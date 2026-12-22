"""Import every stored Python output and build its models with the library it targets; fail on unexempted refusals.

Usage:
    python -m scripts.check_stored_builds (--base REF | --all) [--values] [--workers N] [--timeout S]
        [--draw-budget S] [--report FILE]

A unit is one stored Python output the `.refs` index names: a `.py` file, a file stored under another suffix (`.txt`,
none) whose text is a generated module (it starts with the generator's header and parses), or a tree holding `.py`
files. Each unit
runs in a child forked from a worker that preloaded pydantic and msgspec, so every unit starts in a fresh process and
a unit that crashes, hangs or prints harms no other one. The build tier imports the unit (`model_types`), then builds
each class: `model_rebuild()` for a Pydantic model, `rebuild_dataclass` for a Pydantic dataclass, a
`msgspec.json.Decoder` for a Struct, a `TypeAdapter` for a standard dataclass or TypedDict; and each module-level type
alias (`alias_names`): a `msgspec.json.Decoder` when the alias names a Struct, a msgspec `Meta` constraint or an alias
of a module importing msgspec, a `TypeAdapter` when it names a Pydantic class, else by the library its package imports
(an alias-only module of msgspec output builds with msgspec). A bare type carries no config, so the caller supplies
one: an alias the library refuses is built again with `arbitrary_types_allowed` and `regex_engine="python-re"`, as the
output model docs tell a user validating an alias on its own (the `regex_engine` of the unit's Pydantic classes that
reach it wins), and a standard dataclass or TypedDict with `arbitrary_types_allowed`. A msgspec alias written with
string forward references is resolved in its module first. The value tier (`--values`) draws values from each built
object's JSON Schema (`scripts._stored_module.drawn`) and validates them: an exception other than the library's
validation error fails the object. Each object has a draw budget; an object whose budget runs out, or from whose
schema no value is drawn, is reported as not drawn, not failed. Every failing object is recorded, not only the first
one of a unit. A worker that dies fails the unit it was building, and a unit no worker was left to build fails too.

Two wrong names build all the same, and fail the object that holds them:

- `NameBoundTwice` (`names_bound_twice`): a module binds one name to two things, so the later one takes the place of the
  earlier one. It reads the text of each module, also of a unit that does not import.
- `FieldHidesType` (`hidden_types`): a field with a value hides the type an annotation of its Pydantic class names.

`--base REF` checks the units whose content differs from the merge base of REF (added ones included); a diff that
touches a path of `TRIGGERS` (`uv.lock`, this script, the exemption table, the modules it judges with) builds every
unit and draws values for the changed ones only. Above `VALUES_LIMIT` changed units the run builds them only and
leaves their values to the nightly tier. `--all` checks every unit.

A failure is exempt when a fact the check reads explains it (derived), or when a line of
`scripts/stored_build_exemptions.toml` names it:

- derived `newer-target`: any failure of a unit written for a newer Python than the one that checks it: the test
  passes `--target-python-version`, and the version its parametrize cases write (each case whose pytest id is a part
  of the item's: a `pytest.param`, or a literal of a `parametrize` values list), else the one the test function
  writes, is newer;
- derived `fragment`: an import error of a unit that is one part of a run stored apart: a module stored without its
  package (a relative import with no parent, or one beyond the stored tree), a module that another unit of the same
  test item holds, a module of its own package that a client or server tree misses (`TARGET_TESTS`), a module
  without imports that misses a name (a body written without its import block), or a text holding several modules
  (more than one generated header);
- derived `test-supplied`: a missing top-level module `X`, or a name `N` a module `H` lacks, that the test supplies: a
  string of the test function (its parametrize cases, the module-level functions it calls, or a support module its
  test module imports from a `support` package) names it as a dotted path (`X.Base`, `H.N`, or with a colon), as an
  option value does; a format string there whose text starts the module's name builds it; or an input the test reads
  names it so: a file under `tests/data`,
  outside the expected outputs, whose file name or folder below the format folder is such a string (as a schema's
  `customBasePath` or a configuration file does), a case file in a folder beside the test module that a string of the
  module names, and a file beside such an input that the input names by file name (a configuration naming its map);
  and any failure raised in the test data (a file under `tests/data`, such as validator code the unit imports), or on
  a line of the unit that is a line of a string of the test or of an input it reads (a custom file header, a class
  decorator: the line the test wrote into the output);
- derived `excerpt`: a unit that does not parse, stored by a test that passes `transform=` (it keeps part of a run);
- an `[[exempt]]` line: `test` (`path::function`), optional `params` (a glob of the item's parameter id), `objects` (the
  failing objects it covers: `module:Name`, a module for an import failure, `<unit>` for a timeout or crash), `errors`
  (the exception classes of those failures: the same object failing with another class is not covered), optional
  `messages` (texts one of which the failure's message holds; required for `MESSAGE_ERRORS`, whose class alone says too
  little: the missing module, `No module named 'x'`, or the phase a timeout ran out in, `while building` or `while
  validating values`), `kind` and `reason`. `on-purpose` needs a `quote` of at least `QUOTE_WORDS` words found in one
  string of the test function or its parametrize cases (its docstring too), in its comments, in the test module's
  docstring, or in a stored text file of the unit (beside it or named by the item's `.refs` lines), never in the test's
  code; `legacy` names the `option` or `preset` that builds the unit; `bug` names an `issue`; `upstream` names the
  library `version`.

A unit that needs more time than the run gives (`--timeout`, else 60 s, 180 s for a unit drawing values) gets it from a
`[[timeout]]` line of the table: `test`, optional `params`, `seconds` (the measured need) and `reason`.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import dataclasses
import fnmatch
import json
import os
import queue
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import typing
from bisect import bisect_left
from collections import Counter
from functools import cache, partial
from itertools import takewhile
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, TypeVar

import msgspec
import pydantic
import pydantic_core
import tomllib
import typing_extensions
from hypothesis.errors import HypothesisException
from pydantic.dataclasses import is_pydantic_dataclass, rebuild_dataclass

from datamodel_code_generator.enums import DataModelType
from scripts import declared_changes
from scripts._behaviour_signature import model_types
from scripts._newest_preset_runs import PRESET_NAMES, preset_names
from scripts._source_model import SourceModule
from scripts._stored_module import drawn
from tests.units import split_label

ROOT = Path(__file__).resolve().parents[1]

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator
    from types import ModuleType

    from scripts._source_model import Binding

_T = TypeVar("_T")
_Class = TypeVar("_Class", bound=type)
SCRIPT = "scripts/check_stored_builds.py"
EXEMPTIONS = "scripts/stored_build_exemptions.toml"
TRIGGERS = (
    "uv.lock",
    SCRIPT,
    EXEMPTIONS,
    "scripts/_behaviour_signature.py",
    "scripts/_source_model.py",
    "scripts/_stored_module.py",
    "scripts/declared_changes.py",
    "tests/units.py",
)
"""Paths whose change builds every unit: the locked libraries decide each verdict, so do the check, its table and the
modules it judges with (the import of a unit, the reading of its source and its test, the draws, the `.refs` index)."""
OPTION_TABLE = "src/datamodel_code_generator/_option_table.py"
TEST_DATA = "tests/data/"
TARGET_TESTS = "tests/api_generation/"
"""The tests of the client and server targets: a stored tree of theirs is one package of a run stored apart."""
EXPECTED = declared_changes.EXPECTED
KINDS = {"on-purpose": "quote", "legacy": None, "bug": "issue", "upstream": "version"}
"""The kinds of an `[[exempt]]` line, with the key each needs besides `test`, `kind`, `objects`, `errors`, `reason`."""
KEYS = frozenset({
    "test",
    "params",
    "kind",
    "objects",
    "errors",
    "messages",
    "reason",
    "quote",
    "option",
    "preset",
    "issue",
    "version",
})
MESSAGE_ERRORS = frozenset({"ModuleNotFoundError", "Timeout"})
"""The errors an `[[exempt]]` line covers only with `messages`: any other missing module or phase is a new failure."""
TIMEOUT_KEYS = frozenset({"test", "params", "seconds", "reason"})
"""The keys of a `[[timeout]]` line: the test item, the seconds its units need and why."""
DERIVED = {
    "fragment": "one part of a run stored apart (a module without its package, or one another unit of the item holds)",
    "test-supplied": "imports a module the test supplies, or fails on text the test wrote (a line of its strings)",
    "excerpt": "a part of a run kept through transform=, not a whole module",
    "newer-target": "written for a newer Python than the one that checks it (its --target-python-version)",
}
UNEXEMPTED = "unexempted"
NOT_DRAWN = "not-drawn"
NOT_DRAWN_REASON = "draw budget spent, or no value drawn"
UNIT = "<unit>"
"""The object a timeout or a crash names: the unit as a whole."""
TIMEOUT = 60.0
VALUES_TIMEOUT = 180.0
DRAW_BUDGET = 20.0
"""Seconds one object's draws may take before it counts as not drawn."""
WORKERS = 8
VALUES_LIMIT = 500
"""The most changed units a `--base` run draws values for; above it the run builds them only (the nightly tier draws
values for every unit). Measured on a 14-core workstation: values cost about 0.4 s of one worker per unit on average
(the `--all --values` run of 11,658 units took 778 s at 8 workers, a build-only run of all of them 287 s at 4), so 500
units add under a minute at 4 workers there and about two minutes on a runner core half as fast."""
NAME_ERRORS = frozenset({"NameBoundTwice", "FieldHidesType"})
"""The errors of a wrong name that builds: `--all` fails on an `[[exempt]]` line for them that has nothing to cover."""
FIELD_KINDS = frozenset({"annassign", "annotation-only"})
"""The bindings whose annotation is that of a field in a class body, unlike a parameter's."""
NO_REBINDING = frozenset({"annotation-only", "augassign", "def", "del"})
"""The bindings `names_bound_twice` leaves out: those that bind nothing new, and functions (`@overload`)."""
MSGSPEC_IMPORT = re.compile(r"^\s*(?:import msgspec|from msgspec)\b", re.MULTILINE)
MISSING = re.compile(
    r"No module named '(?P<module>[^']+)'"
    r"|cannot import name '(?P<name>[^']+)' from '(?P<source>[^']+)' \(unknown location\)"
    r"|cannot import name '(?P<lacking>[^']+)' from '(?P<holder>[^']+)'"
)
"""The module an import error misses: by its name, or the package of a name it cannot import (unknown location: a
part stored apart; else a module that lacks the name, which the test supplies when it names the name in the module)."""
RELATIVE_IMPORT = re.compile(r"^\s*from \.", re.MULTILINE)
HEADER_LINE = "# generated by datamodel-codegen:"
"""The first line of the header the generator writes atop each module."""
HEADER = re.compile(rf"^{re.escape(HEADER_LINE)}", re.MULTILINE)
IMPORT_LINE = re.compile(r"^\s*(?:import|from)\s", re.MULTILINE)
BEYOND_TOP = "attempted relative import beyond top-level package"
TARGET_OPTION = "--target-python-version"
MODEL_OPTION = "--output-model-type"
MODEL_TYPES = frozenset(member.value for member in DataModelType)
TARGET_VERSION = re.compile(r"(?P<major>[1-9])\.(?P<minor>\d+)")
SUPPORT = "support"
"""The package of a test folder whose modules build a test's inputs (`tests/api_generation/support`)."""
VERSION = re.compile(r"\S+ \d+(?:\.\d+)+\S*")
ISSUE = re.compile(r"#?[1-9]\d*")
QUOTE_WORDS = 4
"""The fewest words of an on-purpose quote: a sentence of the test, not a word that any code holds."""
ALIAS_TYPES = tuple({
    typing_extensions.TypeAliasType,
    getattr(typing, "TypeAliasType", typing_extensions.TypeAliasType),
})
REJECTIONS = (pydantic.ValidationError, msgspec.ValidationError)
BUILD_ERRORS = (
    ArithmeticError,
    AssertionError,
    AttributeError,
    EOFError,
    HypothesisException,
    ImportError,
    LookupError,
    msgspec.MsgspecError,
    pydantic_core.SchemaError,
    re.error,
    NameError,
    OSError,
    RuntimeError,
    SyntaxError,
    TypeError,
    ValueError,
)
"""What building or drawing a stored module's objects raises: Pydantic's errors are TypeErrors, NameErrors and
ImportErrors. Any other exception ends the child, and the unit counts as a crash."""
WORKER_CODE = (
    "import sys; sys.path.insert(0, sys.argv[1]); from scripts.check_stored_builds import worker; "
    "sys.exit(worker(float(sys.argv[2])))"
)


