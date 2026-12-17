"""Behaviour signature of a generated module or package, for scripts/behaviour_diff.py.

Usage:
  python -I scripts/_behaviour_signature.py <model.py | package dir> <output model type> [payloads.json]

Prints one JSON object: for each public name its kind, bases, config, fields (canonical type, constraints, required,
aliases, default), enum members, TypedDict read-only keys and positional constructor order; the import path of every
re-exported name in packages; whether pydantic (TypeAdapter) or msgspec (Decoder) can build a validator for each
name. With a payload file, also the verdict (accept / reject / error:<Type>) of every payload and a fingerprint of
the parsed value of each accepted one.

Types are canonical: string annotations are parsed and resolved in the module namespace, module-level aliases are
transparent, NotRequired / Required / ReadOnly are dropped (the required flag carries them) and unions are sets.
Run it in a fresh process per tree: it imports the generated modules.
"""

from __future__ import annotations

import ast
import builtins
import concurrent.futures
import contextlib
import copy
import dataclasses
import enum
import functools
import hashlib
import importlib
import importlib.util
import inspect
import json
import subprocess
import sys
import types
import typing
import warnings
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable

    from _typeshed import DataclassInstance

_Built = TypeVar("_Built")
_Node = TypeVar("_Node")

PYDANTIC_CONFIG_KEYS = (
    "extra",
    "frozen",
    "populate_by_name",
    "validate_by_name",
    "validate_by_alias",
    "serialize_by_alias",
    "use_enum_values",
    "arbitrary_types_allowed",
    "strict",
    "regex_engine",
    "coerce_numbers_to_str",
    "alias_generator",
)
MSGSPEC_CONFIG_KEYS = ("array_like", "tag", "tag_field", "rename", "forbid_unknown_fields", "omit_defaults", "frozen")
DOC_ONLY_KEYS = frozenset({
    "title",
    "description",
    "examples",
    "example",
    "extra_json_schema",
    "json_schema_extra",
    "deprecated",
})
WRAPPERS = frozenset({"NotRequired", "Required", "ReadOnly", "ClassVar", "Final", "InitVar"})
TYPING_ALIASES = {
    "List": "list",
    "Dict": "dict",
    "Set": "set",
    "FrozenSet": "frozenset",
    "Tuple": "tuple",
    "Type": "type",
}
ADAPTED_KINDS = frozenset({"alias", "BaseModel", "RootModel", "pydantic.dataclass", "dataclass", "TypedDict"})
PAYLOAD_CLASS_NAME = "Payload"
MAX_DEPTH = 25


class Context:
    """The namespace annotations of one generated module resolve in.

    A quoted name resolves in it, also the string an alias of another module holds, as `typing.get_type_hints`
    resolves it. In the context of a hint (`hints`) a name that does not resolve raises Python's NameError or
    AttributeError, which makes the model's signature that error; elsewhere it keeps its source text.
    """

    def __init__(self, module: types.ModuleType, root: str | None = None) -> None:
        """Capture the module namespace and the root package name (`root`: the package of the module signed)."""
        self.name = module.__name__
        self.namespace = dict(vars(module))
        self.root = root or module.__name__.split(".")[0]
        self.hint = False
        self._written_in: dict[str, Context] = {}
        self._hints: Context | None = None

    def written_in(self, module_name: object) -> Context:
        """Return the context of the module an annotation is written in; this one when no such module is loaded.

        Python and Pydantic resolve an inherited field's annotation in the module of the class that declares it.
        """
        module = sys.modules.get(module_name) if isinstance(module_name, str) else None
        if module is None or module.__name__ == self.name:
            return self
        if module.__name__ not in self._written_in:
            self._written_in[module.__name__] = Context(module, self.root)
        context = self._written_in[module.__name__]
        return context.hints() if self.hint else context

    def hints(self) -> Context:
        """Return this namespace for a field's annotation, which validation and decoding evaluate as Python does.

        A module-level alias's value is no hint: nothing evaluates it until a hint names it.
        """
        if self._hints is None:
            view = copy.copy(self)
            view.hint = True
            self._hints = view
        return self._hints

    def own(self, obj: object) -> bool:
        """Return whether an object is defined in the generated module or package."""
        module = getattr(obj, "__module__", "") or ""
        return module == self.root or module.startswith(f"{self.root}.")


CONSTRAINT_METADATA = {
    "annotated_types": frozenset({"Gt", "Ge", "Lt", "Le", "Interval", "MultipleOf", "MinLen", "MaxLen", "Len"}),
    "pydantic": frozenset({"StringConstraints", "_PydanticGeneralMetadata", "Strict", "AllowInfNan"}),
}
"""The metadata classes whose fields are single constraints: `conint(ge=1)`, `Field(ge=1)` and `Ge(1)` spell one."""


def _constraint_values(meta: object) -> dict[str, object] | None:
    kind = type(meta)
    if kind.__name__ not in CONSTRAINT_METADATA.get(kind.__module__.split(".")[0], ()):
        return None
    if dataclasses.is_dataclass(meta):
        return {field.name: getattr(meta, field.name) for field in dataclasses.fields(meta)}
    return dict(vars(meta))


def meta_items(meta: object) -> list[str]:
    """Return the constraints of one metadata object independent of how they were spelled; none for doc-only metadata.

    Constraint classes (`CONSTRAINT_METADATA`) give one `key=value` item per set constraint, the `None` placeholders
    of con*() give none, and any other metadata is one item of its own text.
    """
    kind = type(meta)
    if meta is None:
        return []
    if kind.__name__ == "FieldInfo":
        items = [item for inner in getattr(meta, "metadata", ()) for item in meta_items(inner)]
        if discriminator := getattr(meta, "discriminator", None):
            items.append(f"discriminator={discriminator!r}")
        return items
    if (constraints := _constraint_values(meta)) is not None:
        return [f"{key}={value!r}" for key, value in constraints.items() if value is not None]
    if kind.__name__ == "Meta" and kind.__module__.startswith("msgspec"):
        values = {key: getattr(meta, key) for key in dir(meta) if not key.startswith("_") and key not in DOC_ONLY_KEYS}
        values = {key: value for key, value in values.items() if value is not None and not callable(value)}
        return ["Meta(" + ",".join(f"{k}={v!r}" for k, v in sorted(values.items())) + ")"] if values else []
    if dataclasses.is_dataclass(meta) and not isinstance(meta, type):
        values = {field.name: getattr(meta, field.name) for field in dataclasses.fields(meta)}
        values = {key: value for key, value in values.items() if value is not None and key not in DOC_ONLY_KEYS}
        text = f"{kind.__name__}(" + ",".join(f"{k}={v!r}" for k, v in sorted(values.items())) + ")" if values else None
    else:
        text = repr(meta)
    return [] if text is None or " at 0x" in text else [text]


def split_top_level(text: str) -> list[str]:
    """Split a comma-separated type list at bracket depth zero."""
    parts: list[str] = []
    depth = 0
    current = ""
    for char in text:
        depth += (char == "[") - (char == "]")
        if char == "," and depth == 0:
            parts.append(current.strip())
            current = ""
        else:
            current += char
    if current.strip():
        parts.append(current.strip())
    return parts


def _balanced(text: str) -> bool:
    depth = 0
    for char in text:
        depth += (char == "[") - (char == "]")
        if depth < 0:
            return False
    return depth == 0


def union_text(parts: list[str]) -> str:
    """Return a flattened, ordered union of canonical type texts; a single member stands for itself."""
    flat: set[str] = set()
    for part in parts:
        if part.startswith("Union[") and part.endswith("]") and _balanced(part[6:-1]):
            flat.update(split_top_level(part[6:-1]))
        else:
            flat.add(part)
    return next(iter(flat)) if len(flat) == 1 else "Union[" + ", ".join(sorted(flat)) + "]"


