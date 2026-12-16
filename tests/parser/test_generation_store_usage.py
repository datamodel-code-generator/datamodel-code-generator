"""Tests for the attribute-to-fact table check.

heki checks the writes against the contracts built from the table (``tests/test_build_heki_contracts_script.py``).
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any

import pytest
from inline_snapshot import snapshot

from scripts import check_generation_store_usage as checker
from scripts.fact_tables import (
    RENDER_FACT_FREEZE_POINTS,
    Access,
    AttributeFact,
    Fact,
    FactKind,
    FreezePoint,
    Phase,
    RenderFact,
    require_freeze_points,
)
from tests.conftest import assert_output

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from pathlib import Path


def _findings(violations: Iterable[Any]) -> list[tuple[int, str, str, str]]:
    return [(item.line, item.function, item.target, item.message) for item in violations]


def test_generation_sources_match_the_table() -> None:
    """The table and the declarations of the model graph agree."""
    assert [violation.format() for violation in checker.check_default_targets()] == snapshot([])
    assert checker.main([]) == 0


def test_cli_reports_table_problems(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """An attribute the model graph declares without a row fails the command line run, which prints each problem."""
    rows = tuple(row for row in checker.ATTRIBUTE_FACTS if (row.owner, row.attribute) != ("Reference", "loaded"))
    monkeypatch.setattr(checker, "ATTRIBUTE_FACTS", rows)

    failing = checker.main([])

    messages = [line.rpartition(": ")[2] for line in capsys.readouterr().err.splitlines()]
    assert (failing, messages) == snapshot((
        1,
        [
            "ATTRIBUTE_FACTS problems found:",
            "Reference.loaded has no ATTRIBUTE_FACTS row in scripts/fact_tables.py (in Reference)",
        ],
    ))


def test_a_module_the_model_cannot_read_is_a_problem(tmp_path: Path) -> None:
    """A module the source model refuses gives no declarations and a problem of its own."""
    source = tmp_path / "refused.py"
    source.write_text("def f():\n    nonlocal x\n    x = 1\n")

    problems = checker.table_problems(rows=(), declaration_paths=[source])

    assert [problem.target for problem in problems] == ["unreadable-source"]


def test_rows_naming_a_missing_operation_or_one_attribute_twice_are_refused() -> None:
    """The checker refuses a row naming an operation the store does not have, and a second row of one attribute."""
    row = partial(AttributeFact, "DataType", "type", FactKind.FACT, (Fact.FIELD_TYPES,), Phase.PARSE)
    tables = {"unknown-store-op": (row(store_ops=("write_directly",)),), "duplicate": (row(), row())}
    outcomes = {}
    for name, rows in tables.items():
        with pytest.raises((RuntimeError, ValueError)) as error:
            checker.checked_rows(rows)
        outcomes[name] = f"{error.type.__name__}: {error.value}"

    assert outcomes == snapshot({
        "unknown-store-op": "RuntimeError: 'write_directly' is not a registered GenerationStore mutation API",
        "duplicate": "ValueError: ATTRIBUTE_FACTS has two rows for DataType.type",
    })


def test_checker_uses_generation_store_api_surface() -> None:
    """Checker messages should stay aligned with the store mutation API."""
    assert sorted(checker.GENERATION_STORE_MUTATION_METHODS) == snapshot(
        [
            "add_model_import",
            "adopt_base_options",
            "append_field",
            "apply_const",
            "apply_literal_default",
            "bind_builtin_names",
            "clear_target_null",
            "collapse_root_data_type",
            "defer_refresh",
            "detach_data_type_ref",
            "detach_model_data_type_refs",
            "discard_derived_facts",
            "drop_field_discriminator",
            "drop_field_extra",
            "drop_held_null",
            "drop_union_member_constraints",
            "drop_union_operator",
            "force_field_assignment",
            "inline_shared",
            "insert_field",
            "mark_forward_references",
            "mark_root_model_subclass",
            "mark_serialized_as_any",
            "mark_target_null",
            "name_additional_properties_classes",
            "name_enum_member",
            "name_enum_member_literal_class",
            "name_reference",
            "note_changed_models",
            "omit_field_default",
            "override_type_import",
            "record_alias_resolution_scope",
            "record_built_default",
            "record_default_named_types",
            "record_dropped_multiple_of",
            "record_hint_alias_values",
            "record_hint_body_types",
            "record_nullable_without_default",
            "record_raw_schema_default",
            "record_site_constraints",
            "record_values_as_written",
            "record_widened_values",
            "redirect_model_reference_users",
            "redirect_reference_users",
            "register_model",
            "rename_field",
            "rename_model",
            "replace_additional_properties_type",
            "replace_data_type_ref",
            "replace_field_type",
            "replace_model",
            "replace_nested_data_type",
            "replace_parsed_model",
            "require_field",
            "reset_base_classes",
            "restore_required_inherited_field",
            "retire_model",
            "set_base_classes",
            "set_field_constraints",
            "set_field_default",
            "set_field_extra",
            "set_field_extras",
            "set_field_identity",
            "set_field_runtime_default",
            "set_fields",
            "set_inlined_discriminator",
            "set_module_models",
            "set_nested_data_types",
            "set_type_discriminator",
            "set_type_expressions",
            "swap_data_type",
            "take_explicit_field_extras",
            "update_model_reference",
            "use_assignment_for_forward_references",
            "use_typing_generics",
            "withdraw_default_build",
            "write_field_call_in_annotated",
            "write_rendered_null",
        ],
    )


def _refusal(build: Callable[[], object]) -> str:
    """Return the message of the error a build raises, or say it built."""
    try:
        build()
    except ValueError as error:
        return str(error)
    return "built"


def test_attribute_fact_rows_refuse_contradictions() -> None:
    """A row its kind, facts or access contradict is refused when it is built."""
    row = partial(AttributeFact, "DataType", "type", FactKind.FACT, (Fact.FIELD_TYPES,), Phase.PARSE)
    builds = {
        "bookkeeping-facts": partial(
            AttributeFact, "DataType", "parent", FactKind.BOOKKEEPING, (Fact.FIELD_TYPES,), Phase.PARSE
        ),
        "bookkeeping-store-ops": partial(
            AttributeFact, "DataType", "parent", FactKind.BOOKKEEPING, (), Phase.PARSE, store_ops=("set_fields",)
        ),
        "fact-without-fact": partial(
            AttributeFact, "DataType", "type", FactKind.FACT, (RenderFact.QUOTING,), Phase.PARSE
        ),
        "fact-without-facts": partial(AttributeFact, "DataType", "type", FactKind.FACT, (), Phase.PARSE),
        "presentation-with-fact": partial(
            AttributeFact, "DataType", "alias", FactKind.PRESENTATION, (Fact.FIELD_TYPES,), Phase.PARSE
        ),
        "cache-with-fact": partial(
            AttributeFact, "DataType", "_MEMO", FactKind.CACHE, (Fact.FIELD_TYPES,), Phase.PARSE
        ),
        "item-without-key": partial(row, access=Access.ITEM),
        "key-without-item": partial(
            AttributeFact, "DataType", 'extras["k"]', FactKind.FACT, (Fact.FIELD_TYPES,), Phase.PARSE
        ),
        "plan-row": partial(AttributeFact, "Parser", "_plans", FactKind.FACT, (RenderFact.PLANS,), Phase.PARSE),
        "rendered-nullability-fact": partial(
            AttributeFact, "DataType", "is_optional", FactKind.FACT, (Fact.NULLABLE,), Phase.RENDER
        ),
        "rendered-nullability-presentation": partial(
            AttributeFact, "DataType", "_NULL", FactKind.PRESENTATION, (Fact.NULLABLE,), Phase.RENDER
        ),
        "cache-of-render-facts": partial(
            AttributeFact, "DataModel", "_PLAN", FactKind.CACHE, (RenderFact.QUOTING,), Phase.PARSE
        ),
        "item": partial(
            AttributeFact,
            "DataType",
            'extras["k"]',
            FactKind.FACT,
            (Fact.FIELD_TYPES,),
            Phase.PARSE,
            access=Access.ITEM,
        ),
    }

    assert_output("".join(f"{name}: {_refusal(build)}\n" for name, build in builds.items()))


def test_attribute_fact_derives_its_freeze_point() -> None:
    """A row freezes at the latest freeze point among its facts; caches and bookkeeping never freeze."""
    cases = {
        "fact": (FactKind.FACT, (Fact.FIELD_TYPES,), Phase.PARSE),
        "no-facts": (FactKind.PRESENTATION, (), Phase.PARSE),
        "mixed": (FactKind.FACT, (Fact.FIELD_TYPES, RenderFact.IMPORT_ALIASES), Phase.IMPORTS),
        "render": (FactKind.PRESENTATION, (RenderFact.KEYWORD_ONLY, RenderFact.CLASS_NAMES), Phase.PARSE),
        "plans": (FactKind.FACT, (RenderFact.PLANS,), Phase.SETTLE),
        "nullability-early": (FactKind.FACT, (Fact.NULLABLE,), Phase.PARSE),
        "nullability-b2": (FactKind.FACT, (Fact.NULLABLE,), Phase.RENDER_PREPARATION),
        "nullability-render": (FactKind.PRESENTATION, (Fact.NULLABLE,), Phase.RENDER),
        "cache": (FactKind.CACHE, (), Phase.RENDER),
        "bookkeeping": (FactKind.BOOKKEEPING, (), Phase.PARSE),
    }

    assert_output(
        "".join(
            f"{name}: {AttributeFact('Owner', 'attribute', kind, facts, final_after).frozen_at}\n"
            for name, (kind, facts, final_after) in cases.items()
        )
    )


def test_every_render_fact_needs_a_freeze_point() -> None:
    """A table without a freeze point for each render fact is refused; the real table has all."""
    assert_output(
        f"{_refusal(lambda: require_freeze_points({RenderFact.QUOTING: FreezePoint.B2}))}\n"
        f"{_refusal(lambda: require_freeze_points(RENDER_FACT_FREEZE_POINTS))}\n"
    )


def test_table_problems_report_unclassified_attributes(tmp_path: Path) -> None:
    """Every declared attribute of the model graph needs a row.

    A row that names nothing is heki's to judge (``unmatched-contract-entries``), and so is a key written without a row.
    """
    declarations = tmp_path / "declarations.py"
    declarations.write_text(
        """
