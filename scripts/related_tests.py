"""Print the test node ids, the environments or a row's paths a diff selects: changed tests, mirrors and table rows.

A changed test function or class of the test suite selects itself, and a changed module-level value, helper or import
the tests that spell the names it binds or may change (through the module's other values and helpers that spell them);
a new module, a helper module or module-level code that cannot be followed (a fixture, a hook, a call, a block)
selects the whole module. A changed source module or script selects its mirror, a module the stored fast-path lists
name the fast-path tests, and the rows of related_tests.toml the tests they name.
"""

from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path
from typing import TYPE_CHECKING

import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts._source_model import SourceModelError, SourceModule

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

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
DYNAMIC = frozenset({"globals", "__name__"})
NAMESPACE_ARGUMENT = 1


class GitError(Exception):
    """A git command failed, so the diff could not be read."""


def _git(root: Path, *args: str, ok: tuple[int, ...] = (0,)) -> str:
    """Run git and return its output; a status outside `ok` raises, so a failure never reads as an empty diff."""
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    if result.returncode not in ok:
        message = f"git {' '.join(args)} failed with status {result.returncode}"
        raise GitError(message)
    return result.stdout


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


def _executed(node: ast.AST, *, class_bodies: bool) -> Iterator[ast.AST]:
    """Yield the nodes of a module-level statement that run when the module is imported.

    A function's or lambda's body runs only when it is called; a class body runs in the class's namespace, entered only
    with `class_bodies`, which also keeps the targets of comprehensions (their own scope) out.
    """
    stack = [node]
    while stack:
        item = stack.pop()
        yield item
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            stack.extend([*item.decorator_list, item.args, *([item.returns] if item.returns else [])])
        elif isinstance(item, ast.Lambda):
            stack.append(item.args)
        elif isinstance(item, ast.ClassDef) and not class_bodies:
            stack.extend([*item.decorator_list, *item.bases, *item.keywords])
        elif isinstance(item, ast.comprehension) and not class_bodies:
            stack.extend([item.iter, *item.ifs])
        else:
            stack.extend(ast.iter_child_nodes(item))


def _names(node: ast.AST) -> tuple[frozenset[str], bool]:
    """Return every name a statement spells, and whether it reads the module's names by a computed name.

    It spells its names, attributes, `global` names and the words of its strings; a computed name is read by
    `globals()`, `__name__`, and `eval` or `exec` without a namespace of their own. A string may name a module-level
    value (`getattr(module, "NAME")`, a parametrize argument, a forward reference), so each of its words counts.
    """
    names: set[str] = set()
    dynamic = False
    for item in ast.walk(node):
        if isinstance(item, ast.Name):
            names.add(item.id)
            dynamic = dynamic or item.id in DYNAMIC
        elif isinstance(item, ast.Call) and isinstance(item.func, ast.Name) and item.func.id in {"eval", "exec"}:
            dynamic = dynamic or (
                len(item.args) <= NAMESPACE_ARGUMENT and all(keyword.arg != "globals" for keyword in item.keywords)
            )
        elif isinstance(item, ast.Attribute):
            names.add(item.attr)
        elif isinstance(item, (ast.Global, ast.Nonlocal)):
            names.update(item.names)
        elif isinstance(item, ast.Constant) and isinstance(item.value, str):
            names.update(WORD.findall(item.value))
    return frozenset(names), dynamic


def _imports(node: ast.stmt) -> list[tuple[str, tuple[object, ...]]] | None:
    """Return the names an import statement binds with what each names, or None for any other statement.

    An `if TYPE_CHECKING:` block of imports alone counts as imports whose names are bound for type checkers only. A star
    import and a `__future__` import are no such statement: they change the meaning of names the module never spells.
    """
    typing_only = (
        isinstance(node, ast.If)
        and not node.orelse
        and isinstance(test := node.test, (ast.Name, ast.Attribute))
        and (test.id if isinstance(test, ast.Name) else test.attr) == "TYPE_CHECKING"
    )
    statements = node.body if typing_only and isinstance(node, ast.If) else [node]
    found: list[tuple[str, tuple[object, ...]]] = []
    for statement in statements:
        if not isinstance(statement, (ast.Import, ast.ImportFrom)):
            return None
        module = statement.module if isinstance(statement, ast.ImportFrom) else None
        level = statement.level if isinstance(statement, ast.ImportFrom) else 0
        if module == "__future__" or any(alias.name == "*" for alias in statement.names):
            return None
        found.extend(
            (
                alias.asname or (alias.name if isinstance(statement, ast.ImportFrom) else alias.name.partition(".")[0]),
                (typing_only, level, module, alias.name, alias.asname),
            )
            for alias in statement.names
        )
    return found


def _inert(node: ast.stmt) -> bool:
    """Whether a statement runs nothing a test sees: a docstring, `pass`, an `if __name__ == "__main__":` block."""
    match node:
        case ast.Expr(value=ast.Constant()) | ast.Pass():
            return True
        case ast.If(test=ast.Compare(left=ast.Name(id="__name__"), comparators=[ast.Constant(value="__main__")])):
            return True
    return False


