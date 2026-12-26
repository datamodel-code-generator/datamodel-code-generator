"""Run mypy, Pyright, ty, and Pyrefly in strict modes over a directory, and report their errors by file, line, and rule.

The checkers resolve imports with the test interpreter, or with another interpreter a caller names.
"""

from __future__ import annotations

import atexit
import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Sequence

PYTHON_VERSION = "3.11"
MYPY: Final = ("uvx", "--quiet", "mypy@2.4.0")
MYPY_OPTIONS: Final = (
    "--strict",
    "--disallow-any-decorated",
    "--disallow-any-unimported",
    "--strict-equality-for-none",
    "--warn-unreachable",
    *(
        f"--enable-error-code={code}"
        for code in (
            "deprecated",
            "exhaustive-match",
            "explicit-override",
            "ignore-without-code",
            "mutable-override",
            "possibly-undefined",
            "redundant-expr",
            "redundant-self",
            "truthy-bool",
            "truthy-iterable",
            "unimported-reveal",
            "unused-awaitable",
        )
    ),
)
"""The options of mypy's runs: its strict mode and the stricter flags and error codes it leaves off."""
PYRIGHT: Final = ("uvx", "--quiet", "pyright@1.1.414")
PYRIGHT_RULES: Final = (
    "reportImplicitOverride",
    "reportImplicitStringConcatenation",
    "reportImportCycles",
    "reportMissingModuleSource",
    "reportPropertyTypeMismatch",
    "reportUninitializedInstanceVariable",
    "reportUnnecessaryTypeIgnoreComment",
    "reportUnreachable",
)
"""The rules Pyright's strict mode leaves off that the runs report as errors."""
PYREFLY: Final = ("uvx", "--quiet", "pyrefly@1.5.2")
PYREFLY_ERRORS: Final = (
    "implicit-any",
    "implicit-any-attribute",
    "implicit-any-empty-container",
    "implicit-any-lambda",
    "implicit-any-parameter",
    "implicit-any-type-argument",
    "implicitly-defined-attribute",
    "unnecessary-type-conversion",
    "unreachable-except-clause",
    "uninitialized-instance-variable",
    "unused-import",
)
"""The kinds Pyrefly's strict preset leaves as warnings or off that the runs report as errors, as Pyrefly exits 0 on
warnings."""
PYRIGHT_PACKAGE_RULES: Final = ("reportMissingSuperCall", "reportUnusedCallResult")
PYREFLY_PACKAGE_ERRORS: Final = ("unused-call-result", "unused-parameter")
"""The rules and kinds the runs report only in generated packages, not in the samples, whose calls made for their
effect, unused parameters and initializers that skip `object.__init__` are code users write."""
TIMEOUT: Final = 600
BIN = Path(sys.executable).parent
_MYPY = re.compile(r"^(\S+?):(\d+): error: .*\[([\w-]+)\]$", re.MULTILINE)
_TY = re.compile(r"^(\S+?):(\d+):\d+: error\[([\w-]+)\]", re.MULTILINE)
_STATED = re.compile(r"^Found (\d+) (?:errors?|diagnostics?)\b", re.MULTILINE)

Found = list[tuple[str, int, str]]


def _run(command: list[str | Path], root: Path) -> subprocess.CompletedProcess[str]:
    """Run one checker, refusing a stall, a crash, or an exit status that no diagnostics explain."""
    completed = subprocess.run(command, cwd=root, capture_output=True, text=True, check=False, timeout=TIMEOUT)
    if completed.returncode not in {0, 1}:
        msg = f"{command[0]} exited with {completed.returncode}:\n{completed.stdout}{completed.stderr}"
        raise RuntimeError(msg)
    return completed


def _matched(completed: subprocess.CompletedProcess[str], error: re.Pattern[str]) -> Found:
    """Read the errors a checker printed one per line, refusing a line that its own total counts and `error` misses."""
    found = [(match[1], int(match[2]), match[3]) for match in error.finditer(completed.stdout)]
    if (stated := sum(int(total) for total in _STATED.findall(completed.stdout))) != len(found):
        msg = f"The checker counts {stated} errors, {len(found)} were read:\n{completed.stdout}{completed.stderr}"
        raise RuntimeError(msg)
    return _diagnostics(completed, found)


