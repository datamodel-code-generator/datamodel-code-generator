"""The preset names of a tree, and the test functions that run its newest dated preset, read through the source model.

`scripts/declared_changes.py` reads the dated presets each side ships through `preset_names`, and
`tests/test_declared_changes_script.py` checks the table of newest-preset runs (`scripts/_change_records.py`
`NEWEST_PRESET_TESTS`) against `newest_preset_runs`. Standard library only, like the static check that copies it.
"""

from __future__ import annotations

import ast
import contextlib
from bisect import bisect_left
from typing import TYPE_CHECKING

from scripts._source_model import SourceModule, SourceTree

if TYPE_CHECKING:
    from pathlib import Path

PRESET_NAMES = "src/datamodel_code_generator/preset_names.py"
PRESET_ALIAS = "PresetName"
RELEASES_READ = "max(PRESET_RELEASES)"
"""What a definition reads where it calls `max` on a `PRESET_RELEASES` table: the newest preset release."""
NEWEST_PRESET_READERS = frozenset({
    "datamodel_code_generator.preset.latest_preset_name",
    "datamodel_code_generator.preset.get_latest_preset_name",
    "scripts.build_preset_docs._get_latest_preset_name_by_prefix",
    RELEASES_READ,
})
"""What returns the newest dated preset of the tree: three functions, and `max(PRESET_RELEASES)` in a test."""
UNFOLLOWED = frozenset({"unbound", "unreadable", "cycle"})
"""The kinds of `Definition` that lead nowhere: such a name counts as the module-level name it is."""


def preset_names(text: str) -> list[str]:
    """Return the preset names a `preset_names.py` lists in its `PresetName` alias."""
    names: list[str] = []
    for binding in SourceModule(text, PRESET_NAMES).module_scope.bindings.get(PRESET_ALIAS, []):
        if isinstance(value := binding.value, ast.Subscript):
            with contextlib.suppress(ValueError):
                literal = ast.literal_eval(value.slice)
                names += [
                    name for name in (literal if isinstance(literal, tuple) else (literal,)) if isinstance(name, str)
                ]
    return names


def _module_level(tree: SourceTree, path: str, known: dict[str, frozenset[str]]) -> frozenset[str]:
    """Return the module-level definitions a dotted path names (`module.name`), following imports and re-exports."""
    if path in known:
        return known[path]
    parts = path.split(".")
    module = next(
        (head for size in range(len(parts) - 1, 0, -1) if (head := ".".join(parts[:size])) in tree.paths), None
    )
    if module is None:
        known[path] = frozenset({path})
        return known[path]
    name = path.removeprefix(f"{module}.").partition(".")[0]
    found = {
        f"{item.module}.{item.name}" if item.name else item.module
        for item in tree.definition(module, name)
        if item.kind not in UNFOLLOWED
    }
    known[path] = frozenset(found or {f"{module}.{name}"})
    return known[path]


def definition_reads(
    tree: SourceTree, module: str, fixtures: dict[str, list[str]], known: dict[str, frozenset[str]]
) -> dict[str, set[str]]:
    """Return what each module-level definition of a module of the tree reads, by the definitions it leads to.

    A module-level statement owns its lines and those after the statement before it (its decorators among them);
    every name and attribute chain loaded there counts by the definitions it leads to (a module by its name; a name of
    the module that leads nowhere, such as one bound twice or one a class body falls back to, by itself), a call of
    `max` on a `PRESET_RELEASES` table as `RELEASES_READ`, and a top-level function reads the conftest fixtures its
    parameters name (`fixtures`, by name), as pytest passes them. `known` keeps the definitions of dotted paths between
    calls.
    """
    model = tree.module(module)
    root = model.module_scope.node
    statements = root.body if isinstance(root, ast.Module) else []
    if not statements:
        return {}
    ends = [statement.end_lineno or statement.lineno for statement in statements]
    owners: list[set[str]] = [set() for _ in statements]

    def at(line: int) -> set[str]:
        return owners[min(bisect_left(ends, line), len(owners) - 1)]

    for name, bindings in model.module_scope.bindings.items():
        for binding in bindings:
            at(binding.line).add(f"{module}.{name}")
    nodes = list(ast.walk(root))
    parents = {id(node.value): node for node in nodes if isinstance(node, ast.Attribute)}
    reads: dict[str, set[str]] = {}
    for reference in (reference for reference in model.references if reference.context == "load"):
        expr: ast.expr = reference.node
        resolution = model.resolve(reference.node)
        bound_here = any(
            read.scope is model.module_scope and read.bindings for read in (resolution, resolution.fallback) if read
        )
        paths = {path for path, _ in model.origins(expr)} or (
            {f"{module}.{reference.mangled}"} if bound_here else set()
        )
        while (parent := parents.get(id(expr))) is not None:
            expr = parent
            paths |= {path for path, _ in model.origins(expr)}
        for owner in at(reference.line):
            reads.setdefault(owner, set()).update(*(_module_level(tree, path, known) for path in paths))
    for scope in model.scopes:
        if scope.parent is model.module_scope and scope.kind == "function":
            parameters = [
                name
                for name, bindings in scope.bindings.items()
                if any(binding.kind == "param" for binding in bindings)
            ]
            used = reads.setdefault(f"{module}.{scope.qualname}", set())
            used.update(fixture for name in parameters for fixture in fixtures.get(name, []))
    for call in nodes:
        if (
            isinstance(call, ast.Call)
            and model.origin(call.func) == "builtins.max"
            and any((model.origin(argument) or "").endswith(".PRESET_RELEASES") for argument in call.args)
        ):
            for owner in at(call.lineno):
                reads.setdefault(owner, set()).add(RELEASES_READ)
    return {owner: read for owner, read in reads.items() if read}


def newest_preset_runs(root: Path) -> set[str]:
    """Return the test functions under ``root``'s tests/ that reach a reader of the newest preset, as `path::name`.

    The source model follows names through the imports of tests/ and scripts/ modules, the attributes of imported
    modules and re-exports; a conftest fixture counts where a test function's parameter names it. Out of reach: dynamic
    imports, and src, which is not read.
    """
    tree = SourceTree(root, ["tests", "scripts"])
    read = [name for name in tree.paths if not name.startswith("tests.data.")]
    fixtures: dict[str, list[str]] = {}
    for module in read:
        if module.rpartition(".")[2] == "conftest":
            for name in tree.module(module).module_scope.bindings:
                fixtures.setdefault(name, []).append(f"{module}.{name}")
    reads: dict[str, set[str]] = {}
    known: dict[str, frozenset[str]] = {}
    for module in read:
        reads |= definition_reads(tree, module, fixtures, known)
    reaching = set(NEWEST_PRESET_READERS)
    while grown := {owner for owner, used in reads.items() if owner not in reaching and used & reaching}:
        reaching |= grown
    tests = {
        f"{module}.{name}": f"{module.replace('.', '/')}.py::{name}"
        for module in read
        if module.startswith("tests.")
        for name, bindings in tree.module(module).module_scope.bindings.items()
        if name.startswith("test_") and any(binding.kind == "def" for binding in bindings)
    }
    return {test for key, test in tests.items() if key in reaching}


__all__ = [
    "NEWEST_PRESET_READERS",
    "PRESET_ALIAS",
    "PRESET_NAMES",
    "RELEASES_READ",
    "UNFOLLOWED",
    "definition_reads",
    "newest_preset_runs",
    "preset_names",
]
