"""The facts of a test's environment a test may need or its output may vary with: one table of names, each a predicate.

A test that runs only where its environment has something says so by name, ``@needs("symlinks")`` (or in
``pytestmark``, or ``pytest.param(..., marks=needs(...))``), and is skipped elsewhere with the capability's reason. A
comparison whose output depends on the environment names the deciding facts the same way, ``assert_output(text,
varies_with=("windows",))``: its stored lines key on the clauses of those entries that hold (`clauses_of`). The facts
are those of `tests.units.FACTS` (``python``, ``formatter``, ``black``, ``isort``, ``platform``, ``pydantic``,
``heki``, ``httpx2``; a tool's is its installed version, empty where it is not installed), read from the running
environment (`expected_environment_facts`).

Each entry is ``name: (clauses, reason)``. The capability holds where every clause holds; a clause is one or more
alternatives joined by ``|``, each ``<fact><op><value>`` (``platform!=win32``, ``black>=24``,
``formatter==builtin|black>=24``; `tests.units.condition_problem`). The table is a literal, so
``scripts/check_source_rules.py`` reads it from the source without importing it: ruff's ``TID251`` (``banned-api``)
forbids raw skips outside this module, ``dead-capability`` fails on a capability that no lane of the CI matrix
(``.github/workflows/test.yaml``) has, and ``never-run`` on a test whose capabilities together exclude every lane.
"""

from __future__ import annotations

import os
import sys
from functools import cache
from importlib.metadata import PackageNotFoundError, version
from typing import TYPE_CHECKING

import pytest

from tests.units import clause_facts, condition_holds

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

TEST_DEFAULT_FORMATTER_ENV = "DATAMODEL_CODE_GENERATOR_TEST_DEFAULT_FORMATTER"
BUILTIN_FORMATTER_VALUE = "builtin"
_PLATFORMS = ("linux", "darwin", "win32")

CAPABILITIES: dict[str, tuple[tuple[str, ...], str]] = {
    "posix": (
        ("platform!=win32",),
        "the test uses a POSIX facility: fork, signals, resource limits, file modes, dir_fd or named pipes",
    ),
    "symlinks": (("platform!=win32",), "Windows creates symlinks and hard links only with elevated privileges"),
    "absolute-url-paths": (
        ("platform!=win32",),
        "the path of a URL is no absolute path on Windows, so no URL names a file above the folder of the input there",
    ),
    "linux": (("platform==linux",), "RLIMIT_DATA caps the memory of a run on Linux only"),
    "type-statements": (("python>=3.12",), "type statements and type parameter syntax (PEP 695) need Python 3.12"),
    "lazy-imports": (("python>=3.15",), "lazy imports (PEP 810) need Python 3.15"),
    "fstring-nested-syntax": (("python>=3.12",), "a comment in an f-string's replacement field needs Python 3.12"),
    "sys-monitoring": (
        ("python>=3.12",),
        "sys.monitoring, which the comparator and the legacy-row witnesses measure runs with, needs Python 3.12",
    ),
    "no-sys-monitoring": (("python<3.12",), "Python 3.11 has no sys.monitoring: the comparator measures nothing there"),
    "branch-events": (
        ("python>=3.14",),
        "sys.monitoring reports each way of a branch (BRANCH_LEFT, BRANCH_RIGHT), which keys a line's arms, from 3.14",
    ),
    "no-branch-events": (
        ("python>=3.12", "python<3.14"),
        "Python 3.12 and 3.13 report no branch's ways apart: a cell catalog keys lines there",
    ),
    "typed-dict-validation": (("python>=3.12",), "Pydantic validates typing.TypedDict from Python 3.12 on"),
    "native-deferred-annotations": (("python>=3.14",), "Python defers annotations natively from 3.14 on"),
    "target-newer-than-runtime": (("python<3.14",), "the test needs a target Python version newer than the runtime"),
    "black-before-24": (("black<24",), "the test checks how black before 24 formats the output"),
    "black-before-24.3": (
        ("black<24.3",),
        "black before 24.3.0 is below the version datamodel-code-generator will require; generation says so",
    ),
    "black-without-py311-target": (
        ("black<22.6",),
        "black before 22.6.0 has no Python 3.11 target version (TargetVersion.PY311), so it cannot format for 3.11",
    ),
    "black-24.2": (
        ("black>=24.2",),
        "black before 24.2.0 stops at a pyproject.toml without a [tool.black] table",
    ),
    "external-black-py313": (
        ("formatter==builtin|black>=24.4.1",),
        "external black before 24.4.1 has no Python 3.13 target version",
    ),
    "external-black-py314": (
        ("formatter==builtin|black>=25.9",),
        "external black before 25.9.0 has no Python 3.14 target version",
    ),
    "pydantic-2.11": (
        ("pydantic>=2.11",),
        "Pydantic before 2.11.0 runs target 2, which does not validate compiled Pattern bounds",
    ),
    "isort-before-6": (("isort<6",), "isort before 6 is below the version datamodel-code-generator will require"),
    "integer-literal-takes-int-only": (
        ("pydantic<2.10",),
        "Pydantic before 2.10 matches an integer Literal only by an int: 1.0 and true fail Literal[1]",
    ),
    "dataclass-variant-rejects-null-tag": (
        ("pydantic<2.12",),
        "Pydantic before 2.12 rejects a null tag in a nested dataclass variant of a discriminated union",
    ),
    "json-enum-skips-enum-call": (
        ("pydantic<2.14",),
        (
            "Pydantic before 2.14 validates a JSON value of an Enum without calling the class: a None member takes a "
            "value no member has, _missing_ is not asked, and an IntEnum member beyond 64 bits rejects its own value"
        ),
    ),
    "json-union-takes-first-open-model": (
        ("pydantic<2.14",),
        (
            "Pydantic before 2.14 validates a JSON object against a union of models that allow extra keys as the first "
            "model it fits, where a Python dict takes the model whose fields the object sets"
        ),
    ),
    "typed-dict-extra-items-not-inherited": (
        ("pydantic<2.14.1",),
        "Pydantic before 2.14.1 ignores the extra_items a TypedDict inherits: its subclass drops the extra keys",
    ),
    "public-missing-sentinel": (
        ("pydantic>=2.14",),
        (
            "pydantic.MISSING is public from Pydantic 2.14: a pydantic_v2.dataclass client or server target implies "
            "--use-missing-sentinel and target 2.14, so its packages import it where a field may be left out"
        ),
    ),
    "recursive-alias-validator": (
        ("pydantic>=2.14",),
        (
            "Pydantic before 2.14 overflows the stack building the validator of a stdlib dataclass that holds a "
            "recursive type alias (pydantic/pydantic#13272), which ends the process"
        ),
    ),
    "httpx2-returns-unusable-redirect": (
        ("httpx2<2.17",),
        (
            "httpx2 before 2.17 raises RemoteProtocolError for a 3xx whose Location it cannot use when redirects are "
            "not followed, where 2.17 and later return the response with its status"
        ),
    ),
    "httpx2-wraps-reader-failure": (
        ("httpx2<2.18.1",),
        (
            "httpx2 before 2.18.1 leaks the ExceptionGroup of a failed WebSocket reader, where 2.18.1 reports it as "
            "WebSocketNetworkError"
        ),
    ),
    "httpx2-reads-first-coding-member": (
        ("httpx2<2.18.2",),
        (
            "httpx2 before 2.18.2 decodes the first gzip member only and accepts truncated or trailing data, where "
            "2.18.2 decodes every member and refuses such data"
        ),
    ),
    "no-type-statements": (
        ("python<3.12",),
        "Python 3.11 has no type statements (PEP 695): their errors read differently there",
    ),
    "windows": (("platform==win32",), "Windows reports paths, processes and network errors in its own way"),
    "heki": (
        ("heki>=0",),
        "the test runs the heki binary, which only the heki dependency group installs (tox run -e heki, or dev)",
    ),
}
"""Every capability a test may need or its output may vary with: its clauses over the facts and why."""