def _diagnostics(completed: subprocess.CompletedProcess[str], found: Found) -> Found:
    if completed.returncode != (1 if found else 0):
        msg = (
            f"The checker exited with {completed.returncode} for {len(found)} errors:\n"
            f"{completed.stdout}{completed.stderr}"
        )
        raise RuntimeError(msg)
    return found


@cache
def _mypy_cache_dir() -> Path:
    """Return the cache directory of this process's mypy runs, which never run at once; it is removed at exit."""
    path = tempfile.mkdtemp(prefix="dcg-mypy-cache-")
    atexit.register(shutil.rmtree, path, ignore_errors=True)
    return Path(path)


def _forget_checked_modules(cache_dir: Path, root: Path) -> None:
    """Drop what mypy cached of the modules in ``root``, so that every run reads them as a run without a cache does.

    Only the standard library and the installed packages stay cached; mypy reads them anew when their files change.
    """
    names = {path.stem if path.suffix in {".py", ".pyi"} else path.name for path in root.iterdir()}
    for entry in (entry for version in cache_dir.iterdir() if version.is_dir() for entry in version.iterdir()):
        if entry.name.partition(".")[0] not in names:
            continue
        if entry.is_dir():
            shutil.rmtree(entry)
        else:
            entry.unlink()


def _mypy(root: Path, targets: list[str], python: str | Path = sys.executable) -> Found:
    cache_dir = _mypy_cache_dir()
    try:
        completed = _run(
            [
                *MYPY,
                *MYPY_OPTIONS,
                "--follow-imports=silent",
                "--cache-dir",
                cache_dir,
                "--no-sqlite-cache",
                "--python-executable",
                python,
                "--python-version",
                PYTHON_VERSION,
                *targets,
            ],
            root,
        )
    finally:
        _forget_checked_modules(cache_dir, root)
    return _matched(completed, _MYPY)


def _packages(root: Path, targets: list[str]) -> list[str]:
    """Return the generated packages among the targets' top directories: those that carry a `py.typed` marker."""
    return sorted({top for target in targets if (root / (top := target.split("/")[0]) / "py.typed").is_file()})


def _pyright(root: Path, targets: list[str], python: str | Path = sys.executable) -> Found:
    (root / "pyrightconfig.json").write_text(
        json.dumps({
            "typeCheckingMode": "strict",
            "enableTypeIgnoreComments": False,
            **dict.fromkeys(PYRIGHT_RULES, "error"),
            "pythonVersion": PYTHON_VERSION,
            "include": targets,
            "extraPaths": ["."],
            "executionEnvironments": [
                {"root": package, "extraPaths": ["."], **dict.fromkeys(PYRIGHT_PACKAGE_RULES, "error")}
                for package in _packages(root, targets)
            ],
        }),
        encoding="utf-8",
    )
    completed = _run([*PYRIGHT, "--outputjson", "--pythonpath", python, "--project", "pyrightconfig.json"], root)
    return _diagnostics(
        completed,
        [
            (
                Path(item["file"]).relative_to(root.resolve()).as_posix(),
                item["range"]["start"]["line"] + 1,
                item["rule"],
            )
            for item in json.loads(completed.stdout)["generalDiagnostics"]
            if item["severity"] == "error"
        ],
    )


def _ty(root: Path, targets: list[str], python: str | Path = sys.executable) -> Found:
    """Report ty's errors, the rules it leaves off that it can meet included, reading `# type: ignore` as no comment."""
    completed = _run(
        [
            BIN / "ty",
            "check",
            "--error",
            "missing-override-decorator",
            "--error",
            "redundant-condition-strict",
            "--error",
            "truthiness-test-of-none-union",
            "--error",
            "unused-ignore-comment",
            "--error",
            "unsound-assignment",
            "--error",
            "unsound-return",
            "--error",
            "disjoint-cast",
            "--error",
            "unsound-yield",
            "--config",
            "analysis.respect-type-ignore-comments=false",
            "--python",
            python,
            "--python-version",
            PYTHON_VERSION,
            "--output-format",
            "concise",
            "--extra-search-path",
            ".",
            *targets,
        ],
        root,
    )
    return _matched(completed, _TY)