def _annotated(inner: str, metas: list[list[str]], *, meta: bool) -> str:
    """Return the text of an annotated type: its constraints sorted, as their order does not change behaviour."""
    texts = sorted(item for items in metas for item in items)
    return f"Annotated[{inner}, {', '.join(texts)}]" if meta and texts else inner


def canonical(tp: object, ctx: Context, *, meta: bool, depth: int = 0, seen: frozenset[int] = frozenset()) -> str:  # ruff: ignore[too-many-return-statements]
    """Return the canonical text of a type; aliases are transparent, classes keep their name."""
    if depth > MAX_DEPTH:
        return "..."
    if tp is None or tp is type(None):
        return "None"
    if isinstance(tp, str):
        try:
            node = ast.parse(tp.strip(), mode="eval").body
        except SyntaxError:
            return tp
        return canonical_node(node, ctx, meta=meta, depth=depth + 1, seen=seen)
    if isinstance(tp, typing.ForwardRef):
        written_in = ctx.written_in(getattr(tp, "__forward_module__", None))
        return canonical(tp.__forward_arg__, written_in, meta=meta, depth=depth + 1, seen=seen)
    if type(tp).__name__ == "TypeAliasType":
        if id(tp) in seen:
            return getattr(tp, "__name__", "...")
        written_in = ctx.written_in(getattr(tp, "__module__", None))
        return canonical(getattr(tp, "__value__", None), written_in, meta=meta, depth=depth + 1, seen=seen | {id(tp)})
    if isinstance(tp, typing.TypeVar):
        return f"~{tp.__name__}"
    origin, args = typing.get_origin(tp), typing.get_args(tp)

    def sub(arg: object) -> str:
        return canonical(arg, ctx, meta=meta, depth=depth + 1, seen=seen)

    if origin is typing.Annotated:
        return _annotated(sub(args[0]), [meta_items(arg) for arg in args[1:]], meta=meta)
    if origin is not None and getattr(origin, "_name", None) in WRAPPERS:
        return sub(args[0])
    if origin is typing.Union or isinstance(tp, types.UnionType):
        return union_text([sub(arg) for arg in args])
    if origin is typing.Literal:
        return "Literal[" + ", ".join(sorted(map(repr, args))) + "]"
    if origin is not None:
        return sub(origin) + (f"[{', '.join(map(sub, args))}]" if args else "")
    if isinstance(tp, type):
        if ctx.own(tp) or tp.__module__ in {"builtins", "typing"}:
            return tp.__qualname__
        return f"{tp.__module__.split('.')[0]}.{tp.__qualname__}"
    if tp is Ellipsis:
        return "..."
    if isinstance(tp, types.ModuleType):
        return f"<module {tp.__name__}>"
    return repr(tp).replace("typing_extensions.", "").replace("typing.", "")


def _resolve(node: ast.expr, ctx: Context) -> object:
    """Return the object a name or attribute expression names; a hint sees only what Python's evaluation sees."""
    if isinstance(node, ast.Name):
        for space in (ctx.namespace, vars(builtins), *(() if ctx.hint else (vars(typing),))):
            if node.id in space:
                return space[node.id]
        msg = f"name {node.id!r} is not defined"
        raise NameError(msg)
    if isinstance(node, ast.Attribute):
        return getattr(_resolve(node.value, ctx), node.attr)
    raise TypeError(type(node).__name__)


def _evaluate(node: ast.expr, ctx: Context) -> object:
    return eval(compile(ast.Expression(node), "<annotation>", "eval"), dict(ctx.namespace))


_UNRESOLVED = object()


def _evaluated(node: ast.expr, ctx: Context) -> object:
    """Return the value of an annotation's expression in the module namespace; `_UNRESOLVED` where it raises."""
    try:
        return _evaluate(node, ctx)
    except Exception:  # ruff: ignore[catch-exception-or-base-exception] - an unresolvable expression keeps its source text
        return _UNRESOLVED


def _value_text(node: ast.expr, ctx: Context) -> str:
    value = _evaluated(node, ctx)
    return ast.unparse(node) if value is _UNRESOLVED else repr(value)


def _meta_node_items(node: ast.expr, ctx: Context) -> list[str]:
    value = _evaluated(node, ctx)
    return [ast.unparse(node)] if value is _UNRESOLVED else meta_items(value)


def _annotated_call_text(node: ast.Call, ctx: Context, *, meta: bool, depth: int, seen: frozenset[int]) -> str:
    """Return the text of a call that builds an Annotated type (pydantic's con*()), else the call's source text."""
    value = _evaluated(node, ctx)
    if typing.get_origin(value) is not typing.Annotated:
        return ast.unparse(node)
    return canonical(value, ctx, meta=meta, depth=depth + 1, seen=seen)


def canonical_node(node: ast.expr, ctx: Context, *, meta: bool, depth: int, seen: frozenset[int]) -> str:  # ruff: ignore[too-many-return-statements]
    """Return the canonical text of a string annotation's expression, resolved in the module namespace."""

    def sub(child: ast.expr) -> str:
        return canonical_node(child, ctx, meta=meta, depth=depth + 1, seen=seen)

    if isinstance(node, ast.Constant):
        if isinstance(node.value, str):
            return canonical(node.value, ctx, meta=meta, depth=depth + 1, seen=seen)
        return "None" if node.value is None else repr(node.value)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return union_text([sub(node.left), sub(node.right)])
    if isinstance(node, ast.List):
        return "[" + ", ".join(map(sub, node.elts)) + "]"
    if isinstance(node, ast.Call):
        return _annotated_call_text(node, ctx, meta=meta, depth=depth, seen=seen)
    if not isinstance(node, (ast.Name, ast.Attribute, ast.Subscript)):
        return ast.unparse(node)
    try:
        resolved = _resolve(node.value if isinstance(node, ast.Subscript) else node, ctx)
    except Exception as exc:
        if ctx.hint and isinstance(exc, (NameError, AttributeError)):
            raise
        return ast.unparse(node)
    if not isinstance(node, ast.Subscript):
        return canonical(resolved, ctx, meta=meta, depth=depth + 1, seen=seen)
    elements = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
    name = getattr(resolved, "_name", None) or getattr(resolved, "__name__", "")
    if name in WRAPPERS:
        return sub(elements[0])
    if name == "Annotated":
        return _annotated(sub(elements[0]), [_meta_node_items(e, ctx) for e in elements[1:]], meta=meta)
    if name in {"Union", "Optional"}:
        return union_text([*map(sub, elements), *(["None"] if name == "Optional" else [])])
    if name == "Literal":
        return "Literal[" + ", ".join(sorted(_value_text(e, ctx) for e in elements)) + "]"
    head = canonical(resolved, ctx, meta=meta, depth=depth + 1, seen=seen)
    return TYPING_ALIASES.get(head, head) + "[" + ", ".join(map(sub, elements)) + "]"


def _default_text(value: object, factory: object = None) -> str:
    if factory is not None:
        return "factory:" + getattr(factory, "__qualname__", type(factory).__name__)
    text = repr(value)
    return "<obj>" if " at 0x" in text else text


def _field(
    ctx: Context,
    annotation: object,
    *,
    required: bool,
    alias: str | None = None,
    validation_alias: str | None = None,
    serialization_alias: str | None = None,
    default: str | None = None,
    metadata: tuple[object, ...] = (),
) -> dict[str, Any]:
    constrained = canonical(annotation, ctx.hints(), meta=True)
    if extra := [item for meta in metadata for item in meta_items(meta)]:
        constrained = _annotated(constrained, [extra], meta=True)
    return {
        "type": canonical(annotation, ctx.hints(), meta=False),
        "ctype": constrained,
        "required": required,
        "alias": alias,
        "validation_alias": validation_alias,
        "serialization_alias": serialization_alias,
        "default": default,
    }


def _positional(cls: type) -> list[str] | None:
    try:
        parameters = inspect.signature(cls).parameters.values()
    except (TypeError, ValueError):
        return None
    return [p.name for p in parameters if p.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD]