def _installed_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return ""


def expected_environment_facts() -> dict[str, str]:
    """Return the facts of this environment (`tests.units.FACTS`) that clauses test (``black<24``)."""
    builtin = os.environ.get(TEST_DEFAULT_FORMATTER_ENV) == BUILTIN_FORMATTER_VALUE
    return {
        "python": f"{sys.version_info[0]}.{sys.version_info[1]}",
        "formatter": BUILTIN_FORMATTER_VALUE if builtin else "external",
        "black": _installed_version("black"),
        "isort": _installed_version("isort"),
        "platform": next((name for name in _PLATFORMS if sys.platform.startswith(name)), sys.platform),
        "pydantic": _installed_version("pydantic"),
        "heki": _installed_version("heki"),
        "httpx2": _installed_version("httpx2"),
    }


def _known(names: Iterable[str]) -> None:
    """Raise for a name that is no capability of the table."""
    if unknown := sorted(set(names) - set(CAPABILITIES)):
        msg = f"unknown capabilities {unknown}: name one of CAPABILITIES in tests/capabilities.py, or add it there"
        raise ValueError(msg)


def missing(names: tuple[str, ...], facts: Mapping[str, str]) -> list[str]:
    """Return the capabilities of ``names`` that an environment with ``facts`` lacks, each with its reason."""
    _known(names)
    return [
        f"{name}: {CAPABILITIES[name][1]}"
        for name in names
        if not all(condition_holds(clause, facts) for clause in CAPABILITIES[name][0])
    ]


def reading(facts: Iterable[str]) -> tuple[str, ...]:
    """Return the capabilities, in table order, with a clause that reads one of the facts (``platform``: ``posix``)."""
    wanted = set(facts)
    return tuple(
        name for name, (clauses, _) in CAPABILITIES.items() if any(wanted & clause_facts(clause) for clause in clauses)
    )


def clauses_of(names: Iterable[str]) -> tuple[str, ...]:
    """Return the condition clauses of the named capabilities, sorted and unique: what a comparison varies with."""
    names = tuple(names)
    _known(names)
    return tuple(sorted({clause for name in names for clause in CAPABILITIES[name][0]}))


@cache
def _facts() -> dict[str, str]:
    """Return the facts of the running environment, read once."""
    return expected_environment_facts()


def holds(name: str) -> bool:
    """Return whether the running environment has the named capability, for test data that depends on it."""
    return not missing((name,), _facts())


def needs(*names: str) -> pytest.MarkDecorator:
    """Return the mark that skips a test where the running environment lacks any of the named capabilities."""
    lacking = missing(names, _facts())
    return pytest.mark.skipif(bool(lacking), reason="; ".join(lacking) or "every capability holds")  # ruff: ignore[banned-api]
