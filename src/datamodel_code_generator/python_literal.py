"""Helpers for rendering Python source literals."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from functools import partial
from itertools import chain
from math import isfinite, isnan
from operator import itemgetter
from pprint import PrettyPrinter
from typing import IO, TYPE_CHECKING, Any, ClassVar, Final, Literal, Protocol, TypeAlias, TypeGuard, cast

from typing_extensions import Self, Sentinel, override

from datamodel_code_generator._copy_on_change import unchanged
from datamodel_code_generator._python_syntax import (
    _normalize_string,
    call_text,
    dict_display,
    list_display,
    set_display,
    tuple_display,
)
from datamodel_code_generator._target_unicode import NEWEST_TARGET, is_dotted_python_name, is_python_name, string_repr
from datamodel_code_generator.imports import IMPORT_DATETIME_MODULE, _import_key

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from datamodel_code_generator._format_types import PythonVersion
    from datamodel_code_generator.imports import Import


class PythonCode(str):  # noqa: FURB189 - must behave as str for regex consumers.
    """Python expression rendered without extra quoting."""

    code: str
    __slots__ = ("code",)

    def __new__(cls, code: str, value: str | None = None) -> Self:
        """Initialize with a raw Python expression and optional string value."""
        obj = super().__new__(cls, code if value is None else value)
        obj.code = code
        return obj

    def __repr__(self) -> str:
        """Render the wrapped expression."""
        return self.code


class _ValueCall(ABC):
    """A parser-owned value written as a call of other values: the dataclass a default builds (``_BuiltModel``).

    The runtime expressions among its values are imported (``runtime_expression_imports``) and take the aliases of
    their imports (``rewrite_runtime_expressions``) as those of a list do.
    """

    __slots__ = ()

    @abstractmethod
    def call_values(self) -> tuple[object, ...]:
        """Return the values the call writes, in order."""

    @abstractmethod
    def with_call_values(self, values: tuple[object, ...]) -> _ValueCall:
        """Return the call with ``values`` in place of its values, in order."""


@dataclass(frozen=True, slots=True, eq=False, init=False)
class PythonRuntimeExpression:
    """Parser-owned source expression with import identities kept until finalization."""

    _value: str | None
    import_: Import
    prefix: str
    suffix: str

    def __init__(self, import_: Import, prefix: str, suffix: str, value: str | None = None) -> None:
        """Retain one import identity and generate source only when rendered."""
        object.__setattr__(self, "import_", import_)
        object.__setattr__(self, "prefix", prefix)
        object.__setattr__(self, "suffix", suffix)
        object.__setattr__(self, "_value", value)

    @property
    def code(self) -> str:
        """Render the expression using its current effective import binding."""
        return f"{self.prefix}{self.import_.binding_name}{self.suffix}"

    @property
    def imports(self) -> tuple[Import, ...]:
        """Expose the single import for compatibility with the legacy XML helper."""
        return (self.import_,)

    @classmethod
    def from_import_call(cls, import_: Import, *arguments: str, value: str | None = None) -> Self:
        """Create a call expression that retains its constructor import identity."""
        return cls(import_, "", call_text("", arguments), value)

    def with_import_aliases(self, aliases: Mapping[tuple[str | None, str], Import]) -> Self:
        """Return self unless module-wide import resolution changed a referenced binding."""
        if (import_ := aliases.get(_import_key(self.import_))) is None or import_ is self.import_:
            return self
        return self._with_import(import_)

    def _with_import(self, import_: Import) -> Self:
        """Return the expression with ``import_`` in place of its import."""
        return self.__class__(import_, self.prefix, self.suffix, self._value)

    def __str__(self) -> str:
        """Preserve the explicit semantic value when a caller requested one."""
        return self._value if self._value is not None else self.code

    def __repr__(self) -> str:
        """Render the expression without quoting it in generated source."""
        return self.code

    __hash__ = object.__hash__

    def __deepcopy__(self, _memo: dict[int, object]) -> Self:
        """Share immutable parser-owned expression state across copied model graphs."""
        return self


@dataclass(frozen=True, slots=True, eq=False, init=False, repr=False)
class _LogicalDefault(PythonRuntimeExpression):
    """A default a schema converter read as a logical value: the expression that builds it, its text and physical value.

    The converter cannot know the type a field is written as: the output's mappings and ``--type-overrides`` decide
    it later (``render_prep.write_converted_defaults_in_final_types``), which writes the first of the logical object,
    the text and the physical value the schema encodes it as (an Avro ``int``, ``long``, ``bytes`` or ``fixed``
    value; None for XML Schema, which has none) that a member of the field's type takes. ``kind`` names the logical
    class: ``date``, ``time``, ``datetime``, ``timedelta`` or ``decimal``.
    """

    kind: str
    text: str
    physical: object

    def __init__(self, expression: PythonRuntimeExpression, *, kind: str, text: str, physical: object = None) -> None:
        """Write ``expression``, which writes no value of its own; retain the ``kind``, ``text`` and ``physical``."""
        PythonRuntimeExpression.__init__(self, expression.import_, expression.prefix, expression.suffix)
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "text", text)
        object.__setattr__(self, "physical", physical)

    @override
    def _with_import(self, import_: Import) -> Self:
        """Return the default with ``import_`` in place of its expression's import, keeping its other forms."""
        return self.__class__(
            PythonRuntimeExpression(import_, self.prefix, self.suffix),
            kind=self.kind,
            text=self.text,
            physical=self.physical,
        )