def _bases(cls: type) -> list[str]:
    names = []
    for base in cls.__bases__:
        if base is object:
            continue
        generic = getattr(base, "__pydantic_generic_metadata__", None)
        origin = generic.get("origin") if generic else None
        names.append((origin or base).__qualname__.split("[", 1)[0])
    return names


def _annotations(cls: type, ctx: Context) -> dict[str, tuple[Any, Context]]:
    """Return the field annotations of a class and its bases, each with the context of the module declaring it."""
    merged: dict[str, tuple[Any, Context]] = {}
    for klass in reversed(cls.__mro__):
        declared_in = ctx.written_in(klass.__module__)
        merged |= {
            name: (
                typing.ForwardRef(annotation, module=klass.__module__) if isinstance(annotation, str) else annotation,
                declared_in,
            )
            for name, annotation in (getattr(klass, "__annotations__", {}) or {}).items()
        }
    return merged


def _pydantic_item(cls: type, ctx: Context) -> dict[str, Any] | None:
    try:
        import pydantic  # ruff: ignore[import-outside-top-level]
        from pydantic_core import PydanticUndefined  # ruff: ignore[import-outside-top-level]
    except ImportError:
        return None
    if not issubclass(cls, pydantic.BaseModel):
        return None
    with contextlib.suppress(Exception):
        cls.model_rebuild(raise_errors=False, _types_namespace=ctx.namespace)
    config = {
        key: repr(cls.model_config.get(key)) for key in PYDANTIC_CONFIG_KEYS if cls.model_config.get(key) is not None
    }
    fields = cls.model_fields
    if issubclass(cls, pydantic.RootModel):
        info = fields.get("root")
        return {
            "kind": "RootModel",
            "bases": _bases(cls),
            "config": config,
            "root": canonical(info.annotation, ctx.hints(), meta=False) if info else None,
            "croot": _field(ctx, info.annotation, required=True, metadata=tuple(info.metadata))["ctype"]
            if info
            else None,
            "default": None
            if info is None or info.is_required()
            else _default_text(info.default, info.default_factory),
        }
    out = {}
    for name, info in fields.items():
        required = info.is_required()
        default = None if info.default is PydanticUndefined else info.default
        out[name] = _field(
            ctx,
            info.annotation,
            required=required,
            alias=info.alias,
            validation_alias=None if info.validation_alias is None else repr(info.validation_alias),
            serialization_alias=info.serialization_alias,
            default=None if required else _default_text(default, info.default_factory),
            metadata=(*info.metadata, *([f"discriminator={info.discriminator!r}"] if info.discriminator else [])),
        )
    return {"kind": "BaseModel", "bases": _bases(cls), "config": config, "fields": out}


def _enum_item(cls: type[enum.Enum]) -> dict[str, Any]:
    flags = (enum.IntEnum, getattr(enum, "StrEnum", None), enum.IntFlag, enum.Flag)
    base = next((b.__name__ for b in cls.__mro__[1:] if b in flags), None) or next(
        (b.__name__ for b in cls.__mro__[1:] if b in {str, int, float}), None
    )
    return {
        "kind": "Enum",
        "bases": _bases(cls),
        "enum_base": base,
        "members": {name: repr(member.value) for name, member in cls.__members__.items()},
    }


def _no_extra_items() -> object:
    try:
        import typing_extensions  # ruff: ignore[import-outside-top-level]
    except ImportError:
        return object()
    return getattr(typing_extensions, "NoExtraItems", object())


def _is_typeddict(obj: type) -> bool:
    """Return whether a class is a TypedDict of typing or typing_extensions (typing's check misses the latter)."""
    try:
        import typing_extensions  # ruff: ignore[import-outside-top-level]
    except ImportError:
        return typing.is_typeddict(obj)
    return typing_extensions.is_typeddict(obj)


QUALIFIERS = frozenset({"NotRequired", "Required", "ReadOnly", "Annotated"})


def qualifiers(annotation: object) -> set[str]:
    """Return the NotRequired / Required / ReadOnly wrappers of a TypedDict annotation, also of a string one.

    The class's required and read-only keys miss wrappers that `from __future__ import annotations` left as strings.
    """
    found: set[str] = set()
    if isinstance(annotation, typing.ForwardRef):
        annotation = annotation.__forward_arg__
    if isinstance(annotation, str):
        try:
            node: ast.expr | None = ast.parse(annotation.strip(), mode="eval").body
        except SyntaxError:
            return found
        while isinstance(node, ast.Subscript):
            if (name := _dotted_name(node.value).rpartition(".")[2]) not in QUALIFIERS:
                break
            found.add(name)
            node = node.slice.elts[0] if isinstance(node.slice, ast.Tuple) else node.slice
        return found
    while (name := getattr(typing.get_origin(annotation), "_name", None) or "") in QUALIFIERS or (
        typing.get_origin(annotation) is typing.Annotated
    ):
        found.add(name or "Annotated")
        annotation = typing.get_args(annotation)[0]
    return found


def _dotted_name(node: ast.expr) -> str:
    if isinstance(node, ast.Attribute):
        return f"{_dotted_name(node.value)}.{node.attr}"
    return node.id if isinstance(node, ast.Name) else ""


def _typed_dict_item(cls: type, ctx: Context) -> dict[str, Any]:
    required_keys = getattr(cls, "__required_keys__", frozenset())
    annotations = _annotations(cls, ctx)
    wrappers = {name: qualifiers(tp) for name, (tp, _) in annotations.items()}
    required = {
        name
        for name, found in wrappers.items()
        if "Required" in found or ("NotRequired" not in found and name in required_keys)
    }
    readonly = set(getattr(cls, "__readonly_keys__", frozenset())) | {n for n, f in wrappers.items() if "ReadOnly" in f}
    config = {}
    for key in ("__closed__", "__extra_items__"):
        value = getattr(cls, key, None)
        if value is not None and value is not _no_extra_items():
            config[key.strip("_")] = (
                canonical(value, ctx.hints(), meta=True) if key == "__extra_items__" else repr(value)
            )
    return {
        "kind": "TypedDict",
        "bases": [b.__qualname__ for b in getattr(cls, "__orig_bases__", ()) if isinstance(b, type)],
        "config": config,
        "readonly": sorted(readonly),
        "fields": {
            name: _field(declared_in, tp, required=name in required) for name, (tp, declared_in) in annotations.items()
        },
    }


def _struct_item(cls: type, ctx: Context) -> dict[str, Any]:
    annotations = _annotations(cls, ctx)
    names = cls.__struct_fields__  # ty: ignore[missing-attribute]
    defaults = cls.__struct_defaults__  # ty: ignore[missing-attribute]
    required_count = len(names) - len(defaults)
    encoded = getattr(cls, "__struct_encode_fields__", names)
    struct_config = getattr(cls, "__struct_config__", None)
    config = {
        key: repr(getattr(struct_config, key))
        for key in MSGSPEC_CONFIG_KEYS
        if getattr(struct_config, key, None) not in {None, False}
    }
    fields = {}
    for index, name in enumerate(names):
        default = None
        if index >= required_count:
            value = defaults[index - required_count]
            default = _default_text(
                value, getattr(value, "factory", None) if type(value).__name__ == "Factory" else None
            )
        annotation, declared_in = annotations.get(name, (None, ctx))
        fields[name] = _field(
            declared_in,
            annotation,
            required=index < required_count,
            alias=encoded[index] if encoded[index] != name else None,
            default=default,
        )
    return {
        "kind": "msgspec.Struct",
        "bases": _bases(cls),
        "config": config,
        "fields": fields,
        "positional": _positional(cls),
    }


