"""Tests for the ``legacy-*`` rows that src/ names and their records in scripts/legacy_rows.py."""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import pytest

from datamodel_code_generator.cli_options import get_all_argparse_options
from scripts.build_architecture_docs import LEGACY_BEGIN_MARKER, LEGACY_END_MARKER, generate_legacy_table
from scripts.compare_release import built
from scripts.legacy_row_reads import ROW, untested_rows
from scripts.legacy_row_witness import copied_rows, reading_lines, reading_sites, run_witness, write_reading_lines
from scripts.legacy_rows import KEEP, LEGACY_ROWS, UNTESTED, LegacyRow
from tests.capabilities import needs

if TYPE_CHECKING:
    from collections.abc import Sequence

scans_package = pytest.mark.xdist_group("legacy-row-reads")
"""Keeps the tests that call `reading_sites` in one worker: it parses the package once per process."""
ROOT = Path(__file__).parents[1]
FLAGS = get_all_argparse_options()
WITNESSES = tuple(dict.fromkeys(row.witness for row in LEGACY_ROWS))
"""Every witness once, in the order of the rows."""


@pytest.mark.allow_direct_assert("an invariant of the records must fail the test, not be stored as an expected output")
def test_legacy_rows_are_the_rows_src_names() -> None:
    used = {
        row
        for path in (ROOT / "src" / "datamodel_code_generator").rglob("*.py")
        for row in ROW.findall(path.read_text(encoding="utf-8"))
    }
    recorded = Counter(row.name for row in LEGACY_ROWS)
    report = [
        *(f"{row}: src/ names it; add its record to scripts/legacy_rows.py" for row in sorted(used - set(recorded))),
        *(f"{row}: scripts/legacy_rows.py records it; src/ does not name it" for row in sorted(set(recorded) - used)),
        *(f"{row}: scripts/legacy_rows.py records it {count} times" for row, count in recorded.items() if count > 1),
    ]

    assert not report, "\n".join(report)


def _arguments(witness: tuple[str, ...]) -> dict[str, str]:
    """Return the option values of a witness, its ``--option value`` and ``--option=value`` spellings alike."""
    arguments: dict[str, str] = {}
    for index, token in enumerate(witness):
        if token.startswith("--"):
            option, equals, value = token.partition("=")
            following = witness[index + 1] if index + 1 < len(witness) else ""
            arguments[option] = value if equals else "" if following.startswith("--") else following
    return arguments


def _witness_input(witness: tuple[str, ...]) -> Path | None:
    """Return the file or directory under tests/data that a witness reads: its ``--input``, or its ``--input-model``."""
    arguments = _arguments(witness)
    model = arguments.get("--input-model", "").partition(":")[0]
    path = ROOT / arguments["--input"] if "--input" in arguments else ROOT / f"{model.replace('.', '/')}.py"
    data = ROOT / "tests" / "data"
    return path if (model or "--input" in arguments) and path.resolve().is_relative_to(data) and path.exists() else None


def _problems(row: LegacyRow) -> list[str]:
    """Return what is wrong with a record: its fix, its option or its witness."""
    checks = (
        (
            row.fix == KEEP or (isinstance(row.fix, int) and row.fix > 0),
            f"the fix {row.fix!r} is neither keep nor an issue",
        ),
        (row.option is None or row.option.split()[0] in FLAGS, f"the option {row.option} is no command-line option"),
        (_witness_input(row.arguments) is not None, "the witness reads no input under tests/data"),
        ("--output" not in _arguments(row.arguments), "the witness names --output"),
        ("--disable-timestamp" not in row.arguments, "the witness names --disable-timestamp, run_witness adds it"),
        (
            row.option is None or row.option.split()[0] not in _arguments(row.arguments),
            "the witness turns the row's option on",
        ),
        (bool(reading_lines().get(row.name)), "src/ names it on no line that reads it"),
    )
    return [f"{row.name}: {message}" for holds, message in checks if not holds]


@scans_package
@pytest.mark.allow_direct_assert("an invariant of the records must fail the test, not be stored as an expected output")
def test_legacy_row_records_are_complete() -> None:
    problems = [problem for row in LEGACY_ROWS for problem in _problems(row)]

    assert not problems, "\n".join(problems)


@scans_package
@pytest.mark.allow_direct_assert("an invariant of the records must fail the test, not be stored as an expected output")
def test_untested_rows_are_the_rows_no_line_tests() -> None:
    untested = untested_rows(reading_sites())
    report = [
        *(
            f"{row}: no line of src/ tests it (only {', '.join(sorted(untested[row]))} sites name it); "
            "name it in the comparison, case or call that decides its branch"
            for row in sorted(set(untested) - UNTESTED)
        ),
        *(
            f"{row}: a line of src/ tests it, or src/ names it no more; drop it from UNTESTED in scripts/legacy_rows.py"
            for row in sorted(UNTESTED - set(untested))
        ),
    ]

    assert not report, "\n".join(report)