import typing
from typing import ClassVar

from pydantic import BaseModel

from datamodel_code_generator.model.base import DataModel as Base


class DataModel:
    covered: int
    LIMIT: int = 1
    cache: ClassVar[dict] = {}
    COUNT = 0

    def __init__(self):
        self.fresh = 1
        self.annotated: int = 2
        self.fresh.attribute = 3

    def method(self):
        self.later = 1
        setattr(self, "dynamic", 2)
        self.first, self.second = 1, 2
        self.head, *self.rest = 1, 2
        self.covered += 1
        self.__dict__["key"] = 1


class Child(Base):
    extra: int


class External(BaseModel):
    ignored: int


class Other(typing.NamedTuple):
    value: int


class Derived(Base):
    shadowed: int

    def method(self):
        from pydantic import BaseModel as Base
""",
    )

    rows = (
        AttributeFact(
            "DataModel", 'covered["key"]', FactKind.FACT, (Fact.FIELD_TYPES,), Phase.PARSE, access=Access.ITEM
        ),
    )

    problems = checker.table_problems(rows=rows, declaration_paths=[declarations])

    assert _findings(problems) == snapshot([
        (
            31,
            "Child",
            "extra",
            "Child.extra has no ATTRIBUTE_FACTS row in scripts/fact_tables.py",
        ),
        (
            17,
            "DataModel",
            "fresh",
            "DataModel.fresh has no ATTRIBUTE_FACTS row in scripts/fact_tables.py",
        ),
        (
            18,
            "DataModel",
            "annotated",
            "DataModel.annotated has no ATTRIBUTE_FACTS row in scripts/fact_tables.py",
        ),
        (
            22,
            "DataModel",
            "later",
            "DataModel.later has no ATTRIBUTE_FACTS row in scripts/fact_tables.py",
        ),
        (
            24,
            "DataModel",
            "first",
            "DataModel.first has no ATTRIBUTE_FACTS row in scripts/fact_tables.py",
        ),
        (
            24,
            "DataModel",
            "second",
            "DataModel.second has no ATTRIBUTE_FACTS row in scripts/fact_tables.py",
        ),
        (
            25,
            "DataModel",
            "head",
            "DataModel.head has no ATTRIBUTE_FACTS row in scripts/fact_tables.py",
        ),
        (
            25,
            "DataModel",
            "rest",
            "DataModel.rest has no ATTRIBUTE_FACTS row in scripts/fact_tables.py",
        ),
        (
            23,
            "DataModel",
            "dynamic",
            "DataModel.dynamic has no ATTRIBUTE_FACTS row in scripts/fact_tables.py",
        ),
        (
            43,
            "Derived",
            "shadowed",
            "Derived.shadowed has no ATTRIBUTE_FACTS row in scripts/fact_tables.py",
        ),
    ])


def test_declarations_leave_out_the_compiled_templates(tmp_path: Path) -> None:
    """The declarations are read from Python modules, without the compiled templates."""
    source_root = checker.ROOT / "src" / "datamodel_code_generator"
    compiled = sorted((source_root / "model" / "_compiled_templates").glob("*.py"))[:1]
    assert checker.iter_python_files([tmp_path / "notes.txt", *compiled]) == []


@pytest.mark.parametrize(
    "assignment",
    [
        pytest.param('SITE_EFFECTS = {"set_fields": "copied"}\nNO_SITE_EFFECT = {"rename_field"}', id="literals"),
        pytest.param("SITE_EFFECTS = MappingProxyType(EFFECTS)\nNO_SITE_EFFECT = frozenset()", id="not-literal"),
        pytest.param("SITE_EFFECTS = {}\nNO_SITE_EFFECT = frozenset({1})", id="not-strings"),
        pytest.param("SITE_EFFECTS = {}", id="missing"),
    ],
)
def test_store_api_list_must_be_literal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, assignment: str, request: pytest.FixtureRequest
) -> None:
    """The checker reads the store mutation API as the names of two literal tables."""
    store_module = tmp_path / checker.GENERATION_STORE_MODULE
    store_module.parent.mkdir(parents=True)
    store_module.write_text(f"{assignment}\n")
    monkeypatch.setattr(checker, "ROOT", tmp_path)

    try:
        outcome = repr(sorted(checker._load_generation_store_mutation_methods()))
    except (TypeError, RuntimeError) as error:
        outcome = f"{type(error).__name__}: {error}"

    assert (
        outcome
        == snapshot({
            "literals": "['rename_field', 'set_fields']",
            "not-literal": "TypeError: SITE_EFFECTS must be a literal set or dict of strings",
            "not-strings": "TypeError: NO_SITE_EFFECT must contain only literal strings",
            "missing": "RuntimeError: NO_SITE_EFFECT was not found",
        })[request.node.callspec.id]
    )
