"""Import every stored Python output and build its models with the library it targets; fail on unexempted refusals.

Usage:
    python -m scripts.check_stored_builds (--base REF | --all) [--values] [--workers N] [--timeout S]
        [--draw-budget S] [--report FILE]

A unit is one stored Python output the `.refs` index names: a `.py` file, or a tree holding `.py` files. Each unit
runs in a child forked from a worker that preloaded pydantic and msgspec, so every unit starts in a fresh process and
a unit that crashes, hangs or prints harms no other one. The build tier imports the unit (`model_types`), then builds
each class: `model_rebuild()` for a Pydantic model, `rebuild_dataclass` for a Pydantic dataclass, a
`msgspec.json.Decoder` for a Struct, a `TypeAdapter` for a standard dataclass or TypedDict; and each module-level type
alias (`alias_names`): a `msgspec.json.Decoder` when the alias names a Struct, a `TypeAdapter` when it names a Pydantic
class, else by the library the unit imports. A bare type carries no config, so the caller supplies one: an alias the
library refuses is built again with `arbitrary_types_allowed` and the `regex_engine` the unit's Pydantic classes that
reach it set, and a standard dataclass or TypedDict with `arbitrary_types_allowed`. A msgspec alias written with
string forward references is resolved in its module first. The value tier (`--values`) draws values from each built
object's JSON Schema (`scripts._stored_module.drawn`) and validates them: an exception other than the library's
validation error fails the object. Each object has a draw budget; an object whose budget runs out is reported as not
drawn, not failed. Every failing object is recorded, not only the first one of a unit.

`--base REF` checks the units whose content differs from the merge base of REF (added ones included); a diff that
touches `uv.lock`, this script or the exemption table builds every unit and draws values for the changed ones only.
`--all` checks every unit.

A failure is exempt when a fact the check reads explains it (derived), or when a line of
`scripts/stored_build_exemptions.toml` names it:

- derived `newer-target`: any failure of a unit written for a newer Python than the one that checks it: the test
  passes `--target-python-version`, and the version its parametrize case (`pytest.param(..., id=...)`) writes, else
  the one the test function writes, is newer;
- derived `fragment`: an import error of a unit that is one part of a run stored apart: a module stored without its
  package (a relative import with no parent, or one beyond the stored tree), a module that another unit of the same
  test item holds, a module without imports that misses a name (a body written without its import block), or a text
  holding several modules (more than one `from __future__` import);
- derived `test-supplied`: a missing top-level module that the test supplies: a string of the test function (its
  parametrize cases, the module-level functions it calls, or a support module its test module imports from a
  `support` package) holds its name, as an option value; a format string there whose text starts the name builds it;
  or an input of the test names it (a file under `tests/data`, outside the expected outputs, whose file name or folder
  below the format folder is such a string, holds the name, as a schema's `customBasePath` or a configuration file
  does);
- derived `excerpt`: a unit that does not parse, stored by a test that passes `transform=` (it keeps part of a run);
- an `[[exempt]]` line: `test` (`path::function`), optional `params` (a glob of the item's parameter id), `objects`
  (the failing objects it covers: `module:Name`, a module for an import failure, `<unit>` for a timeout or crash),
  `kind` and `reason`. `on-purpose` needs a `quote` found in the test function's source or parametrize cases, the test
  module's docstring, or a stored text file of the unit (beside it or named by the item's `.refs` lines); `legacy`
  names the `option` or `preset` that builds the unit; `bug` names an `issue`; `upstream` names the library `version`;
  `env` gives the reason only.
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

from scripts import declared_changes
from scripts._behaviour_signature import model_types
from scripts._newest_preset_runs import PRESET_NAMES, preset_names
from scripts._source_model import SourceModule
from scripts._stored_module import drawn
from tests.units import split_label

ROOT = Path(__file__).resolve().parents[1]

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from types import FrameType, ModuleType

_T = TypeVar("_T")
_Class = TypeVar("_Class", bound=type)
SCRIPT = "scripts/check_stored_builds.py"
EXEMPTIONS = "scripts/stored_build_exemptions.toml"
TRIGGERS = ("uv.lock", SCRIPT, EXEMPTIONS)
"""Paths whose change builds every unit: the locked libraries decide each verdict, so do the check and its table."""
OPTION_TABLE = "src/datamodel_code_generator/_option_table.py"
EXPECTED = declared_changes.EXPECTED
KINDS = {"on-purpose": "quote", "legacy": None, "bug": "issue", "upstream": "version", "env": None}
"""The kinds of an `[[exempt]]` line, with the key each needs besides `test`, `kind`, `objects` and `reason`."""
KEYS = frozenset({"test", "params", "kind", "objects", "reason", "quote", "option", "preset", "issue", "version"})
DERIVED = {
    "fragment": "one part of a run stored apart (a module without its package, or one another unit of the item holds)",
    "test-supplied": "imports a module the test supplies (a string of the test names it)",
    "excerpt": "a part of a run kept through transform=, not a whole module",
    "newer-target": "written for a newer Python than the one that checks it (its --target-python-version)",
}
UNEXEMPTED = "unexempted"
NOT_DRAWN = "not-drawn"
UNIT = "<unit>"
"""The object a timeout or a crash names: the unit as a whole."""
TIMEOUT = 60.0
VALUES_TIMEOUT = 180.0
DRAW_BUDGET = 20.0
"""Seconds one object's draws may take before it counts as not drawn."""
WORKERS = 8
MSGSPEC_IMPORT = re.compile(r"^\s*(?:import msgspec|from msgspec)\b", re.MULTILINE)
MISSING = re.compile(
    r"No module named '(?P<module>[^']+)'"
    r"|cannot import name '(?P<name>[^']+)' from '(?P<source>[^']+)' \(unknown location\)"
)
"""The module an import error misses: by its name, or the package of a name it cannot import."""
RELATIVE_IMPORT = re.compile(r"^\s*from \.", re.MULTILINE)
FUTURE_IMPORT = re.compile(r"^from __future__ import\b", re.MULTILINE)
IMPORT_LINE = re.compile(r"^\s*(?:import|from)\s", re.MULTILINE)
BEYOND_TOP = "attempted relative import beyond top-level package"
TARGET_OPTION = "--target-python-version"
TARGET_VERSION = re.compile(r"(?P<major>[1-9])\.(?P<minor>\d+)")
SUPPORT = "support"
"""The package of a test folder whose modules build a test's inputs (`tests/api_generation/support`)."""
VERSION = re.compile(r"\S+ \d+(?:\.\d+)+\S*")
ISSUE = re.compile(r"#?[1-9]\d*")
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
    "sys.exit(worker(float(sys.argv[2]), float(sys.argv[3])))"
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