def _alias_value(value: ast.expr | None) -> bool:
    """Return whether an assigned value is written as a type alias: `A[...]`, `A | B` or `TypeAliasType(...)`."""
    return (
        isinstance(value, ast.Subscript)
        or (isinstance(value, ast.BinOp) and isinstance(value.op, ast.BitOr))
        or (isinstance(value, ast.Call) and ast.unparse(value.func).endswith("TypeAliasType"))
    )


def alias_names(source: str) -> list[str]:
    """Return the module-level type aliases a module's source defines, in order.

    The forms: `type X = ...`, `X: TypeAlias = ...`, `X = TypeAliasType(...)`, and `X = A[...]` or `X = A | B`.
    `__all__` and a plain `X = Y` are no aliases.
    """
    model = SourceModule(source, "<module>")
    annotations = {id(item.target): item.node for item in model.annotations}
    names: list[str] = []
    for binding in (found for found in model.bindings(scope=model.module_scope) if not found.guard):
        value = binding.value
        statement = model.statement_at(binding.line)
        if binding.kind == "type-alias":
            names.append(binding.name)
        elif binding.kind == "annassign" and value is not None:
            if ast.unparse(annotations[id(binding.node)]).endswith("TypeAlias"):
                names.append(binding.name)
        elif binding.kind == "assign" and len(getattr(statement, "targets", ())) == 1 and _alias_value(value):
            names.append(binding.name)
    return [name for name in names if name != "__all__"]


def names_bound_twice(source: SourceModule) -> dict[str, list[str]]:
    """Return each name a module binds to two things (two definitions, or imports of two origins), with both places.

    A binding under a condition (`try`, `if`), an import written twice and the `__future__` import count for nothing.
    """
    found: dict[str, dict[object, str]] = {}
    for binding in source.bindings(scope=source.module_scope):
        origin = binding.origin or ""
        if not binding.guard and binding.kind not in NO_REBINDING and not origin.startswith("__future__."):
            place = f"{origin or binding.kind} on line {binding.line}"
            found.setdefault(binding.name, {}).setdefault(origin or binding.line, place)
    return {name: list(things.values()) for name, things in found.items() if len(things) > 1}


def hidden_types(source: SourceModule) -> dict[str, set[str]]:
    """Return, for each class, the names its annotations read that a field with a value binds in the class body.

    Pydantic looks a name up in the class first and finds the value: `date: Optional[date] = None` takes only None. The
    class's own name (Pydantic mostly finds the class), a name in a string (it may be a key) and the annotations of
    methods, which Pydantic does not read, count for nothing.
    """
    hidden: dict[str, set[str]] = {}
    for item in source.annotations:
        bound = None if item.target is None else source.binding_at(item.target)
        for reference in source.type_positions(item.node) if bound and bound.kind in FIELD_KINDS else ():
            scope, name = reference.scope, reference.name
            kinds = {binding.kind for binding in scope.bindings.get(reference.mangled, [])}
            if reference.annotation in {"deferred", "evaluated"} and "annassign" in kinds and name != scope.qualname:
                hidden.setdefault(scope.qualname, set()).add(name)
    return hidden


@dataclasses.dataclass(frozen=True)
class Failure:
    """One object of a unit the library refused: the stage, the object, the exception class and its first line."""

    stage: str
    where: str
    error: str
    message: str
    file: str = ""
    """Where the failure is raised: the innermost frame's file in the unit (`model.py`, `<package>/a.py`) or in the
    repository's tests (`tests/data/python/a.py`), or empty when no frame is in either."""
    line: int = 0


@dataclasses.dataclass
class Unit:
    """A stored Python output, the test items that compare it, and what the check found."""

    storage: str
    references: list[declared_changes.Reference]
    values: bool
    timeout: float = TIMEOUT
    """The seconds the unit may take: the run's, or more where a `[[timeout]]` line names its test item."""
    msgspec: bool = False
    """Whether a test item records msgspec output for the unit (`--output-model-type msgspec.Struct`)."""
    failures: list[Failure] = dataclasses.field(default_factory=list)
    not_drawn: list[str] = dataclasses.field(default_factory=list)
    verdicts: list[tuple[str, str]] = dataclasses.field(default_factory=list)
    """The kind and the reason of each failure, in order."""
    done: bool = False
    """Whether a worker returned the unit's result (a unit no worker returned fails as a whole)."""


def _first_line(exc: BaseException) -> str:
    lines = str(exc).strip().splitlines()
    return (lines[0] if lines else "")[:300].replace("\t", " ")


