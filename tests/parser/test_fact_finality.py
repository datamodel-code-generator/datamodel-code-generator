"""The finality check that ``DATAMODEL_CODE_GENERATOR_CHECK_FACT_FINALITY`` turns on, seen through custom parsers.

A pass changes a row before its freeze point, or after it when its module is a late writer of the row, and a module pass
changes only the models of its module. A write outside every pass is reported where the next comparison finds it; the
violations of today's pipeline are listed with a witness, reported and never raised.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from typing_extensions import override

from datamodel_code_generator import DataModelType, OpenEnums, PythonVersion
from datamodel_code_generator.format import Formatter
from datamodel_code_generator.imports import Import
from datamodel_code_generator.model import get_data_model_types
from datamodel_code_generator.parser.jsonschema import JsonSchemaParser
from datamodel_code_generator.parser.openapi import OpenAPIParser
from datamodel_code_generator.types import DataType
from scripts import check_fact_finality
from scripts.check_fact_finality import decision
from tests.checks.areas import CheckFailure
from tests.conftest import (
    CHECK_FACT_FINALITY_ENV,
    CHECK_FACT_FINALITY_SWEEP_ENV,
    CHECK_RENDER_PLANS_ENV,
    assert_output,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from datamodel_code_generator import YamlValue
    from datamodel_code_generator.model.base import DataModel
    from datamodel_code_generator.parser.base import ModuleContext
    from datamodel_code_generator.reference import SchemaLocation

SCHEMA = Path(__file__).parents[1] / "data" / "jsonschema" / "person.json"
REPORTED = ("pass_name", "rule", "row", "facts", "model", "phase", "known")


class DescribingParser(JsonSchemaParser):
    """Describes every model while it checks model inheritance, after B2, from a module that writes no row late."""

    def _check_model_inheritance(self, contexts: Sequence[ModuleContext]) -> None:
        super()._check_model_inheritance(contexts)
        for model in self.results:
            model.description = "described"


class RenderImportingParser(JsonSchemaParser):
    """Writes the import of a field's type while the module render writes the module: a write at render (#6526)."""

    def _generate_module_output(self, *args: Any, **kwargs: Any) -> Any:
        self.results[0].fields[0].data_type.import_ = Import.from_full_path("typing.Any")
        return super()._generate_module_output(*args, **kwargs)


class LooseParser(JsonSchemaParser):
    """Describes every model of a module directly, outside every pass, before the module is processed."""

    def _process_single_module(self, module_: Any, models: list[DataModel], *args: Any) -> ModuleContext:
        for model in models:
            model.description = "described"
        return super()._process_single_module(module_, models, *args)


class InvalidatingParser(JsonSchemaParser):
    """Titles every field of a module in place, outside every pass, and invalidates it: no guarded write sees it."""

    def _process_single_module(self, module_: Any, models: list[DataModel], *args: Any) -> ModuleContext:
        for model in models:
            for field in model.fields:
                field.extras["title"] = "titled"
                field.invalidate_semantic_caches()
        return super()._process_single_module(module_, models, *args)


class RefinalizingParser(JsonSchemaParser):
    """Finalizes the modules twice, so that the passes of the second time run in a later phase than they declare."""

    def _finalize_modules(self, *args: Any, **kwargs: object) -> None:
        super()._finalize_modules(*args, **kwargs)
        super()._finalize_modules(*args, **kwargs)


class SealedWriteParser(JsonSchemaParser):
    """Changes every model through the store's builder once its modules are finalized: after B2, outside every pass.

    Moving a model to its own path and forgetting a target null write nothing frozen; removing a field does.
    """

    def _finalize_modules(self, *args: Any, **kwargs: object) -> None:
        super()._finalize_modules(*args, **kwargs)
        builder = self.generation_store.builder()
        for model in self.results:
            builder.update_model_reference(model, new_path=model.path)
            builder.clear_target_null(model.fields[0].data_type)
            builder.set_fields(model, model.fields[:-1])