def _binding(model: SourceModule, node: ast.stmt, bound: frozenset[str]) -> bool:
    """Whether a module-level statement only binds names a test reaches by spelling them: a value, a helper, a class.

    A fixture (pytest finds it by its name), a name pytest reads itself (`pytestmark`, `pytest_*` hooks, xunit setup and
    teardown, dunders, a `test*` callable) and a `unittest.TestCase` class are not: their change keeps the whole module.
    """
    if any(SPECIAL.fullmatch(name) for name in bound):
        return False
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        spelled = {"TestCase", "__test__"} & _code_names(ast.walk(node)) if isinstance(node, ast.ClassDef) else set()
        return not spelled and "pytest.fixture" not in model.decorator_origins(node)
    targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
    names = [item for target in targets for item in ast.walk(target)]
    return (
        bool(targets)
        and all(isinstance(item, (ast.Name, ast.Tuple, ast.List, ast.Starred, ast.Store)) for item in names)
        and "fixture" not in _code_names(_executed(node, class_bodies=True))
    )


def _root(node: ast.expr) -> str | None:
    """Return the name an attribute or item chain starts from (`CASES` of `CASES["a"].append`), if it has one."""
    while isinstance(node, (ast.Attribute, ast.Subscript)):
        node = node.value
    return node.id if isinstance(node, ast.Name) else None


def _code_names(nodes: Iterable[ast.AST]) -> set[str]:
    """Return the names and attributes the nodes spell as code (not in strings)."""
    return {
        item.id if isinstance(item, ast.Name) else item.attr
        for item in nodes
        if isinstance(item, (ast.Name, ast.Attribute))
    }


def _changes_of(nodes: Iterable[ast.AST]) -> tuple[set[str], set[str], set[str]]:
    """Return the names code may change in place, the `global` names it may bind and the names it calls.

    It may change the receiver of a method call, an item or attribute it stores or deletes, and what it passes to a
    call by name; a decorator that is no call is called with what it decorates.
    """
    roots: list[ast.expr] = []
    rebound: set[str] = set()
    called: set[str] = set()
    for item in nodes:
        if isinstance(item, (ast.Attribute, ast.Subscript)) and isinstance(item.ctx, (ast.Store, ast.Del)):
            roots.append(item)
        elif isinstance(item, ast.Global):
            rebound.update(item.names)
        if isinstance(item, ast.Call):
            calls = [(item.func, [*item.args, *(keyword.value for keyword in item.keywords)])]
        elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            calls = [(decorator, []) for decorator in item.decorator_list if not isinstance(decorator, ast.Call)]
        else:
            calls = []
        for function, arguments in calls:
            if isinstance(function, ast.Name):
                called.add(function.id)
                roots.extend(
                    argument.value if isinstance(argument, ast.Starred) else argument for argument in arguments
                )
            else:
                roots.append(function)
    return {name for node in roots if (name := _root(node))}, rebound, called


