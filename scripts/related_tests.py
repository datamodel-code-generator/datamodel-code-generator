"""Print the test node ids, the environments or a row's paths a diff selects: changed tests, mirrors and table rows.

A changed test function or class of the test suite selects itself, and a changed module-level value, helper or import of
a test module or a helper module of the suite the tests that spell the names it binds (through the module's other values
and helpers that spell them), there and in each test-suite module importing them (`_importer_tests`, through its
importers in turn); a changed conftest.py, or one importing a changed name or listing a changed module in
`pytest_plugins`, also selects the test modules below it, which reach its fixtures by name. A new module or
module-level code that cannot be followed (a fixture, a hook, a call of anything but a builtin constructor of literals,
a class whose creation runs a hook of the module, a block, a lazy import, an import of a requested fixture or one moved
across other code or imports) selects the whole module. An imported base's class-creation
hook changes only its own module's state, which the tests reach by importing that module. A changed source module or
script selects its mirror, a module the stored fast-path lists name the fast-path tests, and the rows of
related_tests.toml the tests they name.

With `--map FILE`, a per-test dependency map built outside the repository adds tests (it never removes one). The map
is an SQLite file with these tables (`MAP_SCHEMA`): `meta(key, value)` holds the `commit` it was built on, when
(`built`, UTC ISO time) and the `schema` version of its tables (`MAP_SCHEMA_VERSION`; a map of another version is not
read); `tests(id, nodeid, env, seconds)` each test, with the environment it needs when the default run
skips it (empty otherwise); `linesets(id, path, lines)` the lines of one file some tests ran (`encode_lines`), shared by
the tests with the same set; `test_lines(test, lineset)`; `reads(path, test)` the files a test opened for reading and
`dirs(path, test)` the directories it listed, while it ran or while pytest collected its module. Changed lines are
taken in the merge base's numbering and moved to the map's commit through their diff: a line in a function body
selects the tests that ran its statement, a function's header line (decorators included) the tests that ran any line
of its body, and a module- or class-level line or one the two commits wrote differently the tests that ran any line of
the file. Every changed path selects its readers, an added or deleted one the tests that listed its directory. A unit
that selects more than `MAP_CAP` tests is dropped and its file named once; a test the head no longer defines adds
nothing, and a test the default run skips adds its environment to `--envs` instead of a node id. Notes on the map (its
age, capped files, why it is not used) go to stderr; `--paths-of` does not read the map.
"""

from __future__ import annotations

import argparse
import ast
import io
import re
import sqlite3
import subprocess
import sys
import tokenize
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from fnmatch import fnmatchcase
from pathlib import Path
from typing import TYPE_CHECKING

import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts._source_model import UNKNOWN, SourceModelError, SourceModule, argument, bases

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from scripts._source_model import Binding, Import, Reference, Scope