def _dataclass_item(cls: type[DataclassInstance], ctx: Context) -> dict[str, Any]:
    annotations = _annotations(cls, ctx)
    fields = {}
    for field in dataclasses.fields(cls):
        factory = None if field.default_factory is dataclasses.MISSING else field.default_factory
        has_default = field.default is not dataclasses.MISSING or factory is not None
        annotation, declared_in = annotations.get(field.name, (field.type, ctx))
        fields[field.name] = _field(
            declared_in,
            annotation,
            required=not has_default,
            default=_default_text(field.default, factory) if has_default else None,
        )
    kind = "pydantic.dataclass" if hasattr(cls, "__pydantic_validator__") else "dataclass"
    return {"kind": kind, "bases": _bases(cls), "fields": fields, "positional": _positional(cls)}


def item_signature(  # ruff: ignore[too-many-return-statements]
    name: str, obj: object, ctx: Context, *, callables: bool = False
) -> dict[str, Any]:
    """Return the behaviour signature of one public name.

    With `callables` (the modules of a target package: a client, a server) a plain class also lists the
    signatures of its methods and a function its own (`_callable_text`): their parameters are the target's
    behaviour, as the fields are a model's.
    """
    if isinstance(obj, type):
        if obj.__name__ != name or not ctx.own(obj):
            return {"kind": "alias", "type": canonical(obj, ctx, meta=True)}
        if (pydantic_item := _pydantic_item(obj, ctx)) is not None:
            return pydantic_item
        if issubclass(obj, enum.Enum):
            return _enum_item(obj)
        if _is_typeddict(obj):
            return _typed_dict_item(obj, ctx)
        if hasattr(obj, "__struct_fields__"):
            return _struct_item(obj, ctx)
        if dataclasses.is_dataclass(obj):
            return _dataclass_item(obj, ctx)
        return {"kind": "class", "bases": _bases(obj), **({"methods": _methods(obj)} if callables else {})}
    if (
        type(obj).__name__ == "TypeAliasType"
        or typing.get_origin(obj) is not None
        or isinstance(obj, (typing.TypeVar, typing.ForwardRef, str, types.UnionType))
        or obj is None
    ):
        return {"kind": "alias", "type": canonical(obj, ctx, meta=True)}
    if callable(obj):
        return {"kind": "function", **({"signature": _callable_text(obj)} if callables else {})}
    return {"kind": "other", "type": type(obj).__name__}


def _annotation_text(annotation: object) -> str:
    """Return an annotation as text: a postponed one as written, none as empty."""
    if annotation is inspect.Parameter.empty:
        return ""
    return annotation if isinstance(annotation, str) else inspect.formatannotation(annotation)


def _callable_text(obj: Callable[..., object]) -> str:
    """Return a callable's parameters (kind, name, annotation, default) and return annotation as text.

    Defaults read as `_default_text` writes them, so a sentinel's address never differs between two runs.
    """
    try:
        signature = inspect.signature(obj)
    except (TypeError, ValueError):
        return "<no signature>"
    parameters = [
        f"{parameter.kind.name} {parameter.name}"
        + (f": {annotation}" if (annotation := _annotation_text(parameter.annotation)) else "")
        + ("" if parameter.default is parameter.empty else f" = {_default_text(parameter.default)}")
        for parameter in signature.parameters.values()
    ]
    return f"({', '.join(parameters)}) -> {_annotation_text(signature.return_annotation)}"


def _methods(cls: type) -> dict[str, str]:
    """Return the signature of each method a class defines: its public ones, `__init__` and `__call__`."""
    methods = {}
    for name, member in vars(cls).items():
        function = getattr(member, "__func__", member)
        if inspect.isfunction(function) and (not name.startswith("_") or name in {"__init__", "__call__"}):
            methods[name] = _callable_text(function)
    return methods


def defined_names(tree: ast.Module) -> list[str]:
    """Return the public names a module defines at top level, in source order."""
    names: dict[str, None] = {}
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
            names[node.name] = None
        elif isinstance(node, ast.Assign):
            names.update(dict.fromkeys(target.id for target in node.targets if isinstance(target, ast.Name)))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names[node.target.id] = None
        elif type(node).__name__ == "TypeAlias":
            names[node.name.id] = None  # ty: ignore[missing-attribute]
    return [name for name in names if not name.startswith("_") and name != "model_config"]


TREE_ROOT = [""]
TARGETS_FLAG = "--targets"
"""The command-line flag of a run whose target packages are signed beside its models (`run_signature`)."""


def _error_text(kind: str, message: str, limit: int) -> str:
    """Return the exception class name and the first line of its message, the tree's location written as `<tree>`."""
    if TREE_ROOT[0]:
        message = message.replace(TREE_ROOT[0], "<tree>")
    text = message.splitlines()[0][:limit] if message else ""
    return f"{kind}: {text}"


def _short_error(exc: BaseException, limit: int = 80) -> str:
    """Return the exception's class and first line, the tree's location written as `<tree>`."""
    return _error_text(type(exc).__name__, str(exc), limit)


STRING_FORMATS = {
    "date-time": "2000-01-01T00:00:00Z",
    "date": "2000-01-01",
    "time": "00:00:00Z",
    "duration": "PT1S",
    "uuid": "00000000-0000-4000-8000-000000000000",
    "email": "a@example.com",
    "uri": "https://example.com",
    "ipv4": "127.0.0.1",
    "ipv6": "::1",
    "hostname": "example.com",
}
EXAMPLE_DEPTH = 8
MIN_ITEMS_CAP = 10
EXAMPLE_KEYWORDS = frozenset({
    "$ref",
    "const",
    "enum",
    "anyOf",
    "oneOf",
    "allOf",
    "type",
    "properties",
    "additionalProperties",
    "prefixItems",
    "items",
    "minItems",
    "format",
    "minLength",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "required",
})
_NO_INSTANCE = object()


def _ref_target(ref: str, root: dict[str, Any]) -> object:
    node: object = root
    for part in ref.removeprefix("#/").split("/"):
        node = node.get(part.replace("~1", "/").replace("~0", "~")) if isinstance(node, dict) else None
    return node


def _example_number(schema: dict[str, Any], *, integer: bool) -> float:
    """Return a number inside every bound of the schema (0 when it allows it)."""
    low = high = None
    low_open = high_open = False
    for key, is_open in (("minimum", False), ("exclusiveMinimum", True)):
        bound = schema.get(key)
        if isinstance(bound, (int, float)) and not isinstance(bound, bool) and (low is None or bound >= low):
            low, low_open = bound, is_open
    for key, is_open in (("maximum", False), ("exclusiveMaximum", True)):
        bound = schema.get(key)
        if isinstance(bound, (int, float)) and not isinstance(bound, bool) and (high is None or bound <= high):
            high, high_open = bound, is_open
    value: float = 0
    if low is not None and (value < low or (low_open and value <= low)):
        value = low + _gap(low, high) if low_open else low
    if high is not None and (value > high or (high_open and value >= high)):
        value = high - _gap(low, high) if high_open else high
    if isinstance(step := schema.get("multipleOf"), (int, float)) and step > 0:
        value = -(-value // step) * step
        if high is not None and (value > high or (high_open and value >= high)):
            value -= step
    return int(value) if integer else float(value)


def _gap(low: float | None, high: float | None) -> float:
    """Return the distance from an exclusive bound to the example: 1, or half the interval when it is narrower."""
    return 1 if low is None or high is None or high - low > 1 else (high - low) / 2


def _scalar_example(schema: dict[str, object], kind: object) -> object:
    """Return the example of a schema of `kind` with no properties or items to reach (None where `kind` is unknown)."""
    match kind:
        case "object":
            return {}
        case "string":
            text = STRING_FORMATS.get(schema.get("format", ""), "a")
            if schema.get("format") not in STRING_FORMATS:
                text *= max(_int_keyword(schema, "minLength", 1), 1)
            return text
        case "integer" | "number":
            return _example_number(schema, integer=kind == "integer")
        case "boolean":
            return False
    return None


def example_value(schema: object, *, unpacks: bool = False) -> object:
    """Return a value of a JSON Schema that reaches every property, item and map value once.

    The value is the validator's own schema's witness: string keywords on a date or UUID, constraints the validator
    can only apply at validation time, nested models behind optional fields are all exercised. Patterns are not
    honoured; a value they reject is a plain rejection, never a crash. The schema's definitions are under `$defs`;
    with `unpacks` its root is read the way pydantic's own build writes it (`_Definitions.root_example`).
    """
    root = schema if isinstance(schema, dict) else {}
    entry = {key: value for key, value in root.items() if key != "$defs"} if isinstance(schema, dict) else schema
    return _Definitions(root, [entry], unpacks=unpacks).root_example(entry)


def _probe(validate: Callable[[object], object], rejection: tuple[type[Exception], ...], example: object) -> str:
    """Validate the example of a validator's own schema: an exception other than a rejection makes the name unusable."""
    try:
        validate(example)
    except rejection:
        return "reject"
    except Exception as exc:  # ruff: ignore[catch-exception-or-base-exception] - the failure is the result
        return "error:" + _short_error(exc)
    return "accept"


def _schema_or_none(build: Callable[[], _Built]) -> _Built | None:
    try:
        return build()
    except Exception:  # ruff: ignore[catch-exception-or-base-exception] - without a schema the probe validates None
        return None


def _json_refs(schema: object) -> list[str]:
    """Return the `$ref`s written in a JSON Schema, without following them, where pydantic's count of them reads them.

    pydantic (`GenerateJsonSchema.get_json_ref_counts`) skips `examples` lists and stops at a dict whose `$ref` is not
    text (a property named `$ref`).
    """
    refs: list[str] = []
    stack = [schema]
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, dict) and isinstance(ref := node.get("$ref", ""), str):
            if "$ref" in node:
                refs.append(ref)
            stack.extend(value for key, value in node.items() if key != "examples" or not isinstance(value, list))
    return refs


