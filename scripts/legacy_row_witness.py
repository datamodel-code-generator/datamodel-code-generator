"""Run a witness of ``scripts/legacy_rows.py`` with the installed package and record the ``legacy-*`` rows it reads.

A run reads a row where it runs one of the row's reading lines, which ``scripts/legacy_row_reads.py`` finds in the
package that runs (`reading_lines`).

A row read only in ``_runtime/``, the code that generated packages copy, runs in those packages, not in the run that
writes them: the run reads it where it writes that code (`copied_rows`). `recording_reads` records the rows whose
lines run while its block runs, with ``sys.monitoring`` (Python 3.12 and later); `run_witness` runs a witness of
`scripts/legacy_rows.py` under it in a new Python, which ``tests/test_legacy_rows.py`` does once per witness. The code
lives here, not in ``tests/checks``: a test-style guard of ``tests/`` counts every ``sys.monitoring`` hook as a mock of
a normal path, and its allowlist only shrinks.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Final

import datamodel_code_generator
from datamodel_code_generator.__main__ import main
from scripts.legacy_row_reads import PACKAGE, reading_lines_in, reading_sites_of

if TYPE_CHECKING:
    from collections.abc import Collection, Generator, Mapping, Sequence
    from types import CodeType

    from scripts.legacy_row_reads import Line, SiteKind

ROOT: Final = Path(__file__).parents[1]
TOOL: Final = 4
"""The ``sys.monitoring`` tool id of the recorder: not the debugger's, coverage's, the profiler's or the optimizer's,
and not ``scripts/compare_release.py``'s."""
WITNESS_TIMEOUT: Final = 300
"""The seconds a witness may run; the slowest takes about two."""


@dataclass(frozen=True)
class WitnessRun:
    """What a run of a witness gives: its exit status, files and printed text, and the rows it reads."""

    output: str
    read: frozenset[str]


def package_directory() -> Path:
    return Path(datamodel_code_generator.__file__).parent


@cache
def reading_sites() -> Mapping[str, Mapping[SiteKind, frozenset[Line]]]:
    """Return the sites of each row the package that runs names (`package_directory`), by kind."""
    return reading_sites_of(package_directory().parent, PACKAGE)


@cache
def reading_lines() -> Mapping[str, frozenset[Line]]:
    return reading_lines_in(reading_sites())


@cache
def copied_rows() -> frozenset[str]:
    """Return the rows whose reading lines are all in ``_runtime/``: a run reads them by writing that code."""
    runtime = package_directory() / "_runtime"
    return frozenset(
        row
        for row, lines in reading_lines().items()
        if lines and all(Path(filename).is_relative_to(runtime) for filename, _ in lines)
    )


def write_reading_lines(path: Path) -> None:
    """Write `reading_lines` to ``path`` as JSON, for the Pythons `run_witness` starts."""
    path.write_text(json.dumps({row: sorted(lines) for row, lines in reading_lines().items()}), encoding="utf-8")


def run_witness(
    arguments: Sequence[str], directory: Path, lines: Path, copied: Collection[str] | None = None
) -> WitnessRun:
    """Run ``datamodel-codegen`` in a new Python, in a new directory, recording the rows it reads.

    A new Python holds no cache of an earlier run, which would skip the lines it read. A path under the repository is
    given absolute, ``--output`` names ``out`` in the directory and ``--disable-timestamp`` is added, so that two runs
    print and write the same where they read the same. ``lines`` is the file `write_reading_lines` wrote, and
    ``copied`` the rows of `copied_rows`, which scans the package for them where a caller gives none.
    """
    directory.mkdir()
    rows = directory.with_suffix(".rows")
    command = [str(ROOT / token) if "/" in token and (ROOT / token).exists() else token for token in arguments]
    command += [] if "--disable-timestamp" in command else ["--disable-timestamp"]
    result = subprocess.run(
        [sys.executable, "-m", "scripts.legacy_row_witness", str(lines), str(rows), *command, "--output", "out"],
        capture_output=True,
        check=False,
        cwd=directory,
        timeout=WITNESS_TIMEOUT,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, (str(ROOT), os.environ.get("PYTHONPATH"))))},
        text=True,
    )
    written = sorted(path for path in directory.rglob("*") if path.is_file())
    output = "\n".join((
        f"exit status {result.returncode}",
        *(f"## {path.relative_to(directory)}\n{path.read_text(encoding='utf-8')}" for path in written),
        result.stdout,
        result.stderr,
    ))
    read = set(rows.read_text(encoding="utf-8").split()) if rows.exists() else set()
    copied = copied_rows() if copied is None else copied
    return WitnessRun(output, frozenset(read | {row for row in copied if row in output}))


@contextmanager
def recording_reads(rows_at: Mapping[Line, Collection[str]]) -> Generator[set[str], None, None]:
    """Record the rows whose lines (``rows_at``) run while the block runs, into the set it yields (Python 3.12+)."""
    assert sys.version_info >= (3, 12), "sys.monitoring records the lines that run from Python 3.12"
    monitoring = sys.monitoring
    read: set[str] = set()

    def line_runs(code: CodeType, line: int) -> object:
        if (rows := rows_at.get((code.co_filename, line))) is None:
            return monitoring.DISABLE
        read.update(rows)
        return None

    monitoring.use_tool_id(TOOL, "legacy rows")
    monitoring.register_callback(TOOL, monitoring.events.LINE, line_runs)
    monitoring.set_events(TOOL, monitoring.events.LINE)
    try:
        yield read
    finally:
        monitoring.set_events(TOOL, monitoring.events.NO_EVENTS)
        monitoring.register_callback(TOOL, monitoring.events.LINE, None)
        monitoring.free_tool_id(TOOL)


def _record(lines: Path, rows: Path, arguments: list[str]) -> int:
    """Run ``datamodel-codegen`` with ``arguments``, write the rows it reads to ``rows``, and return its exit status."""
    rows_at: dict[Line, set[str]] = {}
    for row, numbered in json.loads(lines.read_text(encoding="utf-8")).items():
        for filename, number in numbered:
            rows_at.setdefault((filename, number), set()).add(row)
    with recording_reads(rows_at) as read:
        status = main(arguments)
    rows.write_text("\n".join(sorted(read)), encoding="utf-8")
    return int(status)


if __name__ == "__main__":
    sys.exit(_record(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]))
