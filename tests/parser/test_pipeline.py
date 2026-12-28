"""The passes of ``Parser.parse()``: which run, in which order, for a few inputs that reach most of them.

A trace lists every pass that runs, named as in the pipeline tables (``parser/_passes/_tables.py``), with a
``-- module`` line where the pipeline starts processing each output module; ``tests/checks/trace.py`` records it.
"""

from __future__ import annotations

import shlex
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

import pytest

from datamodel_code_generator.__main__ import main as generate_main
from datamodel_code_generator.format import Formatter
from datamodel_code_generator.model.pydantic_v2 import BaseModel
from datamodel_code_generator.parser.jsonschema import JsonSchemaParser
from datamodel_code_generator.parser.openapi import OpenAPIParser
from scripts.check_fact_finality import decision
from scripts.where import table_passes
from tests.checks.trace import MODULE_TRACE_MARK, recording_pass_trace
from tests.conftest import CHECK_FACT_FINALITY_ENV, assert_output

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

DATA = Path(__file__).parents[1] / "data"

GOLDEN_RUNS = {
    "jsonschema": "--input tests/data/jsonschema/person.json --input-file-type jsonschema",
    "openapi-modules": (
        "--input tests/data/openapi/modular.yaml --input-file-type openapi --collapse-root-models --reuse-model "
        "--use-annotated --aliases tests/data/openapi/aliases.json --use-default-factory-for-optional-nested-models "
        "--use-root-model-sequence-interface --generate-schema-validators"
    ),
    "msgspec-tree-reuse": (
        "--input tests/data/openapi/discriminator.yaml --input-file-type openapi --output-model-type msgspec.Struct "
        "--collapse-root-models --reuse-model --reuse-scope tree"
    ),
    "typed-dict-import-overrides": (
        "--input tests/data/jsonschema/datetime.json --input-file-type jsonschema --output-model-type typing.TypedDict "
        "--target-python-version 3.10 "
        """--import-overrides '{"TypedDict": "my_project.typing_compat", "NotRequired": "my_project.typing_compat"}'"""
    ),
    "renamed-sequence-roots": (
        "--input tests/data/jsonschema/root_sequence_final/reuse.json --input-file-type jsonschema "
        "--use-root-model-sequence-interface --reuse-model --collapse-reuse-models --generate-schema-validators"
    ),
}
COVERAGE_RUNS = (
    (
        "--input tests/data/jsonschema/person.json --input-file-type jsonschema "
        "--custom-template-dir tests/data/templates --emit-model-metadata {tmp}/metadata.json"
    ),
    (
        "--input tests/data/jsonschema/type_overrides_target.json --input-file-type jsonschema "
        "--output-model-type typing.TypedDict --target-python-version 3.10 "
        """--type-overrides '{"Model.c": "typing.LiteralString", "Model.missing": "enum.StrEnum"}'"""
    ),
    (
        "--input tests/data/jsonschema/typed_dict_allof_extra_items.json --input-file-type jsonschema "
        "--output-model-type typing.TypedDict --target-python-version 3.10"
    ),
    (
        "--input tests/data/openapi/nullable_map_value_types.yaml --input-file-type openapi "
        "--use-typed-nullable-map-values"
    ),
    (
        "--input tests/data/jsonschema/field_named_like_type_redeclared.json --input-file-type jsonschema "
        "--rename-redeclared-fields-hiding-types"
    ),
    (
        "--input tests/data/jsonschema/serialized_decimal_default_collision.json --input-file-type jsonschema "
        "--deserialize-default-values decimal"
    ),
    (
        "--input tests/data/jsonschema/default_factory_nested_model_reference_cycle.json --input-file-type jsonschema "
        "--output-model-type pydantic_v2.dataclass --use-default-factory-for-optional-nested-models "
        "--strip-default-none --order-constructor-fields-by written-defaults"
    ),
    (
        "--input tests/data/jsonschema/object_maps/collapsed_rule_reference_root_modules.json --input-file-type "
        "jsonschema --generate-schema-validators --collapse-root-models --collapse-root-models-name-strategy parent"
    ),
    (
        "--input tests/data/openapi/external_ref_mapping_all_of/api.yaml --input-file-type openapi "
        "--external-ref-mapping shared.yaml=mapped.models"
    ),
    (
        "--input tests/data/openapi/collapse_root_models_name_strategy/two_holders.yaml --input-file-type openapi "
        "--collapse-root-models --collapse-root-models-name-strategy parent --field-type-collision-strategy rename-type"
    ),
    (
        "--input tests/data/jsonschema/field_type_collision_class_keys.json --input-file-type jsonschema "
        "--field-type-collision-strategy rename-type "
        """--base-class-map '{"Pet_1": "explicit_alias_base.NamespaceBase"}'"""
    ),
    (
        "--input tests/data/jsonschema/submodule_named_like_package_class.json --input-file-type jsonschema "
        "--rename-submodules-hidden-by-classes"
    ),
    (
        "--input tests/data/jsonschema/alias_classes_named_like_builtins.json --input-file-type jsonschema "
        "--alias-classes-named-like-builtins"
    ),
    (
        "--input tests/data/jsonschema/written_types_in_extra_items.json --input-file-type jsonschema "
        "--output-model-type typing.TypedDict --collapse-root-models --use-written-types-in-extra-items"
    ),
    (
        "--input tests/data/openapi/ref_sibling_cycle_maps.yaml --input-file-type openapi "
        "--output-model-type typing.TypedDict"
    ),
    "--input tests/data/openapi/discriminator_enum.yaml --input-file-type openapi --use-enum-values-in-discriminator",
    (
        "--input tests/data/openapi/incomplete_model_defaults.yaml --input-file-type openapi "
        "--omit-incomplete-model-defaults"
    ),
    (
        "--input tests/data/jsonschema/extra_fields.json --input-file-type jsonschema --extra-fields forbid "
        "--use-generic-base-class --keep-model-order --use-one-literal-as-default --set-default-enum-member "
        """--use-unique-items-as-set --type-overrides '{"Baz": "decimal.Decimal"}'"""
    ),
    "--input tests/data/jsonschema/enum_const_positions.json --input-file-type jsonschema --read-const-beside-enum",
    (
        "--input tests/data/openapi/discriminator_msgspec_tagged_base_redefined_field.yaml --input-file-type openapi "
        "--output-model-type msgspec.Struct"
    ),
    (
        "--input tests/data/jsonschema/root_model_class_bases/chain.json --input-file-type jsonschema "
        "--output-model-type dataclasses.dataclass --keep-root-model-bases-of-fieldless-children"
    ),
    "--input tests/data/jsonschema/default_engine_pattern_sites.json --input-file-type jsonschema --untrusted-input",
    (
        "--input tests/data/jsonschema/tag_variants_by_listed_schema/owner.json --input-file-type jsonschema "
        "--tag-variants-by-listed-schema"
    ),
)
"""Runs that reach the passes no golden run reaches, each under the condition it names."""
TEMPORARY_DIRECTORY = "{tmp}"
"""Replaced, in traced arguments, by a temporary directory that the run may write files into."""