@dataclass(frozen=True, slots=True, eq=False)
class _UnrepresentableDefault:
    """A default a schema converter read as a logical value that the logical class cannot hold, and its physical value.

    An Avro ``timestamp-nanos`` below microsecond precision, a temporal value outside Python's range, a decimal over its
    precision or a duration with months or days: a field with a member of its type that takes the ``physical`` value
    gets it (``render_prep.write_converted_defaults_in_final_types``); any other raises ``error``, the error the
    conversion met.
    """

    physical: object
    error: Exception


def _datetime_expression(suffix: str, *, prefix: str = "") -> PythonRuntimeExpression:
    """Return an expression on the ``datetime`` module, which generated code imports under one alias."""
    return PythonRuntimeExpression(IMPORT_DATETIME_MODULE, prefix, suffix)


def _isoformat_expression(kind: str, text: str) -> PythonRuntimeExpression:
    """Return the expression that builds the ``datetime`` module's ``kind`` (date, time, datetime) from ISO ``text``."""
    return _datetime_expression(call_text(f".{kind}.fromisoformat", (stable_repr(text),)))


def _logical_default(
    expression: PythonRuntimeExpression, kind: str, text: str, physical: object = None
) -> _LogicalDefault:
    """Return ``expression``, which writes no value of its own, as the ``kind`` default a converter read from ``text``.

    ``physical`` is the value the schema encodes it as, None where the schema has none.
    """
    return _LogicalDefault(expression, kind=kind, text=text, physical=physical)


_RFC3339_DATE: Final = r"([0-9]{4})-([0-9]{2})-([0-9]{2})"
_RFC3339_TIME: Final = r"([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]{1,6}))?)?([Zz]|[+-][0-9]{2}:?[0-5][0-9])?"
_RFC3339_PATTERNS: Final = {
    "date": re.compile(_RFC3339_DATE),
    "time": re.compile(_RFC3339_TIME),
    "datetime": re.compile(f"{_RFC3339_DATE}[Tt _]{_RFC3339_TIME}"),
}
"""The texts read as a date, a time or a datetime: RFC 3339 forms, with the separators Pydantic reads from JSON.

ASCII digits only, and offset minutes below 60, as Pydantic reads them.
"""