def _refs_reaching(edges: dict[str, list[str]], targets: set[str]) -> set[str]:
    """Return the refs of `edges` from which one of `targets` is reached in one step or more."""
    backward: dict[str, list[str]] = {}
    for ref, refs in edges.items():
        for target in refs:
            backward.setdefault(target, []).append(ref)
    reaching: set[str] = set()
    stack = [ref for target in targets for ref in backward.get(target, [])]
    while stack:
        if (ref := stack.pop()) not in reaching:
            reaching.add(ref)
            stack.extend(backward.get(ref, []))
    return reaching


def _on_cycles(edges: dict[_Node, list[_Node]]) -> set[_Node]:
    """Return the nodes of `edges` that reach themselves (Tarjan's strongly connected components, without recursion)."""
    index: dict[_Node, int] = {}
    low: dict[_Node, int] = {}
    stack: list[_Node] = []
    on_stack: set[_Node] = set()
    cyclic: set[_Node] = set()
    for start, first in edges.items():
        if start in index:
            continue
        index[start] = low[start] = len(index)
        stack.append(start)
        on_stack.add(start)
        work = [(start, iter(first))]
        while work:
            ref, children = work[-1]
            for child in children:
                if child not in index:
                    index[child] = low[child] = len(index)
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(edges[child])))
                    break
                if child in on_stack:
                    low[ref] = min(low[ref], index[child])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[ref])
                if low[ref] == index[ref]:
                    at = stack.index(ref)
                    component = stack[at:]
                    del stack[at:]
                    on_stack.difference_update(component)
                    if len(component) > 1 or ref in edges[ref]:
                        cyclic.update(component)
    return cyclic