class OutsideModel(BaseModel):
    """A model class defined outside the package, whose imports a module cannot keep cached."""


def call_trace(call: Callable[[], object]) -> list[str]:
    """Return the pass trace of ``call``, which runs one or more generations."""
    with recording_pass_trace() as trace:
        call()
    return trace


def pass_trace(arguments: str) -> str:
    """Return the pass trace of one ``datamodel-codegen`` run with ``arguments``, and its exit status."""
    with TemporaryDirectory() as directory:
        argv = [*shlex.split(arguments.replace(TEMPORARY_DIRECTORY, directory)), "--output", f"{directory}/output"]
        status: list[int] = []
        trace = call_trace(lambda: status.append(int(generate_main(argv))))
    return "".join(f"{line}\n" for line in [*trace, f"exit status: {status[0]}"])


def unrun_passes(traces: Iterable[str]) -> list[str]:
    """Return the passes of the pipeline tables that none of ``traces`` runs, in the order the tables run them.

    The decisions of the registry run in the decision phase and are not in a trace.
    """
    run = {line for trace in traces for line in trace.splitlines() if line != MODULE_TRACE_MARK}
    return [
        table_pass.name
        for table_pass in table_passes()
        if table_pass.phase.name != "DECIDE" and table_pass.name not in run
    ]


@pytest.mark.parametrize("arguments", GOLDEN_RUNS.values(), ids=GOLDEN_RUNS)
def test_pipeline_trace_matches_golden(arguments: str) -> None:
    assert_output(pass_trace(f"{arguments} --disable-timestamp"))


def test_every_declared_pass_runs() -> None:
    traces = [pass_trace(arguments) for arguments in [*GOLDEN_RUNS.values(), *COVERAGE_RUNS]]
    outside = JsonSchemaParser(
        DATA / "jsonschema" / "person.json", data_model_type=OutsideModel, formatters=[Formatter.BUILTIN]
    )
    traces.append("\n".join(call_trace(outside.parse)))

    assert_output("".join(f"{name}\n" for name in unrun_passes(traces)) or "every pass runs\n")


WAVE_B_REGISTRATION = ("decide_literal_fields", "decide_unique_containers", "decide_constraints", "decide_defaults")
"""The wave-B decisions in the order they run."""


@pytest.mark.parametrize("finality", ["1", "0"], ids=["checked", "unchecked"])
def test_decision_phase_runs_the_registry_after_the_generic_base_class(
    monkeypatch: pytest.MonkeyPatch, finality: str
) -> None:
    """The decisions run once each, in registry order, between the generic base class and render preparation.

    Each reads the field names of the models that render in every module; collapsed root models, which leave their
    modules later, are not among them.
    """
    monkeypatch.setenv(CHECK_FACT_FINALITY_ENV, finality)
    seen: list[object] = []

    class DecidingParser(OpenAPIParser):
        _DECISION_PASSES = tuple(
            decision(name, lambda facts, _writer: seen.append(facts)) for name in WAVE_B_REGISTRATION
        )

    parser = DecidingParser(
        DATA / "openapi" / "modular.yaml",
        collapse_root_models=True,
        use_generic_base_class=True,
        extra_fields="forbid",
        formatters=[Formatter.BUILTIN],
    )
    trace = call_trace(parser.parse)
    start = trace.index("apply_generic_base_class")
    facts = seen[0]

    assert_output(
        "".join([
            *(f"{name}\n" for name in trace[start : start + 6]),
            f"decisions that read these facts: {sum(item is facts for item in seen)}\n",
            *(
                f"{'/'.join(module.module)}: {[[field.name for field in m.fields] for m in module.live_models]}\n"
                for module in facts.modules
            ),
            f"live models: {len(facts.live_models)}\n",
        ])
    )