class RewritingParser(JsonSchemaParser):
    """Writes the lists of every model back through the store's builder once its modules are finalized."""

    def _finalize_modules(self, *args: Any, **kwargs: object) -> None:
        super()._finalize_modules(*args, **kwargs)
        builder = self.generation_store.builder()
        for model in self.results:
            builder.set_fields(model, list(model.fields))
            builder.set_base_classes(model, list(model.base_classes))


class GrowingParser(JsonSchemaParser):
    """Gives a field a new type with a new member list once the modules are finalized, then appends to that list."""

    def _finalize_modules(self, *args: Any, **kwargs: object) -> None:
        super()._finalize_modules(*args, **kwargs)
        model = self.results[0]
        new = DataType(data_types=[DataType(type="int")])
        self.generation_store.builder().replace_field_type(model.fields[0], new)
        store = self.generation_store
        store.enter_phase(store.phase)
        new.data_types.append(DataType(type="str"))


class NoOpMutatingParser(JsonSchemaParser):
    """Calls list mutators that leave the lists of every model as they were once its modules are finalized."""

    def _finalize_modules(self, *args: Any, **kwargs: object) -> None:
        super()._finalize_modules(*args, **kwargs)
        for model in self.results:
            model.fields.extend([])
            model.fields.sort(key=lambda _field: 0)
            model.base_classes.sort(key=lambda _base: 0)


def _reported(report: Path) -> str:
    """Return the reported violations without what depends on the checkout."""
    lines = report.read_text(encoding="utf-8").splitlines() if report.exists() else []
    return "".join(json.dumps({key: violation[key] for key in REPORTED}) + "\n" for violation in map(json.loads, lines))


def _finality_only(monkeypatch: pytest.MonkeyPatch, value: str, *, sweep: bool = False) -> None:
    monkeypatch.setenv(CHECK_FACT_FINALITY_ENV, value)
    monkeypatch.setenv(CHECK_FACT_FINALITY_SWEEP_ENV, "1" if sweep else "0")
    monkeypatch.setenv(CHECK_RENDER_PLANS_ENV, "0")


@pytest.mark.parametrize("flag", ["check", "report", "off"])
def test_fact_finality_reports_a_write_after_the_freeze_point(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str
) -> None:
    report = tmp_path / "violations.jsonl"
    _finality_only(monkeypatch, {"check": "1", "report": f"report:{report}", "off": "0"}[flag])
    parser = DescribingParser(SCHEMA, formatters=[Formatter.BUILTIN])
    if flag == "check":
        with pytest.raises(
            CheckFailure,
            match=rf"^{CHECK_FACT_FINALITY_ENV}: check_model_inheritance frozen: DataModel\.description "
            r"\(METADATA\) of Person during IMPORTS$",
        ):
            parser.parse()
        return
    assert_output(parser.parse(), name="output")
    assert_output(_reported(report), name="violations")


def test_fact_finality_reports_a_write_at_render(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    report = tmp_path / "violations.jsonl"
    _finality_only(monkeypatch, f"report:{report}")

    RenderImportingParser(SCHEMA, formatters=[Formatter.BUILTIN]).parse()

    assert_output(_reported(report))


@pytest.mark.parametrize("sweep", [False, True], ids=["touched", "sweep"])
def test_fact_finality_reports_a_write_outside_every_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, sweep: bool
) -> None:
    report = tmp_path / "violations.jsonl"
    _finality_only(monkeypatch, f"report:{report}", sweep=sweep)

    LooseParser(SCHEMA, formatters=[Formatter.BUILTIN]).parse()

    assert_output(_reported(report))


def test_fact_finality_reports_an_invalidated_change_outside_every_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    report = tmp_path / "violations.jsonl"
    _finality_only(monkeypatch, f"report:{report}")

    InvalidatingParser(SCHEMA, formatters=[Formatter.BUILTIN]).parse()

    assert_output(_reported(report))