def _rfc3339_expression(kind: str, text: str) -> PythonRuntimeExpression | None:
    """Return the expression that builds the ``kind`` (date, time, datetime) an RFC 3339 ``text`` gives, or None.

    The value is built from the parts of the text, so it is the same on every Python version, and written as its
    ``isoformat()``, which ``fromisoformat`` reads on every supported Python (``Z`` as ``+00:00``, six fraction
    digits). A text of another form (``20200101``, a week date, a date alone for a datetime, more than six fraction
    digits) or out of range (``2020-02-30``, ``24:00:00``, an offset of a day) gives none.
    """
    if (match := _RFC3339_PATTERNS[kind].fullmatch(text)) is None:
        return None
    parts = match.groups()
    try:
        if kind == "date":
            value: date | time = date(*map(int, parts))
        else:
            hour, minute, second, fraction, offset = parts[-5:]
            value = time(
                int(hour), int(minute), int(second or 0), int((fraction or "").ljust(6, "0")), _rfc3339_offset(offset)
            )
            if kind == "datetime":
                value = datetime.combine(date(*map(int, parts[:3])), value)
    except ValueError:
        return None
    return _isoformat_expression(kind, value.isoformat())


def _rfc3339_offset(offset: str | None) -> tzinfo | None:
    """Return the time zone of an RFC 3339 offset (``Z``, ``+01:00``, ``+0100``), None for none."""
    if offset is None:
        return None
    if offset in {"Z", "z"}:
        return timezone.utc
    digits = offset[1:].replace(":", "")
    delta = timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))
    return timezone(-delta if offset[0] == "-" else delta)


def _text_constructor_expression(import_: Import, text: str) -> PythonRuntimeExpression:
    """Return the call of the constructor ``import_`` on the string literal of ``text``, whose value is ``text``."""
    return PythonRuntimeExpression.from_import_call(import_, stable_repr(text), value=text)


_RUNTIME_EXPRESSION_CONTAINERS = frozenset({list, tuple, set, frozenset})


def _runtime_expression_container_items(value: object) -> Iterable[object] | None:
    """Return only exact built-in literal containers eligible for recursive handling."""
    if type(value) is dict:
        return value.items()
    if isinstance(value, _ValueCall):
        return value.call_values()
    return cast("Iterable[object]", value) if type(value) in _RUNTIME_EXPRESSION_CONTAINERS else None


def runtime_expression_imports(value: object) -> tuple[Import, ...]:
    """Collect imports from parser-owned runtime expressions in built-in literal containers."""
    if isinstance(value, PythonRuntimeExpression):
        return (value.import_,)
    if _runtime_expression_container_items(value) is None:
        return ()

    imports: list[Import] = []
    stack: list[object] = [value]
    seen: dict[int, object] = {}
    while stack:
        value = stack.pop()
        if isinstance(value, PythonRuntimeExpression):
            imports.append(value.import_)
            continue
        if (items := _runtime_expression_container_items(value)) is None:
            continue
        value_id = id(value)
        if value_id in seen:
            continue
        seen[value_id] = value
        stack.extend(items)
    return tuple(imports)


def rewrite_runtime_imports(
    imports: tuple[Import, ...],
    aliases: Mapping[tuple[str | None, str], Import],
) -> tuple[Import, ...]:
    """Return original imports unless module-wide resolution changed a binding."""
    if not aliases:
        return imports
    for index, import_ in enumerate(imports):
        if (aliased_import := aliases.get(_import_key(import_))) is None or aliased_import is import_:
            continue
        rewritten = [*imports[:index], aliased_import]
        rewritten.extend(aliases.get(_import_key(remaining), remaining) for remaining in imports[index + 1 :])
        return tuple(rewritten)
    return imports


def rewrite_runtime_expressions(
    value: object,
    aliases: Mapping[tuple[str | None, str], Import],
) -> object:
    """Alias nested parser-owned runtime expressions while preserving unchanged containers.

    Structural copies are made only after an actual change.
    """
    if isinstance(value, PythonRuntimeExpression):
        return value.with_import_aliases(aliases)
    if type(value) is dict:
        return _rewrite_runtime_mapping(cast("dict[object, object]", value), aliases)
    if (items := _runtime_expression_container_items(value)) is None:
        return value
    rewritten = tuple(rewrite_runtime_expressions(item, aliases) for item in items)
    if unchanged(rewritten, items):
        return value
    if isinstance(value, _ValueCall):
        return value.with_call_values(rewritten)
    return rewritten if type(value) is tuple else type(value)(rewritten)


