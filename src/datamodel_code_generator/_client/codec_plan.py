"""Plan native client codecs from acquired model types, names and discriminator declarations."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Final, Literal, TypeAlias, get_args

from datamodel_code_generator._client.model_facts import _name
from datamodel_code_generator._container_kinds import MAPPINGS
from datamodel_code_generator._message_text import english_list
from datamodel_code_generator._openapi_codec_plan import EXTRAS, REQUIRED, codec_file, dumped_apart, named_symbols
from datamodel_code_generator._openapi_wire_plan import CodecDiagnostic
from datamodel_code_generator._python_type_annotation import render_python_type_expr
from datamodel_code_generator._runtime.model_codecs.media import JSONKind
from datamodel_code_generator._target_contract import (
    BoundType,
    GeneratedEnumMember,
    GeneratedSymbolType,
    GenericType,
    LiteralScalar,
    LiteralType,
    UnionDiscriminator,
    UnionType,
)
from datamodel_code_generator._target_operations import UNSPELLABLE, Refusal, native_type
from datamodel_code_generator._target_types import container_slot, is_none, is_wrapper, present
from datamodel_code_generator.model._decisions.tag_value import tag_key

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Iterator

    from datamodel_code_generator._client.model_facts import ModelFacts
    from datamodel_code_generator._container_kinds import ContainerSlot
    from datamodel_code_generator._openapi_codec_plan import ExtrasRuntime, RequiredFields
    from datamodel_code_generator._openapi_wire_plan import CodecReason, WirePlan
    from datamodel_code_generator._target_contract import (
        GeneratedTypeContractBatch,
        SourceLocation,
        SymbolId,
        TypeUseId,
        TypeView,
    )
    from datamodel_code_generator._target_module import TypeNames

CodecBackend: TypeAlias = Literal[
    "pydantic_v2.BaseModel", "pydantic_v2.dataclass", "msgspec.Struct", "dataclasses.dataclass", "typing.TypedDict"
]
Shape: TypeAlias = "Class | Items | Fixed | Values | Choice | None"
_ITEM_KINDS: Final[dict[ContainerSlot, str]] = {
    "frozen_set": "frozenset",
    "set": "set",
    "sequence": "list",
    "list": "list",
}
_PAIR: Final = 2
_LEAVES: Final = frozenset({
    "bytes",
    "datetime.datetime",
    "datetime.date",
    "datetime.time",
    "decimal.Decimal",
    "uuid.UUID",
})
_PLAIN: Final = frozenset({
    "str",
    "int",
    "float",
    "bool",
    "object",
    "typing.Any",
    "typing_extensions.Any",
    "types.NoneType",
    "list",
    "dict",
})
_ALL_KINDS: Final[tuple[JSONKind, ...]] = get_args(JSONKind)


@dataclass(frozen=True, slots=True)
class CodecRuntime:
    """The runtime module and class of a backend's codec, the modules that one imports, and whether it maps fields.

    A package's bindings import the codec from `module` and the package copies `modules`, so both follow one record.
    """

    module: str
    codec: str
    imports: tuple[str, ...] = ()
    mapped: bool = False

    @property
    def modules(self) -> tuple[str, ...]:
        return tuple(map(codec_file, (*self.imports, self.module)))


CODEC_RUNTIMES: Final[dict[CodecBackend, CodecRuntime]] = {
    "pydantic_v2.BaseModel": CodecRuntime("pydantic_models", "PydanticCodec", ("pydantic_adapters",)),
    "pydantic_v2.dataclass": CodecRuntime("pydantic_dataclasses", "PydanticDataclassCodec", ("pydantic_adapters",)),
    "msgspec.Struct": CodecRuntime("msgspec_structs", "MsgspecCodec"),
    "dataclasses.dataclass": CodecRuntime("stdlib_dataclasses", "DataclassCodec", mapped=True),
    "typing.TypedDict": CodecRuntime("stdlib_typeddicts", "TypedDictCodec", mapped=True),
}


@dataclass(frozen=True, slots=True)
class Class:
    """An acquired model, enum or supported leaf type."""

    type: TypeView


@dataclass(frozen=True, slots=True)
class Items:
    """The conversion of a sequence's elements and its native container kind."""

    item: Shape
    kind: str = "list"