def test_fact_finality_reports_passes_in_a_later_phase(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    report = tmp_path / "violations.jsonl"
    _finality_only(monkeypatch, f"report:{report}")

    RefinalizingParser(SCHEMA, formatters=[Formatter.BUILTIN]).parse()

    assert_output(_reported(report))


@pytest.mark.parametrize("flag", ["check", "report"])
def test_fact_finality_reports_a_frozen_write_where_it_is_made(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str
) -> None:
    report = tmp_path / "violations.jsonl"
    _finality_only(monkeypatch, {"check": "1", "report": f"report:{report}"}[flag])
    parser = SealedWriteParser(SCHEMA, formatters=[Formatter.BUILTIN])
    if flag == "check":
        with pytest.raises(
            CheckFailure,
            match=rf"^{CHECK_FACT_FINALITY_ENV}: <IMPORTS> frozen: DataModel\.fields \(FIELD_ORDER, FIELD_SET\) "
            r"of Person during IMPORTS$",
        ):
            parser.parse()
        return
    assert_output(parser.parse(), name="output")
    assert_output(_reported(report), name="violations")


def test_fact_finality_does_not_judge_a_list_write_that_changes_no_item(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _finality_only(monkeypatch, "1")

    assert_output(RewritingParser(SCHEMA, formatters=[Formatter.BUILTIN]).parse())


def test_fact_finality_does_not_judge_a_list_mutator_that_changes_no_item(monkeypatch: pytest.MonkeyPatch) -> None:
    _finality_only(monkeypatch, "1")

    assert_output(NoOpMutatingParser(SCHEMA, formatters=[Formatter.BUILTIN]).parse())


def test_fact_finality_judges_a_write_to_a_list_created_after_arming_where_it_is_made(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    report = tmp_path / "violations.jsonl"
    _finality_only(monkeypatch, f"report:{report}")

    GrowingParser(SCHEMA, formatters=[Formatter.BUILTIN]).parse()

    assert_output(_reported(report))


def test_fact_finality_reports_known_violations_without_raising(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    report = tmp_path / "violations.jsonl"
    schema = SCHEMA.with_name("type_alias_lookaround") / "model.json"
    options = {
        "formatters": [Formatter.BUILTIN],
        "use_type_alias": True,
        "use_annotated": True,
        "field_constraints": True,
    }
    _finality_only(monkeypatch, "1")
    raised = JsonSchemaParser(schema, **options).parse()
    _finality_only(monkeypatch, f"report:{report}")

    reported = JsonSchemaParser(schema, **options).parse()

    assert_output(raised, name="raised")
    assert_output(reported, name="reported")
    assert_output(_reported(report), name="violations")


@pytest.mark.allow_direct_assert("a soundness gate fails on its own, never through a stored output a fix run accepts")
def test_known_violations_are_made_by_their_witnesses(capsys: pytest.CaptureFixture[str]) -> None:
    assert check_fact_finality.main([]) == 0, capsys.readouterr().err


def test_witness_problems_report_stale_entries_and_broken_witnesses() -> None:
    known = check_fact_finality.KNOWN_WRITES[0]
    stale = replace(known, witness="--input tests/data/jsonschema/person.json --input-file-type jsonschema")

    problems = check_fact_finality.witness_problems([stale])
    with pytest.raises(RuntimeError) as error:
        check_fact_finality.witness_problems([replace(known, witness="--input missing.json")])

    assert_output("".join(f"{problem}\n" for problem in [*problems, str(error.value)]))


def _decide_writing(name: str, run: Callable[[Any, Any], None]) -> tuple[object, ...]:
    """Return a registry of one decision ``name`` that runs ``run``."""
    return (decision(name, run),)


MODELS: list[DataModel] = []


class CapturingParser(JsonSchemaParser):
    """Keeps the models of the module it processes, for a decision that writes them."""

    def _process_single_module(self, module_: Any, models: list[DataModel], *args: Any) -> ModuleContext:
        MODELS[:] = models
        return super()._process_single_module(module_, models, *args)


def _write_default(_facts: Any, _writer: Any) -> None:
    """Write the default of a field."""
    MODELS[0].fields[0].default = "written"


class DefaultWritingParser(CapturingParser):
    """Runs a decision that writes a default during DECIDE."""

    _DECISION_PASSES = _decide_writing("write_default", _write_default)


def _write_required(_facts: Any, _writer: Any) -> None:
    """Make a field required: the cross-module passes write requiredness last."""
    MODELS[0].fields[1].required = True


class RequiredWritingParser(CapturingParser):
    """Runs a decision that writes requiredness during DECIDE."""

    _DECISION_PASSES = _decide_writing("write_required", _write_required)


def _default_base_field(_facts: Any, _writer: Any) -> None:
    """Give the field of the base a default, which a field of the subclass without one then follows."""
    base = next(model for model in MODELS if model.class_name == "Base")
    base.fields[0].required = False
    base.fields[0].default = "x"


class BaseDefaultingParser(CapturingParser):
    """Runs a decision that makes a base field optional with a default."""

    _DECISION_PASSES = _decide_writing("default_base_field", _default_base_field)


def test_fact_finality_lets_a_decision_write_facts(monkeypatch: pytest.MonkeyPatch) -> None:
    _finality_only(monkeypatch, "1")

    assert_output(DefaultWritingParser(SCHEMA, formatters=[Formatter.BUILTIN]).parse(), name="output")


def test_fact_finality_lets_a_decision_write_requiredness(monkeypatch: pytest.MonkeyPatch) -> None:
    _finality_only(monkeypatch, "1")

    assert_output(RequiredWritingParser(SCHEMA, formatters=[Formatter.BUILTIN]).parse())


def test_constructor_order_follows_a_decided_base_default(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _finality_only(monkeypatch, "1")
    schema = tmp_path / "inheritance.json"
    schema.write_text(
        json.dumps({
            "$defs": {
                "Base": {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]},
                "Child": {
                    "allOf": [
                        {"$ref": "#/$defs/Base"},
                        {"type": "object", "properties": {"b": {"type": "string"}}, "required": ["b"]},
                    ]
                },
            },
            "$ref": "#/$defs/Child",
        }),
        encoding="utf-8",
    )
    model_types = get_data_model_types(DataModelType.DataclassesDataclass, target_python_version=PythonVersion.PY_311)

    assert_output(
        BaseDefaultingParser(
            schema,
            data_model_type=model_types.data_model,
            data_model_root_type=model_types.root_model,
            data_model_field_type=model_types.field_model,
            data_type_manager_type=model_types.data_type_manager,
            dump_resolve_reference_action=model_types.dump_resolve_reference_action,
            target_python_version=PythonVersion.PY_311,
            formatters=[Formatter.BUILTIN],
        ).parse()
    )


INHERITANCE_SCHEMA = {
    "$defs": {
        "Base": {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]},
        "Child": {
            "allOf": [
                {"$ref": "#/$defs/Base"},
                {"type": "object", "properties": {"b": {"type": "string"}}, "required": ["b"]},
            ]
        },
    },
    "$ref": "#/$defs/Child",
}


class BaseDefaultingAfterOrderingParser(JsonSchemaParser):
    """Gives the field of a base a default after constructor ordering read it."""

    def _finalize_modules(self, *args: Any, **kwargs: object) -> None:
        base = next(model for model in self.results if model.class_name == "Base")
        base.fields[0].default = "x"
        base.fields[0].invalidate_semantic_caches()
        super()._finalize_modules(*args, **kwargs)


class BaseFieldDroppingAfterOrderingParser(JsonSchemaParser):
    """Removes the field of a base after constructor ordering read it."""

    def _finalize_modules(self, *args: Any, **kwargs: object) -> None:
        base = next(model for model in self.results if model.class_name == "Base")
        base.fields.clear()
        super()._finalize_modules(*args, **kwargs)


@pytest.mark.parametrize("parser_type", [BaseDefaultingAfterOrderingParser, BaseFieldDroppingAfterOrderingParser])
def test_fact_finality_reports_a_base_field_that_changes_after_constructor_ordering(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, parser_type: type[JsonSchemaParser]
) -> None:
    report = tmp_path / "violations.jsonl"
    _finality_only(monkeypatch, f"report:{report}")
    schema = tmp_path / "inheritance.json"
    schema.write_text(json.dumps(INHERITANCE_SCHEMA), encoding="utf-8")
    model_types = get_data_model_types(DataModelType.DataclassesDataclass, target_python_version=PythonVersion.PY_311)

    parser_type(
        schema,
        data_model_type=model_types.data_model,
        data_model_root_type=model_types.root_model,
        data_model_field_type=model_types.field_model,
        data_type_manager_type=model_types.data_type_manager,
        dump_resolve_reference_action=model_types.dump_resolve_reference_action,
        target_python_version=PythonVersion.PY_311,
        formatters=[Formatter.BUILTIN],
    ).parse()

    assert_output(_reported(report))


class BaseClassStrictingParser(JsonSchemaParser):
    """Makes the base classes of every model strict while it checks model inheritance, after B2."""

    def _check_model_inheritance(self, contexts: Sequence[ModuleContext]) -> None:
        super()._check_model_inheritance(contexts)
        for model in self.results:
            for base_class in model.base_classes:
                base_class.strict = True


def test_fact_finality_reports_a_type_fact_of_a_base_class_as_the_bases(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    report = tmp_path / "violations.jsonl"
    _finality_only(monkeypatch, f"report:{report}")
    schema = tmp_path / "inheritance.json"
    schema.write_text(json.dumps(INHERITANCE_SCHEMA), encoding="utf-8")

    BaseClassStrictingParser(schema, formatters=[Formatter.BUILTIN]).parse()

    assert_output(_reported(report))


OPEN_ENUMS_DIRECTORY = Path(__file__).parents[1] / "data" / "openapi" / "open_enums_responses_directory"


SIDES_AT_PARSE: list[dict[SchemaLocation, frozenset[str]]] = []


def _sides_text(sides: dict[SchemaLocation, frozenset[str]]) -> str:
    """Return the sides each schema is reached from, one line per schema."""
    lines = sorted(f"{location}: {' '.join(sorted(found))}\n" for location, found in sides.items())
    return "".join(lines)


class SideRecordingParser(OpenAPIParser):
    """Records the sides the operations reach (``_usage_sides``) as the parse of each input specification starts."""

    @override
    def _parse_specification(self, specification: dict[str, YamlValue], path_parts: list[str]) -> None:
        SIDES_AT_PARSE.append(dict(self._usage_sides))
        super()._parse_specification(specification, path_parts)


def test_usage_sides_final_before_first_parse() -> None:
    """The sides of the operations of every input are final before the first input is parsed, across documents.

    Under --read-refs-in-their-resources every input of the directory is read before the first is parsed.
    The response of ``a.yaml`` reaches ``Status`` and ``Level`` of ``b.yaml``; the request of ``b.yaml``, which is
    parsed second, reaches ``Status`` as well, and the parse of ``a.yaml`` already reads both sides.
    """
    model_types = get_data_model_types(DataModelType.PydanticV2BaseModel, target_python_version=PythonVersion.PY_311)
    parser = SideRecordingParser(
        OPEN_ENUMS_DIRECTORY,
        data_model_type=model_types.data_model,
        data_model_root_type=model_types.root_model,
        data_model_field_type=model_types.field_model,
        data_type_manager_type=model_types.data_type_manager,
        dump_resolve_reference_action=model_types.dump_resolve_reference_action,
        target_python_version=PythonVersion.PY_311,
        formatters=[Formatter.BUILTIN],
        open_enums=OpenEnums.Responses,
        read_refs_in_their_resources=True,
    )
    SIDES_AT_PARSE.clear()
    parser.parse()

    assert_output(f"{len(SIDES_AT_PARSE)}\n", name="parses")
    for sides in (*SIDES_AT_PARSE, parser._usage_sides):
        assert_output(_sides_text(sides), name="sides")
