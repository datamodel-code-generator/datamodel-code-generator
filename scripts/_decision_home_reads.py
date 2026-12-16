"""Read the decision homes of scripts/decision_homes.py in the package: where they are defined, and what builders hold.

The record checks of `tests/test_decision_homes.py` and the test that holds the builder contracts of
`scripts/heki_contracts/decisions.toml` to the records read the same builders and held parse methods from here.
"""

from __future__ import annotations

import ast
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, NotRequired, TypedDict

import tomllib

from scripts._package_classes import module_name
from scripts.decision_homes import BuilderHome, Home
from scripts.where import PACKAGE_DIR, SPAN, Page, Repo, scope_name

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from scripts._source_model import Reference, Scope, SourceModule

ROOT = Path(__file__).parents[1]
PACKAGE = "datamodel_code_generator"


@cache
def default_repo() -> Repo:
    """Return the package and the scripts as `scripts/where.py` reads them, through the source model."""
    return Repo(ROOT, Page([], [], [], []))


def missing(home: Home, repo: Repo | None = None) -> str | None:
    """Return what ``src/`` lacks of a home: its module, or a def, class or module-level assignment of its name.

    `Repo.definitions` finds a def or class by its qualified name and a module-level assignment by its name; an import
    defines nothing, so an imported name is no home. The repository is this one unless given.
    """
    repo = repo or default_repo()
    path = f"src/{PACKAGE}/{home.path}"
    if path not in repo.names:
        return f"{path} does not exist"
    if home.name and not any(found.qualname == home.name for found in repo.definitions(home.name, path)):
        return f"{home.path} defines no {home.name}"
    return None


def _covers(site: Home, module: str, scope: str) -> bool:
    """Return whether an adapter site holds a scope: its whole module, its def or class, or a scope within."""
    return site.path == module and (not site.name or scope == site.name or scope.startswith(f"{site.name}."))


DISPATCH = f"{PACKAGE}.parser._schema_dispatch"
"""The module of the dispatch tables, as the names its classes lead to through imports."""
BUILD_INDEX = {f"{DISPATCH}.Row": 2, f"{DISPATCH}.Default": 1}
"""The position of the parse method among the arguments of a table entry that holds one (``build``)."""


class _Reads:
    """The reads of names and attributes in the package's modules, indexed once per module."""

    def __init__(self, repo: Repo, package: str) -> None:
        """Read the modules of the package under the repository."""
        self.repo = repo
        self.package = package
        self.modules = {module: rel for rel, (_, module) in repo.names.items() if rel.startswith(package)}
        self._attributes: dict[str, dict[str, list[tuple[ast.Attribute, Scope]]]] = {}

    def paths(self, word: str = "") -> list[str]:
        """Return the module paths of the package whose text holds a word."""
        return [rel for rel in self.modules.values() if word in self.repo.text(rel)]

    def home_of(self, rel: str, reference: Reference) -> Home | None:
        """Return the def a name of a module leads to: a def of the class body it is read in, or one of a module."""
        model = self.repo.model(rel)
        resolution = model.resolve(reference.node)
        if resolution.scope is not None and resolution.scope.kind == "class" and resolution.bindings:
            return Home(rel.removeprefix(self.package), f"{resolution.scope.qualname}.{reference.name}")
        module, _, name = (model.origin(reference.node) or "").rpartition(".")
        return Home(self.modules[module].removeprefix(self.package), name) if module in self.modules else None

    def attributes(self, rel: str) -> dict[str, list[tuple[ast.Attribute, Scope]]]:
        """Return the attributes a module loads, by name, each with the scope it runs in (a def's body in the def's).

        A def or class statement, its decorators, defaults, bases and annotations run in the scope around it.
        """
        if (found := self._attributes.get(rel)) is None:
            model = self.repo.model(rel)
            defs = {id(scope.node): scope for scope in model.scopes if scope.kind in {"function", "class"}}
            found = self._attributes[rel] = {}
            todo: list[tuple[ast.AST, Scope]] = [(model.tree, model.module_scope)]
            while todo:
                node, scope = todo.pop()
                if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
                    found.setdefault(node.attr, []).append((node, scope))
                inner = defs.get(id(node), scope)
                body = {id(statement) for statement in getattr(node, "body", [])} if inner is not scope else set()
                todo += [(child, inner if id(child) in body else scope) for child in ast.iter_child_nodes(node)]
        return found

    def reads(self, home: Home) -> list[tuple[str, ast.expr, Scope]]:
        """Return the reads of a def by module path: a name that leads to it, or an attribute of its name.

        Name resolution does not follow an attribute (``self.method``, ``module.function``), so every attribute
        spelled as the def's name reads it.
        """
        leaf = home.name.rpartition(".")[2]
        found: list[tuple[str, ast.expr, Scope]] = []
        for rel in self.paths(leaf):
            found += [(rel, node, scope) for node, scope in self.attributes(rel).get(leaf, [])]
            found += [
                (rel, reference.node, reference.scope)
                for reference in self.repo.model(rel).references
                if reference.name == leaf
                and reference.context == "load"
                and not reference.annotation
                and self.home_of(rel, reference) == home
            ]
        return found