class _Units:
    """The top-level statements of one side of a test module, read for the tests a change of some of them reaches.

    Each statement is a test (a `test_*` function or `Test*` class), an import, a binding (a value, helper function or
    class a test reaches by its name), inert, or opaque (anything else: what it reaches cannot be read statically).
    """

    def __init__(self, model: SourceModule) -> None:
        self.tests: list[str | None] = []
        self.kinds: list[str] = []
        self.lines: dict[int, set[int]] = {}
        self.bound: list[frozenset[str]] = []
        self.forms: list[dict[str, tuple[object, ...]]] = []
        self.spelled: dict[str, set[int]] = {}
        self.dynamic: list[int] = []
        self.code_lines = model.code_lines
        statements = model.tree.body
        for index, (node, (lines, test)) in enumerate(zip(statements, test_units(model), strict=True)):
            aliases = _imports(node)
            bound = frozenset(
                [name for name, _ in aliases or []]
                + [
                    item.id if isinstance(item, ast.Name) else item.name
                    for item in _executed(node, class_bodies=False)
                    if (isinstance(item, ast.Name) and not isinstance(item.ctx, ast.Load))
                    or isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                ]
            )
            if test is not None:
                kind = "test"
            elif aliases is not None:
                kind = "import"
            elif _inert(node):
                kind = "inert"
            else:
                kind = "binding" if _binding(model, node, bound) else "opaque"
            self.tests.append(test)
            self.kinds.append(kind)
            self.bound.append(bound)
            self.forms.append(dict(aliases or []))
            for line in lines:
                self.lines.setdefault(line, set()).add(index)
            if kind in {"import", "inert"}:
                continue
            spelled, dynamic = _names(node)
            for name in spelled:
                self.spelled.setdefault(name, set()).add(index)
            if dynamic:
                self.dynamic.append(index)
        self.statements = statements
        self.binders: dict[str, list[int]] = {}
        for index, names in enumerate(self.bound):
            for name in names:
                self.binders.setdefault(name, []).append(index)
        external = {name for name, indices in self.binders.items() if all(self.kinds[i] == "import" for i in indices)}
        constant = {
            name
            for name, indices in self.binders.items()
            if all(
                isinstance(node := statements[i], (ast.Assign, ast.AnnAssign))
                and isinstance(node.value, (ast.Constant, ast.JoinedStr))
                for i in indices
            )
        }
        self.changeable = set(self.binders) - external - constant
        self.callables = {
            node.name: node
            for node in statements
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        }

    def meaning(self, name: str) -> tuple[object, ...]:
        """Return what the module binds a name to: each statement binding it, in order (an import by what it names)."""
        return tuple(
            self.forms[index].get(name) or ast.dump(self.statements[index]) for index in self.binders.get(name, [])
        )

    def statements_at(self, numbers: range) -> set[int]:
        """Return the statements the code lines `numbers` fall in (blank and comment-only lines change nothing)."""
        return {index for number in numbers if number in self.code_lines for index in self.lines.get(number, ())}

    def changes(self, index: int) -> set[str]:
        """Return the names a binding binds, and those a statement may change when the module is imported.

        A statement changes what its import-time code changes in place and what the helpers it calls change: what their
        bodies change in place or bind as `global` names, what the helpers they call change, and what they are passed.
        A value bound to a constant alone cannot change in place.
        """
        changed, rebound, called = _changes_of(_executed(self.statements[index], class_bodies=True))
        seen: set[str] = set()
        while pending := (called & set(self.callables)) - seen:
            seen |= pending
            for name in pending:
                more, names, calls = _changes_of(ast.walk(self.callables[name]))
                changed |= more
                rebound |= names
                called |= calls
        own = set(self.bound[index]) if self.kinds[index] == "binding" else set()
        return own | rebound | (changed & self.changeable)

    def reach(self, names: set[str]) -> set[str] | None:
        """Return the tests whose statements spell one of the names, or None when an opaque statement spells one.

        The names the statements that spell them bind or may change are followed to a fixpoint. A statement that reads
        the module's names by a computed name (`_names`) spells every name.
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
            if self.kinds[index] == "opaque":
                return None
            tests.update([test] if (test := self.tests[index]) else [])
            new = self.changes(index) - reached
            reached |= new
            pending.extend(new)
        return tests


def _reached(units: list[_Units], touched: list[set[int]]) -> set[str] | None:
    """Return the tests a change of the `touched` statements of the base and head sides reaches, or None for all.

    A changed test selects itself; a changed binding selects the tests that spell the names it binds or may change; a
    changed import those that spell a name whose meaning differs between the sides; a changed opaque statement all.
    """
    tests: set[str] = set()
    names: set[str] = set()
    for side, indices in zip(units, touched, strict=True):
        for index in indices:
            match side.kinds[index]:
                case "opaque":
                    return None
                case "import":
                    names.update(name for name in side.bound[index] if units[0].meaning(name) != units[1].meaning(name))
                case "test":
                    tests.update([test] if (test := side.tests[index]) else [])
                case "binding":
                    names.update(side.changes(index))
    for side in units:
        if (found := side.reach(names)) is None:
            return None
        tests |= found
    return tests


def _changed_tests(root: Path, base: str, head: str | None, path: str, letter: str) -> list[str]:
    """Return the node ids a change of a test-suite module selects.

    A new module, a helper module (not `test_*.py`), a side the source model cannot read or a change `_reached` cannot
    follow selects the module; otherwise the `test_*` functions and `Test*` classes it reaches that the head holds.
    """
    if letter == "A" or not path.rpartition("/")[2].startswith("test_"):
        return [path]
    left = _merge_base(root, base, head)
    new = (root / path).read_text(encoding="utf-8") if head is None else _git(root, "show", f"{head}:{path}")
    old = _git(root, "show", f"{left}:{path}")
    try:
        sides = [SourceModule(text, path) for text in (old, new)]
    except (SyntaxError, SourceModelError):
        return [path]
    diff = _git(root, "diff", "-U0", "--no-renames", left, *([head] if head else []), "--", path)
    units = [_Units(side) for side in sides]
    touched: list[set[int]] = [set(), set()]
    for match in HUNK.finditer(diff):
        for side, (start, count) in enumerate(((match[1], match[2]), (match[3], match[4]))):
            first = int(start)
            touched[side] |= units[side].statements_at(range(first, first + int(count or "1")))
    if (reached := _reached(units, touched)) is None:
        return [path]
    present = {name for name in units[1].tests if name is not None}
    return [f"{path}::{name}" for name in sorted(present & reached)]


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
    for path, letter in changed.items():
        if letter == "D":
            continue
        if own_module(path) and _exists(root, head, path):
            nodes.update(_changed_tests(root, base, head, path, letter))
        nodes.update(next(([test] for test in mirrors(path) if _exists(root, head, test)), []))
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


def _selection(root: Path, args: argparse.Namespace, rules: list[dict]) -> list[str]:
    """Return the lines the arguments ask for: a row's changed paths, the environments or the test node ids."""
    if args.paths_of:
        return row_paths(root, args.base, args.head, rules, args.paths_of)
    if args.envs:
        return [f"{env}\t{','.join(ids)}" for env, ids in select_envs(root, args.base, args.head, rules).items()]
    return select(root, args.base, args.head, rules)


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
        lines = _selection(root, args, rules)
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