RULES = Path(__file__).with_name("related_tests.toml")
SRC = "src/datamodel_code_generator/"
FAST_PATH_TEST = "tests/main/test_cli_fast_paths.py"
FAST_PATH_LISTS = "tests/data/expected/main/cli_fast_paths/"
TESTS = "tests/"
TEST_INPUTS = "tests/data/"
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.MULTILINE)
MODULE_NAME = re.compile(r'"(datamodel_code_generator[\w.]*)"')
TOX = "tox.ini"
TOX_SECTION = re.compile(r"^\[testenv:([^\]]+)\]", re.MULTILINE)
TOX_FACTORS = re.compile(r"\{([^{}]*)\}")
LANES = frozenset({"nightly-tier", "dispatch"})
WORD = re.compile(r"[A-Za-z_]\w*")
SPECIAL = re.compile(
    r"pytest\w*|collect_ignore\w*|(?:setup|teardown)(?:_module|_function)?|setUpModule|tearDownModule|[Tt]est\w*|__\w*__"
)
DYNAMIC = frozenset({"globals", "locals", "vars", "__name__"})
EVALUATORS = frozenset({"eval", "exec"})
NAMESPACE_ARGUMENT = 1
CONSTRUCTORS = frozenset(
    f"builtins.{type_.__name__}"
    for type_ in (
        bool,
        bytes,
        classmethod,
        complex,
        dict,
        float,
        frozenset,
        int,
        list,
        property,
        range,
        set,
        staticmethod,
        str,
        tuple,
    )
)
DEFINITIONS = frozenset({"def", "class"})
VALUES = frozenset({"assign", "annassign", "annotation-only"})
ASSIGNMENTS = VALUES | {"walrus"}
WRITES = frozenset({"subscript-store", "subscript-del", "attribute-store", "attribute-del"})
DEFERRED_SCOPES = frozenset({"function", "lambda"})
CODE = (ast.expr, ast.stmt)
MAP_CAP = 2000
MAP_AGE = timedelta(days=7)
MAP_SCHEMA_VERSION = "1"
MAP_SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE tests(id INTEGER PRIMARY KEY, nodeid TEXT NOT NULL UNIQUE, env TEXT NOT NULL, seconds REAL NOT NULL);
CREATE TABLE linesets(id INTEGER PRIMARY KEY, path TEXT NOT NULL, lines BLOB NOT NULL);
CREATE TABLE test_lines(test INTEGER NOT NULL, lineset INTEGER NOT NULL);
CREATE TABLE reads(path TEXT NOT NULL, test INTEGER NOT NULL);
CREATE TABLE dirs(path TEXT NOT NULL, test INTEGER NOT NULL);
"""
MAP_INDEXES = """
CREATE INDEX linesets_path ON linesets(path);
CREATE INDEX test_lines_lineset ON test_lines(lineset);
CREATE INDEX reads_path ON reads(path);
CREATE INDEX dirs_path ON dirs(path);
"""
MAP_CHUNK = 500


class GitError(Exception):
    """A git command failed, so the diff could not be read."""


def _git_bytes(root: Path, *args: str, ok: tuple[int, ...] = (0,)) -> bytes:
    """Run git and return its output; a status outside `ok` raises, so a failure never reads as an empty diff."""
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)
    if result.returncode not in ok:
        message = f"git {' '.join(args)} failed with status {result.returncode}"
        raise GitError(message)
    return result.stdout


def _git(root: Path, *args: str, ok: tuple[int, ...] = (0,)) -> str:
    """Run git and return its output as text with universal newlines; bytes that are not UTF-8 are kept escaped."""
    return io.TextIOWrapper(io.BytesIO(_git_bytes(root, *args, ok=ok)), "utf-8", "surrogateescape").read()


def _merge_base(root: Path, base: str, head: str | None) -> str:
    """Return the merge base of base and head, or the base when the histories share none."""
    return _git(root, "merge-base", base, head or "HEAD", ok=(0, 1)).strip() or base


def _untracked(root: Path) -> list[str]:
    """Return the untracked files that are not ignored, with their names unquoted."""
    return [path for path in _git(root, "ls-files", "-z", "-o", "--exclude-standard").split("\0") if path]


def _exists(root: Path, head: str | None, path: str) -> bool:
    """Whether the file or directory is in the head commit, or in the working tree without a head."""
    if head is None:
        return (root / path).exists()
    return bool(_git(root, "ls-tree", head, "--", path).strip())


def _changes(root: Path, base: str, head: str | None) -> dict[str, str]:
    """Map each changed path to its diff letter, for base...head or for the merge base and the working tree."""
    left = _merge_base(root, base, head)
    fields = _git(root, "diff", "-z", "--name-status", "--no-renames", left, *([head] if head else [])).split("\0")
    changed = {path: letter[0] for letter, path in zip(fields[0::2], fields[1::2], strict=False)}
    if head is None:
        changed.update(dict.fromkeys(_untracked(root), "A"))
    return changed


def _changed_lines(root: Path, base: str, head: str | None, paths: list[str]) -> list[str]:
    """Return the added and removed lines of the paths; without a head, untracked files count as added."""
    left = _merge_base(root, base, head)
    diff = _git(root, "diff", "-U0", "--no-renames", left, *([head] if head else []), "--", *paths)
    lines = [line[1:] for line in diff.splitlines() if line[:1] in "+-" and line[:3] not in {"+++", "---"}]
    if head is None:
        for path in sorted(set(paths) & set(_untracked(root))):
            lines.extend((root / path).read_text(encoding="utf-8", errors="replace").splitlines())
    return lines


def _hunks(root: Path, left: str, right: str | None, path: str) -> list[tuple[int, int, int, int]]:
    """Return the first line and line count of each hunk of a file's diff, on the left side and on the right one.

    Without `right` the right side is the working tree.
    """
    diff = _git(root, "diff", "-U0", "--no-renames", left, *([right] if right else []), "--", path)
    return [(int(hunk[1]), int(hunk[2] or "1"), int(hunk[3]), int(hunk[4] or "1")) for hunk in HUNK.finditer(diff)]


def _matches(path: str, globs: list[str]) -> bool:
    return any(fnmatchcase(path, glob) for glob in globs)


def mirrors(path: str) -> list[str]:
    """Name the test modules that mirror a source module or a script."""
    if path.startswith(SRC) and path.endswith(".py"):
        directory, _, name = path.removeprefix(SRC).rpartition("/")
        prefix = f"tests/{directory}/" if directory else "tests/"
        stem = name.removesuffix(".py")
        return [f"{prefix}test_{stem}.py", f"{prefix}test_{stem.removeprefix('_')}.py"]
    if path.startswith("scripts/") and path.endswith(".py"):
        return [f"tests/test_{path.rpartition('/')[2].removesuffix('.py')}_script.py"]
    return []


def own_module(path: str) -> bool:
    """Whether a path is a module of the test suite (a test module or a helper), whose change selects its own tests.

    The suite's inputs under tests/data are no such module: the rows of related_tests.toml select their tests.
    """
    return path.startswith(TESTS) and path.endswith(".py") and not path.startswith(TEST_INPUTS)


def test_units(model: SourceModule) -> list[tuple[range, str | None]]:
    """Return the top-level statements of a test module with their lines and the node id suffix they select.

    A `test_*` function and a `Test*` class (the scope whose header the statement starts) are units of their own (a
    parametrized test is its function); any other statement (imports, fixtures, constants, helpers) is module-level
    code, None (a fixture too, even one named `test_*`).
    """
    units: list[tuple[range, str | None]] = []
    for node in model.tree.body:
        scope = model.header_of(node.lineno, node.col_offset)
        prefix = {"function": "test", "class": "Test"}.get(scope.kind if scope else "")
        named = scope is not None and prefix is not None and scope.qualname.startswith(prefix)
        test = named and "pytest.fixture" not in model.decorator_origins(node)
        units.append((model.extent(node), scope.qualname if test and scope else None))
    return units


class _Units:
    """The top-level statements of one side of a test module, read for the tests a change of some of them reaches.

    Each statement is a test (a `test_*` function or `Test*` class), an import, a binding (a value, helper function or
    class a test reaches by its name), inert, or opaque (anything else: what it reaches cannot be read statically).
    Bindings, reads, imports and scopes are the source model's answers.
    """

    def __init__(self, model: SourceModule) -> None:
        self.model = model
        self.module = model.module_scope
        self.reads: dict[ast.AST, Reference] = {reference.node: reference for reference in model.references}
        self.imported: dict[ast.AST, list[Import]] = {}
        self.aliases: dict[ast.AST, Import] = {}
        for item in model.imports:
            self.imported.setdefault(item.node, []).append(item)
            self.aliases.update({item.alias: item} if item.alias is not None else {})
        self.statements = model.tree.body
        self.nodes = [list(ast.walk(node)) for node in self.statements]
        self.tests: list[str | None] = []
        self.kinds: list[str] = []
        self.lines: dict[int, set[int]] = {}
        self.bound: list[frozenset[str]] = []
        self.statement_imports: list[list[Import]] = []
        self.spelled: dict[str, set[int]] = {}
        self.code: set[str] = set()
        self.dynamic: list[int] = []
        self.code_lines = model.code_lines
        self.binders: dict[str, list[tuple[Binding, int]]] = {}
        self.requested = {binding.name for binding in model.bindings() if binding.kind == "param"}
        self.keys: list[str | None] = []
        self.import_sites: dict[str, int] = {}
        hooks = self._hooks()
        for index, (node, (lines, test)) in enumerate(zip(self.statements, test_units(model), strict=True)):
            bindings = self._module_bindings(self.nodes[index])
            for binding in bindings:
                self.binders.setdefault(binding.name, []).append((binding, index))
            imports = self._imports(node)
            if self._hooked(node, hooks):
                kind = "opaque"
            elif test is not None:
                kind = "test"
            elif imports is not None:
                kind = "import"
            elif self._inert(node):
                kind = "inert"
            else:
                kind = "binding" if self._binding(index, bindings) else "opaque"
            self.tests.append(test)
            self.kinds.append(kind)
            self.bound.append(frozenset(binding.name for binding in bindings))
            self.statement_imports.append(imports or [])
            runtime = [str(item.source) for item in imports or [] if not item.typing_only]
            sites = [*runtime, ast.dump(node)] if runtime else []
            self.keys.append(
                sites[-1]
                if sites
                else None
                if kind in {"import", "inert"}
                else " ".join(sorted(self.bound[index])) or ast.dump(node)
            )
            for marker in sites:
                self.import_sites.setdefault(marker, index)
            for line in lines:
                self.lines.setdefault(line, set()).add(index)
            if kind == "import":
                self.code.update(reference.name for item in self.nodes[index] if (reference := self.reads.get(item)))
            if kind in {"import", "inert"}:
                continue
            code, words = self._spelling(self.nodes[index])
            self.code |= code
            for name in code | words:
                self.spelled.setdefault(name, set()).add(index)
            if self._dynamic(self.nodes[index]):
                self.dynamic.append(index)

    def _hooks(self) -> set[str]:
        """Return the module's classes whose subclasses run code when they are created, through module-local bases.

        A class does when it defines `__init_subclass__` or its own creation runs code (`_hooked`).
        """
        classes = [
            (binding.name, node, self.model.scope_defined_by(node))
            for node in self.statements
            if (binding := self.model.binding_at(node)) is not None and binding.kind == "class"
        ]
        hooks: set[str] = set()
        while new := {
            name
            for name, node, scope in classes
            if name not in hooks and ("__init_subclass__" in scope.bindings or self._hooked(node, hooks))
        }:
            hooks |= new
        return hooks

    def _hooked(self, node: ast.stmt, hooks: set[str]) -> bool:
        """Whether a statement is a class whose creation runs code no binding follows: a keyword, a base in `hooks`."""
        if (binding := self.model.binding_at(node)) is None or binding.kind != "class":
            return False
        names = {
            reference.name
            for base in bases(self.model.scope_defined_by(node))
            for item in ast.walk(base)
            if (reference := self.reads.get(item)) is not None
        }
        return any(isinstance(child, ast.keyword) for child in ast.iter_child_nodes(node)) or bool(names & hooks)

    def _deferred(self, node: ast.AST) -> bool:
        """Whether a node runs only when a function or lambda it sits in is called, not when the module is imported."""
        scope: Scope | None = self.model.scope_of(node)
        while scope is not None and scope.kind not in DEFERRED_SCOPES:
            scope = scope.parent
        return scope is not None

    def _module_bindings(self, nodes: list[ast.AST]) -> list[Binding]:
        """Return the module-level names a statement binds when the module is imported (class bodies, defs, ...)."""
        return [
            binding
            for item in nodes
            if (binding := self.model.binding_at(item)) is not None
            and binding.scope is self.module
            and not self._deferred(item)
        ]

    def _imports(self, node: ast.stmt) -> list[Import] | None:
        """Return the imports of an import statement, or None for any other statement.

        An `if TYPE_CHECKING:` block of imports alone counts as imports whose names are bound for type checkers only.
        A star import, a `__future__` import and a lazy import are no such statement: the first two change the meaning
        of names the module never spells, and a lazy one runs its module at a first use, not where it stands.
        """
        found = self.imported.get(node)
        if found is None and isinstance(node, ast.If) and node.body and not node.orelse:
            parts = [self.imported.get(statement) for statement in node.body]
            found = [item for part in parts for item in part or []] if all(parts) else None
            found = found if found and all(item.typing_only for item in found) else None
        if found is None or any(item.kind == "star" or item.source == "__future__" or item.lazy for item in found):
            return None
        return found

    def _inert(self, node: ast.stmt) -> bool:
        """Whether a statement runs nothing a test sees: a docstring, `pass`, an `if __name__ == "__main__":` block.

        The block has no `else`: pytest imports the module under another name, so only the `else` would run.
        """
        if isinstance(node, ast.Pass) or (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)):
            return True
        if not (isinstance(node, ast.If) and not node.orelse and isinstance(test := node.test, ast.Compare)):
            return False
        reference = self.reads.get(test.left)
        main = [item.value if isinstance(item, ast.Constant) else None for item in test.comparators] == ["__main__"]
        equal = [type(item) for item in test.ops] == [ast.Eq]
        return main and equal and reference is not None and reference.name == "__name__"

    def _spelling(self, nodes: list[ast.AST]) -> tuple[set[str], set[str]]:
        """Return the names a statement spells as code, and the words of its strings.

        It spells the names it reads, binds (a test's parameters too: pytest requests a fixture by its parameter's name)
        and the attributes it reads or stores. A string may name a module-level value (`getattr(module, "NAME")`, a
        parametrize argument, a forward reference), so each of its words counts.
        """
        code: set[str] = set()
        words: set[str] = set()
        for item in nodes:
            if (reference := self.reads.get(item)) is not None:
                code.add(reference.name)
            elif (binding := self.model.binding_at(item)) is not None:
                code.add(binding.name)
            elif isinstance(item, ast.Attribute):
                code.add(item.attr)
            elif isinstance(item, ast.Constant) and isinstance(item.value, str):
                words.update(WORD.findall(item.value))
        return code, words

    def _dynamic(self, nodes: list[ast.AST]) -> bool:
        """Whether a statement reads the module's names by a computed name.

        It does through `globals()`, `locals()` and `vars()` (the module's namespace at module level), `__name__`, and
        `eval` or `exec` without a namespace of their own: none passed, an explicit `None`, or one an unpacked argument
        may pass.
        """
        names = {reference.name for item in nodes if (reference := self.reads.get(item)) is not None}
        namespaces = (
            argument(item, NAMESPACE_ARGUMENT, "globals")
            for item in nodes
            if isinstance(item, ast.Call)
            and (callee := self.reads.get(item.func)) is not None
            and callee.name in EVALUATORS
        )
        none = (
            space is None or space is UNKNOWN or (isinstance(space, ast.Constant) and space.value is None)
            for space in namespaces
        )
        return bool(names & DYNAMIC) or any(none)

    def _binding(self, index: int, bindings: list[Binding]) -> bool:
        """Whether a module-level statement only binds names a test reaches by spelling them: a value, helper or class.

        A fixture (pytest finds it by its name), a name pytest reads itself (`pytestmark`, `pytest_*` hooks, xunit setup
        and teardown, dunders, a `test*` callable) and a `unittest.TestCase` class are not: their change keeps the whole
        module. Nor is a statement whose import calls anything but a builtin constructor of literals (a decorator too)
        or stores through an attribute or item: what that code changes is not followed. A value is an assignment of
        names.
        """
        if any(SPECIAL.fullmatch(binding.name) for binding in bindings):
            return False
        node, nodes = self.statements[index], self.nodes[index]
        running = [item for item in nodes if not (isinstance(item, CODE) and self._deferred(item))]
        if self._calls(running) or self._writes(running):
            return False
        code, _ = self._spelling(nodes)
        definition = self.model.binding_at(node)
        if definition is not None and definition.kind in DEFINITIONS:
            return definition.kind == "def" or not {"TestCase", "__test__"} & code
        kinds = {binding.kind for binding in bindings}
        return bool(kinds & VALUES) and kinds <= ASSIGNMENTS and not self.model.clauses(node) and "fixture" not in code

    def _calls(self, nodes: list[ast.AST]) -> bool:
        """Whether the nodes call anything but a builtin constructor of literals (`frozenset({"a"})`, `@property`).

        Decorators count as calls. An argument that is no literal (a name, a starred or `**` argument) may run code
        when the constructor iterates or converts it.
        """
        calls = [item for item in nodes if isinstance(item, ast.Call)]
        callees = {self.model.origin(item.func) for item in calls}
        callees.update(
            origin for item in nodes if isinstance(item, ast.stmt) for origin in self.model.decorator_origins(item)
        )
        arguments = [value for item in calls for value in (*item.args, *(keyword.value for keyword in item.keywords))]
        return not callees <= CONSTRUCTORS or not all(map(_literal, arguments))

    def _writes(self, nodes: list[ast.AST]) -> bool:
        """Whether the nodes store or delete an attribute or an item."""
        return any(
            isinstance(item, (ast.Attribute, ast.Subscript)) and self.model.use_of(item.value) in WRITES
            for item in nodes
        )

    def meaning(self, name: str) -> tuple[object, ...]:
        """Return what the module binds a name to: each statement binding it, in order (an import by what it names)."""
        return tuple(
            (item.typing_only, item.kind, str(item.source), str(item.target))
            if (item := self.aliases.get(binding.node)) is not None
            else ast.dump(self.statements[index])
            for binding, index in self.binders.get(name, [])
        )

    def effect_only(self, index: int) -> bool:
        """Whether an import makes a name available that no code of the module spells: one kept for its effect.

        Such an import (an imported autouse fixture, a module run for what it registers) reaches tests that never spell
        its name. `import a.b` makes `a` and its attribute `b` available; an import for type checkers has no effect. The
        test of an `if TYPE_CHECKING:` block of imports reads its name.
        """
        needed: set[str] = set()
        for item in self.statement_imports[index]:
            if item.typing_only or item.bound is None:
                continue
            dotted = item.source.split(".") if isinstance(item.source, str) else []
            plain = item.kind == "import" and dotted[:1] == [item.bound]
            needed.update([item.bound, *dotted[1:]] if plain else [item.bound])
        return not needed <= self.code

    def statements_at(self, numbers: range) -> set[int]:
        """Return the statements the code lines `numbers` fall in (blank and comment-only lines change nothing)."""
        return {index for number in numbers if number in self.code_lines for index in self.lines.get(number, ())}

    def reach(self, names: set[str]) -> tuple[set[str], set[str]] | None:
        """Return the tests whose statements spell one of the names and the names reached, or None for all.

        The names the bindings that spell them bind are followed to a fixpoint; an opaque statement spelling one gives
        None. A statement that reads the module's names by a computed name (`_dynamic`) spells every name.
        """
        reached = set(names)
        pending = list(names)
        queue = list(self.dynamic) if names else []
        visited: set[int] = set()
        tests: set[str] = set()
        while queue or pending:
            if not queue:
                queue = list(self.spelled.get(pending.pop(), ()))
                continue
            if (index := queue.pop()) in visited:
                continue
            visited.add(index)
            match self.kinds[index]:
                case "opaque":
                    return None
                case "binding":
                    new = self.bound[index] - reached
                    reached |= new
                    pending.extend(new)
                case _:
                    tests.update([test] if (test := self.tests[index]) else [])
        return tests, reached


def _literal(node: ast.expr) -> bool:
    """Whether an expression is a literal `ast.literal_eval` reads; a starred argument is none."""
    try:
        ast.literal_eval(node)
    except (ValueError, TypeError):
        return False
    return True


def _reordered(units: list[_Units]) -> bool:
    """Whether a module or an import statement both sides hold runs after other statements on one side than the other.

    An import runs its module where it stands and reads the names it binds there, so moving it across another import or
    a statement both sides hold may change what either sees. A module counts by its first import, an import statement
    by its text.
    """
    common = {key for key in units[0].keys if key is not None} & set(units[1].keys)
    after = [
        {marker: common.intersection(side.keys[:index]) for marker, index in side.import_sites.items()}
        for side in units
    ]
    return any(after[0][marker] != after[1][marker] for marker in after[0].keys() & after[1].keys())


def _reached(units: list[_Units], touched: list[set[int]]) -> tuple[set[str], set[str]] | None:
    """Return the tests and module-level names a change of the `touched` statements reaches, or None for all.

    A changed test selects itself; a changed binding selects the tests that spell the names it binds; a changed import
    those that spell a name whose meaning differs between the sides, or all when it is kept for its effect
    (`_Units.effect_only`), binds a name a parameter requests (an imported fixture may be autouse) or moved across
    other statements or imports (`_reordered`); a changed opaque statement all.
    """
    tests: set[str] = set()
    names: set[str] = set()
    requested = units[0].requested | units[1].requested
    imports = False
    for side, indices in zip(units, touched, strict=True):
        for index in indices:
            match side.kinds[index]:
                case "opaque":
                    return None
                case "import":
                    meant = {name for name in side.bound[index] if units[0].meaning(name) != units[1].meaning(name)}
                    if side.effect_only(index) or meant & requested:
                        return None
                    names |= meant
                    imports = True
                case "test":
                    tests.update([test] if (test := side.tests[index]) else [])
                case "binding":
                    names |= side.bound[index]
    if imports and _reordered(units):
        return None
    reached = set(names)
    for side in units:
        if (found := side.reach(names)) is None:
            return None
        tests |= found[0]
        reached |= found[1]
    return tests, reached


def _source(root: Path, revision: str | None, path: str) -> SourceModule | None:
    """Return the source model of a Python file at a revision (the working tree for None), or None if it is unreadable.

    The bytes are decoded as Python decodes a source file (the PEP 263 cookie or UTF-8, universal newlines); text it
    could not decode or parse, or a form the source model has no rule for, gives None, which each caller answers the
    conservative way.
    """
    data = (root / path).read_bytes() if revision is None else _git_bytes(root, "show", f"{revision}:{path}")
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        text = io.TextIOWrapper(io.BytesIO(data), encoding).read()
        return SourceModule(text, path, _dotted(path))
    except (SyntaxError, UnicodeDecodeError, SourceModelError):
        return None


def _changed_tests(
    root: Path, base: str, head: str | None, path: str, letter: str
) -> tuple[list[str], set[str] | None]:
    """Return the node ids a change of a test-suite module selects and the module-level names it reaches (None: all).

    A new module selects itself and reaches no name (its importers change their own import lines). A side the source
    model cannot read or a change `_reached` cannot follow selects the module and reaches every name; otherwise the
    `test_*` functions and `Test*` classes it reaches that the head holds. A helper module (not `test_*.py`) is read
    the same way: it holds no test, so what it selects are the importers `_importer_tests` finds for the names reached.
    """
    if letter == "A":
        return [path], set()
    left = _merge_base(root, base, head)
    if (old := _source(root, left, path)) is None or (new := _source(root, head, path)) is None:
        return [path], None
    units = [_Units(old), _Units(new)]
    touched: list[set[int]] = [set(), set()]
    for hunk in _hunks(root, left, head, path):
        for side, (first, count) in enumerate((hunk[:2], hunk[2:])):
            touched[side] |= units[side].statements_at(range(first, first + count))
    if (reached := _reached(units, touched)) is None:
        return [path], None
    present = {name for name in units[1].tests if name is not None}
    return [f"{path}::{name}" for name in sorted(present & reached[0])], reached[1]


def _dotted(path: str) -> str:
    """Return the dotted name of a module file of the repository (`a/b.py` or the package `a/b/__init__.py`)."""
    return path.removesuffix(".py").removesuffix("/__init__").replace("/", ".")


def _plugins(units: _Units) -> set[str]:
    """Return the module names a conftest.py lists in its module-level `pytest_plugins` (a string or a sequence)."""
    if units.model.path.rpartition("/")[2] != "conftest.py":
        return set()
    value = units.model.constant("pytest_plugins")
    names = [value] if isinstance(value, str) else value if isinstance(value, (tuple, list)) else []
    return {name for name in names if isinstance(name, str)}


def _importer_reach(units: _Units, module: str, names: set[str] | None) -> tuple[set[str], set[str]] | None:
    """Return the tests and names a module reaches through what it imports of `module`'s `names` (None: all).

    It binds such a name (`from m import NAME as LOCAL`) or the module itself (`import m as LOCAL`, `from p import m`);
    the names it binds are followed as a changed import's are in `_reached`. The whole module (None) is reached when
    such an import cannot be read (a star or computed one) or, where pytest reads fixtures (a test module or a
    conftest.py), binds a requested fixture or is kept for its effect; elsewhere an unspelled import re-exports.
    """
    local: set[str] = set()
    for item in units.model.imports:
        if item.source == module and item.kind in {"star", "dynamic"}:
            return None
        itself = (item.target if item.kind == "from" else item.source) == module
        named = item.kind == "from" and item.source == module
        if itself or (named and (names is None or str(item.target).rpartition(".")[2] in names)):
            local.update([item.bound] if item.bound is not None else [])
    fixtures = units.model.path.rpartition("/")[2].startswith(("test_", "conftest."))
    sites = [index for index, items in enumerate(units.statement_imports) if any(i.bound in local for i in items)]
    if fixtures and (local & units.requested or any(units.effect_only(index) for index in sites)):
        return None
    return units.reach(local)


def _importer_tests(root: Path, head: str | None, changed: dict[str, set[str] | None]) -> set[str]:
    """Return the node ids the changed names of test modules reach in the test-suite modules that import them.

    Each importer of the head is read like the changed module (`_importer_reach`); the names it reaches are followed
    into its own importers (chains, re-exports), each name once; each importer is read once. An importer reached whole
    selects itself; a conftest.py reached at all, or one registering the module in `pytest_plugins` (loaded whole),
    selects the test modules below it (`_below`).
    """
    nodes: set[str] = set()
    done: dict[str, set[str] | None] = {}
    read: dict[str, _Units | None] = {}
    pending = list(changed.items())
    while pending:
        path, names = pending.pop()
        if (known := done.get(path, set())) is None or (names is not None and names <= known):
            continue
        done[path] = None if names is None else known | names
        module = _dotted(path)
        word = module.rpartition(".")[2]
        found = _git(
            root, "grep", "-zlwFe", word, *([head] if head else []), "--", "tests/*.py", f":!{TEST_INPUTS}", ok=(0, 1)
        )
        for importer in (line.removeprefix(f"{head}:") for line in found.split("\0") if line):
            if importer not in read:
                model = _source(root, head, importer)
                read[importer] = None if model is None else _Units(model)
            if (units := read[importer]) is not None and module in _plugins(units):
                nodes.update({importer}, _below(root, head, importer))  # loaded whole; the conftest's own names stay
                continue
            if units is None or (reached := _importer_reach(units, module, names)) is None:
                nodes.update({importer}, _below(root, head, importer))
                pending.append((importer, None))
                continue
            nodes.update(f"{importer}::{test}" for test in reached[0])
            if reached[0] or reached[1]:
                nodes.update(_below(root, head, importer))
            pending.append((importer, reached[1]))
    return nodes


def _below(root: Path, head: str | None, path: str) -> set[str]:
    """Return the test modules below a changed conftest.py, which reach its fixtures by name, not by import."""
    directory, _, name = path.rpartition("/")
    if name != "conftest.py":
        return set()
    found = _git(
        root,
        *("grep", "-zlFe", "def test_", "-e", "class Test", *([head] if head else [])),
        *("--", f"{directory}/*.py", f":!{TEST_INPUTS}"),
        ok=(0, 1),
    )
    return {
        module
        for line in found.split("\0")
        if (module := line.removeprefix(f"{head}:")).rpartition("/")[2].startswith("test_")
    }


def _module_name(path: str) -> str | None:
    """Return the dotted name of a package module file (`a/b.py` or `a/b/__init__.py`), or None for other paths."""
    if not (path.startswith(SRC) and path.endswith(".py")):
        return None
    parts = ["datamodel_code_generator", *path.removeprefix(SRC).removesuffix(".py").split("/")]
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _fast_path_modules(root: Path, base: str, head: str | None) -> set[str]:
    """Return the modules the stored fast-path lists name: from the merge base, or the working tree without a head."""
    if head is None:
        files = [path.read_text(encoding="utf-8") for path in sorted((root / FAST_PATH_LISTS).glob("fast_paths_*.txt"))]
    else:
        left = _merge_base(root, base, head)
        names = _git(root, "ls-tree", "-z", "--name-only", left, FAST_PATH_LISTS).split("\0")
        files = [
            _git(root, "show", f"{left}:{name}") for name in names if name.rpartition("/")[2].startswith("fast_paths_")
        ]
    return {name for text in files for name in MODULE_NAME.findall(text)}


def _row_paths(root: Path, base: str, head: str | None, changed: dict[str, str], rule: dict) -> list[str]:
    """Return the changed paths that fire a row: it matches the path, and an added or removed line its pattern."""
    status = rule.get("status")
    hit = [
        path
        for path, letter in changed.items()
        if _matches(path, rule["paths"])
        and not _matches(path, rule.get("exclude", []))
        and (status is None or letter in status)
    ]
    if hit and "pattern" in rule:
        pattern = re.compile(rule["pattern"])
        hit = [path for path in hit if any(pattern.search(line) for line in _changed_lines(root, base, head, [path]))]
    return sorted(hit)


def _fired(root: Path, base: str, head: str | None, changed: dict[str, str], rules: list[dict]) -> list[dict]:
    """Return the rows a change fires: a changed path matches, and an added or removed line matches the pattern."""
    return [rule for rule in rules if _row_paths(root, base, head, changed, rule)]


def row_paths(root: Path, base: str, head: str | None, rules: list[dict], row: str) -> list[str]:
    """Return the sorted changed paths that fire the row with the id `row`; an unknown id raises KeyError.

    The payload suite reads the inputs the `payload-inputs` row names this way: each input holds its own cases.
    """
    rule = next((rule for rule in rules if rule["id"] == row), None)
    if rule is None:
        raise KeyError(row)
    return _row_paths(root, base, head, _changes(root, base, head), rule)


def select(root: Path, base: str, head: str | None, rules: list[dict]) -> list[str]:
    """Return the sorted node ids the diff selects: changed tests, mirrors and every row that fires."""
    changed = _changes(root, base, head)
    nodes: set[str] = set()
    reached: dict[str, set[str] | None] = {}
    for path, letter in changed.items():
        if letter == "D":
            continue
        if own_module(path) and _exists(root, head, path):
            found, names = _changed_tests(root, base, head, path, letter)
            nodes.update(found, _below(root, head, path))
            reached[path] = names
        nodes.update(next(([test] for test in mirrors(path) if _exists(root, head, test)), []))
    nodes.update(_importer_tests(root, head, reached))
    listed = _fast_path_modules(root, base, head)
    if any(_module_name(path) in listed for path, letter in changed.items() if letter != "D") and _exists(
        root, head, FAST_PATH_TEST
    ):
        nodes.add(FAST_PATH_TEST)
    for rule in _fired(root, base, head, changed, rules):
        nodes.update(test for test in rule.get("tests", []) if _exists(root, head, test.partition("::")[0]))
    return sorted(nodes)


def select_envs(root: Path, base: str, head: str | None, rules: list[dict]) -> dict[str, list[str]]:
    """Map each environment the diff needs, sorted by name, to the ids of the rows that ask for it."""
    envs: dict[str, list[str]] = {}
    for rule in _fired(root, base, head, _changes(root, base, head), rules):
        for env in rule.get("envs", []):
            envs.setdefault(env, []).append(rule["id"])
    return dict(sorted(envs.items()))


def encode_lines(lines: Iterable[int]) -> bytes:
    """Return the map's form of a set of line numbers: bit n of a little-endian integer stands for line n."""
    value = 0
    for line in lines:
        value |= 1 << line
    return value.to_bytes((value.bit_length() + 7) // 8, "little")


def _span(first: int, last: int) -> int:
    """Return the bits of the lines first to last, in the form `encode_lines` writes."""
    return (1 << (last + 1)) - (1 << first)


def _pre_image(hunks: list[tuple[int, int, int, int]]) -> set[int]:
    """Return the left side's lines a diff changes; a pure insertion counts the lines on both sides of it."""
    return {
        line for first, count, _, _ in hunks for line in (range(first, first + count) if count else (first, first + 1))
    }


def _mover(hunks: list[tuple[int, int, int, int]]) -> Callable[[int], int | None]:
    """Return a function moving a left line to the right side of a diff, or to None where the diff rewrote it."""

    def move(line: int) -> int | None:
        delta = 0
        for first, count, _, new_count in hunks:
            if first <= line < first + count:
                return None
            if first + max(count, 1) <= line:
                delta += new_count - count
        return line + delta

    return move


class _Layout:
    """The functions and statements of one side of a Python file, by line, through the source model."""

    def __init__(self, model: SourceModule) -> None:
        self.model = model
        statements = [self.model.statement_at(scope.line) for scope in self.model.scopes if scope.kind == "function"]
        clauses = [clause for item in statements if item is not None for clause in self.model.clauses(item)[:1]]
        self.functions = [(clause.header.start, clause.suite.start, clause.suite.stop - 1) for clause in clauses]

    def function_at(self, line: int) -> tuple[int, int, int] | None:
        """Return the innermost function whose header or body holds the line: header line, first body line, last."""
        return max((item for item in self.functions if item[0] <= line <= item[2]), default=None)

    def bits(self, line: int, move: Callable[[int], int | None], other: _Layout) -> int | None:
        """Return the lines of `other` a changed line stands for, or None when only the whole file can answer.

        A body line stands for its statement's first line (a compound one by its header) and itself; a header line,
        or a body line no statement holds (a blank or comment line, such as the lines around an insertion), for the
        body of the function `other` holds at the moved header; a line outside functions or one the diff rewrote
        stands for none.
        """
        if (function := self.function_at(line)) is None:
            return None
        header, body, _ = function
        statement = self.model.statement_at(line)
        if line < body or statement is None:
            moved = move(header)
            target = next((item for item in other.functions if item[0] == moved), None)
            return None if target is None else _span(target[1], target[2])
        lines = [move(number) for number in {self.model.extent(statement).start, line}]
        return None if None in lines else sum(1 << number for number in set(lines) if number is not None)


@dataclass(frozen=True)
class MapAnswer:
    """What the dependency map adds to a selection: node ids, environments, and notes on the map."""

    nodes: frozenset[str] = frozenset()
    envs: frozenset[str] = frozenset()
    notes: tuple[str, ...] = ()


class DependencyMap:
    """A per-test dependency map read from its SQLite file (tables in the module docstring)."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        meta = dict(self.connection.execute("SELECT key, value FROM meta").fetchall())
        self.commit: str = meta["commit"]
        self.built: str = meta["built"]
        self.schema: str | None = meta.get("schema")

    def tests(self, table: str, path: str) -> set[int]:
        """Return the tests that read the path (`reads`) or listed the directory (`dirs`)."""
        return {test for (test,) in self.connection.execute(f"SELECT test FROM {table} WHERE path = ?", (path,))}

    def sets(self, path: str) -> list[tuple[int, set[int]]]:
        """Return each line set of the file with the tests that ran it."""
        found: dict[int, tuple[int, set[int]]] = {}
        query = "SELECT l.id, l.lines, t.test FROM linesets l JOIN test_lines t ON t.lineset = l.id WHERE l.path = ?"
        for lineset, lines, test in self.connection.execute(query, (path,)):
            found.setdefault(lineset, (int.from_bytes(lines, "little"), set()))[1].add(test)
        return list(found.values())

    def nodes(self, ids: set[int]) -> list[tuple[str, str]]:
        """Return the node id and environment of each test."""
        ordered = sorted(ids)
        chunks = (ordered[start : start + MAP_CHUNK] for start in range(0, len(ordered), MAP_CHUNK))
        return [
            (nodeid, env)
            for chunk in chunks
            for nodeid, env in self.connection.execute(
                f"SELECT nodeid, env FROM tests WHERE id IN ({','.join('?' * len(chunk))})", chunk
            )
        ]


def _python_units(
    root: Path, left: str, head: str | None, path: str, depmap: DependencyMap
) -> list[tuple[str, set[int]]]:
    """Return the units a changed Python file selects through the map: one per changed line, and the whole file once.

    A file one side lacks, or whose base or map-commit source the source model cannot read, selects the whole file
    alone. A changed line only the whole file answers adds the whole file once, beside the units of the other lines,
    which keep their own tests.
    """
    if not (sets := depmap.sets(path)):
        return []
    whole = (path, {test for _, tests in sets for test in tests})
    if not _exists(root, depmap.commit, path) or not _exists(root, left, path):
        return [whole]
    if (old_model := _source(root, left, path)) is None or (new_model := _source(root, depmap.commit, path)) is None:
        return [whole]
    old, new = _Layout(old_model), _Layout(new_model)
    move = _mover(_hunks(root, left, depmap.commit, path))
    units: list[tuple[str, set[int]]] = []
    needs_whole = False
    for line in sorted(_pre_image(_hunks(root, left, head, path))):
        if (bits := old.bits(line, move, new)) is None:
            needs_whole = True
            continue
        units.append((path, {test for lines, tests in sets if lines & bits for test in tests}))
    return [*units, whole] if needs_whole else units


def _map_units(root: Path, left: str, head: str | None, depmap: DependencyMap) -> list[tuple[str, set[int]]]:
    """Return each unit the diff selects through the map, with the file or directory it stands for and its tests."""
    units: list[tuple[str, set[int]]] = []
    for path, letter in sorted(_changes(root, left, head).items()):
        units.append((path, depmap.tests("reads", path)))
        if letter in {"A", "D"}:
            directory = path.rpartition("/")[0]
            units.append((directory, depmap.tests("dirs", directory)))
        if path.endswith(".py"):
            units.extend(_python_units(root, left, head, path, depmap))
    return units


def _map_age(root: Path, left: str, depmap: DependencyMap, now: datetime) -> str:
    """Return the note on the map's commit and age; a stale map is still used, as it only adds tests."""
    old = now - datetime.fromisoformat(depmap.built) > MAP_AGE
    behind = _git(root, "merge-base", depmap.commit, left, ok=(0, 1)).strip() != depmap.commit
    reasons = [
        *([f"older than {MAP_AGE.days} days"] if old else []),
        *(["not an ancestor of the base"] if behind else []),
    ]
    detail = f" ({', '.join(reasons)})" if reasons else ""
    return f"map{' stale' if reasons else ''}: {depmap.commit[:12]} built {depmap.built}{detail}"


def map_selection(root: Path, base: str, head: str | None, path: Path) -> MapAnswer:
    """Return what the map at `path` adds to the selection of the diff; no usable map adds nothing, with a note."""
    if not path.is_file():
        return MapAnswer(notes=(f"map: no map at {path}: selection without it",))
    try:
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as connection:
            depmap = DependencyMap(connection)
            if depmap.schema != MAP_SCHEMA_VERSION:
                return MapAnswer(
                    notes=(
                        f"map: schema {depmap.schema}, this script reads {MAP_SCHEMA_VERSION}: selection without it",
                    )
                )
            if not _git(root, "rev-parse", "--verify", "--quiet", f"{depmap.commit}^{{commit}}", ok=(0, 1)).strip():
                return MapAnswer(
                    notes=(f"map: commit {depmap.commit} is not in this repository: selection without it",)
                )
            return _map_answer(root, base, head, depmap)
    except (sqlite3.Error, KeyError, ValueError, TypeError) as error:
        return MapAnswer(notes=(f"map: unreadable {path} ({error!r}): selection without it",))


def _head_tests(root: Path, head: str | None, path: str) -> dict[str, bool] | None:
    """Return the node id parts of the names a Python file binds in the head, as pytest collects them.

    pytest collects the names in a module's namespace and in a class's namespace and its bases': every name bound at
    module level or in a class body there, whatever binds it (`def`, `class`, an import, an assignment). Each part says
    whether it may hold names it does not spell: a class with a base other than `object`, or a name bound otherwise
    than by `def` or `class` (an imported class carries any members). None when the file is unreadable or binds names
    the source does not spell (a star import, `globals()`, `exec`).
    """
    if (model := _source(root, head, path)) is None or model.dynamic_sites:
        return None
    inherits = {
        scope.node: any(model.origin(base) != "builtins.object" for base in bases(scope))
        for scope in model.scopes
        if scope.kind == "class"
    }
    parts: dict[str, bool] = {}
    for scope in model.scopes:
        if scope.kind not in {"module", "class"} or "<locals>" in scope.qualname:
            continue
        prefix = "" if scope.kind == "module" else f"{scope.qualname.replace('.', '::')}::"
        for name, items in scope.bindings.items():
            opens = any(item.kind != "def" and inherits.get(item.node, True) for item in items)
            parts[prefix + name] = parts.get(prefix + name, False) or opens
    return parts


def _in_head(nodeid: str, heads: dict[str, dict[str, bool] | None]) -> bool:
    """Whether a mapped test may still be in the head: only a test the source shows gone is dropped.

    A deleted file or a name the file no longer binds drops it, and so does a method its class neither defines nor can
    inherit (no base but `object`). A file `_head_tests` cannot answer for keeps it, as does a member of a name that
    may hold names it does not spell (a class with another base, an imported name: neither is followed). A name the
    file does not bind is judged by the nearest enclosing name it binds (a class nested in an imported or inherited
    class). A parameter id is checked by its function.
    """
    file, _, test = nodeid.partition("::")
    if file not in heads:
        return False
    if (parts := heads[file]) is None:
        return True
    if (name := test.partition("[")[0]) in parts:
        return True
    while "::" in name:
        if (name := name.rpartition("::")[0]) in parts:
            return parts[name]
    return False


def _map_answer(root: Path, base: str, head: str | None, depmap: DependencyMap) -> MapAnswer:
    """Return what a usable map adds: the tests of every unit under the cap, the environments, and the notes."""
    left = _merge_base(root, base, head)
    notes = [_map_age(root, left, depmap, datetime.now(UTC))]
    chosen: set[int] = set()
    capped: dict[str, list[int]] = {}
    for path, tests in _map_units(root, left, head, depmap):
        if len(tests) > MAP_CAP:
            capped.setdefault(path, []).append(len(tests))
            continue
        chosen |= tests
    notes.extend(
        f"map: capped {path}: {len(sizes)} of its units select over {MAP_CAP} tests (largest {max(sizes)})"
        for path, sizes in capped.items()
    )
    found = depmap.nodes(chosen)
    files = sorted({nodeid.partition("::")[0] for nodeid, _ in found})
    heads = {file: _head_tests(root, head, file) for file in files if _exists(root, head, file)}
    kept = [(nodeid, env) for nodeid, env in found if _in_head(nodeid, heads)]
    nodes = frozenset(nodeid for nodeid, env in kept if not env)
    envs = frozenset(env for _, env in kept if env)
    notes.append(f"map: {len(nodes)} tests added" + (f", environments {', '.join(sorted(envs))}" if envs else ""))
    return MapAnswer(nodes, envs, tuple(notes))


def _expand(name: str) -> list[str]:
    """Expand the `{a,b}` factor groups of a tox section name, an empty option included."""
    if not (group := TOX_FACTORS.search(name)):
        return [name]
    head, tail = name[: group.start()], name[group.end() :]
    return [expanded for option in group[1].split(",") for expanded in _expand(f"{head}{option}{tail}")]


def _tox_envs(root: Path) -> set[str]:
    """Return the environment names tox.ini defines, factor groups expanded."""
    text = (root / TOX).read_text(encoding="utf-8") if (root / TOX).exists() else ""
    return {env for section in TOX_SECTION.findall(text) for env in _expand(section)}


def problems(root: Path, rules: list[dict]) -> list[str]:
    """One line per row without an incident, with a repeated id, an unknown environment or a missing target."""
    found: list[str] = []
    seen: set[str] = set()
    known = (_tox_envs(root) if any(rule.get("envs") for rule in rules) else set()) | LANES
    for rule in rules:
        if rule["id"] in seen:
            found.append(f"{rule['id']}: the id is used twice")
        seen.add(rule["id"])
        if not rule.get("incident"):
            found.append(f"{rule['id']}: no incident")
        if not (rule.get("tests") or rule.get("envs")):
            found.append(f"{rule['id']}: selects no test and no environment")
        if rule.get("envs") and not rule.get("prs"):
            found.append(f"{rule['id']}: envs without the pull requests of their incident (prs)")
        found.extend(f"{rule['id']}: unknown environment {env}" for env in rule.get("envs", []) if env not in known)
        for test in rule.get("tests", []):
            file, _, function = test.partition("::")
            path = root / file
            if not path.exists() or (
                function and not re.search(rf"^\s*def {function}\(", path.read_text("utf-8"), re.MULTILINE)
            ):
                found.append(f"{rule['id']}: missing target {test}")
    return found


def _selection(root: Path, args: argparse.Namespace, rules: list[dict], depmap: MapAnswer) -> list[str]:
    """Return the lines the arguments ask for: a row's changed paths, the environments or the test node ids."""
    if args.paths_of:
        return row_paths(root, args.base, args.head, rules, args.paths_of)
    if args.envs:
        envs = select_envs(root, args.base, args.head, rules)
        for env in depmap.envs:
            envs.setdefault(env, []).append("map")
        return [f"{env}\t{','.join(ids)}" for env, ids in sorted(envs.items())]
    return sorted({*select(root, args.base, args.head, rules), *depmap.nodes})


def main(argv: list[str] | None = None) -> int:
    """Print the selection of a diff, or check that every row's target exists."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="the commit the change is measured against")
    parser.add_argument("--head", help="the commit with the change (default: the working tree)")
    parser.add_argument("--rules", type=Path, default=RULES, help="the rows to read (default: related_tests.toml)")
    parser.add_argument(
        "--check",
        action="store_true",
        help="list the rows with a problem (missing target, unknown environment, no incident) and exit 1 if any",
    )
    parser.add_argument(
        "--envs",
        action="store_true",
        help="print the environments the change needs, each with the rows that ask for it, instead of the tests",
    )
    parser.add_argument(
        "--paths-of",
        metavar="ROW",
        help="print the changed paths that fire the row with this id, instead of the tests",
    )
    parser.add_argument(
        "--map",
        type=Path,
        metavar="FILE",
        help="add the tests a per-test dependency map (SQLite, tables in this script's docstring) selects",
    )
    args = parser.parse_args(argv)
    rules = tomllib.loads(args.rules.read_text(encoding="utf-8"))["rule"]
    root = Path.cwd()
    if args.check:
        found = problems(root, rules)
        sys.stdout.write("".join(f"{line}\n" for line in found))
        return 1 if found else 0
    if not args.base:
        parser.error("--base is required unless --check is given")
    try:
        depmap = map_selection(root, args.base, args.head, args.map) if args.map and not args.paths_of else MapAnswer()
        sys.stderr.write("".join(f"{line}\n" for line in depmap.notes))
        lines = _selection(root, args, rules, depmap)
    except GitError as error:
        sys.stderr.write(f"related_tests: {error}\n")
        return 2
    except KeyError as error:
        sys.stderr.write(f"related_tests: no row has the id {error}\n")
        return 2
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
