"""Tests for the attribute-to-fact table check.

heki checks the writes against the contracts built from the table (``tests/test_build_heki_contracts_script.py``).
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any

import pytest
from inline_snapshot import snapshot

from scripts import check_generation_store_usage as checker
from scripts.fact_tables import Access, AttributeFact, Fact, FactKind, RenderFact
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


def test_a_second_row_of_one_attribute_is_refused() -> None:
    """The checker refuses a second row of one attribute."""
    row = partial(AttributeFact, "DataType", "type", FactKind.FACT, (Fact.FIELD_TYPES,))
    with pytest.raises(ValueError, match="two rows") as error:
        checker.checked_rows((row(), row()))

    assert str(error.value) == snapshot("ATTRIBUTE_FACTS has two rows for DataType.type")


def _refusal(build: Callable[[], object]) -> str:
    """Return the message of the error a build raises, or say it built."""
    try:
        build()
    except ValueError as error:
        return str(error)
    return "built"


def test_attribute_fact_rows_refuse_contradictions() -> None:
    """A row its kind, facts or access contradict is refused when it is built."""
    row = partial(AttributeFact, "DataType", "type", FactKind.FACT, (Fact.FIELD_TYPES,))
    builds = {
        "bookkeeping-facts": partial(AttributeFact, "DataType", "parent", FactKind.BOOKKEEPING, (Fact.FIELD_TYPES,)),
        "fact-without-fact": partial(AttributeFact, "DataType", "type", FactKind.FACT, (RenderFact.QUOTING,)),
        "fact-without-facts": partial(AttributeFact, "DataType", "type", FactKind.FACT, ()),
        "presentation-with-fact": partial(
            AttributeFact, "DataType", "alias", FactKind.PRESENTATION, (Fact.FIELD_TYPES,)
        ),
        "cache-with-fact": partial(AttributeFact, "DataType", "_MEMO", FactKind.CACHE, (Fact.FIELD_TYPES,)),
        "item-without-key": partial(row, access=Access.ITEM),
        "key-without-item": partial(AttributeFact, "DataType", 'extras["k"]', FactKind.FACT, (Fact.FIELD_TYPES,)),
        "plan-row": partial(AttributeFact, "Parser", "_plans", FactKind.FACT, (RenderFact.PLANS,)),
        "rendered-nullability-fact": partial(AttributeFact, "DataType", "is_optional", FactKind.FACT, (Fact.NULLABLE,)),
        "rendered-nullability-presentation": partial(
            AttributeFact, "DataType", "_NULL", FactKind.PRESENTATION, (Fact.NULLABLE,)
        ),
        "cache-of-render-facts": partial(AttributeFact, "DataModel", "_PLAN", FactKind.CACHE, (RenderFact.QUOTING,)),
        "item": partial(
            AttributeFact,
            "DataType",
            'extras["k"]',
            FactKind.FACT,
            (Fact.FIELD_TYPES,),
            access=Access.ITEM,
        ),
    }

    assert_output("".join(f"{name}: {_refusal(build)}\n" for name, build in builds.items()))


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

    rows = (AttributeFact("DataModel", 'covered["key"]', FactKind.FACT, (Fact.FIELD_TYPES,), access=Access.ITEM),)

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