@dataclass(frozen=True, slots=True)
class Fixed:
    """One conversion for each position of a tuple."""

    items: tuple[Shape, ...]


@dataclass(frozen=True, slots=True)
class Values:
    """The conversion of mapping values."""

    value: Shape


@dataclass(frozen=True, slots=True)
class Choice:
    """Conversions selected solely by JSON kind or a declared discriminator."""

    kinds: tuple[tuple[JSONKind, Shape], ...]
    tag: str | None = None
    tags: tuple[tuple[str | int | bool, SymbolId], ...] = ()


@dataclass(frozen=True, slots=True)
class Field:
    """A stdlib model field's wire name, Python name and required conversion."""

    wire: str
    name: str
    shape: Shape
    omit_none: bool = False


@dataclass(frozen=True, slots=True)
class Model:
    """A static map of the actual emitted dataclass or TypedDict fields."""

    symbol: SymbolId
    fields: tuple[Field, ...]


@dataclass(frozen=True, slots=True)
class CodecUse:
    """One directional use's acquired native type and optional stdlib conversion.

    `extras` says the type reaches a model that Pydantic's own dump leaves something out of (`dumped_apart`), which its
    codec writes by the runtime `ClientCodecs.extras` names.
    """

    use: TypeUseId
    type: TypeView
    shape: Shape = None
    extras: bool = False


@dataclass(frozen=True, slots=True)
class ClientCodecs:
    """Native codecs in stable use order, static model maps, and generation diagnostics.

    `required` gives the fields of the BaseModels that a request holds also when only their defaults set them.
    """

    uses: tuple[CodecUse, ...]
    models: tuple[Model, ...]
    diagnostics: tuple[CodecDiagnostic, ...]
    backend: CodecBackend
    required: RequiredFields

    def __contains__(self, use: TypeUseId) -> bool:
        return any(item.use == use for item in self.uses)

    @property
    def runtime(self) -> CodecRuntime:
        return CODEC_RUNTIMES[self.backend]

    @property
    def extras(self) -> ExtrasRuntime | None:
        return (REQUIRED if self.required else EXTRAS) if any(item.extras for item in self.uses) else None


