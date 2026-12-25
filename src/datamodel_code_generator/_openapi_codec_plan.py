"""Shared native backend names, model artifact import locations, and the model facts both API targets serialize by."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal, TypeAlias

from datamodel_code_generator._graph import reaching
from datamodel_code_generator._module_paths import dotted_module
from datamodel_code_generator._target_contract import (
    GeneratedSymbolType,
    GenericType,
    ImportedType,
    UnionType,
)
from datamodel_code_generator.imports import IMPORT_ANY

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence

    from datamodel_code_generator._target_contract import (
        Direction,
        FieldUseBinding,
        FinalModelSymbol,
        ModelArtifactAddress,
        SymbolId,
        TypeView,
    )

RequiredFields: TypeAlias = "dict[SymbolId, tuple[tuple[str, ...], tuple[str, ...]]]"
"""The required fields of a BaseModel that have a default, and the fields whose values may hold such a model."""
PydanticBackend: TypeAlias = Literal["pydantic_v2.BaseModel", "pydantic_v2.dataclass"]


@dataclass(frozen=True, slots=True)
class ExtrasRuntime:
    """The runtime module that writes what Pydantic's own dump leaves out, such as a dataclass's extra members.

    A client's codecs take its `serializer` and a server's responses dump by its `writer`; a target that uses either
    copies the module's `paths`, its own and those of the codec modules it `imports`, and imports from its `module`.
    """

    name: str = "pydantic_extras"
    serializer: str = "extras_serializer"
    writer: str = "extras_json"
    imports: tuple[str, ...] = ("shared",)

    @property
    def paths(self) -> tuple[str, ...]:
        return tuple(map(codec_file, (*self.imports, self.name)))

    @property
    def module(self) -> str:
        return codec_module(self.name)


EXTRAS: Final = ExtrasRuntime()
REQUIRED: Final = ExtrasRuntime(
    "pydantic_required", "RequiredCodec", "filled", ("shared", "pydantic_adapters", "pydantic_models")
)


def codec_file(name: str) -> str:
    return f"model_codecs/{name}.py"


def codec_module(name: str) -> str:
    return f"_runtime.model_codecs.{name}"


def artifact_module(artifact: ModelArtifactAddress) -> str:
    if artifact.result_key == "single":
        return artifact.model_package.removesuffix(".__init__")
    return dotted_module(artifact.relative_path, artifact.model_package)


def dumped_apart(
    symbols: Mapping[SymbolId, FinalModelSymbol],
    members: Mapping[SymbolId, Sequence[FieldUseBinding]],
    direction: Direction,
) -> tuple[set[SymbolId | None], RequiredFields]:
    """Return the models whose values Pydantic's own dump may leave something out of, and the BaseModels' such fields.

    A dataclass that allows extra members, by the configuration it applies (``FinalModelSymbol.extra``), loses them. A
    BaseModel loses the fields its schema requires in this direction while only their defaults set them
    (``ModelFieldFacts.keeps_default``). A model, root model, or alias reaches what the types of its fields, inherited
    ones included, reach; None stands for any value, extra members included, which may be such a BaseModel.
    """
    fields = {
        symbol: [
            (member.slot.name, facts, {*named_symbols(facts.type)})
            for member in members.get(symbol, ())
            if (facts := member.model_facts) is not None
            and member.slot is not None
            and member.member_kind not in {"additional_properties", "pattern_properties"}
        ]
        for symbol in symbols
    }
    unsent = "read_only" if direction == "request" else "write_only"
    required = {
        symbol: names
        for symbol, declared in symbols.items()
        if declared.backend == "pydantic"
        and declared.kind != "alias"
        and (
            names := tuple(
                name for name, facts, _ in fields[symbol] if facts.keeps_default and not getattr(facts, unsent)
            )
        )
    }
    extras = [symbol for symbol, declared in symbols.items() if declared.extra == "allow"]
    apart = reaching(
        (*required, None) if required else (key for key in extras if symbols[key].backend == "pydantic_dataclass"),
        (*((key, held) for key, items in fields.items() for *_, held in items), *((key, (None,)) for key in extras)),
    )
    return apart, {
        symbol: (required.get(symbol, ()), tuple(name for name, _, held in items if not apart.isdisjoint(held)))
        for symbol, items in fields.items()
        if required and symbol in apart and symbols[symbol].kind != "alias"
    }


def named_symbols(value: TypeView) -> Iterator[SymbolId | None]:
    """Yield the generated models, enums, and aliases a type names, and None where it takes any value."""
    match value:
        case ImportedType(import_=imported) if imported == IMPORT_ANY:
            yield None
        case GeneratedSymbolType():
            yield value.symbol
        case UnionType():
            for item in value.members:
                yield from named_symbols(item)
        case GenericType():
            for item in value.arguments:
                yield from named_symbols(item)