def _rewrite_runtime_mapping(
    value: dict[object, object],
    aliases: Mapping[tuple[str | None, str], Import],
) -> object:
    """Copy a mapping only when a key or value received an alias."""
    items = tuple(
        (rewrite_runtime_expressions(key, aliases), rewrite_runtime_expressions(item, aliases))
        for key, item in value.items()
    )
    if unchanged(chain.from_iterable(items), chain.from_iterable(value.items())):
        return value
    return dict(items)


class _NonFiniteFloat(float):
    """A parser-owned non-finite float with a source-safe representation."""

    __slots__ = ()

    def __repr__(self) -> str:
        """Render a valid Python expression without changing numeric semantics."""
        return represent_python_value(float(self))

    def __str__(self) -> str:
        """Render a valid Python expression for templates that stringify values."""
        return repr(self)


def _safe_non_finite_float(value: float) -> float:
    """Preserve regular floats while making non-finite parser values source-safe."""
    return _NonFiniteFloat(value) if not isfinite(value) else value


def _converted_float(value: float, *, source_safe_non_finite: bool) -> float:
    """Return a float of a converted schema, source-safe when the converter's caller writes Python source."""
    return _safe_non_finite_float(value) if source_safe_non_finite else value


def _safe_non_finite_value(value: Any) -> Any:
    """Make every non-finite float of a parsed JSON value source-safe, copying only containers that hold one."""
    match value:
        case float():
            return _safe_non_finite_float(value)
        case dict():
            safe_items = {key: _safe_non_finite_value(item) for key, item in value.items()}
            return value if unchanged(safe_items.values(), value.values()) else safe_items
        case list():
            safe_list = [_safe_non_finite_value(item) for item in value]
            return value if unchanged(safe_list, value) else safe_list
    return value


def _semantic_value_text(value: object) -> str:
    """Return parser-internal text without source-literal replacements."""
    return repr(float(value)) if isinstance(value, _NonFiniteFloat) else str(value)


_INTERNAL_TYPE_EXPRESSION_TOKEN = Sentinel("_INTERNAL_TYPE_EXPRESSION_TOKEN")
_INTERNAL_TYPE_EXPRESSION_ERROR = "internal type expressions must be created by the parser"


class _TypeHintSource(Protocol):
    """An object that renders a type hint with the current names of the classes it references."""

    @property
    def type_hint(self) -> str:
        """The type hint with the current class names."""


class _InternalTypeExpression(str):  # noqa: FURB189 - must remain string-compatible for template contexts.
    """A parser-owned Python type expression.

    Public template data never creates this value.  The private token makes the
    raw-expression path unavailable to ordinary API and JSON template data.
    ``source`` is the parser data type the expression was rendered from, when the
    classes it references may still be renamed.
    """

    code: str
    source: _TypeHintSource | None
    __slots__ = ("code", "source")

    def __new__(cls, value: str, token: object, code: str | None = None, source: _TypeHintSource | None = None) -> Self:
        if token is not _INTERNAL_TYPE_EXPRESSION_TOKEN:
            raise TypeError(_INTERNAL_TYPE_EXPRESSION_ERROR)
        obj = super().__new__(cls, value)
        obj.code = value if code is None else code
        obj.source = source
        return obj


def _make_internal_type_expression(value: str, code: str | None = None) -> _InternalTypeExpression:
    """Mark a parser-generated type hint as safe to emit as Python source; an internal ``value`` keeps its source."""
    source = value.source if isinstance(value, _InternalTypeExpression) else None
    return _InternalTypeExpression(value, _INTERNAL_TYPE_EXPRESSION_TOKEN, code, source)


def _make_referencing_type_expression(source: _TypeHintSource) -> _InternalTypeExpression:
    """Mark the type hint of ``source`` so that it can be rendered again once class names are final."""
    return _InternalTypeExpression(source.type_hint, _INTERNAL_TYPE_EXPRESSION_TOKEN, source=source)