class _Planner:
    """Plan the conversions of the emitted models' types, reporting where a use's field has no conversion.

    A union of models is told apart by the discriminator its type records from the union's declaration.
    """

    def __init__(self, backend: CodecBackend, facts: ModelFacts) -> None:
        self.backend, self.facts = backend, facts
        self.symbols = facts.symbols
        self.tables = replace(facts.tables, mapped=True)
        self.models: dict[SymbolId, Model] = {}
        self.building: set[SymbolId] = set()
        self.aliases: set[SymbolId] = set()
        self.diagnostics: dict[CodecDiagnostic, None] = {}
        self.source: SourceLocation

    def report(
        self, message: str, source: SourceLocation | None = None, code: CodecReason = "MC_CODEC_UNSUPPORTED"
    ) -> None:
        self.diagnostics[CodecDiagnostic(code, source or self.source, message)] = None

    def label(self, value: TypeView) -> str:
        if isinstance(value, GeneratedSymbolType):
            return self.symbols[value.symbol].name
        if isinstance(value, BoundType):
            return render_python_type_expr(value.binding.expression)
        return _name(value) or type(value).__name__

    def unsupported(self, value: TypeView, schema: SourceLocation | None) -> None:
        self.report(f"The {self.backend} converter has no conversion for the {self.label(value)} type", schema)

    def shape(  # ruff: ignore[too-many-return-statements, too-many-branches]
        self, value: TypeView, schema: SourceLocation | None, declared: UnionDiscriminator | None = None
    ) -> Shape:
        if is_none(value):
            return None
        if isinstance(value, BoundType) and value.mapping is not None:
            value = value.mapping
        if isinstance(value, UnionType):
            return self.union(value, schema, declared or value.discriminator)
        if isinstance(value, GeneratedSymbolType):
            symbol = self.symbols[value.symbol]
            if (facts := self.tables.wrapped(value, self.aliases)) is not None:
                self.aliases.add(value.symbol)
                try:
                    return self.shape(facts.type, schema, declared or symbol.discriminator)
                finally:
                    self.aliases.remove(value.symbol)
            if is_wrapper(symbol):
                return None
            if symbol.kind == "enum":
                return Class(value)
            if symbol.id not in self.models and symbol.id not in self.building:
                self.building.add(symbol.id)
                fields = tuple(
                    Field(
                        field.wire_name,
                        field.name,
                        self.shape(field.type, field.member.schema),
                        field.member.model_facts.backend.emitted.emitted_default_value
                        == LiteralScalar(kind="none", value=None)
                        and (field.read_only or not field.member.model_facts.keeps_default),
                    )
                    for field in self.facts.fields(symbol.id)
                    if field.member.model_facts is not None and field.member.model_facts.in_init
                )
                self.models[symbol.id] = Model(symbol.id, fields)
                self.building.remove(symbol.id)
            return Class(value)
        if isinstance(value, GenericType):
            if value.tuple_form == "fixed":
                return Fixed(tuple(self.shape(item, schema) for item in value.arguments))
            slot = container_slot(value)
            if slot in MAPPINGS.slots and len(value.arguments) == _PAIR:
                key, item = value.arguments
                if _name(key) not in {"str", "object", "typing.Any", "typing_extensions.Any"}:
                    self.report(f"The {self.label(key)} key type has no {self.backend} conversion", schema)
                nested = self.shape(item, schema)
                return None if nested is None else Values(nested)
            if (kind := "tuple" if value.tuple_form == "variadic" else _ITEM_KINDS.get(slot)) is not None and len(
                value.arguments
            ) == 1:
                item = self.shape(value.arguments[0], schema)
                return None if item is None and kind == "list" else Items(item, kind)
            return None
        if isinstance(value, LiteralType):
            enums = [item for item in value.values if isinstance(item, GeneratedEnumMember)]
            return Class(GeneratedSymbolType(enums[0].symbol)) if enums else None
        if _name(value) in _PLAIN:
            return None
        if _name(value) in _LEAVES:
            return Class(value)
        self.unsupported(value, schema)
        return None

    def flattened(
        self,
        members: tuple[TypeView, ...],
        declared: UnionDiscriminator | None = None,
        seen: frozenset[SymbolId] = frozenset(),
    ) -> Iterator[tuple[TypeView, UnionDiscriminator | None]]:
        """Yield the members a union stands for, through its aliases and root models, each with its discriminator.

        A member's discriminator is the outermost declaration on its path, as ``shape`` passes it on: the union's, then
        the one of each alias or root model, or of the union it wraps, it passes through, then the one of the nested
        union the wrapped union merged the member from.
        """
        for member in members:
            if isinstance(member, GeneratedSymbolType) and (facts := self.tables.wrapped(member, seen)) is not None:
                own = self.symbols[member.symbol].discriminator or (
                    facts.type.discriminator if isinstance(facts.type, UnionType) else None
                )
                inner = dict(facts.type.member_discriminators) if isinstance(facts.type, UnionType) else {}
                for item in present(facts.type):
                    yield from self.flattened((item,), declared or own or inner.get(item), seen | {member.symbol})
            elif not is_none(member):
                yield member, declared

    def union(self, value: UnionType, schema: SourceLocation | None, declared: UnionDiscriminator | None) -> Shape:
        flat: dict[TypeView, UnionDiscriminator | None] = {}
        merged = dict(value.member_discriminators)
        for item in value.members:
            for member, given in self.flattened((item,), merged.get(item)):
                flat.setdefault(member, given)
        members = tuple(flat)
        shapes = [(member, self.shape(member, schema)) for member in members]
        if not any(shape is not None for _, shape in shapes):
            return None
        models = [
            member.symbol
            for member, shape in shapes
            if isinstance(member, GeneratedSymbolType)
            and isinstance(shape, Class)
            and (member.symbol in self.models or member.symbol in self.building)
        ]
        model_shapes = [Class(GeneratedSymbolType(symbol)) for symbol in models]
        kinds: dict[JSONKind, Shape] = {}
        for member, shape in shapes:
            found = self.tables.json_kinds(member, "codec")
            for kind in (kind for kind in _ALL_KINDS if found is None or kind in found):
                if (
                    kind in kinds
                    and (shape is not None or kinds[kind] is not None)
                    and not (
                        kind == "object" and len(models) > 1 and shape in model_shapes and kinds[kind] in model_shapes
                    )
                ):
                    self.report(
                        f"The union members are both JSON {kind}s, which the {self.backend} converter cannot tell apart"
                    )
                kinds[kind] = shape
        tag, tags = None, ()
        if len(models) > 1:
            tag, tags = self.discriminator(
                models, declared or _joined_declarations(flat[GeneratedSymbolType(symbol)] for symbol in models)
            )
            kinds.pop("object", None)
        return Choice(tuple(kinds.items()), tag, tags)

    def discriminator(
        self, models: list[SymbolId], declared: UnionDiscriminator | None
    ) -> tuple[str | None, tuple[tuple[str | int | bool, SymbolId], ...]]:
        if declared is None:
            self.report(
                f"The union of {english_list((self.symbols[item].name for item in models), 'and', 'each')} "
                f"needs a declared discriminator for the {self.backend} converter"
            )
            return None, ()
        tag = declared.property_name
        variants = dict(declared.variants)
        tags: dict[object, tuple[str | int | bool, SymbolId]] = {}
        for symbol in models:
            for name in variants.get(self.symbols[symbol].source, ()):
                key = tag_key(name, "type-and-value")
                if key in tags and tags[key][1] != symbol:
                    self.report(f"The discriminator {tag} gives {name} to two union models")
                tags[key] = name, symbol
        return tag, tuple(tags.values())