def _module_name(file: str, root: Path) -> str | None:
    """Return the dotted name of a frame's file in the unit (none for a frozen module, `<frozen importlib...>`)."""
    path = Path(file)
    if not path.is_absolute() or not (path := path.resolve()).is_relative_to(root):
        return None
    parts = list(path.relative_to(root).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _raised_at(frames: list[tuple[str, int]], root: Path) -> tuple[str, int]:
    tests = ROOT / "tests"
    for file, line in reversed(frames):
        path = Path(file).resolve()
        for top, base in ((root, root), (tests, ROOT)):
            if path.is_relative_to(top):
                return path.relative_to(base).as_posix(), line
    return "", 0


def _attempt(
    stage: str, where: str, build: Callable[[], _T], root: Path, *, by_module: bool = False
) -> tuple[_T | None, Failure | None]:
    """Run one build step; a refusal names the object, or (`by_module`) the unit's module the failure starts in."""
    try:
        return build(), None
    except BUILD_ERRORS as exc:
        frames = [(frame.filename, frame.lineno or 0) for frame in traceback.extract_tb(exc.__traceback__)]
        frames += [(exc.filename, exc.lineno or 0)] if isinstance(exc, SyntaxError) and exc.filename else []
        if by_module:
            where = next((name for file, _ in reversed(frames) if (name := _module_name(file, root))), where)
        return None, Failure(stage, where, type(exc).__name__, _first_line(exc), *_raised_at(frames, root))


def _names(node: ast.AST, loaded: dict[int, str]) -> set[str]:
    """Return the names an expression or a class body uses, also inside string forward references.

    `loaded` maps the id of each name node of the module to its name (`_loaded`).
    """
    found: set[str] = set()
    for child in ast.walk(node):
        if id(child) in loaded:
            found.add(loaded[id(child)])
        elif isinstance(child, ast.Attribute):
            found.add(child.attr)
        elif isinstance(child, ast.Constant) and isinstance(child.value, str):
            found.update(re.findall(r"[A-Za-z_]\w*", child.value))
    return found


def _loaded(model: SourceModule) -> dict[int, str]:
    return {id(reference.node): reference.name for reference in model.references}


def _is_struct(value: object) -> bool:
    return isinstance(value, type) and issubclass(value, msgspec.Struct)


def _is_pydantic(value: object) -> bool:
    return isinstance(value, type) and (issubclass(value, pydantic.BaseModel) or is_pydantic_dataclass(value))


def _is_msgspec(value: object, modules: set[str]) -> bool:
    """Return whether an alias's member is msgspec's: a Struct, a `Meta` constraint, or an alias of a msgspec module."""
    return (
        _is_struct(value)
        or isinstance(value, msgspec.Meta)
        or (isinstance(value, ALIAS_TYPES) and getattr(value, "__module__", None) in modules)
    )


def _is_adapted(value: object) -> bool:
    return isinstance(value, type) and (dataclasses.is_dataclass(value) or typing_extensions.is_typeddict(value))


def _members(value: object, namespace: dict[str, object], seen: set[int]) -> Iterator[object]:
    if isinstance(value, typing.ForwardRef):
        value = value.__forward_arg__
    if isinstance(value, str):
        value = namespace.get(value)
    if id(value) in seen:
        return
    seen.add(id(value))
    if isinstance(value, ALIAS_TYPES):
        yield from _members(value.__value__, namespace, seen)
    yield value
    for argument in typing.get_args(value):
        yield from _members(argument, namespace, seen)


def _resolved(value: _T, namespace: dict[str, object]) -> _T:
    """Return an alias with the forward references inside it evaluated in its module; an unresolvable one stays.

    An alias whose whole value is a string stays as written: no library takes a string for a type.
    """
    if isinstance(value, str):
        return value
    holder = type("Alias", (), {"__annotations__": {"value": value}})
    with contextlib.suppress(Exception):
        return typing.get_type_hints(holder, globalns=namespace, include_extras=True)["value"]
    return value


def _uses(models: dict[str, SourceModule]) -> dict[str, set[str]]:
    """Return the names each class (`module:Name`) and each module-level name of a unit reaches, transitively."""
    direct: dict[str, set[str]] = {}
    for module, model in models.items():
        loaded = _loaded(model)
        for binding in (found for found in model.bindings(scope=model.module_scope) if not found.guard):
            statement = model.statement_at(binding.line)
            if binding.kind == "class":
                direct[f"{module}:{binding.name}"] = _names(binding.node, loaded)
            elif binding.kind == "type-alias" and (value := getattr(statement, "value", None)) is not None:
                direct.setdefault(binding.name, set()).update(_names(value, loaded))
            elif binding.kind in {"assign", "annassign"} and binding.value is not None:
                direct.setdefault(binding.name, set()).update(_names(binding.value, loaded))
    reached: dict[str, set[str]] = {}
    for key, names in direct.items():
        seen, pending = set(names), list(names)
        while pending:
            for name in direct.get(pending.pop(), set()) - seen:
                seen.add(name)
                pending.append(name)
        reached[key] = seen
    return reached


def _config(cls: type) -> dict[str, object]:
    config = cls.model_config if issubclass(cls, pydantic.BaseModel) else getattr(cls, "__pydantic_config__", {})
    return {"regex_engine": config["regex_engine"]} if config.get("regex_engine") else {}


def _complete(rebuild: Callable[[], object], cls: _Class) -> _Class:
    rebuild()
    return cls


def _checked(validate: Callable[[object], object], value: object) -> bool:
    with contextlib.suppress(*REJECTIONS):
        validate(value)
    return True


def _adapted(target: type) -> Callable[[object], object]:
    adapter: pydantic.TypeAdapter[object] = pydantic.TypeAdapter(target)
    adapter.rebuild(raise_errors=True)
    return adapter.validate_python


def _held(target: type, config: dict[str, object]) -> Callable[[object], object]:
    holder = pydantic.create_model("Holder", __config__=pydantic.ConfigDict(**config), value=(target, ...))
    _complete(holder.model_rebuild, holder)
    return lambda value: holder.model_validate({"value": value})


def _converter(target: object) -> Callable[[object], object]:
    return lambda value: msgspec.convert(value, type=target)


@dataclasses.dataclass
class _Built:
    """An object of a unit that built: how to validate a value with it, and what to draw values for."""

    where: str
    validate: Callable[[object], object]
    target: type
    output_model_type: str


class _Probe:
    """Build one materialized unit in this (forked) process and collect every refusal."""

    def __init__(self, root: Path, *, msgspec: bool) -> None:
        self.root = root = root.resolve()
        self.msgspec = msgspec
        self.target = (
            root / "model.py" if (root / "model.py").is_file() else next(p for p in root.iterdir() if p.is_dir())
        )
        self.failures: list[Failure] = []
        self.built: list[_Built] = []
        self.not_drawn: list[str] = []
        self.hidden: dict[str, set[str]] = {}
        """What `hidden_types` finds in each class of the unit (`module:Name`), wrong where the class is Pydantic's."""
        self.counts: Counter[str] = Counter()

    def run(self, mark: Callable[[str], None], *, values: bool, budget: float) -> dict[str, object]:
        mark("building")
        self.check_names()
        classes, failure = _attempt(
            "import", self.target.stem, partial(model_types, self.target), self.root, by_module=True
        )
        if failure is not None or classes is None:
            self.failures += [failure] if failure else []
        else:
            modules = [
                module
                for module in list(sys.modules.values())
                if (file := getattr(module, "__file__", None)) and _module_name(file, self.root) is not None
            ]
            self.counts["modules"] = len(modules)
            self.build_classes(classes)
            self.build_aliases(modules, classes)
            if values:
                mark("validating values")
                self.draw(budget)
        return {
            "failures": [dataclasses.asdict(failure) for failure in self.failures],
            "not_drawn": self.not_drawn,
            "counts": dict(self.counts),
        }

    def check_names(self) -> None:
        """Read the names of each module and report those bound twice; the import reports a text that does not parse.

        A text of several modules is no module: each may bind a name.
        """
        for path in sorted(self.root.rglob("*.py")):
            module, text = str(_module_name(str(path), self.root)), path.read_text(encoding="utf-8")
            if len(HEADER.findall(text)) > 1:
                continue
            with contextlib.suppress(SyntaxError, ValueError):
                source = SourceModule(text, path.name, module)
                self.hidden |= {f"{module}:{name}": names for name, names in hidden_types(source).items()}
                for name, places in names_bound_twice(source).items():
                    message = f"the last of these takes the name: {', '.join(places)}"
                    self.failures.append(Failure("names", f"{module}:{name}", "NameBoundTwice", message))

    def add(self, stage: str, where: str, *builds: Callable[[], _T]) -> _T | None:
        refusals: list[Failure] = []
        for build in builds:
            built, failure = _attempt(stage, where, build, self.root)
            if failure is None:
                self.counts[stage] += 1
                self.counts["retried"] += len(refusals)
                return built
            refusals.append(failure)
        self.failures.append(refusals[0])
        return None

    @staticmethod
    def adapters(target: type, config: dict[str, object]) -> list[Callable[[], Callable[[object], object]]]:
        return [partial(_adapted, target), *([partial(_held, target, config)] if config else [])]

    def build_classes(self, classes: dict[str, type]) -> None:
        for where, cls in sorted(classes.items()):
            if (names := self.hidden.get(where)) and _is_pydantic(cls):
                message = f"an annotation reads the value of a field, not the type: {', '.join(sorted(names))}"
                self.failures.append(Failure("names", where, "FieldHidesType", message))
            if issubclass(cls, pydantic.BaseModel):
                if self.add("model", where, partial(_complete, cls.model_rebuild, cls)) is not None:
                    self.built.append(_Built(where, cls.model_validate, cls, "pydantic_v2.BaseModel"))
            elif is_pydantic_dataclass(cls):
                if self.add("model", where, partial(_complete, partial(rebuild_dataclass, cls), cls)) is not None:
                    self.built.append(
                        _Built(where, pydantic.TypeAdapter(cls).validate_python, cls, "pydantic_v2.BaseModel")
                    )
            elif _is_struct(cls):
                if self.add("model", where, partial(msgspec.json.Decoder, cls)) is not None:
                    self.built.append(_Built(where, _converter(cls), cls, "msgspec.Struct"))
            elif _is_adapted(cls):
                validate = self.add("adapter", where, *self.adapters(cls, {"arbitrary_types_allowed": True}))
                if validate is not None:
                    self.built.append(_Built(where, validate, cls, "pydantic_v2.BaseModel"))

    def build_aliases(self, modules: list[ModuleType], classes: dict[str, type]) -> None:
        sources = {module.__name__: Path(str(module.__file__)).read_text(encoding="utf-8") for module in modules}
        msgspec_modules = {name for name, text in sources.items() if MSGSPEC_IMPORT.search(text)}
        uses = _uses({name: SourceModule(text, name) for name, text in sources.items()})
        for module in sorted(modules, key=lambda module: module.__name__):
            namespace = vars(module)
            for name in alias_names(sources[module.__name__]):
                where, value = f"{module.__name__}:{name}", namespace[name]
                members = list(_members(value, namespace, set()))
                package = module.__name__.rpartition(".")[0] or module.__name__
                library = (
                    "msgspec"
                    if any(_is_msgspec(member, msgspec_modules) for member in members)
                    else "pydantic"
                    if any(map(_is_pydantic, members)) or any(map(_is_adapted, members))
                    else "msgspec"
                    if self.msgspec
                    or any(name == package or name.startswith(f"{package}.") for name in msgspec_modules)
                    else "pydantic"
                )
                target = _resolved(value, namespace)
                if library == "msgspec":
                    if self.add("alias", where, partial(msgspec.json.Decoder, target)) is not None:
                        self.built.append(_Built(where, _converter(target), target, "msgspec.Struct"))
                    continue
                config: dict[str, object] = {"arbitrary_types_allowed": True, "regex_engine": "python-re"}
                for key, cls in classes.items():
                    if _is_pydantic(cls) and name in uses.get(key, set()):
                        config |= _config(cls)
                if (validate := self.add("alias", where, *self.adapters(target, config))) is not None:
                    self.built.append(_Built(where, validate, target, "pydantic_v2.BaseModel"))

    def draw(self, budget: float) -> None:
        """Validate values drawn from each built object's schema.

        Each object draws in a forked child killed at the end of its draw budget, so no exception is raised into the
        middle of other code (a lock taken and never released). An object out of its draw budget, or with no value
        drawn (no JSON Schema, or a schema nothing is drawn from), is not drawn; a draw that crashes fails the unit.
        """
        for built in self.built:
            values, failure = _forked(partial(_drawn, built), budget, own_group=False)
            if failure is not None and failure.stage == "crash":
                self.failures.append(failure)
                return
            if not isinstance(values, list) or not values:
                self.not_drawn.append(built.where)
                continue
            for value in values:
                if self.add("value", built.where, partial(_checked, built.validate, value)) is None:
                    break


def _drawn(built: _Built, _mark: Callable[[str], None]) -> list[object]:
    return drawn(built.target, built.output_model_type)


def _reap(pid: int, deadline: float, *, group: bool) -> tuple[bool, int]:
    """Wait for a child until the deadline, then kill it (its process group when `group`); return (killed, status)."""
    while (done := os.waitpid(pid, os.WNOHANG))[0] == 0:
        if time.monotonic() >= deadline:
            (os.killpg if group else os.kill)(pid, signal.SIGKILL)
            return True, os.waitpid(pid, 0)[1]
        time.sleep(0.005)
    return False, done[1]


def _forked(
    run: Callable[[Callable[[str], None]], object], timeout: float, *, own_group: bool = True
) -> tuple[object, Failure | None]:
    """Return what `run` returns in a forked child (as JSON), or a failure of the unit when the child crashed or hung.

    `run` gets a function that names the phase the child enters (one line on the pipe before the result); a timeout
    says the last phase named (`over 60 s while building`).

    One deadline bounds the child's whole life: a child still running at the deadline is killed, also one that wrote
    its result and then does not end (an exit hook that blocks), whose result still counts. The child never returns
    into the caller's frames, not even when `run` raises.

    The child leads its own process group (`own_group`), and the kill at the deadline reaches the whole group, so a
    child that `run` forks in turn without a group of its own (the draw of one object) dies with it.
    """
    read, write = os.pipe()
    sys.stdout.flush()
    if (pid := os.fork()) == 0:
        status = 1
        try:
            if own_group:
                os.setpgid(0, 0)
            os.close(read)
            with os.fdopen(write, "w", encoding="utf-8") as handle:

                def mark(phase: str) -> None:
                    handle.write(f"{phase}\n")
                    handle.flush()

                json.dump(run(mark), handle)
            status = 0
        finally:
            os._exit(status)
    os.close(write)
    chunks: list[bytes] = []
    deadline = time.monotonic() + timeout
    while (remaining := deadline - time.monotonic()) > 0 and select.select([read], [], [], remaining)[0]:
        if not (chunk := os.read(read, 1 << 16)):
            break
        chunks.append(chunk)
    os.close(read)
    killed, status = _reap(pid, deadline, group=own_group)
    *phases, text = b"".join(chunks).split(b"\n")
    try:
        result = json.loads(text)
    except ValueError:
        if killed:
            phase = f" while {phases[-1].decode()}" if phases else ""
            return None, Failure("timeout", UNIT, "Timeout", f"over {timeout:g} s{phase}")
        return None, Failure("crash", UNIT, "Crash", f"the child ended without a result (wait status {status})")
    return result, None


def _build(root: Path, mark: Callable[[str], None], *, values: bool, msgspec: bool, budget: float) -> dict[str, object]:
    """Build a unit in this forked child, its output silenced, naming each phase it enters through `mark`."""
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 1)
    os.dup2(devnull, 2)
    os.close(devnull)
    os.chdir(root)
    return _Probe(root, msgspec=msgspec).run(mark, values=values, budget=budget)