class _Definitions:
    """JSON Schema definitions read for probe examples the same way whichever spelling pydantic chose for them.

    pydantic writes an alias of a model (`TypeAliasType`, `type X = Model`) either as a `$ref` to the model's
    definition or as a copy of its body, depending on the names built before it. So that a name's example depends only
    on its own type graph:
    - a chain of definitions that are only a `$ref` is one hop, so both spellings unfold to the same tree;
    - a root is unpacked the way pydantic's own build unpacks it (`root_example`);
    - whether a definition is recursive is decided on the definitions merged where their bodies, as the example reads
      them, are equal (a copy is equal to its original);
    - past the depth cut the example is the definition's minimal valid value, computed once for all definitions.
    """

    def __init__(self, root: dict[str, object], entries: list[object], *, unpacks: bool) -> None:
        self._root = root
        self._unpacks = unpacks
        self._resolved: dict[str, str] = {}
        edges: dict[str, list[str]] = {}
        stack = [ref for entry in entries for ref in _json_refs(entry)]
        while stack:
            if (ref := stack.pop()) not in edges:
                edges[ref] = _json_refs(target) if isinstance(target := _ref_target(ref, root), dict) else []
                stack.extend(edges[ref])
        missing = {ref for ref in edges if not isinstance(_ref_target(ref, root), dict)}
        self.broken = missing | _refs_reaching(edges, missing)
        self._body: dict[str, object] = {}
        self._refs: dict[str, list[str]] = {}
        self._merges: dict[str, list[str]] = {}
        shapes: dict[str, str] = {}
        stack = [self.resolve(ref) for entry in entries for ref in _json_refs(entry)]
        while stack:
            if (key := stack.pop()) in self._body:
                continue
            self._body[key] = body = _ref_target(key, root)
            self._refs[key], self._merges[key] = refs, merges = [], []
            shapes[key] = json.dumps(self._project(body, refs, merges), sort_keys=True)
            stack.extend(refs)
        self._classes = self._quotient(shapes)
        edges_of_classes: dict[int, list[int]] = {}
        for key, refs in self._refs.items():
            edges_of_classes.setdefault(self._classes[key], []).extend(self._classes[ref] for ref in refs)
        self._cyclic = _on_cycles(edges_of_classes)
        self._minimal_values = self._minimal_fixpoint()

    def resolve(self, ref: str) -> str:
        """Return the definition a `$ref` reaches through definitions that are only a `$ref` (siblings ignored)."""
        if (done := self._resolved.get(ref)) is not None:
            return done
        chain: list[str] = []
        key = ref
        while key not in chain:
            chain.append(key)
            target = _ref_target(key, self._root)
            if not (isinstance(target, dict) and isinstance(target.get("$ref"), str)):
                break
            key = target["$ref"]
        for link in chain:
            self._resolved[link] = key
        return key

    def _project(self, schema: object, refs: list[str], merges: list[str]) -> object:
        """Return the keywords of `schema` an example reads, each `$ref` as a mark; collect the definitions it names."""
        if not isinstance(schema, dict):
            return schema
        if isinstance(ref := schema.get("$ref"), str):
            refs.append(self.resolve(ref))
            return "@"
        projected: dict[str, object] = {}
        for key in EXAMPLE_KEYWORDS & schema.keys():
            value = schema[key]
            if key in {"anyOf", "oneOf", "allOf", "prefixItems"} and isinstance(value, list):
                projected[key] = [self._project(sub, refs, merges) for sub in value]
            elif key == "properties" and isinstance(value, dict):
                projected[key] = [[name, self._project(sub, refs, merges)] for name, sub in value.items()]
            elif key in {"items", "additionalProperties"}:
                projected[key] = self._project(value, refs, merges)
            else:
                projected[key] = value
        if isinstance(parts := schema.get("allOf"), list):
            merges.extend(self.resolve(ref) for part in parts if isinstance(ref := _part_ref(part), str))
        return projected

    def _quotient(self, shapes: dict[str, str]) -> dict[str, int]:
        """Return each definition's class: definitions are in one class while their bodies and references match."""
        ids: dict[object, int] = {}
        classes = {key: ids.setdefault(shape, len(ids)) for key, shape in shapes.items()}
        count = len(ids)
        while True:
            ids = {}
            classes = {
                key: ids.setdefault((classes[key], tuple(classes[ref] for ref in self._refs[key])), len(ids))
                for key in self._body
            }
            if len(ids) == count:
                return classes
            count = len(ids)

    def _minimal_fixpoint(self) -> dict[str, object]:
        """Return each definition's minimal value that has one, the same whatever order the definitions come in.

        Each round builds values only from the values of the rounds before it, and looks again only at the definitions
        whose references (their own, or those of the definitions their `allOf` merges) got a value in the last round.
        """
        watchers: dict[str, set[str]] = {}
        for key in self._body:
            merged: set[str] = set()
            stack = [key]
            while stack:
                if (part := stack.pop()) not in merged:
                    merged.add(part)
                    stack.extend(self._merges[part])
                    for ref in self._refs[part]:
                        watchers.setdefault(ref, set()).add(key)
        values: dict[str, object] = {}
        layer = set(self._body)
        while layer:
            found = {
                key: value for key in layer if (value := self._minimal(self._body[key], values)) is not _NO_INSTANCE
            }
            values.update(found)
            layer = {watcher for key in found for watcher in watchers.get(key, ()) if watcher not in values}
        return values

    def _minimal(self, schema: object, known: dict[str, object]) -> object:
        """Return the smallest valid value of `schema` from the definitions' values in `known`, or `_NO_INSTANCE`.

        Required properties only, None where null is allowed, `[]` where no item is required, the first branch that
        has a value; scalars as `example_value` writes them.
        """
        if not isinstance(schema, dict):
            return None
        if isinstance(ref := schema.get("$ref"), str):
            return known.get(self.resolve(ref), _NO_INSTANCE)
        if (fixed := _fixed_value(schema)) is not _NO_INSTANCE:
            return fixed
        for key in ("anyOf", "oneOf"):
            if isinstance(branches := schema.get(key), list) and branches:
                values = (self._minimal(branch, known) for branch in branches)
                return (
                    None
                    if any(isinstance(branch, dict) and branch.get("type") == "null" for branch in branches)
                    else next((value for value in values if value is not _NO_INSTANCE), _NO_INSTANCE)
                )
        if isinstance(parts := schema.get("allOf"), list) and parts:
            return self._minimal(self._merged(schema, parts), known)
        return self._minimal_of_type(schema, known)

    def _minimal_of_type(self, schema: dict[str, object], known: dict[str, object]) -> object:
        """Return `_minimal` of a schema read by its `type`."""
        kind = schema.get("type")
        if isinstance(kind, list):
            if "null" in kind:
                return None
            kind = next(iter(kind), None)
        match kind:
            case "object" | None if "properties" in schema or "additionalProperties" in schema:
                properties = schema.get("properties")
                properties = properties if isinstance(properties, dict) else {}
                required = schema.get("required")
                value = {
                    name: self._minimal(properties[name], known)
                    for name in (required if isinstance(required, list) else ())
                    if name in properties
                }
                return _NO_INSTANCE if any(item is _NO_INSTANCE for item in value.values()) else value
            case "array":
                if isinstance(prefix := schema.get("prefixItems"), list):
                    items = [self._minimal(sub, known) for sub in prefix]
                else:
                    count = min(_int_keyword(schema, "minItems", 0), MIN_ITEMS_CAP)
                    items = [self._minimal(schema.get("items", {}), known)] * count if count else []
                return _NO_INSTANCE if any(item is _NO_INSTANCE for item in items) else items
        return _scalar_example(schema, kind)

    def _merged(self, schema: dict[str, object], parts: list[object]) -> dict[str, object]:
        """Return `schema` with the keywords of its `allOf` parts it does not set itself."""
        merged = {key: value for key, value in schema.items() if key != "allOf"}
        for part in parts:
            target = _ref_target(self.resolve(ref), self._root) if isinstance(ref := _part_ref(part), str) else part
            if isinstance(target, dict):
                merged = {**target, **merged}
        return merged

    def example(self, schema: object, depth: int = 0) -> object:  # ruff: ignore[too-many-return-statements]
        """Return a value of `schema` that reaches every property, item and map value once, down to the depth cut."""
        if depth > EXAMPLE_DEPTH or not isinstance(schema, dict):
            return None if (value := self._minimal(schema, self._minimal_values)) is _NO_INSTANCE else value
        if isinstance(ref := schema.get("$ref"), str):
            return self.example(self._body.get(self.resolve(ref)), depth + 1)
        if (fixed := _fixed_value(schema)) is not _NO_INSTANCE:
            return fixed
        for key in ("anyOf", "oneOf"):
            if isinstance(branches := schema.get(key), list) and branches:
                chosen = next(
                    (branch for branch in branches if not (isinstance(branch, dict) and branch.get("type") == "null")),
                    branches[0],
                )
                return self.example(chosen, depth + 1)
        if isinstance(parts := schema.get("allOf"), list) and parts:
            return self.example(self._merged(schema, parts), depth + 1)
        kind = schema.get("type")
        if isinstance(kind, list):
            kind = next((name for name in kind if name != "null"), "null")
        match kind:
            case "object" | None if "properties" in schema or "additionalProperties" in schema:
                properties = schema.get("properties") or {}
                value = {name: self.example(sub, depth + 1) for name, sub in properties.items()}
                if isinstance(extra := schema.get("additionalProperties"), dict):
                    key = "a"
                    while key in properties:
                        key += "_"
                    value[key] = self.example(extra, depth + 1)
                return value
            case "array":
                if isinstance(prefix := schema.get("prefixItems"), list):
                    return [self.example(sub, depth + 1) for sub in prefix]
                item = self.example(schema.get("items", {}), depth + 1)
                return [item] * min(max(schema.get("minItems", 1), 1), MIN_ITEMS_CAP)
        return _scalar_example(schema, kind)

    def root_example(self, entry: object) -> object:
        """Return a name's example from its entry, unpacked (with `unpacks`) the way pydantic's own build unpacks it.

        A lone `$ref` is followed without a hop; a `$ref` with siblings (a RootModel's `{"$ref", "title"}`) is a hop, as
        pydantic never unpacks it. A body reached starts at depth 0, or 1 where it lies on a cycle. msgspec never
        unpacks.
        """
        if not self._unpacks:
            return self.example(entry)
        node, key, seen = entry, None, set()
        while (
            isinstance(node, dict)
            and node.keys() == {"$ref"}
            and isinstance(ref := node["$ref"], str)
            and ref not in seen
        ):
            seen.add(key := ref)
            node = _ref_target(ref, self._root)
        if key is None or (isinstance(node, dict) and isinstance(node.get("$ref"), str)):
            return self.example(node)
        return self.example(node, 1 if self._classes.get(self.resolve(key)) in self._cyclic else 0)


def _int_keyword(schema: dict[str, object], keyword: str, default: int) -> int:
    """Return the integer `keyword` of `schema` (`default` where it is absent or not an integer)."""
    return value if isinstance(value := schema.get(keyword, default), int) else default


def _fixed_value(schema: dict[str, object]) -> object:
    """Return the value a `const` or a non-empty `enum` (its first member) fixes, or `_NO_INSTANCE`."""
    if "const" in schema:
        return schema["const"]
    members = schema.get("enum")
    return members[0] if isinstance(members, list) and members else _NO_INSTANCE


def _part_ref(part: object) -> object:
    """Return the `$ref` of an `allOf` part (None where it has none)."""
    return part.get("$ref") if isinstance(part, dict) else None