@dataclasses.dataclass(frozen=True)
class Failure:
    """One object of a unit the library refused: the stage, the object, the exception class and its first line."""

    stage: str
    where: str
    error: str
    message: str


@dataclasses.dataclass
class Unit:
    """A stored Python output, the test items that compare it, and what the check found."""

    storage: str
    references: list[declared_changes.Reference]
    values: bool
    failures: list[Failure] = dataclasses.field(default_factory=list)
    not_drawn: list[str] = dataclasses.field(default_factory=list)
    verdicts: list[tuple[str, str]] = dataclasses.field(default_factory=list)
    """The kind and the reason of each failure, in order."""


def _first_line(exc: BaseException) -> str:
    lines = str(exc).strip().splitlines()
    return (lines[0] if lines else "")[:300].replace("\t", " ")


def _module_name(file: str, root: Path) -> str | None:
    path = Path(file).resolve()
    if not path.is_relative_to(root):
        return None
    parts = list(path.relative_to(root).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _attempt(
    stage: str, where: str, build: Callable[[], _T], root: Path | None = None
) -> tuple[_T | None, Failure | None]:
    """Run one build step; a refusal names the object, or for an import the unit's module the failure starts in."""
    try:
        return build(), None
    except BUILD_ERRORS as exc:
        if root is not None:
            files = [frame.filename for frame in traceback.extract_tb(exc.__traceback__)]
            files += [exc.filename] if isinstance(exc, SyntaxError) and exc.filename else []
            where = next((name for file in reversed(files) if (name := _module_name(file, root))), where)
        return None, Failure(stage, where, type(exc).__name__, _first_line(exc))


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


def _is_adapted(value: object) -> bool:
    """Return whether a class is one Pydantic validates through a TypeAdapter: a standard dataclass or a TypedDict."""
    return isinstance(value, type) and (dataclasses.is_dataclass(value) or typing_extensions.is_typeddict(value))


def _members(value: object, namespace: dict[str, object], seen: set[int]) -> Iterator[object]:
    """Yield the classes an alias's value names, through nested aliases and string forward references."""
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
    """Return the setting of a Pydantic class's config that decides whether a bare alias it reaches builds."""
    config = cls.model_config if issubclass(cls, pydantic.BaseModel) else getattr(cls, "__pydantic_config__", {})
    return {"regex_engine": config["regex_engine"]} if config.get("regex_engine") else {}


def _complete(rebuild: Callable[[], object], cls: _Class) -> _Class:
    """Rebuild a Pydantic class and return it; the rebuild raises where the schema still has undefined names."""
    rebuild()
    return cls


def _checked(validate: Callable[[object], object], value: object) -> bool:
    """Validate a value; the library's validation error is a verdict, not a refusal."""
    with contextlib.suppress(*REJECTIONS):
        validate(value)
    return True


def _adapted(target: type) -> Callable[[object], object]:
    """Return the validator of a complete TypeAdapter of a bare type; one with undefined names fails."""
    adapter: pydantic.TypeAdapter[object] = pydantic.TypeAdapter(target)
    adapter.rebuild(raise_errors=True)
    return adapter.validate_python


def _held(target: type, config: dict[str, object]) -> Callable[[object], object]:
    """Return the validator of a model holding a bare type with the config its caller supplies, as a field of it."""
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

    def __init__(self, root: Path) -> None:
        self.root = root = root.resolve()
        self.target = (
            root / "model.py" if (root / "model.py").is_file() else next(p for p in root.iterdir() if p.is_dir())
        )
        self.failures: list[Failure] = []
        self.built: list[_Built] = []
        self.not_drawn: list[str] = []
        self.counts: Counter[str] = Counter()

    def run(self, *, values: bool, budget: float) -> dict[str, object]:
        classes, failure = _attempt("import", self.target.stem, partial(model_types, self.target), self.root)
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
                self.draw(budget)
        return {
            "failures": [dataclasses.asdict(failure) for failure in self.failures],
            "not_drawn": self.not_drawn,
            "counts": dict(self.counts),
        }

    def add(self, stage: str, where: str, *builds: Callable[[], _T]) -> _T | None:
        """Build an object by the first step that succeeds; when none does, record the first refusal."""
        refusals: list[Failure] = []
        for build in builds:
            built, failure = _attempt(stage, where, build)
            if failure is None:
                self.counts[stage] += 1
                self.counts["retried"] += len(refusals)
                return built
            refusals.append(failure)
        self.failures.append(refusals[0])
        return None

    @staticmethod
    def adapters(target: type, config: dict[str, object]) -> list[Callable[[], Callable[[object], object]]]:
        """Return the steps that validate a bare type: alone, then held with the config its caller supplies."""
        return [partial(_adapted, target), *([partial(_held, target, config)] if config else [])]

    def build_classes(self, classes: dict[str, type]) -> None:
        for where, cls in sorted(classes.items()):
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
                    if any(map(_is_struct, members))
                    else "pydantic"
                    if any(map(_is_pydantic, members)) or any(map(_is_adapted, members))
                    else "msgspec"
                    if any(name == package or name.startswith(f"{package}.") for name in msgspec_modules)
                    else "pydantic"
                )
                target = _resolved(value, namespace)
                if library == "msgspec":
                    if self.add("alias", where, partial(msgspec.json.Decoder, target)) is not None:
                        self.built.append(_Built(where, _converter(target), target, "msgspec.Struct"))
                    continue
                config: dict[str, object] = {"arbitrary_types_allowed": True}
                for key, cls in classes.items():
                    if _is_pydantic(cls) and name in uses.get(key, set()):
                        config |= _config(cls)
                if (validate := self.add("alias", where, *self.adapters(target, config))) is not None:
                    self.built.append(_Built(where, validate, target, "pydantic_v2.BaseModel"))

    def draw(self, budget: float) -> None:
        """Validate values drawn from each built object's schema; an object out of its draw budget is not drawn."""
        expired: list[bool] = []

        def expire(_signum: int, _frame: FrameType | None) -> None:
            expired.append(True)
            raise TimeoutError

        signal.signal(signal.SIGALRM, expire)
        for built in self.built:
            expired.clear()
            values: list[object] = []
            signal.setitimer(signal.ITIMER_REAL, budget)
            with contextlib.suppress(TimeoutError):
                values = drawn(built.target, built.output_model_type)
            signal.setitimer(signal.ITIMER_REAL, 0)
            if expired:
                self.not_drawn.append(built.where)
                continue
            for value in values:
                if self.add("value", built.where, partial(_checked, built.validate, value)) is None:
                    break