def _normalized_safe_python_name(value: object, target: PythonVersion | None, *, dotted: bool = False) -> str | None:
    """Return untrusted data as a plain string when it is a Python name, or Python names joined by dots with ``dotted``.

    Only a ``str`` counts, read without its subclass's overrides, and its names are names of the target Python, the
    newest when ``target`` is None.
    Template keys, option names and the simple type names of built-in templates (``str``, ``datetime.date``) take this
    form; more expressive type syntax belongs to the parser-owned boundary above, since accepting it here would parse
    source at runtime and make this public extension point an execution sink.
    """
    if not isinstance(value, str):
        return None
    normalized_value = _normalize_string(value)
    is_name = is_dotted_python_name if dotted else is_python_name
    return normalized_value if is_name(normalized_value, NEWEST_TARGET if target is None else target) else None


def is_safe_public_type_name(value: object, *, target: PythonVersion | None = None) -> bool:
    """Return whether public data is a bare or dotted Python identifier of the target Python, the newest by default."""
    return _normalized_safe_python_name(value, target, dotted=True) is not None


def represent_untrusted_public_type_name(value: Any, *, target: PythonVersion | None = None) -> str:
    """Render a public type name without admitting executable source syntax.

    A name of the target Python, the newest by default, is written as a name, and any other text as a string.
    """
    if isinstance(value, str):
        if normalized_value := _normalized_safe_python_name(value, target, dotted=True):
            return normalized_value
        return represent_untrusted_python_value(_normalize_string(value))
    return represent_untrusted_python_value(value)


_SetOrder: TypeAlias = Literal["iteration", "repr", "text"]
"""The order of the items of a set display: ``iteration`` as the set yields them, as ``repr()`` writes a set
(``stable_repr``); else by type name, then by the ``repr()`` of each item (``repr``, a string by its rendered text:
``represent_python_value``) or by its rendered text (``text``: ``represent_untrusted_python_value``)."""


def _represent_container(value: object, render: Callable[[Any], str], *, set_order: _SetOrder) -> str | None:
    """Render a dict, list, tuple or set with ``render`` for its items, a set's in ``set_order``; None otherwise."""
    match value:
        case dict():
            return dict_display((render(key), render(item)) for key, item in value.items())
        case list():
            return list_display(map(render, value))
        case tuple():
            return tuple_display(map(render, value))
        case set():
            rows = [
                (type(item).__name__, repr(item) if set_order == "repr" and type(item) is not str else text, text)
                for item in value
                for text in (render(item),)
            ]
            if set_order != "iteration":
                rows.sort(key=itemgetter(0, 1))
            return set_display(text for _, _, text in rows)
    return None


def _has_str_repr(value: object) -> TypeGuard[str]:
    """Return whether ``repr()`` writes a value as it writes a ``str``: a ``str``, or a subclass that keeps it."""
    return isinstance(value, str) and type(value).__repr__ is str.__repr__


def stable_repr(value: object) -> str:
    """Return ``repr()`` of a value as the newest target writes it, whatever interpreter runs.

    ``repr()`` escapes the characters of a string that the running interpreter does not print, which follow its
    Unicode version; here they follow the newest target's, in a string, also of a class that keeps the ``repr()`` of
    ``str``, and in the tuples, lists, sets and dicts that hold one, so a message or a literal reads the same on every
    interpreter. A container that holds itself is written as ``repr()`` writes it again (``[...]``). Any other value
    is its ``repr()``.
    """
    return _stable_repr(value, set())


def _stable_repr(value: object, active: set[int]) -> str:
    """Return ``stable_repr`` of a value inside the containers whose ids ``active`` holds."""
    if _has_str_repr(value):
        return string_repr(_normalize_string(value), NEWEST_TARGET)
    if (recursive := _RECURSIVE_REPRS.get(type(value))) is None:
        return repr(value)
    if (key := id(value)) in active:
        return recursive
    active.add(key)
    try:
        return cast("str", _represent_container(value, partial(_stable_repr, active=active), set_order="iteration"))
    finally:
        active.discard(key)


_RECURSIVE_REPRS: Final[dict[type, str]] = {tuple: "(...)", list: "[...]", set: "set(...)", dict: "{...}"}
"""The containers whose ``repr()`` holds the ``repr()`` of their items, which ``stable_repr`` writes as ``repr()``
does, and what ``repr()`` writes for one inside itself."""