def _class_value(repo: Repo, home: Home) -> tuple[SourceModule, ast.expr] | None:
    """Return the module and the value a class attribute or module-level name of a home is assigned once."""
    path = f"src/{PACKAGE}/{home.path}"
    if path not in repo.names:
        return None
    model = repo.model(path)
    owner, _, name = home.name.rpartition(".")
    for scope in model.scopes:
        if scope.qualname == owner and scope.kind == ("class" if owner else "module"):
            values = [binding.value for binding in scope.bindings.get(name, []) if binding.value is not None]
            return (model, values[0]) if len(values) == 1 else None
    return None


def _is_table(model: SourceModule, value: ast.expr) -> bool:
    """Return whether a value is a dispatch table: a call of ``DispatchTable``."""
    return isinstance(value, ast.Call) and model.origin(value.func) == f"{DISPATCH}.DispatchTable"


def _held(model: SourceModule, value: ast.expr) -> list[ast.expr]:
    """Return a table and the values of the names it reads that hold table entries (shared rows), until none is new."""
    held: dict[int, ast.expr] = {}
    todo = [value]
    while todo:
        expr = todo.pop()
        held[id(expr)] = expr
        nodes = {id(node) for node in ast.walk(expr)}
        todo += [
            binding.value
            for reference in model.references
            if id(reference.node) in nodes and reference.context == "load"
            for binding in model.resolve(reference.node).bindings
            if binding.value is not None
            and id(binding.value) not in held
            and any(
                isinstance(call, ast.Call) and model.origin(call.func) in BUILD_INDEX
                for call in ast.walk(binding.value)
            )
        ]
    return list(held.values())


def _builds(held: Iterable[ast.expr], model: SourceModule) -> list[Reference]:
    """Return the parse methods that the entries of held table values name (``Row`` and ``Default``).

    A wrapper call around one (``_then_parse_refs(f)``, ``partial(f, ...)``) names its first argument; an attribute
    (``row.build`` of shared rows, held themselves) and a def a row factory makes inside itself name none.
    """
    names: list[Reference] = []
    references = {id(reference.node): reference for reference in model.references}
    for expr in held:
        for call in ast.walk(expr):
            if not isinstance(call, ast.Call) or (index := BUILD_INDEX.get(model.origin(call.func) or "")) is None:
                continue
            build = next((item.value for item in call.keywords if item.arg == "build"), None)
            build = build or (call.args[index] if len(call.args) > index else None)
            while isinstance(build, ast.Call) and build.args:
                build = build.args[0]
            names += [references[id(build)]] if id(build) in references else []
    return names