def _probe_examples(
    names: list[str],
    shared: Callable[[list[str]], tuple[dict[str, object], dict[str, object]]],
    own: Callable[[str], object],
    *,
    unpacks: bool,
) -> dict[str, object]:
    """Return each name's probe example, drawn from one build of the names' JSON Schemas with shared definitions.

    `shared` builds the schemas of the names it is given at once, the definitions shared (`$defs`), so the module costs
    one build where a build per name is quadratic in it; `_Definitions` keeps a name's example independent of the
    names built with it. Where the shared build raises, each half of the names is built again, down to a single name
    built by `own`. A name whose schema reaches a `$ref` the shared definitions lack is built by `own` too: pydantic
    leaves out a definition invalid for JSON Schema, where the name's own build raises.
    """
    if (built := _schema_or_none(functools.partial(shared, names))) is None:
        if len(names) <= 1:
            return {
                name: example_value(_schema_or_none(functools.partial(own, name)), unpacks=unpacks) for name in names
            }
        half = len(names) // 2
        return {
            **_probe_examples(names[:half], shared, own, unpacks=unpacks),
            **_probe_examples(names[half:], shared, own, unpacks=unpacks),
        }
    entries, defs = built
    definitions = _Definitions({"$defs": defs}, list(entries.values()), unpacks=unpacks)
    return {
        name: example_value(_schema_or_none(functools.partial(own, name)), unpacks=unpacks)
        if not definitions.broken.isdisjoint(_json_refs(entries[name]))
        else definitions.root_example(entries[name])
        for name in names
    }


def _usability(
    module: types.ModuleType, items: dict[str, Any], output_model_type: str
) -> tuple[str, dict[str, str], dict[str, str]]:
    """Return whether a validator can be built for each public name (msgspec Decoder or pydantic TypeAdapter).

    Each name's validator also validates one example of its own JSON Schema (the probe): pydantic applies some
    constraints only while validating, e.g. `min_length` on a UUID raises TypeError on every value.
    """
    results: dict[str, str] = {}
    if output_model_type == "msgspec.Struct":
        import msgspec  # ruff: ignore[import-outside-top-level]

        types_: dict[str, object] = {}
        for name, item in items.items():
            obj = module.__dict__[name]
            if item["kind"] not in {"msgspec.Struct", "alias"} or (
                isinstance(obj, type) and not issubclass(obj, msgspec.Struct)
            ):
                continue
            try:
                msgspec.json.Decoder(obj)
            except Exception as exc:  # ruff: ignore[catch-exception-or-base-exception] - the failure is the result
                results[name] = _short_error(exc)
                continue
            results[name] = "ok"
            types_[name] = obj

        def components(names: list[str]) -> tuple[dict[str, object], dict[str, object]]:
            schemas, defs = msgspec.json.schema_components([types_[name] for name in names])
            return dict(zip(names, schemas, strict=True)), defs

        examples = _probe_examples(
            list(types_), components, lambda name: msgspec.json.schema(types_[name]), unpacks=False
        )
        probes = {
            name: _probe(functools.partial(msgspec.convert, type=obj), (msgspec.ValidationError,), examples[name])
            for name, obj in types_.items()
        }
        return "decoders", results, probes
    import pydantic  # ruff: ignore[import-outside-top-level]

    adapters: dict[str, pydantic.TypeAdapter[object]] = {}
    for name, item in items.items():
        if item["kind"] not in ADAPTED_KINDS:
            continue
        try:
            adapters[name] = pydantic.TypeAdapter(module.__dict__[name])
        except Exception as exc:  # ruff: ignore[catch-exception-or-base-exception] - the failure is the result
            results[name] = _short_error(exc)
            continue
        results[name] = "ok"

    def definitions(names: list[str]) -> tuple[dict[str, object], dict[str, object]]:
        inputs: list[tuple[str, Literal["validation"], pydantic.TypeAdapter[object]]] = [
            (name, "validation", adapters[name]) for name in names
        ]
        entries, shared = pydantic.TypeAdapter.json_schemas(inputs)
        return {name: entries[name, "validation"] for name in names}, shared.get("$defs", {})

    examples = _probe_examples(list(adapters), definitions, lambda name: adapters[name].json_schema(), unpacks=True)
    probes = {
        name: _probe(adapter.validate_python, (pydantic.ValidationError,), examples[name])
        for name, adapter in adapters.items()
    }
    return "adapters", results, probes


def module_signature(
    module: types.ModuleType, source: str, output_model_type: str, *, callables: bool = False
) -> dict[str, Any]:
    """Return the signature of one imported module; with `callables` its callables' too (`item_signature`)."""
    ctx = Context(module)
    items: dict[str, Any] = {}
    for name in defined_names(ast.parse(source)):
        if name not in module.__dict__:
            continue
        try:
            items[name] = item_signature(name, module.__dict__[name], ctx, callables=callables)
        except Exception as exc:  # ruff: ignore[catch-exception-or-base-exception] - an introspection failure makes the name unusable
            items[name] = {"kind": "error", "error": _short_error(exc, 120)}
    signature: dict[str, Any] = {"names": sorted(items), "items": items}
    exports = {}
    for name, obj in vars(module).items():
        if name.startswith("_") or name in items:
            continue
        if isinstance(obj, types.ModuleType):
            if obj.__name__ == ctx.root or obj.__name__.startswith(f"{ctx.root}."):
                exports[name] = "<module " + obj.__name__.partition(".")[2] + ">"
            continue
        defined_in = getattr(obj, "__module__", None)
        if isinstance(defined_in, str) and ctx.own(obj) and defined_in != module.__name__:
            exports[name] = defined_in.partition(".")[2] or "__init__"
    if exports:
        signature["exports"] = exports
    key, results, probes = _usability(module, items, output_model_type)
    signature[key] = results
    if probes:
        signature["probes"] = probes
    return signature


def fingerprint(value: object) -> object:  # ruff: ignore[too-many-return-statements]
    """Reduce a parsed payload to (kind, class name, value) per node, so `None` and `X(root=None)` differ."""
    if isinstance(value, enum.Enum):
        return ["enum", type(value).__name__, repr(value.value)]
    if isinstance(value, dict):
        return ["dict", sorted((json.dumps(fingerprint(k)), fingerprint(v)) for k, v in value.items())]
    if isinstance(value, (list, tuple)):
        return [type(value).__name__, [fingerprint(v) for v in value]]
    if isinstance(value, (set, frozenset)):
        return [type(value).__name__, sorted(json.dumps(fingerprint(v)) for v in value)]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return [
            "object",
            type(value).__name__,
            {f.name: fingerprint(getattr(value, f.name)) for f in dataclasses.fields(value)},
        ]
    if (fields := getattr(value, "__struct_fields__", None)) is not None:
        return ["object", type(value).__name__, {name: fingerprint(getattr(value, name)) for name in fields}]
    if hasattr(value, "__pydantic_fields__") and not isinstance(value, type):
        names = type(value).__pydantic_fields__  # ty: ignore[missing-attribute]
        return ["object", type(value).__name__, {name: fingerprint(getattr(value, name, None)) for name in names}]
    return [type(value).__name__, repr(value)]


def module_classes(module: types.ModuleType) -> dict[str, type]:
    """Return the classes a module's code binds at top level, by name.

    pydantic stores a parametrized generic such as `RootModel[Pet]` in the namespace of the module that subscripts it,
    under its bracketed name and with that module as `__module__`; code binds identifiers only, so those are left out.
    """
    return {
        name: value
        for name, value in vars(module).items()
        if isinstance(value, type) and value.__module__ == module.__name__ and name.isidentifier()
    }


def _payload_type(module: types.ModuleType) -> type:
    if PAYLOAD_CLASS_NAME in module.__dict__:
        return module.__dict__[PAYLOAD_CLASS_NAME]
    generated = list(module_classes(module).values())
    if len(generated) == 1:
        return generated[0]
    msg = f"{len(generated)} generated types instead of {PAYLOAD_CLASS_NAME}"
    raise LookupError(msg)


def payload_verdicts(
    module: types.ModuleType, payloads: list[dict[str, Any]], output_model_type: str
) -> dict[str, Any]:
    """Validate each payload: msgspec.convert for msgspec Structs, a pydantic TypeAdapter for the other types."""
    try:
        validate, rejection = _validator(_payload_type(module), output_model_type)
    except Exception as exc:  # ruff: ignore[catch-exception-or-base-exception] - no validator means every payload errors
        return {"verdicts": dict.fromkeys((p["id"] for p in payloads), "error:lookup"), "lookup": _short_error(exc)}
    verdicts: dict[str, str] = {}
    values: dict[str, str] = {}
    for payload in payloads:
        verdict, parsed = _verdict(validate, rejection, payload["payload"])
        verdicts[payload["id"]] = verdict
        if verdict == "accept":
            digest = hashlib.sha256(json.dumps(fingerprint(parsed), sort_keys=True).encode()).hexdigest()
            values[payload["id"]] = digest[:16]
    return {"verdicts": verdicts, "values": values}