def _child(root: Path, write: int, *, values: bool, budget: float) -> typing.NoReturn:
    """Build a unit in this forked child, write its result to the pipe and end the process without cleanup."""
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 1)
    os.dup2(devnull, 2)
    os.chdir(root)
    result = _Probe(root).run(values=values, budget=budget)
    with os.fdopen(write, "w", encoding="utf-8") as handle:
        json.dump(result, handle)
    os._exit(0)


def _forked(root: Path, *, values: bool, timeout: float, budget: float) -> dict[str, object]:
    """Build a unit in a forked child and return its result, or a failure of the unit when it crashed or hung."""
    read, write = os.pipe()
    sys.stdout.flush()
    if (pid := os.fork()) == 0:
        os.close(read)
        _child(root, write, values=values, budget=budget)
    os.close(write)
    chunks: list[bytes] = []
    deadline = time.monotonic() + timeout
    while (remaining := deadline - time.monotonic()) > 0:
        if select.select([read], [], [], remaining)[0]:
            if not (chunk := os.read(read, 1 << 16)):
                break
            chunks.append(chunk)
    else:
        os.kill(pid, signal.SIGKILL)
    os.close(read)
    status = os.waitpid(pid, 0)[1]
    if remaining <= 0:
        return {"failures": [dataclasses.asdict(Failure("timeout", UNIT, "Timeout", f"over {timeout:g} s"))]}
    if not chunks:
        message = f"the child ended without a result (wait status {status})"
        return {"failures": [dataclasses.asdict(Failure("crash", UNIT, "Crash", message))]}
    return json.loads(b"".join(chunks))