def worker(budget: float) -> int:
    r"""Build each unit a line of stdin names (`<directory>\\t<1 with values>\\t<seconds>\\t<1 for msgspec output>`).

    Write a JSON line for each.
    """
    sys.dont_write_bytecode = True
    for line in sys.stdin:
        directory, values, timeout, msgspec = line.rstrip("\n").split("\t")
        build = partial(_build, Path(directory), values=values == "1", msgspec=msgspec == "1", budget=budget)
        result, failure = _forked(build, float(timeout))
        result = {"failures": [dataclasses.asdict(failure)]} if failure is not None else result
        sys.stdout.write(json.dumps(result) + "\n")
        sys.stdout.flush()
    return 0


def _package_name(storage: str) -> str:
    """Return the name a stored tree is imported by: its folder name, the part after its last dot, or `pkg`."""
    name = PurePosixPath(split_label(storage)[0]).name
    for candidate in (name, name.rpartition(".")[2]):
        if candidate.isidentifier() and candidate not in sys.stdlib_module_names and candidate not in sys.modules:
            return candidate
    return "pkg"


def _part_name(storage: str) -> str:
    path, pattern = split_label(storage)
    return PurePosixPath(path).stem.rpartition(".")[2] if pattern is None else _package_name(storage)


def _materialize(side: declared_changes.Side, storage: str, target: Path) -> None:
    path, pattern = split_label(storage)
    target.mkdir(parents=True)
    if pattern is None:
        (target / "model.py").write_bytes(side.read(f"{EXPECTED}{path}"))
        return
    name = _package_name(storage)
    for relative, file in side.members(storage):
        if relative.endswith(".py"):
            (target / name / relative).parent.mkdir(parents=True, exist_ok=True)
            (target / name / relative).write_bytes(side.read(file))


def _next(tasks: queue.SimpleQueue[tuple[Unit, Path]]) -> tuple[Unit, Path] | None:
    try:
        return tasks.get_nowait()
    except queue.Empty:
        return None