def _joined_declarations(declared: Iterable[UnionDiscriminator | None]) -> UnionDiscriminator | None:
    """Return the one declaration the unions of several models make together, or None.

    The models of a union that declares no discriminator are told apart by the declarations of the unions they come
    from, the aliases and root models it lists: every model needs one, and all of them the same property.
    """
    found = tuple(declared)
    known = tuple(item for item in found if item is not None)
    if not known or len(known) != len(found) or len({item.property_name for item in known}) != 1:
        return None
    by_source: dict[str, list[str | int | bool]] = {}
    for item in known:
        for source, names in item.variants:
            by_source.setdefault(source, []).extend(names)
    variants = tuple((source, tuple(names)) for source, names in by_source.items())
    return UnionDiscriminator(known[0].property_name, variants)


def plan_client_codecs(
    batch: GeneratedTypeContractBatch,
    wire: WirePlan,
    backend: CodecBackend,
    uses: Collection[TypeUseId],
    facts: ModelFacts,
    *,
    names: TypeNames,
) -> ClientCodecs:
    """Plan only selected directional uses, keeping the accepted batch's final model names and modules.

    A use whose type `names` cannot import in a generated module is reported instead.
    """
    planner = _Planner(backend, facts)
    apart, required = dumped_apart(facts.symbols, facts.members, "request")
    planned = []
    for use in batch.type_uses:
        if use.id not in uses or use.id.direction == "neutral" or use.schema is None:
            continue
        planner.source = use.id.use_site
        if isinstance(value := native_type(use), Refusal):
            planner.report(value.message, code=value.code)
            continue
        if names.unspellable(value):
            planner.report(UNSPELLABLE.message, code=UNSPELLABLE.code)
            continue
        shape = planner.shape(value, use.schema) if CODEC_RUNTIMES[backend].mapped else None
        extras = not (required and use.id.direction == "response") and not apart.isdisjoint(named_symbols(value))
        planned.append(CodecUse(use.id, value, shape, extras))
    return ClientCodecs(
        tuple(planned),
        tuple(planner.models[key] for key in sorted(planner.models)),
        (*wire.diagnostics, *planner.diagnostics),
        backend,
        required,
    )