def worker(timeout: float, budget: float) -> int:
    r"""Build each unit a line of stdin names (`<directory>\\t<1 with values>`) and write one JSON line per unit."""
    sys.dont_write_bytecode = True
    for line in sys.stdin:
        directory, _, values = line.rstrip("\n").partition("\t")
        result = _forked(Path(directory), values=values == "1", timeout=timeout, budget=budget)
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
    """Return the module name a stored unit holds within its run: a tree's package, a file's last dotted part."""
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


def _drive(tasks: queue.SimpleQueue[tuple[Unit, Path]], timeout: float, budget: float) -> None:
    """Hand units to one worker process until none is left."""
    command = [sys.executable, "-I", "-c", WORKER_CODE, str(ROOT), str(timeout), str(budget)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8") as proc:
        assert proc.stdin is not None
        assert proc.stdout is not None
        while (task := _next(tasks)) is not None:
            unit, directory = task
            proc.stdin.write(f"{directory}\t{int(unit.values)}\n")
            proc.stdin.flush()
            result = json.loads(proc.stdout.readline())
            unit.failures = [Failure(**failure) for failure in result["failures"]]
            unit.not_drawn = result.get("not_drawn", [])
        proc.stdin.close()


def run_units(side: declared_changes.Side, units: list[Unit], *, workers: int, timeout: float, budget: float) -> None:
    """Build every unit, each in its own forked child, with `workers` workers."""
    scratch = Path(tempfile.mkdtemp(prefix="stored-builds-"))
    try:
        tasks: queue.SimpleQueue[tuple[Unit, Path]] = queue.SimpleQueue()
        for index, unit in enumerate(units):
            _materialize(side, unit.storage, scratch / str(index))
            tasks.put((unit, scratch / str(index)))
        threads = [
            threading.Thread(target=_drive, args=(tasks, timeout, budget)) for _ in range(min(workers, len(units)))
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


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
    """Return the working tree and the units to check: all of them, or those changed since the merge base."""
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
    path, pattern = split_label(storage)
    if pattern is None:
        return path.endswith(".py") and f"{EXPECTED}{path}" in side.files
    return any(relative.endswith(".py") for relative, _ in side.members(storage))


@dataclasses.dataclass(frozen=True)
class _TestText:
    """What a test function says: its source with decorators and the module-level cases they name, its strings."""

    source: str
    strings: str
    docstring: str
    formats: tuple[re.Pattern[str], ...]
    """The format strings that start with text, as patterns of the names they build."""
    targets: dict[str, tuple[tuple[int, int], ...]] = dataclasses.field(default_factory=dict)
    """The Python versions a test passing `--target-python-version` writes: per case id, and its own (`""`)."""
    support: tuple[str, ...] = ()
    """The support modules the test's module imports (`SUPPORT`), as paths."""


def _strings(nodes: list[ast.AST]) -> list[str]:
    return [
        child.value
        for node in nodes
        for child in ast.walk(node)
        if isinstance(child, ast.Constant) and isinstance(child.value, str)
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


def _versions(strings: list[str]) -> tuple[tuple[int, int], ...]:
    return tuple(
        (int(found["major"]), int(found["minor"])) for text in strings if (found := TARGET_VERSION.fullmatch(text))
    )


def _targets(node: ast.stmt, cases: list[ast.stmt]) -> dict[str, tuple[tuple[int, int], ...]]:
    """Return the versions written in each `pytest.param(..., id=...)` case and in the function's own body."""
    targets = {"": _versions(_strings([*getattr(node, "body", [])]))}
    for statement in [*getattr(node, "decorator_list", []), *cases]:
        for child in ast.walk(statement):
            if (
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Attribute)
                and child.func.attr == "param"
                and (case := next((word.value for word in child.keywords if word.arg == "id"), None)) is not None
                and isinstance(case, ast.Constant)
            ):
                targets[str(case.value)] = _versions(_strings([*child.args]))
    return targets


@cache
def _test_text(repo: Path, test: str) -> _TestText | None:
    path, _, function = test.partition("::")
    if not (file := repo / path).is_file():
        return None
    text = file.read_text(encoding="utf-8")
    model = SourceModule(text, path)
    loaded = _loaded(model)
    definition = next(
        (binding for binding in model.bindings(function.rpartition("::")[2]) if binding.kind == "def"), None
    )
    if definition is None or (node := model.statement_at(definition.line)) is None:
        return None
    used = {name for decorator in getattr(node, "decorator_list", []) for name in _names(decorator, loaded)}
    called = _names(node, loaded) - {definition.name}
    cases: list[ast.stmt] = []
    support: set[str] = set()
    for binding in model.bindings(scope=model.module_scope):
        statement = model.statement_at(binding.line)
        if binding.origin and SUPPORT in (parts := binding.origin.split("."))[:-2] and parts[0] == "tests":
            support.add("/".join(parts[: parts.index(SUPPORT) + 2]) + ".py")
        if statement is None or binding.guard or statement in cases:
            continue
        helper = binding.kind == "def" and binding.name in called
        named = binding.kind in {"assign", "annassign"} and bool(
            used & {loaded[id(child)] for child in ast.walk(statement) if id(child) in loaded}
        )
        if helper or named:
            cases.append(statement)
    lines = text.splitlines(keepends=True)
    segments = ["".join(lines[line - 1] for line in model.extent(node))]
    segments += ["".join(lines[line - 1] for line in model.extent(statement)) for statement in cases]
    strings = _strings([node, *cases])
    return _TestText(
        "\n".join(segments),
        "\n".join(strings),
        ast.get_docstring(model.tree) or "",
        _formats([node, *cases]),
        _targets(node, cases) if TARGET_OPTION in strings else {},
        tuple(sorted(support)),
    )


@cache
def _support_text(repo: Path, path: str) -> _TestText | None:
    """Return the strings and format strings of a support module, read as a test's own are."""
    if not (file := repo / path).is_file():
        return None
    tree = ast.parse(file.read_text(encoding="utf-8"))
    return _TestText("", "\n".join(_strings([tree])), "", _formats([tree]))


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


@cache
def _input_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _listed(entry: dict[str, object], key: str) -> list[object]:
    """Return the list a table line holds under a key (empty where it holds none)."""
    value = entry.get(key, [])
    return value if isinstance(value, list) else []


def _flat(text: str) -> str:
    return " ".join(text.split())


class Judge:
    """Give each failure its verdict: a derived exemption, a line of the table, or unexempted."""

    def __init__(self, repo: Path, side: declared_changes.Side) -> None:
        self.repo, self.side = repo, side
        self.items: dict[tuple[str, str, str], set[str]] = {}
        for reference, lines in side.references.items():
            self.items.setdefault((reference.sidecar, reference.function, reference.param), set()).update(
                storage for *_, storage in lines
            )
        self.entries, self.problems = self.read_table()

    def read_table(self) -> tuple[list[dict[str, object]], list[str]]:
        path = self.repo / EXEMPTIONS
        entries = tomllib.loads(path.read_text(encoding="utf-8")).get("exempt", []) if path.is_file() else []
        problems = [
            f"{EXEMPTIONS} [[exempt]] #{index}: {problem}"
            for index, entry in enumerate(entries, 1)
            for problem in self.entry_problems(entry)
        ]
        return entries, problems

    def entry_problems(self, entry: dict[str, object]) -> list[str]:
        problems = [f"unknown key {key!r}" for key in sorted(set(entry) - KEYS)]
        problems += [f"needs {key!r}" for key in ("test", "kind", "objects", "reason") if not entry.get(key)]
        kind = entry.get("kind")
        if not isinstance(kind, str) or kind not in KINDS:
            return [*problems, f"kind {kind!r} is none of {', '.join(KINDS)}"]
        if (needed := KINDS[kind]) and not entry.get(needed):
            problems.append(f"a {kind} line needs {needed!r}")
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
        """Return the texts an on-purpose quote may come from: test sources and docstrings, the unit's text files."""
        found = [
            part
            for reference in unit.references
            if (text := _test_text(self.repo, reference.test))
            for part in (text.source, text.strings, text.docstring)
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
        found += [text for storage in sorted(stored) if (text := self.side.text(f"{EXPECTED}{storage}")) is not None]
        return [_flat(text) for text in found]

    def newer_target(self, unit: Unit) -> bool:
        """Return whether a test item writes the unit for a newer Python than this one.

        The version is the one its parametrize case (`pytest.param(..., id=...)`) writes, else the one the test
        function writes, in a test that passes `--target-python-version`.
        """
        for reference in unit.references:
            targets = text.targets if (text := _test_text(self.repo, reference.test)) else {}
            if any(version > sys.version_info[:2] for version in targets.get(reference.param) or targets.get("", ())):
                return True
        return False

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

        A text holding several modules (more than one `from __future__` import) and a body written without its import
        block are parts of a run; a test that passes `transform=` keeps an excerpt.
        """
        text = self.module_text(unit, failure.where)
        if failure.error in {"SyntaxError", "IndentationError", "TabError"}:
            if len(FUTURE_IMPORT.findall(text)) > 1:
                return "fragment"
            return "excerpt" if any("transform=" in test.source for test in texts) else None
        return "fragment" if failure.error == "NameError" and not IMPORT_LINE.search(text) else None

    def derived(self, unit: Unit, failure: Failure) -> str | None:
        """Return the derived exemption of an import failure that a fact of the unit or of its test explains."""
        if failure.stage != "import":
            return None
        texts = [text for reference in unit.references if (text := _test_text(self.repo, reference.test))]
        if failure.error not in {"ImportError", "ModuleNotFoundError"}:
            return self.part_kind(unit, failure, texts)
        texts += [
            support
            for text in list(texts)
            for path in text.support
            if (support := _support_text(self.repo, path)) is not None
        ]
        found = MISSING.search(failure.message)
        names = (found["module"] or found["source"], found["name"]) if found else ()
        tops = {name.split(".")[0] for name in names if name}
        if BEYOND_TOP in failure.message or self.stored_apart(unit, tops):
            return "fragment"
        if not (found and found["module"]):
            return None
        words = [re.compile(rf"\b{re.escape(top)}\b") for top in tops]
        inputs = _inputs(self.repo)
        supplied = any(
            word.search(text.strings)
            or any(pattern.fullmatch(top) for pattern in text.formats for top in tops)
            or any(
                word.search(_input_text(path))
                for name in set(text.strings.splitlines())
                for path in inputs.get(name, [])
            )
            for word in words
            for text in texts
        )
        return "test-supplied" if supplied else None

    def stored_apart(self, unit: Unit, missing: set[str]) -> bool:
        """Return whether a unit is a part of a run stored apart from the module it misses.

        A module with relative imports stored as a file is one without its package; a tree misses a module of its own
        package or one that another unit of the same test item holds.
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
        return bool(missing & (parts | ({_package_name(unit.storage)} if pattern is not None else set())))

    def judge(self, unit: Unit) -> None:
        texts: list[str] | None = None
        newer = self.newer_target(unit)
        for failure in unit.failures:
            if kind := "newer-target" if newer else self.derived(unit, failure):
                unit.verdicts.append((kind, DERIVED[kind]))
                continue
            verdict = (UNEXEMPTED, "-")
            for entry in self.entries:
                if failure.where not in _listed(entry, "objects") or not any(
                    reference.test == entry.get("test")
                    and fnmatch.fnmatchcase(reference.param, str(entry.get("params", "*")))
                    for reference in unit.references
                ):
                    continue
                if entry.get("kind") == "on-purpose":
                    texts = self.texts(unit) if texts is None else texts
                    if not any(_flat(str(entry.get("quote"))) in text for text in texts):
                        self.problems.append(
                            f"{unit.storage}: the quote of {entry.get('test')} is in none of its texts"
                        )
                        continue
                verdict = (str(entry.get("kind")), str(entry.get("reason")))
                break
            unit.verdicts.append(verdict)


def summary(units: list[Unit], problems: list[str]) -> str:
    """Return the counts per kind and the unexempted failures, one per line."""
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
    lines.append(f"  {NOT_DRAWN}: {sum(len(unit.not_drawn) for unit in units)} objects (draw budget spent)")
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

    The columns: storage, kind, reason, stage, object, error, message and the first test item.
    """
    rows = []
    for unit in units:
        rows += [
            f"{unit.storage}\t{kind}\t{reason}\t{failure.stage}\t{failure.where}\t{failure.error}\t{failure.message}\t{unit.references[0].nodeid}"
            for failure, (kind, reason) in zip(unit.failures, unit.verdicts, strict=True)
        ]
        rows += [
            f"{unit.storage}\t{NOT_DRAWN}\tdraw budget spent\tvalue\t{where}\t-\t-\t{unit.references[0].nodeid}"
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
    """Check the selected units; return 1 when a failure is not exempt or the table has a problem."""
    ns = _parse_args(argv)
    repo = (repo or Path.cwd()).resolve()
    side, units = select_units(repo, ns.base, values=ns.values)
    timeout = ns.timeout or (VALUES_TIMEOUT if ns.values else TIMEOUT)
    run_units(side, units, workers=ns.workers, timeout=timeout, budget=ns.draw_budget)
    judge = Judge(repo, side)
    for unit in units:
        judge.judge(unit)
    print(summary(units, judge.problems), end="")
    if ns.report:
        ns.report.write_text("".join(f"{row}\n" for row in report_rows(units)), encoding="utf-8")
    return 1 if judge.problems or any(kind == UNEXEMPTED for unit in units for kind, _ in unit.verdicts) else 0


if __name__ == "__main__":
    raise SystemExit(main())