def _drive(tasks: queue.SimpleQueue[tuple[Unit, Path]], budget: float) -> None:
    """Hand units to one worker process until none is left, or until the worker dies.

    The worker runs isolated (no `PYTHON*` variable, user site or current folder) with a fixed hash seed, so a verdict
    that depends on the order of a set (msgspec's check of the Structs of a union) is the same in every run. A worker
    that dies fails the unit it was building; the units it would have taken go to the other workers, and a
    unit no worker took fails as a whole after the run (`run_units`).
    """
    command = [sys.executable, "-s", "-P", "-c", WORKER_CODE, str(ROOT), str(budget)]
    env = {key: value for key, value in os.environ.items() if not key.startswith("PYTHON")} | {"PYTHONHASHSEED": "0"}
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8", env=env
    ) as proc:
        assert proc.stdin is not None
        assert proc.stdout is not None
        while (task := _next(tasks)) is not None:
            unit, directory = task
            try:
                proc.stdin.write(f"{directory}\t{int(unit.values)}\t{unit.timeout}\t{int(unit.msgspec)}\n")
                proc.stdin.flush()
                result = json.loads(proc.stdout.readline())
            except (OSError, ValueError):
                proc.kill()
                message = f"the worker building the unit ended (exit status {proc.wait()})"
                unit.failures, unit.done = [Failure("crash", UNIT, "WorkerCrash", message)], True
                break
            unit.failures = [Failure(**failure) for failure in result["failures"]]
            unit.not_drawn, unit.done = result.get("not_drawn", []), True
        with contextlib.suppress(OSError):
            proc.stdin.close()


