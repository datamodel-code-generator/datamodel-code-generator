"""List the lines excluded from coverage (`pragma: no cover` and the other configured forms) that the suite ran."""

from __future__ import annotations

import ast
import re
import sys
from bisect import bisect_left, bisect_right
from pathlib import Path
from typing import TYPE_CHECKING

from coverage import Coverage
from coverage.exceptions import CoverageException
from coverage.python import PythonFileReporter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts._source_model import SourceModule

if TYPE_CHECKING:
    from collections.abc import Iterator

    from coverage.python import PythonParser

HEADER_MESSAGE = "Executed coverage exclusions: {count}"
REGION_MESSAGE = "{file}:{line} [{area}] {ran} line(s) ran: {source}"


def _area(path: str) -> str:
    """Name the package directory below `src/datamodel_code_generator`, or the first directory elsewhere."""
    directories = Path(path).parts[:-1]
    package = directories[2:] if directories[:2] == ("src", "datamodel_code_generator") else directories
    return package[0] if package else "(top level)"


def _clauses(model: SourceModule) -> Iterator[tuple[int, int, int, int]]:
    """Yield `(first header line, last header line, suite start, suite end)` of each clause of the module.

    A clause is a header and the suite it owns, as the source model reads it: a definition's header starts at its first
    decorator, an `else` or `finally` header is the line of its keyword.
    """
    for node in ast.walk(model.tree):
        if isinstance(node, ast.stmt):
            for clause in model.clauses(node):
                yield clause.header.start, clause.header.stop - 1, clause.suite.start, clause.suite.stop - 1


def _executed_regions(parser: PythonParser, executed: set[int]) -> Iterator[tuple[int, int]]:
    """Yield `(marked line, body statements that ran)` of each excluded region whose body ran.

    A region is what coverage excludes for one mark: the marked statement and, for a clause or definition header, its
    suite, a nested region staying inside the suite that owns it. Its body is its statements less the header ones
    (decorators, the `def` or `class` line, a clause line such as `if` or `except`), which run without entering the
    suite: a marked simple statement is its own body, a one-line clause has none apart from its header.
    """
    if not parser.raw_excluded:
        return
    statements = sorted(parser.first_lines(parser.raw_statements - parser.raw_docstrings) - parser.raw_docstrings)

    def between(start: int, end: int) -> set[int]:
        return set(statements[bisect_left(statements, start) : bisect_right(statements, end)])

    headers: dict[int, tuple[int, int, int, int]] = {}
    for first, last, start, end in _clauses(SourceModule(parser.text, parser.filename)):
        headers.update(dict.fromkeys(range(first, last + 1), (first, last, start, end)))
    regions: dict[int, tuple[int, set[int]]] = {}
    for mark in sorted(parser.raw_excluded):
        if clause := headers.get(mark):
            first, last, start, end = clause
            regions.setdefault(first, (mark, between(start, end) - between(first, last)))
        else:
            statement = parser.first_line(mark)
            body = between(statement, statement)
            if clause := headers.get(statement):
                body -= between(clause[0], clause[1])
            regions.setdefault(statement, (mark, body))
    for mark, body in regions.values():
        if ran := body & executed:
            yield mark, len(ran)


def _compile_exclusions(patterns: list[str]) -> tuple[re.Pattern[str], ...]:
    try:
        return (re.compile("|".join(f"(?:{pattern})" for pattern in patterns), re.MULTILINE),)
    except re.error:
        return tuple(re.compile(pattern, re.MULTILINE) for pattern in patterns)


def executed_exclusions(data_file: Path) -> list[tuple[str, int, int, str]]:
    """List `(file, line, executed statements, source)` of each excluded region that ran, by file and line.

    Coverage's own reporter facts decide: the configured patterns with their plugins (so `pragma: no cover` and the
    other exclusion forms count alike), the measured lines translated to statement starts, and the file name relative
    to the directory coverage reports from, whether the data stores it absolute or relative.
    """
    session = Coverage(data_file=str(data_file))
    session.load()
    patterns = session.get_exclude_list()
    if not patterns:
        return []
    exclusions = _compile_exclusions(patterns)
    data = session.get_data()
    found = []
    for file in data.measured_files():
        if not (raw_lines := data.lines(file)):
            continue
        reporter = PythonFileReporter(file, session)
        try:
            source = reporter.source()
            if not any(pattern.search(source) for pattern in exclusions):
                continue
            parser = reporter.parser
        except (CoverageException, OSError):
            continue
        name = Path(reporter.relative_filename()).as_posix()
        lines = parser.text.splitlines()
        found.extend(
            (name, mark, ran, lines[mark - 1].strip())
            for mark, ran in _executed_regions(parser, reporter.translate_lines(raw_lines))
        )
    return sorted(found)


def main(argv: list[str] | None = None) -> None:
    (data_file,) = sys.argv[1:] if argv is None else argv
    found = executed_exclusions(Path(data_file))
    print(HEADER_MESSAGE.format(count=len(found)))
    for file, line, ran, source in found:
        print(REGION_MESSAGE.format(file=file, line=line, area=_area(file), ran=ran, source=source))


if __name__ == "__main__":
    main()
