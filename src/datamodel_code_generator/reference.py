"""Reference resolution and model tracking system.

Provides Reference for tracking model references across schemas, ModelResolver
for managing class names and field names, and FieldNameResolver for converting
schema field names to valid Python identifiers.
"""

from __future__ import annotations

import re
import stat
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from enum import Enum, auto
from functools import cached_property, lru_cache, partial
from itertools import chain, count, zip_longest
from keyword import iskeyword
from pathlib import Path, PurePath
from re import Pattern
from threading import RLock
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Final,
    NamedTuple,
    Optional,
    Protocol,
    SupportsIndex,
    TypeVar,
    cast,
    runtime_checkable,
)
from urllib.parse import ParseResult, urlparse

from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing_extensions import override

from datamodel_code_generator import _model_keys
from datamodel_code_generator._context_scope import context_values
from datamodel_code_generator._format_types import PythonVersion as PythonVersion
from datamodel_code_generator._format_types import (
    PythonVersionMin,
)
from datamodel_code_generator._free_names import Numbering, candidate_at, first_free, is_numbered
from datamodel_code_generator._graph_links import data_model_children, data_type_children
from datamodel_code_generator._json_pointer import document_part, is_pointer_fragment, join_pointer
from datamodel_code_generator._lazy_exports import module_hooks as _module_hooks
from datamodel_code_generator._message_text import printable_text
from datamodel_code_generator._model_keys import MODEL_KEY_ATTRIBUTE
from datamodel_code_generator._paths import working_directory
from datamodel_code_generator._python_target_names import target_builtin_type_attributes
from datamodel_code_generator._records import record
from datamodel_code_generator._shared_types import Error
from datamodel_code_generator._target_unicode import (
    is_identifier,
    is_nfkc,
    is_numeric,
    is_python_name,
    nfkc,
    replace_non_word,
    upper,
)
from datamodel_code_generator._url_redaction import is_url, named_location, redact_path, redact_reference
from datamodel_code_generator._user_keys import (
    ClassScope,
    ModelNameRecord,
    class_key,
    class_scope,
    field_keys,
    first_given,
    first_present,
    model_name_path_keys,
)
from datamodel_code_generator.enums import ClassNameAffixScope, HTTPBackend, NamingStrategy
from datamodel_code_generator.python_literal import stable_repr
from datamodel_code_generator.util import camel_to_snake, last_camel_word

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable, Iterator, Mapping, Sequence
    from collections.abc import Set as AbstractSet
    from typing import Literal, TypeAlias

    import inflect

    from datamodel_code_generator._user_keys import ClassKeyRow, ModelNameKeys, ModelNames

    DEFAULT_FIELD_NAME_RESOLVERS: dict[ModelType, type[FieldNameResolver]]
    _RwDirection: TypeAlias = Literal["request", "response"]
    FieldOriginKind: TypeAlias = Literal["property", "required-only", "additional", "root", "tag"]
    """What a field is built for: a property, a required name without one, the typed extra properties, the value of a
    root model or the tag a discriminated union gives a variant without a field of that name."""


_ALIAS_RESOLUTION_CLASS_NAME_KEY: Final = "_alias_resolution_class_name"
_EXPLICIT_FIELD_ALIAS_KEY: Final = "_explicit_field_alias"
_MODEL_KEY: Final = MODEL_KEY_ATTRIBUTE

ModelKey = _model_keys.ModelKey
"""The identity of the model a `Reference` names (defined in a leaf module that every layer can import)."""
model_key_of = _model_keys.model_key_of
_MODEL_KEYS: Final = count()


class _AliasFieldModel(Protocol):
    """The model of a field as the explicit alias checks read it (``model.base.DataModel``)."""

    EXPLICIT_ALIAS_CONFLICT_CHECKER: ClassVar[Callable[[_AliasField, str], bool] | None]
    """The check of whether a field's explicit alias collides with a name of the output model, if any."""


class _AliasField(Protocol):
    """A field as the explicit alias checks read it (``model.base.DataModelFieldBase``)."""

    @property
    def name(self) -> str | None:
        """Return the field name in the output."""
        raise NotImplementedError

    @property
    def alias(self) -> str | None:
        """Return the alias the field is given in the output."""
        raise NotImplementedError

    @property
    def original_name(self) -> str | None:
        """Return the field name the schema gives."""
        raise NotImplementedError

    @property
    def parent(self) -> object:
        """Return the model that holds the field: an ``_AliasFieldModel`` once the field has one."""
        raise NotImplementedError


def _wire_name(field: _AliasField) -> str | None:
    return field.alias if field.alias is not None else field.original_name