@pytest.mark.allow_direct_assert("an invariant of the records must fail the test, not be stored as an expected output")
def test_the_page_table_is_written_from_the_records() -> None:
    docs = (ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    written = f"{LEGACY_BEGIN_MARKER}{generate_legacy_table()}{LEGACY_END_MARKER}"

    assert written in docs, "docs/architecture.md: run python scripts/build_architecture_docs.py"


class RowReads(NamedTuple):
    """What `run_witness` needs of a scan of the package: the file of the reading lines, and the copied rows."""

    lines: Path
    copied: frozenset[str]


@pytest.fixture(scope="session")
def row_reads(tmp_path_factory: pytest.TempPathFactory) -> RowReads:
    """Scan the package once for all xdist workers: the first one writes what it finds while the others wait.

    `built` hands the lock on when a worker dies or its scan fails. Windows has no such lock: each worker scans there.
    """
    base = tmp_path_factory.getbasetemp()
    once = built if sys.platform != "win32" else None
    root = (base.parent if once and "PYTEST_XDIST_WORKER" in os.environ else base) / "legacy-row-reads"
    lines, copied = root / "reading-lines.json", root / "copied-rows.json"

    def scan() -> None:
        root.mkdir()
        write_reading_lines(lines)
        copied.write_text(json.dumps(sorted(copied_rows())), encoding="utf-8")

    once(root, scan) if once else scan()
    return RowReads(lines, frozenset(json.loads(copied.read_text(encoding="utf-8"))))


def _witness_problems(rows: Sequence[LegacyRow], directory: Path, reads: RowReads) -> list[str]:
    """Run the witness the rows share once, and once more with each row's option; return what fails.

    The witness runs a line that reads each row, or writes the copied code that names it
    (``scripts/legacy_row_witness.py``), and each option changes its exit status, files or printed text.
    """
    witness = rows[0].arguments
    plain = run_witness(witness, directory / "witness", *reads)
    problems = [f"{row.name}: its witness runs no line that reads it" for row in rows if row.name not in plain.read]
    for index, row in enumerate(row for row in rows if row.option is not None):
        if (
            run_witness([*witness, *str(row.option).split()], directory / f"option-{index}", *reads).output
            == plain.output
        ):
            problems.append(f"{row.name}: its witness writes the same with {row.option}")
    return problems


@needs("sys-monitoring")
@pytest.mark.parametrize(
    "witness", WITNESSES, ids=[next(row.name for row in LEGACY_ROWS if row.witness == w) for w in WITNESSES]
)
@pytest.mark.allow_direct_assert("an invariant of the records must fail the test, not be stored as an expected output")
def test_legacy_row_witnesses(witness: str, tmp_path: Path, row_reads: RowReads) -> None:
    problems = _witness_problems([row for row in LEGACY_ROWS if row.witness == witness], tmp_path, row_reads)

    assert not problems, "\n".join(problems)


SEEDED_WITNESS = next(row.witness for row in LEGACY_ROWS if row.name == "legacy-exact-ints-as-floats")
SEEDED_ROWS = (
    LegacyRow(
        "legacy-msgspec-float-bounds", "seeded: a msgspec row on Pydantic output", fix=KEEP, witness=SEEDED_WITNESS
    ),
    LegacyRow(
        "legacy-combined-branch-row",
        "seeded: a witness that loads the table of the intersection rows and runs no line that tests the row",
        fix=KEEP,
        witness=(
            "--input tests/data/jsonschema/inherited_required_names/alias.json --input-file-type jsonschema "
            "--formatters builtin"
        ),
    ),
    LegacyRow(
        "legacy-map-pattern-keys-only",
        "seeded: a witness that collects the object map rows and runs no line that tests the row",
        fix=KEEP,
        witness=(
            "--input tests/data/jsonschema/type_union_constraints/keys_root.json --input-file-type jsonschema "
            "--formatters builtin"
        ),
    ),
    LegacyRow(
        "legacy-exact-ints-as-floats",
        "seeded: an option of msgspec output on Pydantic output",
        fix=KEEP,
        witness=SEEDED_WITNESS,
        option="--read-msgspec-union-bounds-exactly",
    ),
)
"""Records with a witness that runs no line of the row (one that only collects or tabulates rows runs none), and with
an option that changes nothing on the witness."""


@needs("sys-monitoring")
@pytest.mark.allow_direct_assert("the problems of seeded records are the check's verdict, not a stored output")
def test_legacy_row_witness_check_fails_on_seeded_records(tmp_path: Path, row_reads: RowReads) -> None:
    problems: list[str] = []
    for index, witness in enumerate(dict.fromkeys(row.witness for row in SEEDED_ROWS)):
        (directory := tmp_path / str(index)).mkdir()
        rows = [row for row in SEEDED_ROWS if row.witness == witness]
        problems += _witness_problems(rows, directory, row_reads)

    assert problems == [
        "legacy-msgspec-float-bounds: its witness runs no line that reads it",
        "legacy-exact-ints-as-floats: its witness writes the same with --read-msgspec-union-bounds-exactly",
        "legacy-combined-branch-row: its witness runs no line that reads it",
        "legacy-map-pattern-keys-only: its witness runs no line that reads it",
    ]