def _tables(reads: _Reads) -> list[Home]:
    """Return every class attribute or module-level name of the package assigned a dispatch table."""
    found: list[Home] = []
    for rel in reads.paths("DispatchTable("):
        model = reads.repo.model(rel)
        found += [
            Home(rel.removeprefix(reads.package), f"{scope.qualname}.{name}" if scope.qualname else name)
            for scope in model.scopes
            if scope.kind in {"class", "module"}
            for name, bindings in scope.bindings.items()
            if any(binding.value is not None and _is_table(model, binding.value) for binding in bindings)
        ]
    return found


def _unreached(reads: _Reads, record: BuilderHome) -> list[Home]:
    """Return the parts of a record that the builder does not reach by reads through the parts it reaches."""
    reached = [record.builder]
    left = list(record.parts)
    while more := [
        part
        for part in left
        if any(
            _covers(holder, rel.removeprefix(reads.package), scope_name(scope))
            for rel, _, scope in reads.reads(part)
            for holder in reached
        )
    ]:
        reached += more
        left = [part for part in left if part not in more]
    return left


BuilderContract = TypedDict(
    "BuilderContract",
    {
        "name": str,
        "targets": list[str],
        "allowed-readers": NotRequired[list[str]],
        "allowed-callers": NotRequired[list[str]],
    },
)
"""What the checks read of a ``table:`` (``allowed-readers``) or ``builder:`` (``allowed-callers``) contract."""


@cache
def default_contracts() -> dict[str, list[BuilderContract]]:
    """Return the decision contracts of the repository, ``scripts/heki_contracts/decisions.toml``."""
    return tomllib.loads((ROOT / "scripts" / "heki_contracts" / "decisions.toml").read_text(encoding="utf-8"))


def _dotted(home: Home) -> str:
    """Return the dotted name of a home, as heki names a target."""
    return f"{module_name(home.path)}.{home.name}"


def _builder_contracts(contracts: Mapping[str, list[BuilderContract]]) -> list[tuple[str, set[str], list[str]]]:
    """Return the name, the allowed scopes and the targets of each builder contract of decisions.toml.

    A ``table:`` contract names a dispatch table and the scopes that may read it, a ``builder:`` contract an output's
    class and the scopes that may call it; a scope ``<def>.*`` is the def and what it holds.
    """
    kinds = (("read-owners", "table:", "allowed-readers"), ("call-owners", "builder:", "allowed-callers"))
    return [
        (contract["name"], {scope.removesuffix(".*") for scope in contract[allowed]}, contract["targets"])
        for kind, prefix, allowed in kinds
        for contract in contracts.get(kind, [])
        if contract["name"].startswith(prefix)
    ]