def _validator(target: type, output_model_type: str) -> tuple[Callable[[object], object], tuple[type[Exception], ...]]:
    if output_model_type == "msgspec.Struct":
        import msgspec  # ruff: ignore[import-outside-top-level]

        def convert(payload: object) -> object:
            return msgspec.convert(payload, type=target)

        return convert, (msgspec.ValidationError,)
    import pydantic  # ruff: ignore[import-outside-top-level]

    return pydantic.TypeAdapter(target).validate_python, (pydantic.ValidationError,)


def _verdict(
    validate: Callable[[object], object], rejection: tuple[type[Exception], ...], payload: object
) -> tuple[str, object]:
    try:
        return "accept", validate(payload)
    except rejection:
        return "reject", None
    except Exception as exc:  # ruff: ignore[catch-exception-or-base-exception] - another exception is a verdict of its own
        return f"error:{type(exc).__name__}", None


def _import_file(path: Path) -> types.ModuleType:
    spec = importlib.util.spec_from_file_location("model", path)
    if spec is None or spec.loader is None:
        msg = f"cannot import {path}"
        raise ImportError(msg)
    module = importlib.util.module_from_spec(spec)
    sys.modules["model"] = module
    spec.loader.exec_module(module)
    return module


def _import_module(name: str) -> types.ModuleType:
    """Import one module of a generated package by its dotted name."""
    return importlib.import_module(name)


def model_types(path: Path) -> dict[str, type]:
    """Return the public classes a stored module file or package directory defines, by `<module>:<name>`.

    The modules of a package are imported as the signature imports them, with the package's parent on the path.
    """
    path = path.resolve()
    sys.path.insert(0, str(path.parent))
    if path.is_dir():
        files = [file for file in sorted(path.rglob("*.py")) if "__pycache__" not in file.parts]
        names = [
            ".".join([
                path.name,
                *(part for part in file.relative_to(path).with_suffix("").parts if part != "__init__"),
            ])
            for file in files
        ]
        modules = [_import_module(name) for name in names]
    else:
        modules = [_import_file(path)]
    return {
        f"{module.__name__}:{name}": value
        for module in modules
        for name, value in module_classes(module).items()
        if not name.startswith("_")
    }


def model_verdicts(target: type, output_model_type: str, values: list[object]) -> list[list[str | None]]:
    """Return the verdict of each value against one model and the fingerprint digest of each accepted one."""
    validate, rejection = _validator(target, output_model_type)
    found: list[list[str | None]] = []
    for value in values:
        verdict, parsed = _verdict(validate, rejection, value)
        digest = hashlib.sha256(json.dumps(fingerprint(parsed), sort_keys=True).encode()).hexdigest()[:16]
        found.append([verdict, digest if verdict == "accept" else None])
    return found


PRELOADED = ("pydantic", "msgspec", "typing_extensions")
FIRST_IMPORT_CODE = """
import contextlib, importlib, json, sys
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
for name in sys.argv[3:]:
    with contextlib.suppress(ImportError):
        importlib.import_module(name)
result = {}
try:
    importlib.import_module(sys.argv[2])
except Exception as exc:
    result = {"kind": type(exc).__name__, "message": str(exc)}
sys.stdout.write("\\n" + json.dumps(result) + "\\n")
"""
FIRST_IMPORT_WORKERS = 4


def _first_import_error(root: str, name: str) -> str:
    """Import `name` in a fresh interpreter that has only the preloaded libraries and return the error text, if any."""
    completed = subprocess.run(
        [sys.executable, "-c", FIRST_IMPORT_CODE, root, name, *PRELOADED],
        capture_output=True,
        check=False,
    )
    result = json.loads(completed.stdout.decode("utf-8", "replace").splitlines()[-1])
    return _error_text(result["kind"], result["message"], 200) if result else ""


def first_import_errors(names: list[str], root: str) -> dict[str, str]:
    """Return the error of each module that fails when it is the first module of the package a process imports.

    Each module is imported in a fresh interpreter, started with `subprocess` so that it works without `fork`, that
    has imported only the generated code's libraries, so a module that only imports after a sibling put the right
    modules into `sys.modules` first is caught.
    """
    with concurrent.futures.ThreadPoolExecutor(FIRST_IMPORT_WORKERS) as pool:
        messages = list(pool.map(lambda name: _first_import_error(root, name), names))
    return {name: message for name, message in zip(names, messages, strict=False) if message}


def signature_of(
    path: Path, output_model_type: str, payloads: list[dict[str, Any]] | None = None, *, callables: bool = False
) -> dict[str, Any]:
    """Return the signature of a generated module file or package directory (`callables`: `item_signature`)."""
    warnings.simplefilter("ignore")
    path = path.resolve()
    TREE_ROOT[0] = str(path.parent)
    sys.path.insert(0, str(path.parent))
    if not path.is_dir():
        try:
            module = _import_file(path)
        except Exception as exc:  # ruff: ignore[catch-exception-or-base-exception] - a failed import is the result
            return {"import_error": _short_error(exc, 200)}
        signature = module_signature(module, path.read_text(encoding="utf-8"), output_model_type)
        if payloads is not None:
            signature["payloads"] = payload_verdicts(module, payloads, output_model_type)
        return signature
    modules = {}
    for file in sorted(path.rglob("*.py")):
        if "__pycache__" not in file.parts:
            relative = file.relative_to(path).with_suffix("")
            modules[".".join(relative.parts)] = (
                ".".join([path.name, *(part for part in relative.parts if part != "__init__")]),
                file,
            )
    first = first_import_errors([name for name, _ in modules.values()], str(path.parent))
    package = {}
    for key, (name, file) in modules.items():
        if name in first:
            package[key] = {"import_error": f"imported first: {first[name]}"}
            continue
        try:
            module = _import_module(name)
        except Exception as exc:  # ruff: ignore[catch-exception-or-base-exception] - a failed import is the result
            package[key] = {"import_error": _short_error(exc, 200)}
            continue
        package[key] = module_signature(
            module, file.read_text(encoding="utf-8"), output_model_type, callables=callables
        )
    return {"package": package}


def run_signature(root: Path, output_model_type: str, payloads: list[dict[str, object]] | None) -> dict[str, object]:
    """Return the signature of a run that writes target packages (a client, a server) beside its models.

    One package signature: the models (`model.py`) as the module `model`, and each module of each package of
    the run's directory (a directory with `__init__.py`) by its dotted name, with its callables. The targets
    import the models as `model`, the name the models module is imported by.
    """
    modules = {"model": signature_of(root / "model.py", output_model_type, payloads)}
    for package in sorted(path for path in root.iterdir() if (path / "__init__.py").is_file()):
        signed = signature_of(package, output_model_type, callables=True)["package"]
        modules |= {f"{package.name}.{key}": value for key, value in signed.items()}
    return {"package": modules}


def main(argv: list[str]) -> int:
    """Print the signature of the tree named on the command line.

    `TREE BACKEND [PAYLOADS] [--targets]`: with `--targets` TREE is a run's directory whose target packages
    are signed beside its models (`run_signature`).
    """
    sys.dont_write_bytecode = True
    sys.set_int_max_str_digits(0)
    targets = TARGETS_FLAG in argv
    tree, backend, *rest = [arg for arg in argv if arg != TARGETS_FLAG]
    payloads = json.loads(Path(rest[0]).read_text(encoding="utf-8")) if rest else None
    sign = run_signature if targets else signature_of
    print(json.dumps(sign(Path(tree), backend, payloads)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
