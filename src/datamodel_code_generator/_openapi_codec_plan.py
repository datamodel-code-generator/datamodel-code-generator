"""Shared native backend names, model artifact import locations, and the model facts both API targets serialize by."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Literal, TypeAlias

from datamodel_code_generator._graph import reach, reaching
from datamodel_code_generator._module_paths import dotted_module
from datamodel_code_generator._target_contract import (
    GeneratedSymbolType,
    GenericType,
    UnionType,
)

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence

    from datamodel_code_generator._target_contract import (
        FieldUseBinding,
        FinalModelSymbol,
        ModelArtifactAddress,
        SymbolId,
        TypeView,
    )

PydanticBackend: TypeAlias = Literal["pydantic_v2.BaseModel", "pydantic_v2.dataclass"]


@dataclass(frozen=True, slots=True)
class ExtrasRuntime:
    """The runtime module that writes the extra members of Pydantic dataclasses, which Pydantic never dumps.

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


@dataclass(frozen=True, slots=True)
class RequiredDefaultsRuntime:
    """The runtime module that preserves schema-required defaulted BaseModel fields under `exclude_unset=True`."""

    name: str = "pydantic_required_defaults"
    writer: str = "required_defaults_json"

    @property
    def paths(self) -> tuple[str, ...]:
        return (codec_file(self.name),)

    @property
    def module(self) -> str:
        return codec_module(self.name)


REQUIRED_DEFAULTS: Final = RequiredDefaultsRuntime()


def codec_file(name: str) -> str:
    return f"model_codecs/{name}.py"


def codec_module(name: str) -> str:
    return f"_runtime.model_codecs.{name}"


def artifact_module(artifact: ModelArtifactAddress) -> str:
    if artifact.result_key == "single":
        return artifact.model_package.removesuffix(".__init__")
    return dotted_module(artifact.relative_path, artifact.model_package)


def extras_symbols(
    symbols: Mapping[SymbolId, FinalModelSymbol], members: Mapping[SymbolId, Sequence[FieldUseBinding]]
) -> frozenset[SymbolId]:
    """Return the models whose values reach a Pydantic dataclass that allows extra members, which Pydantic never dumps.

    A dataclass allows them by the configuration it applies (``FinalModelSymbol.extra``); a model, root model, or alias
    reaches what the types of its fields, inherited ones included, reach.
    """
    if not (
        allowing := [
            symbol
            for symbol, declared in symbols.items()
            if declared.backend == "pydantic_dataclass" and declared.extra == "allow"
        ]
    ):
        return frozenset()
    return frozenset(
        reaching(
            allowing,
            (
                (
                    symbol,
                    tuple(
                        name
                        for member in members.get(symbol, ())
                        if (facts := member.model_facts) is not None
                        for name in named_symbols(facts.type)
                    ),
                )
                for symbol in symbols
            ),
        )
    )


def required_default_fields(
    symbols: Mapping[SymbolId, FinalModelSymbol], members: Mapping[SymbolId, Sequence[FieldUseBinding]]
) -> dict[SymbolId, tuple[str, ...]]:
    """Return each Pydantic BaseModel's schema-required fields that have a Python default.

    Pydantic's `exclude_unset=True` omits fields populated from defaults because they are absent from
    `model_fields_set`. Tracking schema-required defaulted fields lets response serializers keep them
    while continuing to omit optional unset fields.
    """
    result: dict[SymbolId, tuple[str, ...]] = {}
    for symbol, declared in symbols.items():
        if declared.backend != "pydantic" or declared.kind != "model" or declared.artifact is None:
            continue
        names = tuple(
            dict.fromkeys(
                member.slot.name
                for member in members.get(symbol, ())
                if member.slot is not None
                and member.exclusion is None
                and (facts := member.model_facts) is not None
                and facts.required
                and not facts.constructor_required
            )
        )
        if names:
            result[symbol] = names
    return result


def symbol_references(
    symbols: Mapping[SymbolId, FinalModelSymbol], members: Mapping[SymbolId, Sequence[FieldUseBinding]]
) -> dict[SymbolId, tuple[SymbolId, ...]]:
    """Map each model symbol to the symbols referenced by its members' types."""
    return {
        symbol: tuple(
            dict.fromkeys(
                name
                for member in members.get(symbol, ())
                if (facts := member.model_facts) is not None
                for name in named_symbols(facts.type)
            )
        )
        for symbol in symbols
    }


def reaching_required_defaults(
    value: TypeView,
    symbols: Mapping[SymbolId, FinalModelSymbol],
    edges: Mapping[SymbolId, tuple[SymbolId, ...]],
    required: Mapping[SymbolId, tuple[str, ...]],
) -> tuple[tuple[SymbolId, tuple[str, ...]], ...]:
    """Return every symbol reachable from `value` that has schema-required fields with defaults."""
    if not required:
        return ()
    reached = [
        symbol
        for symbol in reach(named_symbols(value), lambda node: edges.get(node, ()))
        if symbol in required
    ]
    reached.sort(key=lambda symbol: symbols[symbol].order)
    return tuple((symbol, required[symbol]) for symbol in reached)


def named_symbols(value: TypeView) -> Iterator[SymbolId]:
    match value:
        case GeneratedSymbolType():
            yield value.symbol
        case UnionType():
            for item in value.members:
                yield from named_symbols(item)
        case GenericType():
            for item in value.arguments:
                yield from named_symbols(item)