def _pyrefly(root: Path, targets: list[str], python: str | Path = sys.executable) -> Found:
    """Report Pyrefly's errors under its strict preset and the kinds promoted to errors, in generated modules too."""
    (root / "pyrefly.toml").write_text(
        "\n".join((
            'preset = "strict"',
            f'python-version = "{PYTHON_VERSION}"',
            f"python-interpreter-path = {json.dumps(str(python))}",
            'search-path = ["."]',
            "ignore-errors-in-generated-code = false",
            "[errors]",
            *(f'{kind} = "error"' for kind in PYREFLY_ERRORS),
            *(
                line
                for package in _packages(root, targets)
                for line in (
                    "[[sub-config]]",
                    f'matches = "{package}/**"',
                    "[sub-config.errors]",
                    *(f'{kind} = "error"' for kind in PYREFLY_PACKAGE_ERRORS),
                )
            ),
            "",
        )),
        encoding="utf-8",
    )
    completed = _run([*PYREFLY, "check", "--config", "pyrefly.toml", "--output-format", "json", *targets], root)
    return _diagnostics(
        completed,
        [
            (Path(item["path"]).as_posix(), item["line"], item["name"])
            for item in json.loads(completed.stdout)["errors"]
            if item["severity"] == "error"
        ],
    )


CHECKERS = (("mypy", _mypy), ("pyright", _pyright), ("ty", _ty), ("pyrefly", _pyrefly))


def checked(
    root: Path, targets: list[str], label: str, python: str | Path = sys.executable, negatives: Sequence[str] = ()
) -> list[str]:
    """Report each checker's errors over the targets, or that it found none, resolving imports with an interpreter.

    Negative samples are checked in the same runs, since starting a checker costs more than checking a sample, and
    their errors are reported after the targets', line by line. Every other error is reported with the targets.
    """
    named = [*targets, *negatives]
    reports = [(name, check(root, named, python)) for name, check in CHECKERS]
    lines: list[str] = []
    for name, found in reports:
        errors = sorted(item for item in found if item[0] not in negatives)
        lines.append(f"{name} {label}: {'' if errors else 'clean'}".rstrip())
        lines.extend(f"  {file}:{line} {rule}" for file, line, rule in errors)
    for sample in negatives:
        marked = marked_lines(root / sample)
        lines.append(f"{sample} {len(marked)} marked lines")
        for name, found in reports:
            lines.extend(_sample_lines(name, sample, marked, found, named))
    return lines


def marked_lines(path: Path) -> set[int]:
    """Return the lines of a negative sample that end with ``# error``, each of which must hold one error."""
    return {
        index for index, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1) if line.endswith("# error")
    }


def negative(root: Path, sample: str, marked: set[int]) -> list[str]:
    """Report, for each checker, how many marked lines of a sample hold exactly one error, and every error it found."""
    return [
        line
        for name, check in CHECKERS
        for line in _sample_lines(name, sample, marked, check(root, [sample]), [sample])
    ]


def _sample_lines(name: str, sample: str, marked: set[int], found: Found, named: list[str]) -> list[str]:
    """Report a checker's errors in a sample, counting as in other files those in files its run did not name."""
    counts = Counter(line for file, line, _ in found if file == sample)
    others = [file for file, _, _ in found if not any(Path(file).is_relative_to(target) for target in named)]
    summary = (
        f"{name} {sample}: {sum(counts[line] == 1 for line in marked)}/{len(marked)} marked lines"
        f" with one error, {sum(count for line, count in counts.items() if line not in marked)} elsewhere,"
        f" {len(others)} in other files"
    )
    return [summary, *(f"  {line} {rule}" for file, line, rule in sorted(found) if file == sample)]