def _count_reference_names(references: Iterable[Reference]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for reference in references:
        counts[reference.name] = counts.get(reference.name, 0) + 1
    return counts


def split_module_name(
    name: str,
    *,
    treat_dot_as_module: bool | None,
    strict_dotted_module_names: bool = False,
    target_python_version: PythonVersion | None = None,
) -> list[str] | None:
    """Split a dotted model name according to the configured inference policy.

    Strict splitting keeps a name whose parts are identifiers of the target in NFKC form, the form Python looks a
    module up by.
    """
    match treat_dot_as_module:
        case False:
            return None
        case _ if "." not in name:
            return None
        case True:
            return name.split(".")
        case _ if not strict_dotted_module_names:
            return name.split(".")

    parts = name.split(".")
    for part in parts:
        if not is_python_name(part, target_python_version) or not is_nfkc(part, target_python_version):
            return None
    return parts


def get_inferred_module_name(
    name: str,
    *,
    treat_dot_as_module: bool | None,
    strict_dotted_module_names: bool = False,
    target_python_version: PythonVersion | None = None,
) -> str:
    """Return the inferred parent module for a dotted model name."""
    if not (
        parts := split_module_name(
            name,
            treat_dot_as_module=treat_dot_as_module,
            strict_dotted_module_names=strict_dotted_module_names,
            target_python_version=target_python_version,
        )
    ):
        return ""
    return ".".join(parts[:-1])


@runtime_checkable
class ReferenceChild(Protocol):
    """Protocol for objects that can be stored in Reference.children.

    This is a minimal protocol: `_graph_links.py` tells a DataType child by its replace_reference method, and every
    other child is a DataModel, which `Reference.iter_data_model_children` yields. Using a property makes the type
    covariant, allowing both DataModel (Reference) and DataType (Reference | None) to satisfy this protocol.
    """

    @property
    def reference(self) -> Reference | None:
        """Return the reference associated with this object."""


if TYPE_CHECKING:

    class _ReferenceUser(Protocol):
        """A data type that names a reference: a child of it that ``data_type_children`` returns."""

        def replace_reference(self, reference: Reference | None) -> None:
            """Make the data type name ``reference``."""
            raise NotImplementedError

    class _ReferenceSource(ReferenceChild, Protocol):
        """Protocol for objects that can be assigned to Reference.source."""

        @property
        def fields(self) -> Sequence[Any]:
            """The source fields, without requiring a writable sequence."""
            raise NotImplementedError

        @property
        def is_alias(self) -> bool:
            """Return whether this source renders as an alias."""
            raise NotImplementedError

        @property
        def module_name(self) -> str | None:
            """Return this source module name."""
            raise NotImplementedError

        @property
        def nullable(self) -> bool:
            """Return whether this source is nullable."""
            raise NotImplementedError

else:
    _ReferenceSource = ReferenceChild


class _BaseModel(BaseModel):
    """Base model with field exclusion and pass-through support."""

    _exclude_fields: ClassVar[set[str]] = set()
    _pass_fields: ClassVar[set[str]] = set()

    if not TYPE_CHECKING:  # pragma: no branch

        def __init__(self, **values: Any) -> None:
            super().__init__(**values)
            for pass_field_name in self._pass_fields:
                if pass_field_name in values:
                    setattr(self, pass_field_name, values[pass_field_name])

    if not TYPE_CHECKING:  # pragma: no branch

        def dict(
            self,
            *,
            include: AbstractSet[int | str] | Mapping[int | str, Any] | None = None,
            exclude: AbstractSet[int | str] | Mapping[int | str, Any] | None = None,
            by_alias: bool = False,
            exclude_unset: bool = False,
            exclude_defaults: bool = False,
            exclude_none: bool = False,
        ) -> dict[str, Any]:
            return self.model_dump(
                include=include,  # ty: ignore[invalid-argument-type]
                exclude=set(exclude or ()) | self._exclude_fields,
                by_alias=by_alias,
                exclude_unset=exclude_unset,
                exclude_defaults=exclude_defaults,
                exclude_none=exclude_none,
            )


class Reference(_BaseModel):
    """Represents a reference to a model in the schema.

    Tracks path, name, and relationships between models for resolution.
    """

    path: str
    original_name: str = ""
    name: str
    duplicate_name: Optional[str] = None
    loaded: bool = True
    source: Optional[_ReferenceSource] = None
    children: list[ReferenceChild] = Field(default_factory=list)
    _exclude_fields: ClassVar[set[str]] = {"children"}

    @model_validator(mode="before")
    def validate_original_name(cls, values: Any) -> Any:  # noqa: N805
        """Assign name to original_name if original_name is empty."""
        if not isinstance(values, dict):
            return values
        original_name = values.get("original_name")
        if original_name:
            return values

        values["original_name"] = values.get("name", original_name)
        return values

    model_config = ConfigDict(
        arbitrary_types_allowed=True,
        ignored_types=(cached_property,),
        revalidate_instances="never",
        defer_build=True,
    )

    @override
    def model_post_init(self, context: Any, /) -> None:
        """Take the next model key of this process (`parser/_graph_ids.py`); copies of the Reference keep it."""
        self.__dict__[_MODEL_KEY] = next(_MODEL_KEYS)

    @override
    def __setstate__(self, state: dict[Any, Any]) -> None:
        """Restore a pickled Reference under a new model key, as its key may come from another process."""
        super().__setstate__(state)
        self.__dict__[_MODEL_KEY] = next(_MODEL_KEYS)

    @property
    def short_name(self) -> str:
        """Return the last component of the dotted name."""
        return self.name.rsplit(".", 1)[-1]

    def replace_children_references(self, new_reference: Reference) -> None:
        """Replace all DataType children's reference with new_reference."""
        users: list[_ReferenceUser] = data_type_children(self)
        for child in users:
            child.replace_reference(new_reference)

    def iter_data_model_children(self) -> Iterator[Any]:
        """Yield all DataModel children."""
        yield from data_model_children(self.children)


SINGULAR_NAME_SUFFIX: str = "Item"

ID_PATTERN: Pattern[str] = re.compile(r"^#[^/].*")

SPECIAL_PATH_MARKER: str = "#-datamodel-code-generator-#-"
_SPECIAL_PATH_SUFFIX: Final = "-#-special-#"
_SPECIAL_PATH_FORMAT: Final = f"{SPECIAL_PATH_MARKER}{{}}{_SPECIAL_PATH_SUFFIX}"
"""The path token of a model that the generator makes at a path (``parser.base.SPECIAL_PATH_FORMAT``)."""
_RW_DIRECTIONS: Final[tuple[_RwDirection, ...]] = ("request", "response")

SCHEMA_LOCATION_KEY: Final = "_schema_location"
SCHEMA_LOCATION_CONFLICT_KEY: Final = "_schema_location_conflict"


@record
class SchemaLocation:
    """A JSON value of a loaded document: the document as reference paths name it and the tokens from its root."""

    document: str
    tokens: tuple[str, ...]

    @property
    def pointer(self) -> str:
        """Return the RFC 6901 string form of the tokens, without percent-encoding."""
        return join_pointer(self.tokens)

    @override
    def __str__(self) -> str:
        """Return the document and the JSON Pointer joined by ``#``."""
        return f"{self.document}#{self.pointer}"

    def child(self, *tokens: str) -> SchemaLocation:
        """Return the location of a value below this one."""
        return SchemaLocation(self.document, (*self.tokens, *tokens))


def location_of(reference: Reference) -> SchemaLocation | None:
    """Return the location of the schema object the model of a reference is built from.

    The location is recorded on the Reference object, so it survives later changes of ``Reference.path``. A Reference
    that two different schema objects reach (colliding parse paths) has none.
    """
    return reference.__dict__.get(SCHEMA_LOCATION_KEY)


SCHEMA_PATH_KEY: Final = "_schema_path"


def schema_path_of(reference: Reference) -> str:
    """Return the path of the schema the model of a reference is generated from.

    It is the path of the reference, or, where a rename moved the model to a path of the output alone (the
    ``_internal`` module of an import cycle), the path the rename recorded (``SCHEMA_PATH_KEY``).
    """
    return reference.__dict__.get(SCHEMA_PATH_KEY, reference.path)


FIELD_ORIGIN_KEY: Final = "_field_origin"
TYPE_ORIGIN_KEY: Final = "_type_origin"
BINARY_CONTENT_KEY: Final = "_binary_content"
UNIQUE_ITEMS_KEY: Final = "_unique_items"
ENUM_LITERAL_KEY: Final = "_enum_literal"
_JSON_NUMBER_KEY: Final = "_json_number"
SUBTYPE_REF_KEY: Final = "_subtype_ref"


@record
class FieldOrigin:
    """Where a field is built: its kind, and the location of the schema object it is built from, if it has one.

    The location is None for a field built from no schema object of its own (a required name) or from one without a
    location; a boolean property schema is located where its object declares it.
    """

    kind: FieldOriginKind
    location: SchemaLocation | None


def field_origin_of(field: object) -> FieldOrigin | None:
    """Return where a field was built (FIELD_ORIGIN, final after L5); a copy of a field keeps the origin it copies.

    The parser's builders record it when they build the field in L1, and the L5 discriminator pass when it appends a
    tag field (kind ``tag``, without a location). A field built by no builder that records it, such as a parser
    extension's, has none.
    """
    return field.__dict__.get(FIELD_ORIGIN_KEY)


def named_schema_location(location: SchemaLocation | None, reference: Reference) -> str:
    """Return how a message names a schema location, else that of the model of ``reference``, else its path.

    The document URL is redacted (``named_location``), and a lone surrogate, which no stream that writes UTF-8 can
    print, is written as its escape (``printable_text``).
    """
    return printable_text(named_location(location_of(reference) if location is None else location, reference.path))


def type_origin_of(data_type: object) -> SchemaLocation | None:
    """Return the location of the schema object the parser built a type node from (TYPE_ORIGIN, final after L1).

    ``parse_item`` records it on the node it returns for a subschema and on the nodes it built inside that node (a
    container, the members of a type list), a union member the location of its branch, a property field's type and a
    root field's type the location of the property or root schema. The innermost build keeps its record, so a node a
    nested parse returned keeps the location of the nested schema. A copy of a node keeps the origin of the node it
    copies; a node a later pass builds, and a node built from a schema object without a location, has none.
    """
    return data_type.__dict__.get(TYPE_ORIGIN_KEY)


def binary_content_of(data_type: object) -> bool:
    """Return whether the parser reads the string a type node is built for as raw octets (BINARY_CONTENT, L1).

    The type mapping records it when it builds the node, from the schema as the specification reads it, whatever
    the model type: a format that maps to bytes other than bytes mapped from base64 text, or in OpenAPI 3.0 and later
    a content media type without a content encoding. A copy of a node keeps it; an enum or const of such strings, and
    a node a later pass builds, has none.
    """
    return BINARY_CONTENT_KEY in data_type.__dict__


def _json_number_of(data_type: object) -> bool:
    """Return whether the parser built a type node for a JSON number: an ``integer`` or ``number`` schema (L1).

    The type mapping records it when it builds the node, from the schema type, whatever the model type and
    ``--type-mappings`` write for it (a ``number`` of ``format: decimal`` is ``Decimal``, msgspec's ``number`` of
    ``format: time`` is ``str``). A copy of a node keeps it; an enum or const of numbers, and a node a later pass
    builds, has none. ``--merge-msgspec-str-like-union-members`` reads it: such a str-like member decodes a JSON
    number, which one ``str`` refuses.
    """
    return _JSON_NUMBER_KEY in data_type.__dict__


def unique_items_of(data_type: object) -> bool:
    """Return whether the schema the parser built a type node from declares ``uniqueItems: true`` (UNIQUE_ITEMS, L1).

    ``parse_item`` records it on the node it returns for a subschema whose schema, as the site reads it, declares the
    keyword, and the array builders on the array they build for such a schema, whatever the options; a copy of a node
    keeps it. The arrays the keyword declares unique are the node itself or the members of its union.
    """
    return UNIQUE_ITEMS_KEY in data_type.__dict__


def enum_literal_of(data_type: object) -> bool:
    """Return whether the parser built a type node as the ``Literal`` of the values of an ``enum`` (ENUM_LITERAL, L1).

    The root type of a definition records it where the definition's enum is written as a ``Literal`` instead of an
    Enum class, whatever the options; a copy of a node keeps it.
    """
    return ENUM_LITERAL_KEY in data_type.__dict__


def subtype_ref_of(data_type: object) -> str | None:
    """Return the ``$ref``, with its edge, of the schema a member of a discriminator's expansion stands for (L1).

    The OpenAPI parser records it on each member of the union it types a ``$ref`` to a discriminated schema as, when
    it builds the member; ``--distribute-allof-over-unions`` reads it right after the build, where the union is a
    branch of a site that distributes its ``allOf`` members.
    """
    return data_type.__dict__.get(SUBTYPE_REF_KEY)


_NODE_RECORDS: Final = (TYPE_ORIGIN_KEY, BINARY_CONTENT_KEY, _JSON_NUMBER_KEY, UNIQUE_ITEMS_KEY, ENUM_LITERAL_KEY)


def keep_node_records(copy: object, source: object) -> None:
    """Give a copy of a type node the records the parser keeps on the node it copies.

    They are TYPE_ORIGIN, BINARY_CONTENT, JSON_NUMBER, UNIQUE_ITEMS and ENUM_LITERAL.
    """
    copy.__dict__.update((key, source.__dict__[key]) for key in _NODE_RECORDS if key in source.__dict__)


def _special_path(keyword: str, path: list[str]) -> list[str]:
    """Return ``path`` followed by the token of the model that the generator makes there for ``keyword``."""
    return [*path, _SPECIAL_PATH_FORMAT.format(keyword)]


def _is_special_path(path: str) -> bool:
    """Return whether a path, or a token of one, holds a token that ``_special_path`` makes.

    The path names a model the generator makes, or a place below one: no document holds a schema there.
    """
    return SPECIAL_PATH_MARKER in path


def _special_token_pattern(keyword: str) -> Pattern[str]:
    """Return the pattern of a token that ``_special_path`` makes for a keyword the pattern ``keyword`` matches.

    Group 1 is the keyword.
    """
    return re.compile(f"{re.escape(SPECIAL_PATH_MARKER)}({keyword}){re.escape(_SPECIAL_PATH_SUFFIX)}")


def _rw_variant_path(base: str, direction: _RwDirection) -> list[str]:
    """Return the path of the read (request) or write (response) variant of the model at ``base``.

    The parser adds the variant at this path and the target binding finds it there: both join it with the model
    resolver's ``join_path``.
    """
    return _special_path(f"read-write-{direction}", base.split("/"))


def _rw_variant_of(path: str) -> tuple[str, _RwDirection] | None:
    """Return the base path and the direction of the read or write variant a reference path names, else None.

    The variant is named by the last special token of the path.
    """
    base, marker, special = path.rpartition(SPECIAL_PATH_MARKER)
    if marker and (
        direction := next((found for found in _RW_DIRECTIONS if special.startswith(f"read-write-{found}")), None)
    ):
        return base.rstrip("/"), direction
    return None


def _source_path(path: str) -> str:
    """Return a reference path without the marker of a read or write variant of its model."""
    return variant[0] if (variant := _rw_variant_of(path)) else path


def _rw_direction(suffix: Literal["Request", "Response"]) -> _RwDirection:
    """Return the direction of the read or write variant whose class name ends in ``suffix``."""
    return "request" if suffix == "Request" else "response"


def _rw_suffix(direction: _RwDirection) -> Literal["Request", "Response"]:
    """Return the class-name suffix of the read or write variant in ``direction``, as ``_rw_direction`` reads it."""
    return "Request" if direction == "request" else "Response"


T = TypeVar("T")


def _rw_variant_flag(direction: _RwDirection, read_only: T, write_only: T) -> T:
    """Return, of a property's readOnly and writeOnly values, the one by which the variant in ``direction`` drops it.

    A request variant leaves out the read-only properties, a response variant the write-only ones.
    """
    return read_only if direction == "request" else write_only


@contextmanager
def context_variable(setter: Callable[[T], None], current_value: T, new_value: T) -> Generator[None, None, None]:
    """Context manager that temporarily sets a value and restores it on exit."""
    previous_value: T = current_value
    setter(new_value)
    try:
        yield
    finally:
        setter(previous_value)


class FieldNameResolver:
    """Converts schema field names to valid Python identifiers."""

    FIELD_ASSIGNMENT_HELPER: ClassVar[str | None] = None
    capitalise_numbered_enum_members: bool = False
    """Set by ``__init__``; a resolver unpickled from 0.89.0, whose state lacks it, reads it off."""

    def __init__(  # noqa: PLR0917
        self,
        aliases: Mapping[str, str | list[str]] | None = None,
        snake_case_field: bool = False,  # noqa: FBT001, FBT002
        empty_field_name: str | None = None,
        original_delimiter: str | None = None,
        special_field_name_prefix: str | None = None,
        remove_special_field_name_prefix: bool = False,  # noqa: FBT001, FBT002
        capitalise_enum_members: bool = False,  # noqa: FBT001, FBT002
        no_alias: bool = False,  # noqa: FBT001, FBT002
        use_subclass_enum: bool = False,  # noqa: FBT001, FBT002
        target_python_version: PythonVersion | None = None,
        capitalise_numbered_enum_members: bool = False,  # noqa: FBT001, FBT002
    ) -> None:
        """Initialize field name resolver with transformation options.

        Names follow the Unicode rules of `target_python_version`, or of the oldest target when it is None.
        """
        self.target_python_version = target_python_version
        self.aliases: Mapping[str, str | list[str]] = {} if aliases is None else {**aliases}
        self.empty_field_name: str = empty_field_name or "_"
        self.snake_case_field = snake_case_field
        self.original_delimiter: str | None = original_delimiter
        self.special_field_name_prefix: str | None = (
            "field" if special_field_name_prefix is None else special_field_name_prefix
        )
        if self.special_field_name_prefix and not is_identifier(
            f"{self.special_field_name_prefix}_x", target_python_version
        ):
            msg = (
                f"--special-field-name-prefix '{self.special_field_name_prefix}' "
                "is not a valid Python identifier prefix"
            )
            raise Error(msg)
        self.remove_special_field_name_prefix: bool = remove_special_field_name_prefix
        self.capitalise_enum_members: bool = capitalise_enum_members
        self.capitalise_numbered_enum_members: bool = capitalise_numbered_enum_members
        self.no_alias = no_alias
        self.use_subclass_enum: bool = use_subclass_enum

    def prepare_explicit_field_aliases(
        self,
        fields: Sequence[_AliasField],
        reference: Reference,
        *,
        output_names: tuple[str, ...] = (),
    ) -> None:
        """Retain selected explicit aliases until all emitted field names are finalized.

        A field that recorded no class is keyed by the original name of ``reference``, then by ``output_names``, the
        names the class has in the output.
        """
        for field in fields:
            if _wire_name(field) is None:
                continue
            if (explicit := self.explicit_field_alias(field, reference, output_names=output_names)) is not None:
                field.__dict__[_EXPLICIT_FIELD_ALIAS_KEY] = explicit
            else:
                field.__dict__.pop(_EXPLICIT_FIELD_ALIAS_KEY, None)
        self.validate_explicit_field_aliases(fields, final=False)

    def explicit_field_alias(
        self,
        field: _AliasField,
        reference: Reference,
        *,
        output_names: tuple[str, ...] = (),
    ) -> tuple[str, str] | None:
        """Return the string ``--aliases`` entry of a field's class scope and its wire name, the name it is given as is.

        The keys are those of ``field_keys`` under the class the field recorded, or else the original name of
        ``reference`` and ``output_names``; a list entry is no explicit name.
        """
        if (original_name := _wire_name(field)) is None or not self.aliases:
            return None
        scope = (
            field.__dict__[_ALIAS_RESOLUTION_CLASS_NAME_KEY]
            if _ALIAS_RESOLUTION_CLASS_NAME_KEY in field.__dict__
            else ClassScope(class_key("original-name", reference), output_names)
        )
        alias = first_given(self.aliases, field_keys(scope, original_name))
        return (alias, original_name) if isinstance(alias, str) else None

    @classmethod
    def validate_explicit_field_aliases(
        cls,
        fields: Sequence[_AliasField],
        *,
        final: bool,
        target_python_version: PythonVersion | None = None,
    ) -> None:
        """Diagnose collisions without applying automatic naming policy to user choices.

        Final names compare in the NFKC form Python gives them, by the rules of the target Python version.
        """
        if not any(_EXPLICIT_FIELD_ALIAS_KEY in field.__dict__ for field in fields):
            return
        helper_name = cls.FIELD_ASSIGNMENT_HELPER if final else None
        names: dict[str, _AliasField] = {}
        field_helper: _AliasField | None = None
        for field in fields:
            name = cast("str", field.name)
            if final:
                name = nfkc(name, target_python_version)
            original_name = _wire_name(field)
            explicit = _EXPLICIT_FIELD_ALIAS_KEY in field.__dict__
            if (
                (previous := names.get(name)) is not None
                and _wire_name(previous) != original_name
                and (explicit or _EXPLICIT_FIELD_ALIAS_KEY in previous.__dict__)
            ):
                conflict = field if explicit else previous
                alias, original_name = conflict.__dict__[_EXPLICIT_FIELD_ALIAS_KEY]
                msg = f"Alias {stable_repr(alias)} for field {stable_repr(original_name)} conflicts with another field."
                raise Error(msg)
            names[name] = field
            if not final:
                continue
            invalid = explicit and not is_python_name(cast("str", field.name), target_python_version)
            if (
                explicit
                and (conflicts_with_alias := cast("_AliasFieldModel", field.parent).EXPLICIT_ALIAS_CONFLICT_CHECKER)
                is not None
            ):
                invalid |= conflicts_with_alias(field, name)
            if field_helper is not None and str(field).startswith(f"{helper_name}("):
                field = field_helper  # noqa: PLW2901
                invalid = True
            if explicit and name == helper_name:
                field_helper = field
            if invalid:
                alias, original_name = field.__dict__[_EXPLICIT_FIELD_ALIAS_KEY]
                msg = f"Alias {stable_repr(alias)} for field {stable_repr(original_name)} is not a valid field name."
                raise Error(msg)

    def _validate_field_name(self, field_name: str) -> bool:  # noqa: ARG002, PLR6301
        """Check if a field name is valid. Subclasses may override."""
        return True

    def _ascii_identifier_fallback(self, name: str) -> str:
        fallback = "".join(
            character if character == "_" or (character.isascii() and character.isalnum()) else f"_u{ord(character):x}_"
            for character in name
        )
        if fallback.startswith("_"):
            fallback = f"{self.special_field_name_prefix}{fallback}"
        elif not fallback or fallback[0].isnumeric():
            fallback = f"{self.special_field_name_prefix}_{fallback}"
        return fallback

    def _cased(self, name: str, *, upper_camel: bool, host_upper: bool = False) -> str:
        """Return ``name`` cased as a valid name: upper camel case, or upper case under --capitalise-enum-members.

        ``host_upper`` upper-cases by the case tables of the running interpreter rather than the target's, as the name
        an ASCII fallback gives is.
        """
        if upper_camel:
            return snake_to_upper_camel(name, target_python_version=self.target_python_version)
        if not self.capitalise_enum_members:
            return name
        return name.upper() if host_upper else upper(name, self.target_python_version)

    def get_valid_name(
        self,
        name: str,
        excludes: set[str] | None = None,
        ignore_snake_case_field: bool = False,  # noqa: FBT001, FBT002
        upper_camel: bool = False,  # noqa: FBT001, FBT002
    ) -> str:
        """Convert a name to a valid Python identifier.

        Under ``--capitalise-enum-members`` a taken name is numbered without its casing (``a_1`` beside ``A``, row
        ``legacy-number-before-case``), or cased too under ``--capitalise-numbered-enum-members`` (``A_1``).
        """
        if not name:
            name = self.empty_field_name
        if name[0] == "#":
            name = name[1:] or self.empty_field_name

        target = self.target_python_version
        if self.snake_case_field and not ignore_snake_case_field and self.original_delimiter:
            name = snake_to_upper_camel(name, delimiter=self.original_delimiter, target_python_version=target)

        name = replace_non_word(name, target)
        if is_numeric(name[0], target):
            name = f"{self.special_field_name_prefix}_{name}"

        # We should avoid having a field begin with an underscore, as it
        # causes pydantic to consider it as private
        while name.startswith("_"):
            if self.remove_special_field_name_prefix and (stripped_name := name.lstrip("_")):
                name = stripped_name
                continue
            name = f"{self.special_field_name_prefix}{name}"
            break
        if name[0].isnumeric() and name.isascii():
            name = f"{self.special_field_name_prefix}_{name}"
        if self.capitalise_enum_members or (self.snake_case_field and not ignore_snake_case_field):
            name = camel_to_snake(name, target)
        count = 1
        validated_name = self._cased(name, upper_camel=False)
        if iskeyword(validated_name) or not self._validate_field_name(validated_name):
            name += "_"
        new_name = self._cased(name, upper_camel=upper_camel)
        while (
            not is_python_name(new_name, target)
            or (excludes and new_name in excludes)
            or not self._validate_field_name(new_name)
        ):
            if not new_name.isascii() and not is_identifier(new_name, target):
                name = self._ascii_identifier_fallback(name)
                count = 1
                new_name = self._cased(name, upper_camel=upper_camel, host_upper=True)
                continue
            new_name = f"{name}{count}" if upper_camel else f"{name}_{count}"
            if self.capitalise_numbered_enum_members and self.capitalise_enum_members and not upper_camel:
                new_name = upper(new_name, target)
            count += 1
        return new_name

    def _resolve_alias_value(
        self,
        field_name: str,
        alias_value: object,
        excludes: set[str] | None,
    ) -> tuple[str, str | list[str]] | None:
        if isinstance(alias_value, list) and alias_value:
            if not all(isinstance(alias, str) for alias in alias_value):
                return None
            alias_values = cast("list[str]", alias_value)
            valid_name = self.get_valid_name(alias_values[0], excludes=excludes)
            return valid_name, [field_name, *alias_values]
        if isinstance(alias_value, str):
            return alias_value, field_name
        return None

    def get_valid_field_name_and_alias(
        self,
        field_name: str,
        excludes: set[str] | None = None,
        path: list[str] | None = None,
        class_name: str | None = None,
        *,
        output_names: tuple[str, ...] = (),
    ) -> tuple[str, str | list[str] | None]:
        """Get valid field name and original alias if different.

        Supports hierarchical alias resolution with the following priority:
        1. Scoped aliases (ClassName.field_name) - class-level specificity
        2. Flat aliases (field_name) - applies to all occurrences

        Args:
            field_name: The original field name from the schema.
            excludes: Set of names to avoid when generating valid names.
            path: Unused, kept for backward compatibility.
            class_name: Optional class name for scoped alias resolution.
            output_names: The names the class has in the output, scoped after ``class_name``.

        Returns:
            A tuple of (python_field_name, alias_or_aliases) where:
            - python_field_name: The valid Python identifier to use as the field name.
            - alias_or_aliases: None if no alias needed, str for single alias,
              or list[str] for multiple aliases (Pydantic v2 AliasChoices).
        """
        del path
        for key in field_keys(class_scope(class_name, output_names), field_name) if self.aliases else ():
            if (resolved_alias := self._resolve_alias_value(field_name, self.aliases.get(key), excludes)) is not None:
                return resolved_alias

        valid_name = self.get_valid_name(field_name, excludes=excludes)
        return (
            valid_name,
            None if self.no_alias or field_name == valid_name else field_name,
        )


class EnumFieldNameResolver(FieldNameResolver):
    """Field name resolver for enum members with special handling for reserved names."""

    def __init__(self, **kwargs: Any) -> None:
        """Initialize with version-aware builtin type attributes."""
        super().__init__(**kwargs)
        self._builtin_type_attributes = target_builtin_type_attributes(
            (self.target_python_version or PythonVersionMin).version_key
        )

    @override
    def _validate_field_name(self, field_name: str) -> bool:
        """Check field name doesn't conflict with subclass enum base type attributes."""
        if not self.use_subclass_enum:
            return True
        return field_name not in self._builtin_type_attributes

    @override
    def get_valid_name(
        self,
        name: str,
        excludes: set[str] | None = None,
        ignore_snake_case_field: bool = False,
        upper_camel: bool = False,
    ) -> str:
        """Convert name to valid enum member, handling reserved names."""
        return super().get_valid_name(
            name="mro_" if name == "mro" else name,
            excludes={"mro"} | (excludes or set()),
            ignore_snake_case_field=ignore_snake_case_field,
            upper_camel=upper_camel,
        )


class ModelType(Enum):
    """Type of model for field name resolution strategy."""

    PYDANTIC = auto()
    ENUM = auto()
    CLASS = auto()
    MSGSPEC = auto()


_FIELD_NAME_RESOLVER_MODEL_TYPES = (
    ModelType.ENUM,
    ModelType.PYDANTIC,
    ModelType.CLASS,
    ModelType.MSGSPEC,
)


def _default_field_name_resolver_class(model_type: ModelType) -> type[FieldNameResolver]:
    """Resolve legacy defaults lazily while output models own their policies."""
    resolver_class: type[FieldNameResolver] = FieldNameResolver
    match model_type:
        case ModelType.PYDANTIC:
            from datamodel_code_generator.model.field_name import (  # noqa: PLC0415
                PydanticFieldNameResolver,
            )

            resolver_class = PydanticFieldNameResolver
        case ModelType.MSGSPEC:
            from datamodel_code_generator.model.field_name import MsgspecFieldNameResolver  # noqa: PLC0415

            resolver_class = MsgspecFieldNameResolver
        case ModelType.ENUM:
            resolver_class = EnumFieldNameResolver
        case _:
            resolver_class = FieldNameResolver
    return resolver_class


_LAZY_EXPORTS = {
    "PydanticFieldNameResolver": lambda: _default_field_name_resolver_class(ModelType.PYDANTIC),
    "MsgspecFieldNameResolver": lambda: _default_field_name_resolver_class(ModelType.MSGSPEC),
    "DEFAULT_FIELD_NAME_RESOLVERS": lambda: {
        model_type: _default_field_name_resolver_class(model_type) for model_type in _FIELD_NAME_RESOLVER_MODEL_TYPES
    },
}
_lazy_getattr, __dir__ = _module_hooks(__name__, _LAZY_EXPORTS, cache=True)


def __getattr__(name: str) -> Any:
    """Lazily preserve legacy resolver imports without owning output policy.

    ``__all__`` lists the public names of the module, then the lazy ones, each once whichever were read before.
    """
    if name != "__all__":
        return _lazy_getattr(name)
    public_names = (public_name for public_name in globals() if not public_name.startswith("_"))
    value = (*(public_name for public_name in public_names if public_name not in _LAZY_EXPORTS), *_LAZY_EXPORTS)
    globals()[name] = value
    return value


class _FieldNameResolverOptions(NamedTuple):
    """Construction options retained for lazy field-name resolver creation."""

    aliases: Mapping[str, str | list[str]] | None
    snake_case_field: bool
    empty_field_name: str | None
    original_delimiter: str | None
    special_field_name_prefix: str | None
    remove_special_field_name_prefix: bool
    capitalise_enum_members: bool
    no_alias: bool
    use_subclass_enum: bool
    target_python_version: PythonVersion | None
    capitalise_numbered_enum_members: bool


class _FieldNameResolvers:
    """Create output-owned resolvers only when the neutral resolver needs them."""

    __slots__ = ("_model_types", "_options", "_resolved", "_resolver_classes", "_strict_resolver_classes")

    def __init__(
        self,
        resolver_classes: dict[ModelType, type[FieldNameResolver]] | None,
        options: _FieldNameResolverOptions,
    ) -> None:
        if (legacy_defaults := globals().get("DEFAULT_FIELD_NAME_RESOLVERS")) is None:
            self._resolver_classes = () if resolver_classes is None else tuple(resolver_classes.items())
            self._model_types = _FIELD_NAME_RESOLVER_MODEL_TYPES
            self._strict_resolver_classes = False
        else:
            merged_resolver_classes = legacy_defaults.copy()
            if resolver_classes:
                merged_resolver_classes.update(resolver_classes)
            self._resolver_classes = tuple(merged_resolver_classes.items())
            self._model_types = tuple(merged_resolver_classes)
            self._strict_resolver_classes = True
        self._options = options
        self._resolved: dict[ModelType, FieldNameResolver] = {}

    def __getitem__(self, model_type: ModelType) -> FieldNameResolver:
        """Return the resolver of a model type, built at its first use.

        ``capitalise_numbered_enum_members`` is passed only when it is on, so a resolver class whose ``__init__`` takes
        the arguments of 0.89.0 is built as before.
        """
        if (resolved := self._resolved.get(model_type)) is not None:
            return resolved
        resolver_class = None
        for configured_model_type, configured_resolver_class in self._resolver_classes:
            if configured_model_type is model_type:
                resolver_class = configured_resolver_class
                break
        if resolver_class is None and self._strict_resolver_classes:
            raise KeyError(model_type)
        if resolver_class is None:
            resolver_class = _default_field_name_resolver_class(model_type)
        is_enum = model_type is ModelType.ENUM
        options = self._options
        arguments = options._replace(
            capitalise_enum_members=options.capitalise_enum_members if is_enum else False,
            capitalise_numbered_enum_members=options.capitalise_numbered_enum_members if is_enum else False,
            use_subclass_enum=options.use_subclass_enum if is_enum else False,
        )._asdict()
        if not arguments["capitalise_numbered_enum_members"]:
            del arguments["capitalise_numbered_enum_members"]
        resolver = resolver_class(**arguments)
        self._resolved[model_type] = resolver
        return resolver

    def materialize(self) -> dict[ModelType, FieldNameResolver]:
        """Return the exact eager mapping exposed by earlier releases."""
        self._resolved = {model_type: self[model_type] for model_type in self._model_types}
        return self._resolved


class ClassName(NamedTuple):
    """A class name with optional duplicate name for disambiguation."""

    name: str
    duplicate_name: str | None


NAME_REQUEST_KEY: Final = "_name_request"
"""The key of the ``NameRequest`` of a model on its reference, while the resolver records them."""


class NameRequest(NamedTuple):
    """What a model asked the resolver for when it was named: the name, and how a class name is made of it."""

    original_name: str
    singular_name: bool = False
    singular_name_suffix: str | None = None
    model_type: str = "model"
    preserve_class_name: bool = False


def _name_request_of(reference: object) -> NameRequest | None:
    """Return the ``NameRequest`` the resolver recorded on a reference when it named its model, if it recorded one."""
    return reference.__dict__.get(NAME_REQUEST_KEY)


def _record_name_request(reference: Reference, request: NameRequest) -> None:
    """Record on a reference the ``NameRequest`` its model asked the resolver for, which ``_name_request_of`` reads."""
    reference.__dict__[NAME_REQUEST_KEY] = request


class _YieldingName(NamedTuple):
    """A reference whose name moves aside when a reference that does not yield asks for it."""

    reference: Reference
    base_name: str
    model_type: str
    created_name: str


def _underscore_prefixed(parent_name: str, name: str, _target_python_version: PythonVersion | None) -> str:
    """Return ``name`` after ``parent_name`` and ``_``, as ``parent-prefixed`` joins them (``Parent_Name``)."""
    return f"{parent_name}_{name}"


def _camel_prefixed(parent_name: str, name: str, target_python_version: PythonVersion | None) -> str:
    """Return ``name`` in CamelCase after ``parent_name``, as ``full-path`` and ``enclosing-model`` join them."""
    return f"{parent_name}{snake_to_upper_camel(name, target_python_version=target_python_version)}"


class _NamingStrategyRow(NamedTuple):
    """What a ``--naming-strategy`` value does with a name, for models and the names of generated API code."""

    prefix: Callable[[str, str, PythonVersion | None], str] | None
    """How a class name takes the name of its parent before it, or None for a strategy that prefixes none."""
    every_scope: bool
    """Whether a derived name of generated API code takes every enclosing scope's name, not only the innermost."""
    declared_first: bool
    """Whether the names the root document declares are claimed before those another document declares."""


_NAMING_STRATEGIES: Final[Mapping[NamingStrategy, _NamingStrategyRow]] = {
    NamingStrategy.Numbered: _NamingStrategyRow(None, every_scope=False, declared_first=False),
    NamingStrategy.ParentPrefixed: _NamingStrategyRow(_underscore_prefixed, every_scope=False, declared_first=False),
    NamingStrategy.FullPath: _NamingStrategyRow(_camel_prefixed, every_scope=True, declared_first=False),
    NamingStrategy.PrimaryFirst: _NamingStrategyRow(None, every_scope=False, declared_first=True),
    NamingStrategy.DefinitionsFirst: _NamingStrategyRow(None, every_scope=False, declared_first=True),
    NamingStrategy.EnclosingModel: _NamingStrategyRow(_camel_prefixed, every_scope=True, declared_first=False),
}
"""The naming strategies, read by the models (``ModelResolver._naming_rows``) and the targets (``TargetNames``)."""


def get_relative_path(base_path: PurePath, target_path: PurePath) -> PurePath:
    """Calculate relative path from base to target."""
    if base_path == target_path:
        return Path()
    if not target_path.is_absolute():
        return target_path
    parent_count: int = 0
    children: list[str] = []
    for base_part, target_part in zip_longest(base_path.parts, target_path.parts):
        if base_part == target_part and not parent_count:
            continue
        if base_part or not target_part:
            parent_count += 1
        if target_part:
            children.append(target_part)
    return Path(*[".." for _ in range(parent_count)], *children)


def _contains_symlink(path: Path) -> bool:
    """Return whether resolving ``path`` can traverse an existing symlink."""
    while path != path.parent:
        try:
            if stat.S_ISLNK(path.lstat().st_mode):
                return True
        except OSError:
            return True
        path = path.parent
    return False


_UNMATCHED_MODEL_NAME_KEYS_REPORTED: ContextVar[bool] = ContextVar("unmatched_model_name_keys_reported", default=True)


@contextmanager
def unmatched_model_name_keys_unreported() -> Generator[None, None, None]:
    """Leave the ``--model-name-map`` keys that match no model unreported by the generations run inside.

    The ``--type-overrides`` keys that match no model or field are left unreported too. A comparison generates its
    baseline input inside, so the keys are reported for the current input alone.
    """
    with context_values({_UNMATCHED_MODEL_NAME_KEYS_REPORTED: False}):
        yield


class ModelResolver:  # noqa: PLR0904
    """Manages model references, class names, and field name resolution.

    Central registry for all model references during parsing, handling
    name uniqueness, path resolution, and field name transformations.
    """

    # Default suffixes for duplicate name resolution by model type
    DEFAULT_DUPLICATE_NAME_SUFFIX: ClassVar[dict[str, str]] = {
        "model": "Model",
        "enum": "Enum",
    }
    _MAX_RESOLVED_LOCAL_FILE_PARTS: ClassVar[int] = 256
    _MIN_STATEFUL_REDUCE_ITEMS: ClassVar[int] = 3
    _SLOTTED_STATE_ITEMS: ClassVar[int] = 2

    def __init__(  # noqa: PLR0915, PLR0917
        self,
        exclude_names: set[str] | None = None,
        duplicate_name_suffix: str | None = None,
        base_url: str | None = None,
        singular_name_suffix: str | None = None,
        aliases: Mapping[str, str | list[str]] | None = None,
        snake_case_field: bool = False,  # noqa: FBT001, FBT002
        empty_field_name: str | None = None,
        custom_class_name_generator: Callable[[str], str] | None = None,
        base_path: Path | None = None,
        field_name_resolver_classes: dict[ModelType, type[FieldNameResolver]] | None = None,
        original_field_name_delimiter: str | None = None,
        special_field_name_prefix: str | None = None,
        remove_special_field_name_prefix: bool = False,  # noqa: FBT001, FBT002
        capitalise_enum_members: bool = False,  # noqa: FBT001, FBT002
        no_alias: bool = False,  # noqa: FBT001, FBT002
        use_subclass_enum: bool = False,  # noqa: FBT001, FBT002
        target_python_version: PythonVersion | None = None,
        remove_suffix_number: bool = False,  # noqa: FBT001, FBT002
        parent_scoped_naming: bool = False,  # noqa: FBT001, FBT002
        treat_dot_as_module: bool | None = None,  # noqa: FBT001
        strict_dotted_module_names: bool = False,  # noqa: FBT001, FBT002
        naming_strategy: NamingStrategy | None = None,
        duplicate_name_suffix_map: dict[str, str] | None = None,
        class_name_prefix: str | None = None,
        class_name_suffix: str | None = None,
        class_name_affix_scope: ClassNameAffixScope | None = None,
        skip_affix_for_root: bool = False,  # noqa: FBT001, FBT002
        model_name_map: Mapping[str, str] | None = None,
        default_value_overrides: Mapping[str, Any] | None = None,
        http_backend: HTTPBackend = HTTPBackend.AUTO,
        capitalise_numbered_enum_members: bool = False,  # noqa: FBT001, FBT002
        singularize_last_word_of_item_names: bool = False,  # noqa: FBT001, FBT002
        read_ids_with_empty_fragment: bool = False,  # noqa: FBT001, FBT002
    ) -> None:
        """Initialize model resolver with naming and resolution options."""
        self.references: dict[str, Reference] = {}
        self._current_root: Sequence[str] = []
        self._root_id: str | None = None
        self._root_id_base_path: str | None = None
        self.ids: defaultdict[str, dict[str, str]] = defaultdict(dict)
        self.after_load_files: set[str] = set()
        self.exclude_names: set[str] = exclude_names or set()
        self.duplicate_name_suffix: str | None = duplicate_name_suffix
        self._base_url: str | None = base_url
        self.http_backend = http_backend
        self.singular_name_suffix: str = (
            singular_name_suffix if isinstance(singular_name_suffix, str) else SINGULAR_NAME_SUFFIX
        )
        self.singularize_last_word_of_item_names = singularize_last_word_of_item_names
        self.read_ids_with_empty_fragment = read_ids_with_empty_fragment
        self._empty_fragment_id_targets: dict[str, tuple[str, str]] = {}
        """The URLs a reference resolved to that are an `$id` of its document written with an empty fragment."""
        self._field_name_resolvers: dict[ModelType, FieldNameResolver] | _FieldNameResolvers = _FieldNameResolvers(
            field_name_resolver_classes,
            _FieldNameResolverOptions(
                aliases=None if aliases is None else {**aliases},
                snake_case_field=snake_case_field,
                empty_field_name=empty_field_name,
                original_delimiter=original_field_name_delimiter,
                special_field_name_prefix=special_field_name_prefix,
                remove_special_field_name_prefix=remove_special_field_name_prefix,
                capitalise_enum_members=capitalise_enum_members,
                no_alias=no_alias,
                use_subclass_enum=use_subclass_enum,
                target_python_version=target_python_version,
                capitalise_numbered_enum_members=capitalise_numbered_enum_members,
            ),
        )
        self.class_name_generator = custom_class_name_generator or self.default_class_name_generator
        self._base_path: Path = base_path or working_directory()
        self._current_base_path: Path | None = self._base_path
        self._resolved_local_file_parts: dict[tuple[Path, str], str] = {}
        self._resolved_base_path_cache: Path | None = None
        self.remove_suffix_number: bool = remove_suffix_number

        # Handle naming strategy with backward compatibility for parent_scoped_naming
        if naming_strategy is None and parent_scoped_naming:
            naming_strategy = NamingStrategy.ParentPrefixed
        self.naming_strategy: NamingStrategy = naming_strategy or NamingStrategy.Numbered
        self.parent_scoped_naming = parent_scoped_naming or (self.naming_strategy == NamingStrategy.ParentPrefixed)
        self.treat_dot_as_module = treat_dot_as_module
        self.strict_dotted_module_names = strict_dotted_module_names

        # Duplicate name suffix map for type-specific suffixes
        # Only use suffixes when explicitly provided via --duplicate-name-suffix
        self.duplicate_name_suffix_map: dict[str, str] = duplicate_name_suffix_map or {}

        self.class_name_prefix: str = class_name_prefix or ""
        self.class_name_suffix: str = class_name_suffix or ""
        if self.class_name_prefix and not is_identifier(self.class_name_prefix, target_python_version):
            msg = f"--class-name-prefix '{self.class_name_prefix}' is not a valid Python identifier"
            raise ValueError(msg)
        if self.class_name_suffix and not is_identifier(f"A{self.class_name_suffix}", target_python_version):
            msg = f"--class-name-suffix '{self.class_name_suffix}' is not a valid Python identifier component"
            raise ValueError(msg)
        self.class_name_affix_scope: ClassNameAffixScope = class_name_affix_scope or ClassNameAffixScope.All
        self.skip_affix_for_root: bool = skip_affix_for_root
        self.model_name_map: Mapping[str, str] = {} if model_name_map is None else {**model_name_map}

        # Incrementally maintained counts of reference names for O(1) uniqueness checking.
        self._reference_names_cache: dict[str, int] = {}
        self._unique_name_start_hints: dict[tuple[str, str, str], int] = {}
        self._yielding_names: dict[str, _YieldingName] = {}
        self._yielding_name_start_hints: dict[tuple[str, str, str, str], int] = {}
        self._matched_model_name_keys: set[str] = set()
        self._found_model_name_keys: set[str] = set()
        self._released_model_names: set[str] = set()
        self.assigned_yielding_names: Mapping[str, tuple[str, str | None]] = {}
        self._assigned_names: Mapping[str, tuple[str, str | None]] = {}
        self.final_name_keys: Mapping[str, tuple[str, ...]] = {}
        self.final_yielding_names: dict[str, tuple[str, str | None]] = {}
        self.yielding_name_changes: set[str] = set()
        self._new_references_yield = False
        self._paths_named_past_parent: set[tuple[str, ...]] = set()
        self._model_name_map_paths: set[str] = set()
        self._model_name_map_keys: dict[str, str] = {}
        self._model_name_keys: ModelNameKeys | None = None
        self._reserved_names: Mapping[str, frozenset[str]] = {}
        self.model_name_record: ModelNameRecord | None = None
        self._records_name_requests = False

        # Default value overrides from external JSON file
        self.default_value_overrides: Mapping[str, Any] = (
            {} if default_value_overrides is None else {**default_value_overrides}
        )

    @override
    def __reduce_ex__(self, protocol: SupportsIndex, /) -> str | tuple[Any, ...]:
        """Serialize resolver state in the public layout used by earlier releases."""
        reduced = super().__reduce_ex__(protocol)
        if isinstance(reduced, str) or len(reduced) < self._MIN_STATEFUL_REDUCE_ITEMS:
            return reduced
        state = reduced[2]
        if isinstance(state, dict):
            if "_field_name_resolvers" not in state:
                return reduced
            instance_state = state
            slot_state = None
        elif (
            isinstance(state, tuple)
            and len(state) == self._SLOTTED_STATE_ITEMS
            and isinstance(state[0], dict)
            and isinstance(state[1], dict)
            and "_field_name_resolvers" in state[0]
        ):
            instance_state, slot_state = state
        else:
            return reduced
        resolvers = instance_state["_field_name_resolvers"]
        if isinstance(resolvers, _FieldNameResolvers):
            resolvers = resolvers.materialize()
            self._field_name_resolvers = resolvers
        instance_state = instance_state.copy()
        instance_state["field_name_resolvers"] = resolvers
        del instance_state["_field_name_resolvers"]
        instance_state["_reference_names_cache"] = set(self._reference_names_cache)
        state = instance_state if slot_state is None else (instance_state, slot_state.copy())
        return (*reduced[:2], state, *reduced[3:])

    def __setstate__(
        self,
        state: dict[str, Any] | tuple[dict[str, Any], dict[str, Any]],
    ) -> None:
        """Migrate resolver mappings serialized by earlier releases."""
        if isinstance(state, tuple):
            instance_state, slot_state = state
        else:
            instance_state, slot_state = state, {}
        if "field_name_resolvers" in instance_state:
            instance_state["_field_name_resolvers"] = instance_state.pop("field_name_resolvers")
        if type(instance_state.get("_reference_names_cache")) is not dict:
            instance_state["_reference_names_cache"] = _count_reference_names(
                instance_state.get("references", {}).values()
            )
        self.__dict__.update(instance_state)
        self.__dict__.setdefault("_resolved_base_path_cache", None)
        self.__dict__.setdefault("_yielding_names", {})
        self.__dict__.setdefault("_yielding_name_start_hints", {})
        self.__dict__.setdefault("_matched_model_name_keys", set())
        self.__dict__.setdefault("_found_model_name_keys", set())
        self.__dict__.setdefault("_released_model_names", set())
        self.__dict__.setdefault("assigned_yielding_names", {})
        self.__dict__.setdefault("_assigned_names", {})
        self.__dict__.setdefault("final_name_keys", {})
        self.__dict__.setdefault("final_yielding_names", {})
        self.__dict__.setdefault("yielding_name_changes", set())
        self.__dict__.setdefault("_new_references_yield", False)
        self.__dict__.setdefault("_paths_named_past_parent", set())
        self.__dict__.setdefault("_model_name_map_paths", set())
        self.__dict__.setdefault("_model_name_map_keys", {})
        self.__dict__.setdefault("_model_name_keys", None)
        self.__dict__.setdefault("_reserved_names", {})
        self.__dict__.setdefault("model_name_record", None)
        self.__dict__.setdefault("singularize_last_word_of_item_names", False)
        self.__dict__.setdefault("read_ids_with_empty_fragment", False)
        self.__dict__.setdefault("_empty_fragment_id_targets", {})
        self.__dict__.setdefault("_records_name_requests", False)
        for name, value in slot_state.items():
            setattr(self, name, value)

    @property
    def target_python_version(self) -> PythonVersion | None:
        """The target Python version whose Unicode rules class and module names follow."""
        return getattr(self._field_name_resolvers[ModelType.CLASS], "target_python_version", None)

    @property
    def field_name_resolvers(self) -> dict[ModelType, FieldNameResolver]:
        """Expose the same eager plain dictionary as earlier releases."""
        if isinstance(resolvers := self._field_name_resolvers, _FieldNameResolvers):
            resolvers = resolvers.materialize()
            self._field_name_resolvers = resolvers
        return resolvers

    @field_name_resolvers.setter
    def field_name_resolvers(self, resolvers: dict[ModelType, FieldNameResolver]) -> None:
        """Preserve replacement of the public resolver mapping."""
        self._field_name_resolvers = resolvers

    def _get_model_name_map_value(
        self,
        path: str,
        generated_name: str,
        original_name: str,
        *,
        match_names: bool = True,
        row: Literal["created", "settled-final-name"] = "created",
    ) -> tuple[str, str] | None:
        """Return the key and the explicit model rename for a source path or generated name.

        A yielding reference matches only by path: its generated name is not final until parsing ends. The first
        matching candidate wins, and every matching key counts as found. A class name key whose name was released
        (``_apply_model_name_map``) no longer matches by the name of a model, except of the one it renamed. Row
        ``settled-final-name`` (``settle_yielding_names``) matches a yielding reference by its final name
        ``generated_name`` alone, unless a model matched that key by its name before, and records no match by name.
        """
        if not self.model_name_map:
            return None

        if row == "settled-final-name":
            paths: tuple[str, ...] = ()
            names: tuple[str, ...] = () if generated_name in self._matched_model_name_keys else (generated_name,)
        else:
            paths = tuple(chain.from_iterable(map(self._written_path_keys, model_name_path_keys(path))))
            names = (generated_name, original_name) if match_names else ()
            if names and self._released_model_names:
                renamed_by = self._model_name_map_keys.get(path)
                names = tuple(name for name in names if name not in self._released_model_names or name == renamed_by)
        matched: tuple[str, str] | None = None
        for candidate in (*paths, *names):
            if (value := self.model_name_map.get(candidate)) is None:
                continue
            self._found_model_name_keys.add(candidate)
            if matched is None:
                matched = candidate, value
                if row == "created" and candidate in names:
                    self._matched_model_name_keys.add(candidate)
        return matched

    def _written_path_keys(self, key: str) -> tuple[str, ...]:  # noqa: PLR6301
        """Return the ``--model-name-map`` keys the user writes for a path key: the key itself."""
        return (key,)

    def unmatched_model_name_keys(self) -> set[str]:
        """Return the ``--model-name-map`` keys that matched no model, as the user wrote them."""
        if (keys := self._model_name_keys) is not None:
            return keys.unmatched(self._found_model_name_keys)
        return set(self.model_name_map) - self._found_model_name_keys

    def apply_model_name_keys(self, keys: ModelNameKeys) -> None:
        """Apply the translated ``--model-name-map`` (``_user_keys.translate_class_keys``) and reserve its names."""
        self.model_name_map = keys.model_name_map
        self._model_name_keys = keys
        self._reserved_names = keys.reserved

    def record_model_names(self) -> None:
        """Record what this run names (``model_name_record``), for the translation of another run's class-name keys."""
        self.model_name_record = ModelNameRecord()

    def _record_allocation(self, path: str, generated: ClassName, original_name: str) -> None:
        """Record an allocation that class-name keys are matched at, when the run records what it names.

        Where the allocator numbered the name because a ``--model-name-map`` value held it, the name it first offered
        is recorded too (``ModelNameRecord.displaced``).
        """
        if (record := self.model_name_record) is None:
            return
        record.allocated.append((path, generated.name, original_name))
        if generated.duplicate_name is None:
            return
        offered = f"{_module_prefix_and_class(generated.name)[0]}{generated.duplicate_name}"
        if any(
            (holder := self.references.get(mapped_path)) is not None and holder.name == offered
            for mapped_path in self._model_name_map_paths
        ):
            record.displaced[path] = offered

    def reserved_names_in_module(self, prefix: str) -> dict[str, frozenset[str]]:
        """Return the reserved names of the module ``prefix`` names, without the prefix, for the passes after L1."""
        return {
            name.removeprefix(prefix): paths
            for name, paths in self._reserved_names.items()
            if name.rpartition(".")[0] == prefix.removesuffix(".")
        }

    def reserve_names(self, names: Mapping[str, frozenset[str]]) -> None:
        """Keep each of ``names`` free for the paths it maps to only (``reserved_for_another``)."""
        self._reserved_names = names

    def reserved_for_another(self, name: str, path: str | None) -> bool:
        """Return whether ``name`` is reserved for models other than the one at ``path``."""
        return (paths := self._reserved_names.get(name)) is not None and path not in paths

    def _model_name_conflict(self, generated_name: str, mapped_name: str, reserved_name: str | None) -> str | None:
        """Return why ``--model-name-map`` cannot give ``mapped_name`` to a model generated as ``generated_name``."""
        if mapped_name != reserved_name and self._name_taken(mapped_name, row="map-conflict"):
            return "already used"
        return "reserved" if mapped_name != generated_name and mapped_name in self.exclude_names else None

    def _ensure_model_name_map_value(
        self,
        path: str,
        generated_name: str,
        mapped_name: str,
        reserved_name: str | None,
    ) -> None:
        if not self.validate_name(mapped_name, self.target_python_version):
            msg = (
                f"--model-name-map maps {stable_repr(redact_reference(path))} to invalid class name "
                f"{stable_repr(mapped_name)}"
            )
            raise Error(msg)

        if conflict_reason := self._model_name_conflict(generated_name, mapped_name, reserved_name):
            msg = (
                f"--model-name-map maps {stable_repr(redact_reference(path))} to {stable_repr(mapped_name)}, but that "
                f"model name is {conflict_reason}\nHint: --emit-model-metadata lists the generated class names and "
                "their schema locations."
            )
            raise Error(msg)

    def _apply_model_name_map(
        self,
        path: str,
        original_name: str,
        class_name: ClassName,
        *,
        reserved_name: str | None = None,
        match_names: bool = True,
        regenerate: Callable[[], ClassName] | None = None,
    ) -> ClassName:
        """Apply ``--model-name-map`` to a generated class name.

        A class name key that renamed a model gave its name away, so the next model generated under that name matches
        the key again and its rename is used. When ``regenerate`` is given, such a model is named without that name
        instead: the generated name of the model the key renamed stays reserved from then on. A name that is not made
        unique yet stays as it is.
        """
        previously_matched = class_name.name in self._matched_model_name_keys
        if (
            matched := self._get_model_name_map_value(path, class_name.name, original_name, match_names=match_names)
        ) is None:
            return class_name

        key, mapped_name = matched
        if (
            previously_matched
            and regenerate is not None
            and key == class_name.name
            and self._model_name_conflict(class_name.name, mapped_name, reserved_name) == "already used"
        ):
            self._released_model_names.add(key)
            if (renamed := regenerate()).name == key:
                return class_name
            return self._apply_model_name_map(
                path,
                original_name,
                renamed,
                reserved_name=reserved_name,
                match_names=match_names,
                regenerate=regenerate,
            )
        self._ensure_model_name_map_value(path, class_name.name, mapped_name, reserved_name)
        if mapped_name != class_name.name:
            self._model_name_map_paths.add(path)
            self._model_name_map_keys[path] = key
        return ClassName(name=mapped_name, duplicate_name=None)

    def _reset_for_reuse(self, exclude_names: set[str]) -> None:
        """Reset naming state so this resolver behaves like a freshly constructed one.

        Internal helper for hot paths that would otherwise construct a new
        ModelResolver per call; only the state touched by add() is reset.
        """
        self.exclude_names = exclude_names
        self.references.clear()
        self._reference_names_cache.clear()
        self._unique_name_start_hints.clear()
        self._yielding_name_start_hints.clear()
        self._yielding_names.clear()

    @contextmanager
    def yielding_new_references(self) -> Generator[None, None, None]:
        """Let references created inside give their names to every later reference that does not yield."""
        previous = self._new_references_yield
        self._new_references_yield = True
        try:
            yield
        finally:
            self._new_references_yield = previous

    def is_yielding(self, reference: Reference) -> bool:
        """Return whether ``reference`` still gives its name to references that do not yield."""
        return (entry := self._yielding_names.get(reference.name)) is not None and entry.reference is reference

    def settle_yielding_names(self) -> set[ModelKey]:
        """Keep the current names of yielding references from now on and return the model keys of those references.

        Model name keys of ``--model-name-map`` that matched no other reference apply to these references by their
        final names. The final names are recorded, and the names of references that changed name since they were
        created, for a parse that names these references as they end.
        """
        entries = list(self._yielding_names.values())
        self._yielding_names.clear()
        self._yielding_name_start_hints.clear()
        for entry in entries:
            reference, name = entry.reference, entry.reference.name
            if matched := self._get_model_name_map_value(reference.path, name, name, row="settled-final-name"):
                self._ensure_model_name_map_value(reference.path, name, matched[1], name)
                self._rename_reference(reference, matched[1], None)
            self.final_yielding_names[reference.path] = reference.name, reference.duplicate_name
            if reference.name != entry.created_name:
                self.yielding_name_changes.update((entry.created_name, reference.name))
        if (record := self.model_name_record) is not None:
            record.at_settle = {path: reference.name for path, reference in self.references.items()}
            record.settled = {path: name for path, (name, _) in self.final_yielding_names.items()}
        return {model_key_of(entry.reference) for entry in entries}

    def _evict_yielding_reference(self, name: str) -> None:
        """Move a yielding reference off ``name`` so that a reference that does not yield can take it.

        The name changes holder without being released, so no duplicate-name hint is dropped.
        """
        if (entry := self._yielding_names.pop(name, None)) is None or entry.reference.name != name:
            return
        prefix = _module_prefix_and_class(name)[0]
        new_name = prefix + self._get_unique_name(
            entry.base_name,
            camel=True,
            model_type=entry.model_type,
            prefix=prefix,
            yields=True,
            path=entry.reference.path,
        )
        self._rename_reference(entry.reference, new_name, entry.base_name, releases=False)
        self._yielding_names[new_name] = entry

    def _rename_reference(
        self, reference: Reference, name: str, duplicate_name: str | None, *, releases: bool = True
    ) -> None:
        """Rename ``reference`` to ``name``, decided after it was named, with ``duplicate_name``, the name it asked for.

        The name it held is released (``_update_reference_name``), which drops the duplicate-name hints that may
        number that name again; with ``releases=False`` the name changes holder without being released, so no hint is
        dropped. A ``--model-name-map`` value has no duplicate name.
        """
        old_name = reference.name
        reference.name = name
        reference.duplicate_name = duplicate_name
        if releases:
            self._update_reference_name(old_name, name)
            return
        del self._reference_names_cache[old_name]
        self._reference_names_cache[name] = 1

    def _update_reference_name(self, old_name: str | None, new_name: str, *, unique: bool = True) -> None:
        """Update the reference names cache when a reference name changes."""
        if old_name == new_name:
            return
        if old_name:
            self._remove_reference_name(old_name)
        if unique:
            self._reference_names_cache[new_name] = 1
            return
        self._reference_names_cache[new_name] = self._reference_names_cache.get(new_name, 0) + 1

    def _remove_reference_name(self, name: str) -> None:
        """Remove a name from the reference names cache."""
        if (count := self._reference_names_cache.get(name, 0)) > 1:
            self._reference_names_cache[name] = count - 1
            return
        self._reference_names_cache.pop(name, None)
        self._invalidate_unique_name_hints(name)

    def refresh_reference_names(self) -> None:
        """Refresh cached names after a batch reference rename."""
        self._reference_names_cache = _count_reference_names(self.references.values())
        self._unique_name_start_hints.clear()
        self._yielding_name_start_hints.clear()

    @property
    def current_base_path(self) -> Path | None:
        """Return the current base path for file resolution."""
        return self._current_base_path

    def set_current_base_path(self, base_path: Path | None) -> None:
        """Set the current base path for file resolution."""
        self._current_base_path = base_path

    @property
    def base_url(self) -> str | None:
        """Return the base URL for reference resolution."""
        return self._base_url

    def set_base_url(self, base_url: str | None) -> None:
        """Set the base URL for reference resolution."""
        self._base_url = base_url

    @contextmanager
    def current_base_path_context(self, base_path: Path | None) -> Generator[None, None, None]:
        """Temporarily set the current base path within a context."""
        if base_path:
            base_path = (self._base_path / base_path).resolve()
        with context_variable(self.set_current_base_path, self.current_base_path, base_path):
            yield

    @contextmanager
    def base_url_context(self, base_url: str | None) -> Generator[None, None, None]:
        """Temporarily set the base URL within a context.

        Only sets the base_url if:
        - The new value is actually a URL (http://, https://, or file://)
        - OR _base_url was already set (switching between URLs)
        This preserves backward compatibility for local file parsing where
        this method was previously a no-op.
        """
        if self._base_url or (base_url and is_url(base_url)):
            with context_variable(self.set_base_url, self.base_url, base_url):
                yield
        else:
            yield

    @property
    def current_root(self) -> Sequence[str]:
        """Return the current root path components."""
        return self._current_root

    @property
    def current_document(self) -> str:
        """Return the current document: its root path components joined by slashes, the scope of its ids."""
        return "/".join(self.current_root)

    def set_current_root(self, current_root: Sequence[str]) -> None:
        """Set the current root path components."""
        self._current_root = current_root

    @contextmanager
    def current_root_context(self, current_root: Sequence[str]) -> Generator[None, None, None]:
        """Temporarily set the current root path within a context."""
        with context_variable(self.set_current_root, self.current_root, current_root):
            yield

    def document_directory(self, document: str) -> Path:
        """Return the resolved directory of a local document, which ``current_base_path_context`` would set for it."""
        return (self._base_path / Path(document).parent).resolve()

    @contextmanager
    def document_context(
        self, document: str, current_root: Sequence[str], directory: Path | None
    ) -> Generator[None, None, None]:
        """Resolve references from ``document`` with ``current_root``: from ``directory``, or its URL when remote.

        ``directory`` is the resolved directory of a local document and None for a remote one. It sets what
        ``current_base_path_context``, ``base_url_context`` and ``current_root_context`` set for the document.
        """
        previous_base_path, previous_base_url, previous_root = self.current_base_path, self.base_url, self.current_root
        sets_base_url = bool(self._base_url) or directory is None
        self.set_current_base_path(directory)
        if sets_base_url:
            self.set_base_url(None if directory is not None else document)
        self.set_current_root(current_root)
        try:
            yield
        finally:
            self.set_current_root(previous_root)
            if sets_base_url:
                self.set_base_url(previous_base_url)
            self.set_current_base_path(previous_base_path)

    @property
    def root_id(self) -> str | None:
        """Return the root identifier for the current schema."""
        return self._root_id

    @property
    def root_id_base_path(self) -> str | None:
        """Return the base path component of the root identifier."""
        return self._root_id_base_path

    def set_root_id(self, root_id: str | None) -> None:
        """Set the root identifier, recorded as ``_recorded_id`` records it, and extract its base path."""
        root_id = root_id and self._recorded_id(root_id)
        if root_id and "/" in root_id:
            self._root_id_base_path = root_id.rsplit("/", 1)[0]
        else:
            self._root_id_base_path = None

        self._root_id = root_id

    def add_id(self, id_: str, path: Sequence[str]) -> None:
        """Register an identifier mapping to a resolved reference path.

        ``path`` is a parse path, whose document part is relative to the base path as ``current_root`` is, so it is
        resolved from the base path, not from the directory of the document parsed now.
        """
        base_path = self._resolved_base_path() if self.current_base_path else None
        with context_variable(self.set_current_base_path, self.current_base_path, base_path):
            self.ids[self.current_document][self._recorded_id(id_)] = self.resolve_ref(path)

    def _recorded_id(self, id_: str) -> str:
        """Return an `$id` as it is recorded: as written, or under --read-ids-with-empty-fragment without its `#`.

        An `$id` that ends with an empty fragment names the resource the URI without it names (JSON Schema draft 7,
        section 8.2.1), so under the option a reference to that URI resolves to it (#6878). An anchor (``#name``), a
        bare ``#`` and a root identifier that is no string are recorded as written.
        """
        if self.read_ids_with_empty_fragment and isinstance(id_, str) and len(id_) > 1 and id_.endswith("#"):
            return id_[:-1]
        return id_

    def empty_fragment_id_target(self, url: str) -> tuple[str, str] | None:
        """Return the document and `$id` of a reference resolved to ``url``, an `$id` written with an empty fragment.

        It is noted where ``resolve_ref`` returns the URL as a document to fetch, without the option; each one is
        returned once.
        """
        return self._empty_fragment_id_targets.pop(document_part(url), None)

    def registered_id(self, id_: str) -> str | None:
        """Return the resolved reference path an identifier is registered for in the current scope, if any."""
        return self.ids.get(self.current_document, {}).get(id_)

    def _get_path_absolute_local_file(self, ref: str) -> tuple[Path, str] | None:
        """Return the local file path for a path-absolute URI ref."""
        if not (self.root_id and self.current_base_path and self.current_root and ref.startswith("/")):
            return None

        file_path, fragment = ref.partition("#")[::2]
        root_path = urlparse(self.root_id).path
        current_root = self.current_document
        if not (root_path and current_root and root_path.endswith(f"/{current_root}")):
            return None

        uri_root = root_path[: -len(current_root)]
        if not file_path.startswith(uri_root):
            return None

        relative_file_path = file_path.removeprefix(uri_root).lstrip("/")
        if not relative_file_path:
            return None

        base_path = self._base_path.resolve()
        local_file_path = Path(base_path, relative_file_path).resolve()
        if not local_file_path.is_relative_to(base_path) or not local_file_path.is_file():
            return None

        return local_file_path, fragment

    def _resolve_path_absolute_local_ref(self, ref: str) -> str | None:
        """Resolve path-absolute URI refs against the local schema root."""
        local_ref = self._get_path_absolute_local_file(ref)
        current_base_path = self.current_base_path
        if local_ref is None or current_base_path is None:
            return None

        local_file_path, fragment = local_ref
        resolved_ref = get_relative_path(current_base_path, local_file_path).as_posix()
        if fragment:
            resolved_ref += f"#{fragment}"
        return resolved_ref

    def _resolved_base_path(self) -> Path:
        """Return a cached canonical base path for local references."""
        if self._resolved_base_path_cache is None:
            self._resolved_base_path_cache = self._base_path.resolve()
        return self._resolved_base_path_cache

    def resolve_ref(self, path: Sequence[str] | str) -> str:  # noqa: PLR0911, PLR0912, PLR0914, PLR0915
        """Resolve a reference path to its canonical form."""
        joined_path = path if isinstance(path, str) else self.join_path(tuple(path))
        if not joined_path or joined_path == "#":
            return f"{self.current_document}#"
        if path_absolute_ref := self._resolve_path_absolute_local_ref(joined_path):
            joined_path = path_absolute_ref
        if (
            (current_base_path := self.current_base_path)
            and not self.base_url
            and joined_path[0] != "#"
            and not is_url(joined_path)
        ):
            # resolve local file path
            file_path, fragment = joined_path.partition("#")[::2]
            cache_key = current_base_path, file_path
            if (resolved_file_part := self._resolved_local_file_parts.get(cache_key)) is None:
                local_file_path = Path(current_base_path, file_path)
                resolved_file_path = local_file_path.resolve()
                resolved_file_part = get_relative_path(self._resolved_base_path(), resolved_file_path).as_posix()
                if len(self._resolved_local_file_parts) < self._MAX_RESOLVED_LOCAL_FILE_PARTS and not _contains_symlink(
                    local_file_path
                ):
                    self._resolved_local_file_parts[cache_key] = resolved_file_part
            joined_path = resolved_file_part
            if fragment:
                joined_path += f"#{fragment}"
        if "#" in joined_path:
            file_part, fragment = joined_path.split("#", 1)
            if (
                file_part
                and not is_pointer_fragment(fragment)
                and (anchor_ref := self.ids.get(file_part, {}).get(f"#{fragment}"))
            ):
                return anchor_ref
        if (
            joined_path.startswith("#")
            and not is_pointer_fragment(joined_path[1:])
            and not _is_special_path(joined_path)
        ):
            id_scope = self.current_document
            scoped_ids = self.ids[id_scope]
            ref: str | None = scoped_ids.get(joined_path)
            if ref is None:
                msg = (
                    f"Unresolved $id reference '{joined_path}' in scope "
                    f"'{redact_path(self.current_root) or '<root>'}'. "
                    f"Known $id values: {', '.join(sorted(map(redact_reference, scoped_ids))) or '<none>'}"
                )
                raise Error(msg)
        else:
            if "#" not in joined_path:
                joined_path += "#"
            elif joined_path[0] == "#" and self.current_root:
                joined_path = f"{self.current_document}{joined_path}"

            file_path, fragment = joined_path.split("#", 1)
            ref = f"{file_path}#{fragment}"
            if (
                file_path
                and self.root_id_base_path
                and not self.base_url
                and not (is_url(joined_path) or Path(self._base_path, file_path).is_file())
            ):
                ref = f"{self.root_id_base_path}/{ref}"

        if is_url(ref):
            file_part, path_part = ref.split("#", 1)
            id_scope = self.current_document
            scoped_ids = self.ids[id_scope]
            if file_part in scoped_ids:
                mapped_ref = scoped_ids[file_part]
                if path_part:
                    mapped_base, mapped_fragment = mapped_ref.partition("#")[::2]
                    combined_fragment = f"{mapped_fragment.rstrip('/')}/{path_part.lstrip('/')}"
                    return f"{mapped_base}#{combined_fragment}"
                return mapped_ref
            if (written_id := f"{file_part}#") in scoped_ids:
                self._empty_fragment_id_targets.setdefault(file_part, (id_scope, written_id))

        if self.base_url:
            from .http import join_url  # noqa: PLC0415

            effective_base = self.base_url
            if self.root_id:
                effective_base = (
                    self.root_id
                    if is_url(self.root_id)
                    else join_url(self.base_url, self.root_id, http_backend=self.http_backend)
                )
            joined_url = join_url(effective_base, ref, http_backend=self.http_backend)
            joined_url_without_fragment, _, fragment = joined_url.partition("#")
            return f"{joined_url_without_fragment}#{fragment}"

        if is_url(ref):
            file_part, path_part = ref.split("#", 1)
            if file_part == self.root_id:
                return f"{self.current_document}#{path_part}"
            target_url: ParseResult = urlparse(file_part)
            if not (self.root_id and self.current_base_path):
                return ref
            root_id_url: ParseResult = urlparse(self.root_id)
            if (target_url.scheme, target_url.netloc) == (
                root_id_url.scheme,
                root_id_url.netloc,
            ):
                target_url_path = Path(target_url.path)
                target_path = (
                    self.current_base_path
                    / get_relative_path(Path(root_id_url.path).parent, target_url_path.parent)
                    / target_url_path.name
                )
                if target_path.exists():
                    return f"{target_path.resolve().relative_to(self._resolved_base_path())}#{path_part}"

        return ref

    def is_after_load(self, ref: str) -> bool:
        """Check if a reference points to a file loaded after the current one."""
        if is_url(ref) or not self.current_base_path:
            return False
        file_part = document_part(ref)
        absolute_path = Path(self._base_path, file_part).resolve().as_posix()
        if self.is_external_root_ref(ref) or self.is_external_ref(ref):
            return absolute_path in self.after_load_files
        return False

    @staticmethod
    def is_external_ref(ref: str) -> bool:
        """Check if a reference points to an external file."""
        return "#" in ref and ref[0] != "#"

    @staticmethod
    def is_external_root_ref(ref: str) -> bool:
        """Check if a reference points to an external file root."""
        return bool(ref) and ref[-1] == "#"

    @staticmethod
    @lru_cache(maxsize=4096)
    def join_path(path: tuple[str, ...]) -> str:
        """Join path components with slashes and normalize anchors.

        An empty component is left out before the anchor; after it, it is the empty token of a JSON pointer (a key
        ``""``) and stays, as a pointer's other tokens do, so that ``#/definitions/`` is not ``#/definitions``.
        """
        if not all(path):
            anchored = next((index for index, part in enumerate(path) if "#" in part), len(path))
            path = (*filter(None, path[: anchored + 1]), *path[anchored + 1 :])
        joined_path = "/".join(path).replace("/#", "#")
        if "#" not in joined_path:
            joined_path += "#"
        return joined_path

    def _is_external_path(self, resolved_path: str) -> bool:
        """Check if a resolved path belongs to an external file."""
        return document_part(self.join_path(tuple(self._current_root))) != document_part(resolved_path)

    def ref_original_name(self, ref: str, path: str) -> str:
        """Return the model name a reference derives before its schema is parsed."""
        split_ref = ref.rsplit("/", 1)
        if len(split_ref) == 1:
            return Path(split_ref[0].rstrip("#") if self.is_external_root_ref(path) else split_ref[0]).stem
        return Path(split_ref[1].rstrip("#")).stem if self.is_external_root_ref(path) else split_ref[1]

    def add_ref(self, ref: str, resolved: bool = False) -> Reference:  # noqa: FBT001, FBT002
        """Add a reference and return the Reference object."""
        return self._add_ref_at(self.resolve_ref(ref) if not resolved else ref, ref)

    def _add_ref_at(self, path: str, ref: str) -> Reference:
        """Return the Reference at a resolved ``path``, added and named after ``ref``, its spelling, if it is new.

        A reference ``_assigned_names`` names takes the name and duplicate name they give it. Row
        ``legacy-ref-drops-duplicate-name``: a name generated here keeps no duplicate name, so under
        ``--naming-strategy primary-first`` a reference of another file that is numbered here (``Pet1``, where a
        definition of the main file holds ``Pet``) is not given its name back where its module leaves it free, while
        one that took the name first and that the definition renames later is
        (``_rename_external_ref_with_same_name``).
        """
        if reference := self.references.get(path):
            return reference
        original_name = self.ref_original_name(ref, path) or self.ref_original_name(path, path)
        # For PrimaryFirst strategy, use unique=True for external references
        # so that definitions in the main input file get priority for clean names
        use_unique = self.naming_strategy == NamingStrategy.PrimaryFirst and self._is_external_path(path)
        if (assigned := self._assigned_names.get(path)) is not None:
            name, duplicate_name = assigned
        else:
            generate = partial(
                self.get_class_name, original_name, unique=use_unique, skip_affix=self._affix_needs_scope, path=path
            )
            name, duplicate_name = self._allocate_class_name(path, original_name, generate)[0].name, None
        return self._register_reference(
            path, original_name, name, duplicate_name, unique=use_unique, loaded=False, records_request=True
        )

    def _named_by_model_name_map(self, path: str) -> bool:
        """Return whether ``--model-name-map`` named the reference at ``path``."""
        return path in self._model_name_map_paths

    def named_after(self, path: str, original_name: str) -> bool:
        """Return whether the reference at ``path`` is named from ``original_name`` and not by ``--model-name-map``."""
        return (
            (reference := self.references.get(path)) is not None
            and reference.original_name == original_name
            and path not in self._model_name_map_paths
        )

    def name_past_parent(self, path: Sequence[str]) -> None:
        """Prefix the models under ``path`` as if the model that holds ``path`` were not in their path."""
        self._paths_named_past_parent.add(tuple(path))

    def _find_parent_reference(self, path: Sequence[str]) -> Reference | None:
        """Find the closest parent reference for a given path.

        Traverses up the path hierarchy to find the first existing parent reference, passing over one whose child
        on the way is named past it. Row ``legacy-closest-registered-parent``: the parent is the closest path that a
        reference holds when the model is named, not the model it is built for, so a definition that no ``$ref`` named
        first takes the root model's name (``ModelCustomer``) and a model can take the name of a reference above its
        owner (#4855).
        Returns None if no parent reference is found.
        """
        parent_path = list(path[:-1])
        while parent_path:
            if (parent_reference := self.references.get(self.join_path(tuple(parent_path)))) and (
                not self._paths_named_past_parent
                or tuple(path[: len(parent_path) + 1]) not in self._paths_named_past_parent
            ):
                return parent_reference
            parent_path = parent_path[:-1]
        return None

    @property
    def _affix_needs_scope(self) -> bool:
        return bool(self.class_name_prefix or self.class_name_suffix) and (
            self.class_name_affix_scope != ClassNameAffixScope.All
        )

    def _parent_prefixed(self, name: str, path: Sequence[str]) -> str:
        """Return the name of a model at ``path`` with the name of its closest parent reference before it.

        Row ``parent-prefixed`` (``--parent-scoped-naming`` or ``--naming-strategy parent-prefixed``) joins the two
        names with ``_``; row ``full-path`` (``--naming-strategy full-path``) joins the parent's name and the name in
        UpperCamelCase, so ``Order`` > ``properties`` > ``item`` becomes ``OrderItem``, and so does
        ``--naming-strategy enclosing-model``, whose naming plan names the models again after L1. Row
        ``legacy-both-prefixes``: under both options the ``full-path`` prefix goes before the ``parent-prefixed`` one
        (#5666). A model without a parent reference keeps its name.
        """
        if not self._prefixes_parents or not (parent_ref := self._find_parent_reference(path)):
            return name
        return self._prefixed_by(parent_ref.name, name)

    def _naming_rows(self) -> tuple[_NamingStrategyRow, ...]:
        """Return the ``_NAMING_STRATEGIES`` rows that apply: ``--parent-scoped-naming``'s, then the strategy's.

        ``--parent-scoped-naming`` adds the ``parent-prefixed`` row to a strategy that prefixes none; row
        ``legacy-both-prefixes`` (the models, #5666) adds it to one that prefixes too.
        """
        row = _NAMING_STRATEGIES[self.naming_strategy]
        if self.parent_scoped_naming and (scoped := _NAMING_STRATEGIES[NamingStrategy.ParentPrefixed]) is not row:
            return scoped, row
        return (row,)

    @property
    def _prefixes_parents(self) -> bool:
        """Whether L1 prefixes a model with the name of its closest parent reference (``_parent_prefixed``)."""
        return any(row.prefix for row in self._naming_rows())

    def _prefixed_by(self, parent_name: str, name: str) -> str:
        """Return ``name`` with ``parent_name`` before it, as the rows of ``_parent_prefixed`` join them."""
        for row in self._naming_rows():
            if row.prefix is not None:
                name = row.prefix(parent_name, name, self.target_python_version)
        return name

    def _camel_prefixed(self, parent_name: str, name: str) -> str:
        """Return ``name`` in CamelCase after ``parent_name``, as ``full-path`` and ``enclosing-model`` join them."""
        return _camel_prefixed(parent_name, name, self.target_python_version)

    @staticmethod
    def _is_primary_definition(path: Sequence[str]) -> bool:
        """Check if path represents a primary schema definition.

        Row ``legacy-fixed-definition-patterns``: a primary definition is a direct child of ``#/definitions/``,
        ``#/components/schemas/`` or ``#/$defs/`` in the text of its path, not of the definition containers the parser
        reads (``JsonSchemaParser._is_named_schema_definition_path``).
        """
        # Primary definitions are directly under /definitions/ or /components/schemas/
        path_str = "/".join(path)
        primary_patterns = [
            "#/definitions/",
            "#/components/schemas/",
            "#/$defs/",
        ]
        for pattern in primary_patterns:
            if pattern in path_str:
                # Check if it's a direct child (not nested)
                after_pattern = path_str.split(pattern, 1)[-1]
                # If there's no more "/" after the pattern part, it's a primary definition
                if "/" not in after_pattern:
                    return True
        return False

    def _rename_external_ref_with_same_name(self, name: str, current_path: str) -> None:
        """Rename an external reference that has the same name as a primary definition.

        For PrimaryFirst strategy, when a primary definition in the main file
        has the same name as an external reference, rename the external reference
        so the primary definition can use the clean name. A yielding reference is left to give its name way
        when the primary definition takes it. Row ``legacy-external-only-primary-first``: only a reference of another
        file gives its name to the primary definition; an inline model of the same file that took the name first keeps
        it, and the definition is numbered (#4825).
        """
        for ref_path, ref in self.references.items():
            if ref.name == name and ref_path != current_path and not self.is_yielding(ref):
                # Check if this is an external reference (different file)
                ref_file = document_part(ref_path)
                current_file = document_part(current_path)
                if ref_file != current_file:  # pragma: no branch
                    new_name = self._get_unique_name(name, camel=True, path=ref_path)
                    self._evict_yielding_reference(new_name)
                    self._rename_reference(ref, new_name, name)
                    break

    def add(
        self,
        path: Sequence[str],
        original_name: str,
        *,
        class_name: bool = False,
        singular_name: bool = False,
        unique: bool = True,
        singular_name_suffix: str | None = None,
        loaded: bool = False,
        model_type: str = "model",
        preserve_class_name: bool = False,
        yields: bool | None = None,
    ) -> Reference:
        """Add or update a model reference with the given path and name.

        A reference yields its name when ``yields`` says so, or when it is created inside
        ``yielding_new_references()`` and is no primary definition; a yielding reference keeps yielding. A yielding
        reference takes the name ``assigned_yielding_names`` gives its path, the name it ended with in an earlier parse,
        and every reference the name and duplicate name ``_assigned_names`` give it, those a naming plan gave it.
        Row ``legacy-first-come``: the first model to ask for a name takes it and a later one is numbered, in the order
        L1 reaches them, whatever each model is (a definition, an inline model, a variant) (#4825).
        """
        joined_path = self.join_path(tuple(path))
        is_root = _is_root_path(joined_path)
        reference: Reference | None = self.references.get(joined_path)
        if reference:
            was_already_loaded = reference.loaded
            if loaded and not reference.loaded:
                reference.loaded = True
            needs_reprocess = self._affix_needs_scope and not was_already_loaded
            if not needs_reprocess and (
                not original_name or original_name in {reference.original_name, reference.name}
            ):
                return reference
        name = original_name
        duplicate_name: str | None = None
        previous_entry = self._yielding_names.pop(reference.name, None) if reference is not None else None
        yields = previous_entry is not None or (
            yields
            if yields is not None
            else reference is None
            and self._new_references_yield
            and class_name
            and not self._is_primary_definition(path)
        )
        if (assigned := self._assigned_names.get(joined_path)) is not None or (
            yields and (assigned := self.assigned_yielding_names.get(joined_path)) is not None
        ):
            name, duplicate_name = assigned
        elif class_name:
            name = self._parent_prefixed(name, path)

            # For PrimaryFirst strategy, check if this is a primary definition
            # Primary definitions get priority (don't need suffix), others get suffix when there's conflict
            is_primary = self._is_primary_definition(path)
            if self.naming_strategy == NamingStrategy.PrimaryFirst and is_primary:
                # For primary definitions, try to use the clean name first
                # If an external reference has the same name, rename it
                self._rename_external_ref_with_same_name(name, joined_path)
            reserved_name = reference.name if reference else None
            generate = partial(
                self.get_class_name,
                name=name,
                unique=unique,
                reserved_name=reserved_name,
                singular_name=singular_name,
                singular_name_suffix=singular_name_suffix,
                model_type=model_type,
                is_root=is_root,
                preserve_name=preserve_class_name,
                path=joined_path,
                **({"yields": True} if yields else {}),
            )
            (name, duplicate_name), yields = self._allocate_class_name(
                joined_path, original_name, generate, reserved_name=reserved_name, yields=yields
            )
        else:
            # TODO: create a validate for module name
            name = self.get_valid_field_name(name, model_type=ModelType.CLASS)
            if singular_name:
                name = self._singular_name(name, singular_name_suffix)
            elif unique:
                unique_name = self._get_unique_name(name, path=joined_path)
                if unique_name != name:
                    duplicate_name = name
                name = unique_name
        return self._register_reference(
            joined_path,
            original_name,
            name,
            duplicate_name,
            reference=reference,
            unique=unique,
            loaded=loaded,
            yields=yields,
            previous_entry=previous_entry,
            records_request=class_name,
            singular_name=singular_name,
            singular_name_suffix=singular_name_suffix,
            model_type=model_type,
            preserve_class_name=preserve_class_name,
        )

    def _add_affixed(self, path: str, original_name: str, *, model_type: str) -> Reference:
        """Add a loaded reference at ``path`` named by ``get_affixed_name`` alone, the legacy mode of ``add``.

        GraphQL names its types this way (row ``legacy-graphql-affix-only``): no uniqueness, no ``--model-name-map``,
        no naming strategy and no singularization, and a dotted name stays one name.
        """
        return self._register_reference(
            path,
            original_name,
            self.get_affixed_name(original_name, model_type=model_type),
            None,
            unique=False,
            loaded=True,
            records_request=False,
        )

    def _allocate_class_name(
        self,
        path: str,
        original_name: str,
        generate: Callable[[], ClassName],
        *,
        reserved_name: str | None = None,
        yields: bool = False,
    ) -> tuple[ClassName, bool]:
        """Return the class name ``generate`` makes for the reference at ``path``, and whether the reference yields.

        The allocation is recorded (``_record_allocation``) unless the reference yields; ``--model-name-map`` applies
        to the generated name, matches it by name unless the reference yields and may take ``reserved_name``, the
        name the reference holds; a reference the map renames yields no more.
        """
        generated = generate()
        if not yields:
            self._record_allocation(path, generated, original_name)
        allocated = self._apply_model_name_map(
            path,
            original_name,
            generated,
            reserved_name=reserved_name,
            match_names=not yields,
            regenerate=generate,
        )
        return allocated, yields and allocated is generated

    def _register_reference(
        self,
        path: str,
        original_name: str,
        name: str,
        duplicate_name: str | None,
        *,
        reference: Reference | None = None,
        unique: bool,
        loaded: bool,
        yields: bool = False,
        previous_entry: _YieldingName | None = None,
        records_request: bool,
        singular_name: bool = False,
        singular_name_suffix: str | None = None,
        model_type: str = "model",
        preserve_class_name: bool = False,
    ) -> Reference:
        """Register the reference at ``path``, asked for as ``original_name``, under ``name`` and return it.

        Every reference the resolver holds is created here (``add_ref``, ``add``, ``_add_affixed``). A reference that
        does not yield moves a yielding one off ``name``. ``reference``, the one ``path`` holds already, takes the
        names and ``loaded``; without one a new reference is created and held at ``path``. The name cache counts
        ``name`` once when ``unique`` (the name was made unique) and once more per holder otherwise. Where
        ``records_request`` and the resolver records them, the reference records what it asked for (``NameRequest``).
        A yielding reference is entered under ``name`` with ``model_type`` and the name it was created with (that of
        ``previous_entry``, the entry it had).
        """
        if not yields and self._yielding_names:
            self._evict_yielding_reference(name)
        if reference is not None:
            old_name = reference.name
            reference.original_name = original_name
            reference.name = name
            reference.loaded = loaded
            reference.duplicate_name = duplicate_name
            self._update_reference_name(old_name, name, unique=unique)
        else:
            reference = Reference(
                path=path, original_name=original_name, name=name, loaded=loaded, duplicate_name=duplicate_name
            )
            self.references[path] = reference
            self._update_reference_name(None, name, unique=unique)
        if records_request and self._records_name_requests:
            _record_name_request(
                reference,
                NameRequest(original_name, singular_name, singular_name_suffix, model_type, preserve_class_name),
            )
        if yields:
            self._yielding_names[name] = _YieldingName(
                reference,
                duplicate_name or name.rpartition(".")[2],
                model_type,
                previous_entry.created_name if previous_entry is not None else name,
            )
        return reference

    @staticmethod
    def mark_loaded(reference: Reference) -> None:
        """Mark a reference loaded: its schema is parsed, or no schema is parsed for it."""
        reference.loaded = True

    def get(self, path: Sequence[str] | str) -> Reference | None:
        """Get a reference by path, returning None if not found."""
        return self.references.get(self.resolve_ref(path))

    def delete(self, path: Sequence[str] | str) -> None:
        """Delete a reference by path if it exists, together with the name it yields and its recorded allocation.

        A deleted model is no model of the output, so no class-name key of ``--model-name-map`` names it there.
        """
        self._delete_at(self.resolve_ref(path))

    def _delete_at(self, path: str) -> None:
        """Delete the reference at a resolved ``path`` if it exists (``delete``)."""
        if (reference := self.references.pop(path, None)) is not None:
            self._release_reference_name(reference)
            if (record := self.model_name_record) is not None:
                record.allocated[:] = [allocation for allocation in record.allocated if allocation[0] != path]

    def delete_names(self, names: AbstractSet[str]) -> None:
        """Delete the references holding any of ``names``, whatever paths they were added under."""
        for path in [path for path, reference in self.references.items() if reference.name in names]:
            self._release_reference_name(self.references.pop(path))

    def _release_reference_name(self, reference: Reference) -> None:
        if self.is_yielding(reference):
            del self._yielding_names[reference.name]
        self._remove_reference_name(reference.name)

    def default_class_name_generator(self, name: str) -> str:
        """Generate a valid class name from a string."""
        # TODO: create a validate for class name
        return self._field_name_resolvers[ModelType.CLASS].get_valid_name(
            name, ignore_snake_case_field=True, upper_camel=True
        )

    def _apply_class_name_affix(
        self,
        name: str,
        model_type: str = "model",
        *,
        is_root: bool = False,
    ) -> str:
        """Apply prefix/suffix based on scope.

        Args:
            name: The base class name (after singularization)
            model_type: "model" or "enum"
            is_root: True if this is the root schema

        Returns:
            The name with prefix/suffix applied according to scope rules.
        """
        if is_root and self.skip_affix_for_root:
            return name

        scope = self.class_name_affix_scope
        is_enum = model_type == "enum"
        should_apply = (
            scope == ClassNameAffixScope.All
            or (scope == ClassNameAffixScope.Models and not is_enum)
            or (scope == ClassNameAffixScope.Enums and is_enum)
        )

        if not should_apply:
            return name

        return f"{self.class_name_prefix}{name}{self.class_name_suffix}"

    def get_affixed_name(self, name: str, model_type: str = "model") -> str:
        """Apply class name generator and affix without uniqueness checks.

        Used by GraphQL parser which maintains its own naming.
        Note: GraphQL does NOT use singularization - this is intentional.
        Note: GraphQL dotted type names (e.g., 'Foo.Bar') are treated as single names,
              not module paths - treat_dot_as_module splitting is NOT applied.

        Args:
            name: The original name
            model_type: "model" or "enum"

        Returns:
            The name after applying generator and affix (no uniqueness, no singularization).
        """
        class_name = self.class_name_generator(name)
        return self._apply_class_name_affix(class_name, model_type=model_type, is_root=False)

    def _generate_class_name(self, name: str, *, preserve_name: bool = False) -> str:
        if preserve_name and self.validate_name(name, self.target_python_version):
            return name
        return self.class_name_generator(name)

    def get_class_name(  # noqa: PLR0917
        self,
        name: str,
        unique: bool = True,  # noqa: FBT001, FBT002
        reserved_name: str | None = None,
        singular_name: bool = False,  # noqa: FBT001, FBT002
        singular_name_suffix: str | None = None,
        model_type: str = "model",
        is_root: bool = False,  # noqa: FBT001, FBT002
        skip_affix: bool = False,  # noqa: FBT001, FBT002
        preserve_name: bool = False,  # noqa: FBT001, FBT002
        *,
        yields: bool = False,
        path: str | None = None,
    ) -> ClassName:
        """Generate a unique class name with optional singularization, for the model at ``path`` when it is known."""
        split_name = None
        if "." in name and self.treat_dot_as_module is not False:
            split_name = (
                split_module_name(
                    name,
                    treat_dot_as_module=self.treat_dot_as_module,
                    strict_dotted_module_names=self.strict_dotted_module_names,
                    target_python_version=self.target_python_version,
                )
                if self.strict_dotted_module_names and self.treat_dot_as_module is None
                else name.split(".")
            )
        if split_name:
            prefix = ".".join(
                # TODO: create a validate for class name
                self._field_name_resolvers[ModelType.CLASS].get_valid_name(n, ignore_snake_case_field=True)
                for n in split_name[:-1]
            )
            prefix += "."
            class_name = split_name[-1]
        else:
            prefix = ""
            class_name = name.replace(".", "_") if "." in name else name

        class_name = self._generate_class_name(class_name, preserve_name=preserve_name)

        if singular_name:
            class_name = self._singular_name(class_name, singular_name_suffix)

        if not skip_affix:
            class_name = self._apply_class_name_affix(class_name, model_type=model_type, is_root=is_root)

        if unique and reserved_name == class_name:
            return ClassName(name=f"{prefix}{class_name}", duplicate_name=None)

        duplicate_name: str | None = None
        if unique:
            unique_name = self._get_unique_name(
                class_name, camel=True, model_type=model_type, prefix=prefix, yields=yields, path=path
            )
            if unique_name != class_name:
                duplicate_name = class_name
            class_name = unique_name
        return ClassName(name=f"{prefix}{class_name}", duplicate_name=duplicate_name)

    def _singular_name(self, name: str, suffix: str | None) -> str:
        """Return the item name of ``name``, or ``name`` with the suffix where it has no singular.

        The whole name is singularized as one word (row ``legacy-whole-name-singular``), or only its last word under
        ``--singularize-last-word-of-item-names``.
        """
        suffix = suffix or self.singular_name_suffix
        if self.singularize_last_word_of_item_names:
            return get_last_word_singular_name(name, suffix)
        return get_singular_name(name, suffix)

    def _get_unique_name(
        self,
        name: str,
        *,
        camel: bool = False,
        model_type: str = "model",
        prefix: str = "",
        yields: bool = False,
        path: str | None = None,
    ) -> str:
        """Return the first free name of ``name`` and its numbered names for the model at ``path``.

        The start hints skip the candidates given before; while names are reserved, whether a candidate is free
        depends on the model asking, so they are not read.
        """
        suffix = self._duplicate_name_suffix(model_type)
        numbering: Numbering = "joined" if camel else "underscore"
        if yields:
            return self._get_yielding_unique_name(name, suffix, numbering, prefix, path)
        is_taken = partial(self._name_taken, row="beside-yielding" if self._yielding_names else "plain", path=path)
        hint_key = (name, suffix or "", "" if camel else "_")
        count = 0 if self._reserved_names else self._unique_name_start_hints.get(hint_key, 0)
        if count and not is_taken(candidate_at(name, numbering, count - 1, suffix)):
            count = 0
        unique_name, count = first_free(name, is_taken, numbering, suffix=suffix, start=count)
        if count:
            self._unique_name_start_hints[hint_key] = count + 1
        return unique_name

    def _name_taken(
        self,
        name: str,
        *,
        row: Literal["plain", "beside-yielding", "yielding-module", "map-conflict"],
        prefix: str = "",
        path: str | None = None,
    ) -> bool:
        """Return whether the models' scope holds the class name ``name``, as the caller's row counts it.

        A name is taken when a reference holds it, ``exclude_names`` has it or ``--model-name-map`` released it
        (``_apply_model_name_map``). Row ``plain`` counts every reference; row ``beside-yielding`` leaves a name that
        only a yielding reference holds free for a reference that does not yield; row ``yielding-module``, the name of
        a yielding reference, counts the name in the module ``prefix`` names too and leaves a released name free; row
        ``map-conflict``, a ``--model-name-map`` value (``_model_name_conflict``), counts a name that references hold
        while no yielding reference does, and leaves excluded and released names to the caller. A name reserved for
        other models than the one at ``path`` (``translate_class_keys``) is taken on every row but ``map-conflict``:
        a value of the map takes any name.
        """
        names = self._reference_names_cache
        held = name in names
        reserved_name = name
        match row:
            case "map-conflict":
                return held and name not in self._yielding_names
            case "beside-yielding":
                held = names.get(name, 0) > (name in self._yielding_names)
            case "yielding-module":
                reserved_name = f"{prefix}{name}"
                held = held or reserved_name in names
        return (
            held
            or name in self.exclude_names
            or (row != "yielding-module" and name in self._released_model_names)
            or (bool(self._reserved_names) and self.reserved_for_another(reserved_name, path))
        )

    def _get_yielding_unique_name(
        self, name: str, suffix: str | None, numbering: Numbering, prefix: str, path: str | None
    ) -> str:
        """Return a duplicate candidate free also in the module of a yielding reference, after those given before.

        Candidates before the last one given stay skipped even when a name among them is released later, which only
        numbers a later model of a map value higher. While names are reserved, whether a candidate is free depends on
        the model asking, so the start hints are not read, as for the other models.
        """
        hint_key = (name, suffix or "", numbering, prefix)
        unique_name, self._yielding_name_start_hints[hint_key] = first_free(
            name,
            partial(self._name_taken, row="yielding-module", prefix=prefix, path=path),
            numbering,
            suffix=suffix,
            start=0 if self._reserved_names else self._yielding_name_start_hints.get(hint_key, 0),
        )
        return unique_name

    def _invalidate_unique_name_hints(self, released_name: str) -> None:
        """Drop duplicate-name hints whose sequence may reuse a released name."""
        if not self._unique_name_start_hints:
            return
        for hint_key in tuple(self._unique_name_start_hints):
            name, suffix, delimiter = hint_key
            if is_numbered(released_name, name, "underscore" if delimiter else "joined", suffix):
                del self._unique_name_start_hints[hint_key]

    def _get_suffix_for_model_type(self, model_type: str) -> str:
        """Get the suffix for a given model type from the suffix map."""
        return self.duplicate_name_suffix_map.get(model_type, self.duplicate_name_suffix_map.get("default", ""))

    def _duplicate_name_suffix(self, model_type: str) -> str | None:
        """Return the suffix a duplicate name of a model type takes: its suffix map entry, else the lone suffix."""
        return self._get_suffix_for_model_type(model_type) or self.duplicate_name_suffix

    @classmethod
    def validate_name(cls, name: str, target_python_version: PythonVersion | None = None) -> bool:
        """Check if a name is a valid Python identifier in the target Python version."""
        return is_python_name(name, target_python_version)

    def get_valid_field_name(
        self,
        name: str,
        excludes: set[str] | None = None,
        model_type: ModelType = ModelType.PYDANTIC,
    ) -> str:
        """Get a valid field name for the specified model type."""
        return self._field_name_resolvers[model_type].get_valid_name(name, excludes)

    def prepare_explicit_field_aliases(
        self, fields: Sequence[_AliasField], reference: Reference, model_type: ModelType
    ) -> None:
        """Record explicit choices before model transforms can combine fields."""
        self._field_name_resolvers[model_type].prepare_explicit_field_aliases(
            fields, reference, output_names=self.output_names(reference.path)
        )

    def explicit_field_alias(
        self, field: _AliasField, reference: Reference, model_type: ModelType
    ) -> tuple[str, str] | None:
        """Return the ``--aliases`` entry that names a field of the model of ``reference`` as is, with its wire name."""
        return self._field_name_resolvers[model_type].explicit_field_alias(
            field, reference, output_names=self.output_names(reference.path)
        )

    @staticmethod
    def validate_explicit_field_aliases(
        fields: Sequence[_AliasField],
        model_type: ModelType,
        target_python_version: PythonVersion | None = None,
    ) -> None:
        """Check finalized names against output model rules without renaming them."""
        _default_field_name_resolver_class(model_type).validate_explicit_field_aliases(
            fields, final=True, target_python_version=target_python_version
        )

    def _get_unique_field_name(self, name: str) -> str:
        """Return a unique class field name without creating a Reference."""
        return self._get_unique_name(self.get_valid_field_name(name, model_type=ModelType.CLASS))

    def get_valid_field_name_and_alias(
        self,
        field_name: str,
        excludes: set[str] | None = None,
        model_type: ModelType = ModelType.PYDANTIC,
        path: list[str] | None = None,
        class_name: str | None = None,
        *,
        output_names: tuple[str, ...] = (),
    ) -> tuple[str, str | list[str] | None]:
        """Get a valid field name and alias for the specified model type.

        Args:
            field_name: The original field name from the schema.
            excludes: Set of names to avoid when generating valid names.
            model_type: The type of model (PYDANTIC, ENUM, or CLASS).
            path: Unused, kept for backward compatibility.
            class_name: Optional class name for scoped alias resolution.
            output_names: The names the class has in the output, scoped after ``class_name``.

        Returns:
            A tuple of (python_field_name, alias_or_aliases) where:
            - python_field_name: The valid Python identifier to use as the field name.
            - alias_or_aliases: None if no alias needed, str for single alias,
              or list[str] for multiple aliases (Pydantic v2 AliasChoices).
        """
        del path
        return self._field_name_resolvers[model_type].get_valid_field_name_and_alias(
            field_name, excludes, class_name=class_name, output_names=output_names
        )

    def output_names(self, path: str) -> tuple[str, ...]:
        """Return the names the model at schema ``path`` has in the output that keys name (``final_name_keys``)."""
        return self.final_name_keys.get(path, ())

    def class_scope(self, row: ClassKeyRow, model: ModelNames | str, path: str) -> ClassScope:
        """Return the scope of the model at schema ``path``: its name by ``row``, then its output names keyed."""
        return ClassScope(class_key(row, model), self.output_names(path))

    def resolve_default_value(
        self,
        field_name: str,
        original_default: Any,
        has_default: bool,  # noqa: FBT001
        class_name: str | None,
        *,
        output_names: tuple[str, ...] = (),
    ) -> tuple[Any, bool]:
        """Resolve default value for a field, applying overrides if configured.

        ``output_names`` are the names the class has in the output, scoped after ``class_name``.
        """
        if self.default_value_overrides:
            value, found = first_present(
                self.default_value_overrides, field_keys(class_scope(class_name, output_names), field_name)
            )
            if found:
                return value, True
        return original_default, has_default


_inflect_engine: inflect.engine | None = None
_PRIVATE_INFLECT_MODULE = "datamodel_code_generator._inflect"
_INFLECT_IMPORT_LOCK = RLock()


def _noop_typechecked(target: Any = None, **_: Any) -> Any:
    """Return a no-op replacement for typeguard.typechecked."""
    if target is None:
        return lambda wrapped: wrapped
    return target


def _load_private_inflect() -> Any:
    """Execute inflect bytecode with a private package and module-local import policy."""
    import builtins  # ruff: ignore[import-outside-top-level]
    import copy  # ruff: ignore[import-outside-top-level]
    import importlib.util  # ruff: ignore[import-outside-top-level]
    import sys  # ruff: ignore[import-outside-top-level]
    import types  # ruff: ignore[import-outside-top-level]

    source_spec = importlib.util.find_spec("inflect")
    if source_spec is None or (get_code := getattr(source_spec.loader, "get_code", None)) is None:
        msg = "inflect loader does not expose Python code"
        raise ImportError(msg)
    code = get_code("inflect")
    private_spec = copy.copy(source_spec)
    private_spec.name = _PRIVATE_INFLECT_MODULE
    inflect_module = importlib.util.module_from_spec(private_spec)
    typeguard_stub = types.ModuleType("typeguard")
    typeguard_stub.__dict__["typechecked"] = _noop_typechecked
    original_import = builtins.__import__

    def import_without_typeguard(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "typeguard":
            return typeguard_stub
        return original_import(name, *args, **kwargs)

    inflect_module.__dict__["__builtins__"] = {**vars(builtins), "__import__": import_without_typeguard}
    sys.modules[_PRIVATE_INFLECT_MODULE] = inflect_module
    exec(code, inflect_module.__dict__)  # ruff: ignore[exec-builtin]
    return inflect_module


def _import_inflect_without_typeguard_instrumentation() -> Any:
    """Load a private inflect package without changing public dependency modules."""
    import importlib  # ruff: ignore[import-outside-top-level]
    import sys  # ruff: ignore[import-outside-top-level]

    from datamodel_code_generator._module_paths import is_within_name  # ruff: ignore[import-outside-top-level]

    with _INFLECT_IMPORT_LOCK:
        if sys.modules.get("inflect") is None:
            if (inflect_module := sys.modules.get(_PRIVATE_INFLECT_MODULE)) is not None:
                return inflect_module

            try:
                inflect_module = _load_private_inflect()
            except BaseException as error:
                # Failed imports must not leave a reusable partial private package.
                for module_name in tuple(sys.modules):
                    if is_within_name(module_name, _PRIVATE_INFLECT_MODULE):
                        sys.modules.pop(module_name, None)
                if not isinstance(error, (AttributeError, ImportError, TypeError)):
                    raise
            else:
                return inflect_module
    # Public import hooks may reenter generation; do not hold our lock while waiting.
    return importlib.import_module("inflect")


def _get_inflect_engine() -> inflect.engine:
    """Get or create the inflect engine lazily."""
    global _inflect_engine  # noqa: PLW0603
    if _inflect_engine is None:
        inflect = _import_inflect_without_typeguard_instrumentation()

        _inflect_engine = inflect.engine()
    return _inflect_engine


@lru_cache(maxsize=4096)
def get_singular_name(name: str, suffix: str = SINGULAR_NAME_SUFFIX) -> str:
    """Convert a plural name to singular form."""
    singular_name = _get_inflect_engine().singular_noun(cast("inflect.Word", name))  # ty: ignore[redundant-cast]
    if singular_name is False:
        singular_name = f"{name}{suffix}"
    return singular_name


@lru_cache(maxsize=4096)
def get_last_word_singular_name(name: str, suffix: str = SINGULAR_NAME_SUFFIX) -> str:
    """Convert a plural name to singular form by its last word, split as ``camel_to_snake`` splits words.

    ``ActionsCaches`` gives ``ActionsCache`` and ``PaymentStatus``, whose last word has no singular,
    ``PaymentStatusItem``.
    """
    last_word = last_camel_word(name) or name
    return f"{name[: len(name) - len(last_word)]}{get_singular_name(last_word, suffix)}"


def _module_prefix_and_class(name: str) -> tuple[str, str]:
    """Return the module of a dotted name, with its dot (``""`` for the root module), and its class."""
    module, dot, cls = name.rpartition(".")
    return f"{module}{dot}", cls


def _is_root_path(path: str) -> bool:
    """Return whether a joined reference path names the root of its document (``#``, ``file.json#``)."""
    return path.endswith("#")


@lru_cache(maxsize=4096)
def snake_to_upper_camel(word: str, delimiter: str = "_", *, target_python_version: PythonVersion | None = None) -> str:
    """Convert snake_case or delimited string to UpperCamelCase by the case rules of the target Python version."""
    prefix = ""
    if word.startswith(delimiter):
        prefix = "_"
        word = word[1:]

    return prefix + "".join(upper(x[0], target_python_version) + x[1:] for x in word.split(delimiter) if x)