class _StablePrettyPrinter(PrettyPrinter):
    """A ``pprint.PrettyPrinter`` that writes strings as ``stable_repr`` writes them, wrapped where ``pprint`` wraps."""

    @override
    def format(self, object: object, context: dict[int, int], maxlevels: int, level: int) -> tuple[str, bool, bool]:
        """Write a string as ``stable_repr`` does; any other value as ``pprint`` does, its strings so too."""
        if _has_str_repr(object):
            return stable_repr(object), True, False
        return super().format(object, context, maxlevels, level)

    def _pprint_stable_str(
        self,
        text: str,
        stream: IO[str],
        indent: int,
        allowance: int,
        _context: object,
        level: int,
    ) -> None:
        """Write a string too long for its line as the strings ``pprint`` splits it into, each by ``stable_repr``.

        An empty string is written whole, as ``pprint`` writes it, however narrow its line.
        """
        if not text:
            stream.write(stable_repr(text))
            return
        width = self._width  # ty: ignore[missing-attribute]
        if level == 1:
            indent += 1
            allowance += 1
        chunks: list[str] = []
        lines = text.splitlines(keepends=True)
        for index, line in enumerate(lines):
            last_line = index == len(lines) - 1
            if len(rep := stable_repr(line)) <= width - indent - (allowance if last_line else 0):
                chunks.append(rep)
                continue
            parts = re.findall(r"\S*\s*", line)[:-1]
            current = ""
            for part_index, part in enumerate(parts):
                candidate = current + part
                limit = width - indent - (allowance if last_line and part_index == len(parts) - 1 else 0)
                if len(stable_repr(candidate)) > limit:
                    if current:
                        chunks.append(stable_repr(current))
                    current = part
                else:
                    current = candidate
            chunks.append(stable_repr(current))
        if len(chunks) == 1:
            stream.write(chunks[0])
            return
        body = f"\n{' ' * indent}".join(chunks)
        stream.write(f"({body})" if level == 1 else body)

    _dispatch: ClassVar = {**vars(PrettyPrinter)["_dispatch"], str.__repr__: _pprint_stable_str}


def stable_pformat(value: object) -> str:
    """Return ``pprint.pformat()`` of a value with its strings written as ``stable_repr`` writes them."""
    return _StablePrettyPrinter().pformat(value)


def message_repr(value: object) -> str:
    """Return how a message quotes a value a user gave: ``stable_repr`` of it, a string read past its subclass."""
    return stable_repr(_normalize_string(value) if isinstance(value, str) else value)


def represent_python_value(value: Any) -> str:
    """Render a value as a Python expression safe for generated source.

    It is written as ``stable_repr`` writes it, a non-finite float as the call that builds it, a container's subclass
    as the container and a ``str`` subclass by its ``repr()`` (``PythonCode`` as its code): row
    ``legacy-str-subclass-host-repr``, the running interpreter's for one that keeps the ``repr()`` of ``str``.
    """
    match value:
        case float() if isnan(value):
            return "float('nan')"
        case float() if not isfinite(value):
            return "float('inf')" if value > 0 else "float('-inf')"
        case str() if type(value) is not str:
            return repr(value)
    rendered = _represent_container(value, represent_python_value, set_order="repr")
    return stable_repr(value) if rendered is None else rendered


def represent_untrusted_python_value(value: Any) -> str:
    """Render data from a public template context as a non-executing Python literal.

    Unlike :func:`represent_python_value`, this deliberately does not preserve
    ``PythonCode``.  Built-in templates call this at extension-data boundaries;
    parser-owned source fragments remain separate from those boundaries.
    """
    if value is None or type(value) is bool or type(value) is int or type(value) is float:
        return represent_python_value(value)
    if isinstance(value, int):
        return represent_python_value(int.__int__(value))  # noqa: PLC2801 - bypass untrusted subclass overrides
    if isinstance(value, float):
        return represent_python_value(float.__float__(value))  # noqa: PLC2801 - bypass untrusted subclass overrides
    if isinstance(value, str):
        return stable_repr(_normalize_string(value))
    if (rendered := _represent_container(value, represent_untrusted_python_value, set_order="text")) is not None:
        return rendered
    return stable_repr(_normalize_string(str(value)))