def builder_problems(
    repo: Repo,
    records: Iterable[BuilderHome],
    page: str,
    contracts: Mapping[str, list[BuilderContract]] | None = None,
    package: str = PACKAGE_DIR,
) -> list[str]:
    """Return what is wrong with builder records, their contracts and the dispatch tables of a package.

    A record is wrong where its passage is not on the page or does not name its builder (a code span that ends the
    builder's qualified name), where it states neither or both of a table and a mark, where src/ lacks its builder or a
    part and where the builder does not reach a part. A record states a table where a ``table:`` contract of the
    contracts (``scripts/heki_contracts/decisions.toml`` unless given) lets its builder read it, and a mark where it
    holds one or a ``builder:`` contract lets the builder or a part call its target. A contract that lets no record's
    builder (or part, for a ``builder:`` contract) read or call its targets is wrong, a ``table:`` contract that names
    no dispatch table too, and a dispatch table of the package that no ``table:`` contract names.
    """
    problems: list[str] = []
    reads = _Reads(repo, package)
    flat = " ".join(page.split())
    held = _builder_contracts(default_contracts() if contracts is None else contracts)
    places: dict[str, set[str]] = {"table": set(), "builder": set()}
    for record in records:
        key, name = f"{record.output[:60]}...", record.builder.name
        if " ".join(record.prose.split()) not in flat:
            problems.append(f"{key}: the page has no passage {record.prose!r}")
        elif not any(name == span or name.endswith(f".{span}") for span in SPAN.findall(record.prose)):
            problems.append(f"{key}: the passage does not name {name}")
        own = {
            "table": {_dotted(record.builder)},
            "builder": {_dotted(home) for home in (record.builder, *record.parts)},
        }
        for kind, scopes in own.items():
            places[kind] |= scopes
        kinds = {kind for contract, scopes, _ in held for kind in [contract.partition(":")[0]] if scopes & own[kind]}
        if ("table" in kinds) is bool(record.marks or "builder" in kinds):
            problems.append(f"{key}: a record states either a table or a mark")
        problems += [f"{key}: {gap}" for home in (record.builder, *record.parts) if (gap := missing(home, repo))]
        problems += [f"{key}: the builder does not reach {part.path}:{part.name}" for part in _unreached(reads, record)]
    tables = {_dotted(table): table for table in _tables(reads)}
    for contract, scopes, targets in held:
        if not scopes & places[contract.partition(":")[0]]:
            problems.append(f"{contract}: no builder or part of a record is among its scopes")
        if contract.startswith("table:") and not tables.keys() & set(targets):
            problems.append(f"{contract}: names no dispatch table")
    named = {target for _, _, targets in held for target in targets}
    problems += [
        f"{table.path}:{table.name} is a dispatch table no table contract names"
        for dotted, table in tables.items()
        if dotted not in named
    ]
    return problems


def _holders(repo: Repo, tables: Iterable[Home], package: str) -> list[tuple[str, SourceModule, list[ast.expr]]]:
    """Return the module path, the model and the held values (`_held`) of each table of a package."""
    return [
        (rel, model, held)
        for table in tables
        if (value := _class_value(repo, table)) is not None
        for model, assigned in [value]
        for rel in [f"{package}{table.path}"]
        for held in [_held(model, assigned)]
    ]


def _held_builds(reads: _Reads, holders: Iterable[tuple[str, SourceModule, list[ast.expr]]]) -> set[Home]:
    """Return the defs that the entries of held table values name as their parse methods."""
    return {home for rel, model, held in holders for name in _builds(held, model) if (home := reads.home_of(rel, name))}


def held_parse_methods(repo: Repo, package: str = PACKAGE_DIR) -> list[Home]:
    """Return the parse methods that the entries of the dispatch tables the ``table:`` contracts name hold.

    The ``held:parse-methods`` contract of ``scripts/heki_contracts/decisions.toml`` names them: only the bodies that
    build the tables call them, so each runs only through its table.
    """
    reads = _Reads(repo, package)
    held = _builder_contracts(default_contracts())
    named = {target for contract, _, targets in held if contract.startswith("table:") for target in targets}
    return sorted(_held_builds(reads, _holders(repo, [t for t in _tables(reads) if _dotted(t) in named], package)))


def typed_children_readers(repo: Repo, table: Home, package: str = PACKAGE_DIR) -> list[Home]:
    """Return the scopes of a package whose every read of a recorded table asks it for ``typed_children``.

    Such a scope reads what the rows of the table type, not which row parses a site, so it may read the table besides
    the builder; a scope that also reads the table otherwise (its ``choose``, a name bound to it) is none. heki cannot
    tell the method a read is followed by, so the ``table:`` contracts of ``scripts/heki_contracts/decisions.toml``
    name these scopes as readers.
    """
    reads = _Reads(repo, package)
    parents: dict[str, dict[int, ast.AST]] = {}
    only: dict[Home, bool] = {}
    for rel, node, scope in reads.reads(table):
        if rel not in parents:
            tree = repo.model(rel).tree
            parents[rel] = {id(child): parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        parent = parents[rel].get(id(node))
        home = Home(rel.removeprefix(package), scope_name(scope))
        only[home] = only.get(home, True) and isinstance(parent, ast.Attribute) and parent.attr == "typed_children"
    return sorted(home for home, typed in only.items() if typed)