def run_units(side: declared_changes.Side, units: list[Unit], *, workers: int, budget: float) -> None:
    """Build every unit, each in its own forked child, with `workers` workers."""
    scratch = Path(tempfile.mkdtemp(prefix="stored-builds-"))
    try:
        tasks: queue.SimpleQueue[tuple[Unit, Path]] = queue.SimpleQueue()
        for index, unit in enumerate(units):
            _materialize(side, unit.storage, scratch / str(index))
            tasks.put((unit, scratch / str(index)))
        threads = [threading.Thread(target=_drive, args=(tasks, budget)) for _ in range(min(workers, len(units)))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    for unit in units:
        if not unit.done:
            unit.failures = [Failure("crash", UNIT, "NotRun", "no worker was left to build the unit")]


def _blob(repo: Path, rev: str | None, path: str) -> str | None:
    command = [
        "git",
        "-C",
        str(repo),
        *(["rev-parse", "-q", "--verify", f"{rev}:{path}"] if rev else ["hash-object", path]),
    ]
    if rev is None and not (repo / path).is_file():
        return None
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    return completed.stdout.strip() or None


def select_units(repo: Path, base: str | None, *, values: bool) -> tuple[declared_changes.Side, list[Unit]]:
    head = declared_changes.Side(repo, None)
    found: dict[str, list[declared_changes.Reference]] = {}
    for reference, lines in head.references.items():
        for *_, storage in lines:
            found.setdefault(storage, []).append(reference)
    modules = {storage: references for storage, references in sorted(found.items()) if _holds_modules(head, storage)}
    if base is None:
        return head, [Unit(storage, references, values) for storage, references in modules.items()]
    merge_base = declared_changes.git(repo, "merge-base", base, "HEAD").decode().strip()
    old = declared_changes.Side(repo, merge_base)
    changed = {storage for storage in modules if old.digest(storage) != head.digest(storage)}
    everything = any(_blob(repo, merge_base, path) != _blob(repo, None, path) for path in TRIGGERS)
    return head, [
        Unit(storage, references, values and storage in changed)
        for storage, references in modules.items()
        if everything or storage in changed
    ]


def _holds_modules(side: declared_changes.Side, storage: str) -> bool:
    """Return whether a unit holds Python modules.

    A unit does when it is a `.py` file, a tree with one, or a file stored under another suffix (`.txt`, none) whose
    text is a generated module (it starts with the generator's header and parses).
    """
    path, pattern = split_label(storage)
    if pattern is not None:
        return any(relative.endswith(".py") for relative, _ in side.members(storage))
    file = f"{EXPECTED}{path}"
    return file in side.files and (path.endswith(".py") or _generated_module(side.text(file) or ""))


def _generated_module(text: str) -> bool:
    if not text.startswith(HEADER_LINE):
        return False
    try:
        ast.parse(text)
    except (SyntaxError, ValueError):
        return False
    return True


@dataclasses.dataclass(frozen=True)
class _TestText:
    """What a test function says: its source with decorators and the module-level cases they name, its strings."""

    source: str
    strings: tuple[str, ...]
    docstring: str
    formats: tuple[re.Pattern[str], ...]
    """The format strings that start with text, as patterns of the names they build."""
    cases: dict[str, tuple[str, ...]] = dataclasses.field(default_factory=dict)
    """The strings of each parametrize case, by its pytest id, and of the test function's own body (`""`)."""
    support: tuple[str, ...] = ()
    """The support modules the test's module imports (`SUPPORT`), as paths."""
    comments: str = ""
    """The comments of the test function and its cases, joined."""

    @property
    def lines(self) -> set[str]:
        return {line.strip() for string in self.strings for line in string.splitlines()}


def _strings(nodes: list[ast.AST]) -> list[str]:
    return [
        child.value
        for node in nodes
        for child in ast.walk(node)
        if isinstance(child, ast.Constant) and isinstance(child.value, str)
    ]


def _failing_call(node: ast.AST) -> bool:
    """Return whether `node` is a call that expects a failing exit (`expected_exit=Exit.ERROR`): it stores no output."""
    return isinstance(node, ast.Call) and any(
        keyword.arg == "expected_exit" and not (isinstance(keyword.value, ast.Attribute) and keyword.value.attr == "OK")
        for keyword in node.keywords
    )


def _written_strings(nodes: list[ast.AST]) -> list[str]:
    """Return the strings of `nodes` that no comparison reads and no failing call passes.

    `"msgspec.Struct" in extra_args` reads one; a call with `expected_exit=Exit.ERROR` writes no stored output.
    """
    skipped = {
        id(child) for node in nodes for call in ast.walk(node) if _failing_call(call) for child in ast.walk(call)
    } | {
        id(operand)
        for node in nodes
        for child in ast.walk(node)
        if isinstance(child, ast.Compare)
        for operand in (child.left, *child.comparators)
    }
    return [
        child.value
        for node in nodes
        for child in ast.walk(node)
        if isinstance(child, ast.Constant) and isinstance(child.value, str) and id(child) not in skipped
    ]


def _formats(nodes: list[ast.AST]) -> tuple[re.Pattern[str], ...]:
    return tuple(
        re.compile(
            "".join(re.escape(str(part.value)) if isinstance(part, ast.Constant) else r"\w+" for part in child.values)
        )
        for node in nodes
        for child in ast.walk(node)
        if isinstance(child, ast.JoinedStr)
        and child.values
        and isinstance(start := child.values[0], ast.Constant)
        and re.match(r"\w\w", str(start.value))
    )


def _versions(strings: Iterable[str]) -> tuple[tuple[int, int], ...]:
    return tuple(
        (int(found["major"]), int(found["minor"])) for text in strings if (found := TARGET_VERSION.fullmatch(text))
    )


def _case_id(values: list[ast.expr], given: ast.expr | None) -> str | None:
    """Return the id pytest gives a case: its given string, else each value's `str()` joined by `-`.

    pytest names a string, number, bool or None by its `str()`; any other value gets `<argname><index>`, which this
    does not rebuild (None).
    """
    if given is not None:
        return given.value if isinstance(given, ast.Constant) and isinstance(given.value, str) else None
    parts = [
        str(value.value)
        for value in values
        if isinstance(value, ast.Constant) and isinstance(value.value, str | int | float | None)
    ]
    return "-".join(parts) if values and len(parts) == len(values) else None


def _keyword(call: ast.Call, name: str) -> ast.expr | None:
    return next((word.value for word in call.keywords if word.arg == name), None)


def _cases(
    call: ast.Call, lists: dict[str, ast.expr], loaded: dict[int, str]
) -> list[tuple[str | None, list[ast.expr]]]:
    """Return the id and the values of each case a call writes.

    A `pytest.param(*values, id=...)` is one case. A `parametrize(names, values, ids=...)` call adds each literal of
    its values list (or of the module-level list its name binds), unpacked when it names several arguments, named by
    the string `ids` gives it; a `pytest.param` in such a list is read as its own call.
    """
    if not isinstance(call.func, ast.Attribute) or call.func.attr not in {"param", "parametrize"}:
        return []
    if call.func.attr == "param":
        return [(_case_id(call.args, _keyword(call, "id")), call.args)]
    names, values = [*call.args, None, None][:2]
    values = lists.get(name, values) if (name := loaded.get(id(values))) else values
    several = isinstance(names, ast.List | ast.Tuple) or (isinstance(names, ast.Constant) and "," in str(names.value))
    given = ids.elts if isinstance(ids := _keyword(call, "ids"), ast.List | ast.Tuple) else []
    cases = [
        ([*case.elts] if several and isinstance(case, ast.List | ast.Tuple) else [case], index)
        for index, case in enumerate(values.elts if isinstance(values, ast.List | ast.Tuple) else [])
        if not isinstance(case, ast.Call)
    ]
    return [(_case_id(parts, given[index] if index < len(given) else None), parts) for parts, index in cases]


def _model_types(strings: Iterable[str]) -> tuple[str, ...]:
    return tuple(text for text in strings if text in MODEL_TYPES)


def _case_strings(
    node: ast.stmt, cases: list[ast.stmt], lists: dict[str, ast.expr], loaded: dict[int, str]
) -> dict[str, tuple[str, ...]]:
    """Return the strings of each parametrize case (by its pytest id) and of the function's own body (`""`).

    `lists` maps each name a case statement assigns to its value, and `loaded` each name node of the module to its name.
    """
    found = {"": tuple(_written_strings([*getattr(node, "body", [])]))}
    for statement in [*getattr(node, "decorator_list", []), *cases]:
        for child in ast.walk(statement):
            found.update(
                (case, tuple(_written_strings([*values])))
                for case, values in (_cases(child, lists, loaded) if isinstance(child, ast.Call) else [])
                if case is not None
            )
    return found


def _written(
    text: _TestText | None, option: str, param: str, read: Callable[[Iterable[str]], tuple[_T, ...]]
) -> tuple[_T, ...]:
    """Return what a test item writes for an option the test passes, as `read` finds it in strings.

    That is what its parametrize cases write (each case whose id is a `-`-separated part of the item's parameter id:
    stacked parametrizations join theirs so), else what the test function writes; nothing where the test does not
    pass the option.
    """
    if text is None or option not in text.strings:
        return ()
    cased = read(
        string for case, strings in text.cases.items() if case and f"-{case}-" in f"-{param}-" for string in strings
    )
    return cased or read(text.cases.get("", ()))


@dataclasses.dataclass(frozen=True)
class _TestModule:
    """A test module read once for all its test functions: its lines, model, docstring and module-level statements."""

    lines: list[str]
    model: SourceModule
    loaded: dict[int, str]
    defs: dict[str, Binding]
    """The first `def` binding of each name, in any scope (a test method too)."""
    statements: list[tuple[Binding, ast.stmt, frozenset[str]]]
    """Each module-level binding outside a guard, its statement and the names an assignment's statement loads."""
    docstring: str
    support: tuple[str, ...]
    strings: frozenset[str]
    """Every string of the module: the names of its case folders are among them."""


@cache
def _test_module(repo: Path, path: str) -> _TestModule | None:
    if not (file := repo / path).is_file():
        return None
    text = file.read_text(encoding="utf-8")
    model = SourceModule(text, path)
    loaded = _loaded(model)
    defs: dict[str, Binding] = {}
    for binding in model.bindings():
        if binding.kind == "def":
            defs.setdefault(binding.name, binding)
    statements: list[tuple[Binding, ast.stmt, frozenset[str]]] = []
    support: set[str] = set()
    for binding in model.bindings(scope=model.module_scope):
        if binding.origin and SUPPORT in (parts := binding.origin.split("."))[:-2] and parts[0] == "tests":
            support.add("/".join(parts[: parts.index(SUPPORT) + 2]) + ".py")
        if (statement := model.statement_at(binding.line)) is None or binding.guard:
            continue
        names = frozenset(
            loaded[id(child)]
            for child in (ast.walk(statement) if binding.kind in {"assign", "annassign"} else ())
            if id(child) in loaded
        )
        statements.append((binding, statement, names))
    return _TestModule(
        text.splitlines(keepends=True),
        model,
        loaded,
        defs,
        statements,
        ast.get_docstring(model.tree) or "",
        tuple(sorted(support)),
        frozenset(_strings([model.tree])),
    )


@cache
def _test_text(repo: Path, test: str) -> _TestText | None:
    path, _, function = test.partition("::")
    if (module := _test_module(repo, path)) is None:
        return None
    model, loaded = module.model, module.loaded
    definition = module.defs.get(function.rpartition("::")[2])
    if definition is None or (node := model.statement_at(definition.line)) is None:
        return None
    used = {name for decorator in getattr(node, "decorator_list", []) for name in _names(decorator, loaded)}
    called = _names(node, loaded) - {definition.name}
    chosen = [
        (binding, statement)
        for binding, statement, names in module.statements
        if used & names or (binding.kind == "def" and binding.name in called)
    ]
    cases = list(dict.fromkeys(statement for _, statement in chosen))
    lists = {
        binding.name: value
        for binding, _ in chosen
        if binding.kind == "assign" and (value := binding.value) is not None
    }
    extents = [model.extent(statement) for statement in [node, *cases]]
    strings = _strings([node, *cases])
    comments = model.comments
    return _TestText(
        "\n".join("".join(module.lines[line - 1] for line in lines) for lines in extents),
        tuple(strings),
        module.docstring,
        _formats([node, *cases]),
        _case_strings(node, cases, lists, loaded),
        module.support,
        " ".join(comments[line].lstrip("#") for lines in extents for line in lines if line in comments),
    )


@cache
def _support_text(repo: Path, path: str) -> _TestText | None:
    if not (file := repo / path).is_file():
        return None
    tree = ast.parse(file.read_text(encoding="utf-8"))
    return _TestText("", tuple(_strings([tree])), "", _formats([tree]))


@cache
def _inputs(repo: Path) -> dict[str, list[Path]]:
    """Return the test input files under `tests/data` (outside the expected outputs) by their name and folder names.

    The folders of the input formats (`tests/data/openapi`) are left out: a test names them as an option value.
    """
    data, found = repo / "tests" / "data", {}
    for folder, folders, files in os.walk(data):
        folders[:] = sorted(name for name in folders if Path(folder, name) != data / "expected")
        for file in files:
            path = Path(folder, file)
            for name in {file, *path.relative_to(data).parts[1:-1]}:
                found.setdefault(name, []).append(path)
    return found


FILE_NAME = re.compile(r"[\w.-]+\.\w+")
"""A file name an input names (`base_class_map.json`): an input beside it that it reads."""


@cache
def _case_files(repo: Path, path: str) -> tuple[Path, ...]:
    strings = module.strings if (module := _test_module(repo, path)) else frozenset()
    folders = {found for text in strings if text.isidentifier() and (found := (repo / path).parent / text).is_dir()}
    files = (file for folder in folders for file in folder.rglob("*") if file.suffix not in {".py", ".pyc"})
    return tuple(sorted(file for file in files if file.is_file()))


@cache
def _read(inputs: tuple[Path, ...]) -> list[Path]:
    found, pending = dict.fromkeys(inputs), list(inputs)
    while pending:
        path = pending.pop()
        for name in FILE_NAME.findall(_input_text(path)):
            if (beside := path.parent / name) not in found and beside.is_file():
                found[beside] = None
                pending.append(beside)
    return list(found)


@cache
def _input_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _listed(entry: dict[str, object], key: str) -> list[object]:
    value = entry.get(key, [])
    return value if isinstance(value, list) else []


def _flat(text: str) -> str:
    return " ".join(text.split())


def _seconds(entry: dict[str, object]) -> float:
    """Return the seconds a `[[timeout]]` line gives (0 when it gives no positive number)."""
    seconds = entry.get("seconds")
    return float(seconds) if isinstance(seconds, int | float) and not isinstance(seconds, bool) and seconds > 0 else 0


def _names_item(entry: dict[str, object], unit: Unit) -> bool:
    """Return whether a table line names a test item of the unit (its `test` and its `params` glob)."""
    return any(
        reference.test == entry.get("test") and fnmatch.fnmatchcase(reference.param, str(entry.get("params", "*")))
        for reference in unit.references
    )


class Judge:
    """Give each failure its verdict: a derived exemption, a line of the table, or unexempted."""

    def __init__(self, repo: Path, side: declared_changes.Side) -> None:
        self.repo, self.side = repo, side
        self.items: dict[tuple[str, str, str], set[str]] = {}
        for reference, lines in side.references.items():
            self.items.setdefault((reference.sidecar, reference.function, reference.param), set()).update(
                storage for *_, storage in lines
            )
        self.entries, self.timeouts, self.problems = self.read_table()
        self.covered: set[tuple[int, str]] = set()
        """The number of each `[[exempt]]` line that covered a failure, with the object it covered."""

    def read_table(self) -> tuple[list[dict[str, object]], list[dict[str, object]], list[str]]:
        path = self.repo / EXEMPTIONS
        table = tomllib.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        entries, timeouts = table.get("exempt", []), table.get("timeout", [])
        problems = [
            f"{EXEMPTIONS} [[exempt]] #{index}: {problem}"
            for index, entry in enumerate(entries, 1)
            for problem in self.entry_problems(entry)
        ]
        problems += [
            f"{EXEMPTIONS} [[timeout]] #{index}: {problem}"
            for index, entry in enumerate(timeouts, 1)
            for problem in self.timeout_problems(entry)
        ]
        return entries, timeouts, problems

    def timeout_problems(self, entry: dict[str, object]) -> list[str]:
        problems = [f"unknown key {key!r}" for key in sorted(set(entry) - TIMEOUT_KEYS)]
        problems += [f"needs {key!r}" for key in ("test", "seconds", "reason") if not entry.get(key)]
        if entry.get("seconds") and not _seconds(entry):
            problems.append(f"seconds {entry['seconds']!r} is not a number of seconds")
        if entry.get("test") and _test_text(self.repo, str(entry["test"])) is None:
            problems.append(f"no test function {entry['test']}")
        return problems

    def timeout(self, unit: Unit, default: float) -> float:
        """Return the seconds a unit may take: the default, or more where a `[[timeout]]` line names its test item."""
        return max([default, *(_seconds(entry) for entry in self.timeouts if _names_item(entry, unit))])

    def entry_problems(self, entry: dict[str, object]) -> list[str]:
        problems = [f"unknown key {key!r}" for key in sorted(set(entry) - KEYS)]
        problems += [f"needs {key!r}" for key in ("test", "kind", "objects", "errors", "reason") if not entry.get(key)]
        kind = entry.get("kind")
        if not isinstance(kind, str) or kind not in KINDS:
            return [*problems, f"kind {kind!r} is none of {', '.join(KINDS)}"]
        if (needed := KINDS[kind]) and not entry.get(needed):
            problems.append(f"a {kind} line needs {needed!r}")
        if MESSAGE_ERRORS.intersection(map(str, _listed(entry, "errors"))) and not _listed(entry, "messages"):
            problems.append(f"a line covering {' or '.join(sorted(MESSAGE_ERRORS))} needs 'messages'")
        if kind == "on-purpose" and entry.get("quote") and len(str(entry["quote"]).split()) < QUOTE_WORDS:
            problems.append(f"an on-purpose quote has at least {QUOTE_WORDS} words")
        if entry.get("test") and _test_text(self.repo, str(entry["test"])) is None:
            problems.append(f"no test function {entry['test']}")
        match kind:
            case "legacy":
                problems += self.legacy_problems(entry)
            case "bug" if entry.get("issue") and not ISSUE.fullmatch(str(entry["issue"])):
                problems.append(f"issue {entry['issue']!r} is not an issue number")
            case "upstream" if entry.get("version") and not VERSION.fullmatch(str(entry["version"])):
                problems.append(f"version {entry['version']!r} is not '<library> <version>'")
        return problems

    def legacy_problems(self, entry: dict[str, object]) -> list[str]:
        option, preset = entry.get("option"), entry.get("preset")
        if not option and not preset:
            return ["a legacy line names the 'option' or 'preset' under which the unit builds"]
        if option and f'"{option}"' not in (self.repo / OPTION_TABLE).read_text(encoding="utf-8"):
            return [f"option {option!r} is not an option of the generator"]
        if preset and preset not in preset_names((self.repo / PRESET_NAMES).read_text(encoding="utf-8")):
            return [f"preset {preset!r} is not a preset of the generator"]
        return []

    def texts(self, unit: Unit) -> list[str]:
        """Return the texts an on-purpose quote may come from, never the test's code.

        They are each string of the test (its docstring and cases too), its comments, its module's docstring, and the
        unit's stored text files.
        """
        found = [
            part
            for reference in unit.references
            if (text := _test_text(self.repo, reference.test))
            for part in (*text.strings, text.comments, text.docstring)
        ]
        stored = {
            storage
            for reference in unit.references
            for storage in self.items[reference.sidecar, reference.function, reference.param]
            if storage.endswith(".txt")
        }
        path = split_label(unit.storage)[0]
        stem = PurePosixPath(path).stem if path.endswith(".py") else PurePosixPath(path).name
        for prefix in {stem, stem.rpartition(".")[0] or stem}:
            start = f"{EXPECTED}{PurePosixPath(path).parent}/{prefix}."
            inside = takewhile(
                lambda file, start=start: file.startswith(start), self.side.paths[bisect_left(self.side.paths, start) :]
            )
            stored.update(file.removeprefix(EXPECTED) for file in inside if file.endswith(".txt"))
        stored.discard(path)
        found += [text for storage in sorted(stored) if (text := self.side.text(f"{EXPECTED}{storage}")) is not None]
        return [_flat(text) for text in found]

    def newer_target(self, unit: Unit) -> bool:
        """Return whether a test item writes the unit for a newer Python than this one.

        The version is the one its parametrize cases write (each case whose id is a `-`-separated part of the item's
        parameter id: stacked parametrizations join theirs so), else the one the test function writes, in a test that
        passes `--target-python-version`.
        """
        return any(
            version > sys.version_info[:2]
            for reference in unit.references
            for version in _written(_test_text(self.repo, reference.test), TARGET_OPTION, reference.param, _versions)
        )

    def msgspec_output(self, unit: Unit) -> bool:
        """Return whether a test item records msgspec output for the unit.

        msgspec.Struct is the one output model type it writes (read as `newer_target` reads the version, a string
        a comparison reads is not written), in a test that passes `--output-model-type`.
        """
        return any(
            set(_written(_test_text(self.repo, reference.test), MODEL_OPTION, reference.param, _model_types))
            == {DataModelType.MsgspecStruct.value}
            for reference in unit.references
        )

    def module_text(self, unit: Unit, module: str) -> str:
        """Return the text of a module of the unit by its dotted name (`model` for a file unit)."""
        path, pattern = split_label(unit.storage)
        if pattern is None:
            return self.side.text(f"{EXPECTED}{path}") or ""
        folder = PurePosixPath(path, *module.split(".")[1:])
        files = (f"{EXPECTED}{folder}.py", f"{EXPECTED}{folder}/__init__.py")
        return next((text for file in files if (text := self.side.text(file))), "")

    def part_kind(self, unit: Unit, failure: Failure, texts: list[_TestText]) -> str | None:
        """Return the derived kind of an import failure other than an import error: a text that is no whole module.

        A text holding several modules (more than one generated header) and a body written without its import block
        are parts of a run; a test that passes `transform=` keeps an excerpt.
        """
        text = self.module_text(unit, failure.where)
        if failure.error in {"SyntaxError", "IndentationError", "TabError"}:
            if len(HEADER.findall(text)) > 1:
                return "fragment"
            return "excerpt" if any("transform=" in test.source for test in texts) else None
        return "fragment" if failure.error == "NameError" and not IMPORT_LINE.search(text) else None

    def supplied(self, unit: Unit) -> tuple[list[_TestText], list[Path]]:
        texts = [text for reference in unit.references if (text := _test_text(self.repo, reference.test))]
        texts += [
            support
            for text in list(texts)
            for path in text.support
            if (support := _support_text(self.repo, path)) is not None
        ]
        inputs = _inputs(self.repo)
        named = [path for text in texts for name in text.lines for path in inputs.get(name, [])]
        named += [
            path for reference in unit.references for path in _case_files(self.repo, reference.test.partition("::")[0])
        ]
        return texts, _read(tuple(sorted(set(named))))

    def raised_line(self, unit: Unit, failure: Failure) -> str:
        path, pattern = split_label(unit.storage)
        if pattern is None:
            stored = f"{EXPECTED}{path}" if failure.file == "model.py" else None
        else:
            relative = failure.file.partition("/")[2]
            stored = next((file for name, file in self.side.members(unit.storage) if name == relative), None)
        lines = (self.side.text(stored) or "").splitlines() if stored else []
        return lines[failure.line - 1].strip() if 0 < failure.line <= len(lines) else ""

    def test_written(self, unit: Unit, failure: Failure, texts: list[_TestText], inputs: list[Path]) -> bool:
        """Return whether a failure is raised in the test data or on a line that text the test supplies wrote.

        Such a line is one line of a string of the test or of an input it reads (a custom file header, a template, a
        class decorator, an input written into the output tree).
        """
        if failure.file.startswith(TEST_DATA) and not failure.file.startswith(EXPECTED):
            return True
        if not (line := self.raised_line(unit, failure)):
            return False
        return any(line in text.lines for text in texts) or any(
            line in {part.strip() for part in _input_text(path).splitlines()} for path in inputs
        )

    def derived(self, unit: Unit, failure: Failure, texts: list[_TestText], inputs: list[Path]) -> str | None:
        kind = self.import_kind(unit, failure, texts, inputs) if failure.stage == "import" else None
        return kind or ("test-supplied" if self.test_written(unit, failure, texts, inputs) else None)

    def import_kind(self, unit: Unit, failure: Failure, texts: list[_TestText], inputs: list[Path]) -> str | None:
        if failure.error not in {"ImportError", "ModuleNotFoundError"}:
            return self.part_kind(unit, failure, texts)
        found = MISSING.search(failure.message)
        names = (found["module"] or found["source"], found["name"]) if found else ()
        tops = {name.split(".")[0] for name in names if name}
        if BEYOND_TOP in failure.message or self.stored_apart(unit, tops):
            return "fragment"
        if not (found and (found["module"] or found["holder"])):
            return None
        if found["module"]:
            top = found["module"].split(".")[0]
            dotted = re.compile(rf"(?<![\w.]){re.escape(top)}[.:][^\W\d]")
            built = any(pattern.fullmatch(top) for text in texts for pattern in text.formats)
        else:
            dotted = re.compile(rf"(?<![\w.]){re.escape(found['holder'])}[.:]{re.escape(found['lacking'])}\b")
            built = False
        supplied = (
            built
            or any(dotted.search(string) for text in texts for string in text.strings)
            or any(dotted.search(_input_text(path)) for path in inputs)
        )
        return "test-supplied" if supplied else None

    def stored_apart(self, unit: Unit, missing: set[str]) -> bool:
        """Return whether a unit is a part of a run stored apart from the module it misses.

        A module with relative imports stored as a file is one without its package; a tree misses a module that
        another unit of the same test item holds, or, in a target run (`TARGET_TESTS`: a client or server package whose
        runtime and generated modules the test stores apart or not at all), a module of its own package. A model
        output tree that misses a module of its own package is no part: the run wrote an import it did not write the
        module for.
        """
        path, pattern = split_label(unit.storage)
        if pattern is None and RELATIVE_IMPORT.search(self.side.text(f"{EXPECTED}{path}") or ""):
            return True
        parts = {
            _part_name(storage)
            for reference in unit.references
            for storage in self.items[reference.sidecar, reference.function, reference.param]
            if storage != unit.storage and _holds_modules(self.side, storage)
        }
        if pattern is not None and all(reference.test.startswith(TARGET_TESTS) for reference in unit.references):
            parts.add(_package_name(unit.storage))
        return bool(missing & parts)

    def judge(self, unit: Unit) -> None:
        if not unit.failures:
            return
        texts: list[str] | None = None
        newer = self.newer_target(unit)
        supplied = ([], []) if newer else self.supplied(unit)
        for failure in unit.failures:
            if kind := (
                "newer-target" if newer and failure.stage != "names" else self.derived(unit, failure, *supplied)
            ):
                unit.verdicts.append((kind, DERIVED[kind]))
                continue
            verdict = (UNEXEMPTED, "-")
            for index, entry in enumerate(self.entries, 1):
                if (
                    failure.where not in _listed(entry, "objects")
                    or failure.error not in _listed(entry, "errors")
                    or (
                        "messages" in entry
                        and not any(str(text) in failure.message for text in _listed(entry, "messages"))
                    )
                    or not _names_item(entry, unit)
                ):
                    continue
                if entry.get("kind") == "on-purpose":
                    texts = self.texts(unit) if texts is None else texts
                    if len((quote := _flat(str(entry.get("quote")))).split()) < QUOTE_WORDS:
                        continue
                    if not any(quote in text for text in texts):
                        self.problems.append(
                            f"{unit.storage}: the quote of {entry.get('test')} is in none of its texts"
                        )
                        continue
                verdict = (str(entry.get("kind")), str(entry.get("reason")))
                self.covered.add((index, failure.where))
                break
            unit.verdicts.append(verdict)

    def stale(self) -> list[str]:
        """Return a problem for each object of a `NAME_ERRORS` line that covered no failure of a run of all units."""
        return [
            f"{EXEMPTIONS} [[exempt]] #{index}: the name of {where} is right now: remove it"
            for index, entry in enumerate(self.entries, 1)
            if NAME_ERRORS.issuperset(map(str, _listed(entry, "errors")))
            for where in _listed(entry, "objects")
            if (index, where) not in self.covered
        ]


def summary(units: list[Unit], problems: list[str]) -> str:
    failing = [unit for unit in units if unit.failures]
    lines = [
        (
            f"stored builds: {len(units)} units checked ({sum(unit.values for unit in units)} with values), "
            f"{len(units) - len(failing)} build, {len(failing)} with a refusal"
        )
    ]
    objects = Counter(kind for unit in units for kind, _ in unit.verdicts)
    unit_kinds = Counter(kind for unit in units for kind in {kind for kind, _ in unit.verdicts})
    lines += [
        f"  {kind}: {unit_kinds[kind]} units, {objects[kind]} objects"
        for kind in [*DERIVED, *KINDS, UNEXEMPTED]
        if unit_kinds[kind] or kind in {"fragment", UNEXEMPTED}
    ]
    lines.append(f"  {NOT_DRAWN}: {sum(len(unit.not_drawn) for unit in units)} objects ({NOT_DRAWN_REASON})")
    shown = [
        f"FAIL {unit.storage} {failure.where} [{failure.stage}] {failure.error}: {failure.message} "
        f"({unit.references[0].nodeid})"
        for unit in failing
        for failure, (kind, _) in zip(unit.failures, unit.verdicts, strict=True)
        if kind == UNEXEMPTED
    ]
    lines += shown
    lines += [f"PROBLEM {problem}" for problem in problems]
    return "\n".join(lines) + "\n"


def report_rows(units: list[Unit]) -> list[str]:
    """Return one tab-separated row per failure and per object not drawn.

    The columns: storage, kind, reason, stage, object, error, message, the first test item and where the failure is
    raised (`file:line`, `-:0` when no frame is in the unit or the tests).
    """
    rows = []
    for unit in units:
        rows += [
            "\t".join((
                *(unit.storage, kind, reason, failure.stage, failure.where, failure.error, failure.message),
                unit.references[0].nodeid,
                f"{failure.file or '-'}:{failure.line}",
            ))
            for failure, (kind, reason) in zip(unit.failures, unit.verdicts, strict=True)
        ]
        rows += [
            f"{unit.storage}\t{NOT_DRAWN}\t{NOT_DRAWN_REASON}\tvalue\t{where}\t-\t-\t{unit.references[0].nodeid}\t-:0"
            for where in unit.not_drawn
        ]
    return rows


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=SCRIPT, description=__doc__.splitlines()[0])
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--base", help="check the units changed since the merge base of this revision")
    scope.add_argument("--all", action="store_true", help="check every unit")
    parser.add_argument("--values", action="store_true", help="also validate values drawn from each built object")
    parser.add_argument("--workers", type=int, default=min(WORKERS, os.cpu_count() or 1))
    parser.add_argument("--timeout", type=float, help=f"seconds per unit ({TIMEOUT:g}, {VALUES_TIMEOUT:g} with values)")
    parser.add_argument("--draw-budget", type=float, default=DRAW_BUDGET, help="seconds of draws per object")
    parser.add_argument("--report", type=Path, help="write one tab-separated row per failure to this file")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, repo: Path | None = None) -> int:
    ns = _parse_args(argv)
    repo = (repo or Path.cwd()).resolve()
    side, units = select_units(repo, ns.base, values=ns.values)
    if ns.base and (drawing := [unit for unit in units if unit.values]) and len(drawing) > VALUES_LIMIT:
        for unit in drawing:
            unit.values = False
        print(
            f"values: {len(drawing)} changed units are over {VALUES_LIMIT}: this run builds them only; the nightly "
            "tier (--all --values) draws their values"
        )
    judge = Judge(repo, side)
    for unit in units:
        unit.timeout = judge.timeout(unit, ns.timeout or (VALUES_TIMEOUT if unit.values else TIMEOUT))
        unit.msgspec = judge.msgspec_output(unit)
    run_units(side, units, workers=ns.workers, budget=ns.draw_budget)
    for unit in units:
        judge.judge(unit)
    if ns.all:
        judge.problems += judge.stale()
    print(summary(units, judge.problems), end="")
    if ns.report:
        ns.report.write_text("".join(f"{row}\n" for row in report_rows(units)), encoding="utf-8")
    return 1 if judge.problems or any(kind == UNEXEMPTED for unit in units for kind, _ in unit.verdicts) else 0


if __name__ == "__main__":
    raise SystemExit(main())
