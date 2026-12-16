"""The modules, classes and functions of the package as heki names them, read once through the source model.

The heki contract tests (``tests/test_build_heki_contracts_script.py``) hold the hand-written contracts of
``scripts/heki_contracts/`` to the code with them: a module by its dotted name, a class with its bases read by origin,
the members each Protocol declares, and the attribute a fact row names (a ``__dict__`` key constant by its value).
"""

from __future__ import annotations

import ast
import sys
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING, Final

import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts._package_layers import PackageIndex, classify_source_path, protocol_bases
from scripts._source_model import bases
from scripts.fact_tables import Access, AttributeFact
from scripts.where import ASSIGNS, PACKAGE, PACKAGE_DIR, Repo

if TYPE_CHECKING:
    from scripts._source_model import Scope, SourceModule

ROOT = Path(__file__).resolve().parents[1]
VERSION_FILE: Final[str] = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["hatch"][
    "build"
]["hooks"]["vcs"]["version-file"]
"""The module the build's version hook writes into the package: git ignores it, so heki reads no such module."""
SOURCE_ROOT = ROOT / PACKAGE_DIR


def module_name(path: str) -> str:
    """Return the dotted module of a path relative to the package directory."""
    parts = path.removesuffix(".py").split("/")
    return ".".join([PACKAGE, *parts[: -1 if parts[-1] == "__init__" else None]])


def package_modules(repo: Repo) -> dict[str, str]:
    """Return the dotted module of each module path of the package (relative to the repository), as heki reads them.

    The build's version file is left out: it exists only where the package was built, and heki reads no file git
    ignores.
    """
    return {rel: name for rel, (_, name) in repo.names.items() if rel.startswith(PACKAGE_DIR) and rel != VERSION_FILE}


def import_layers(repo: Repo) -> dict[str, list[str]]:
    """Return the modules of the package by their layer (`classify_source_path` of the architecture check)."""
    layers: dict[str, list[str]] = defaultdict(list)
    for rel, module in sorted(package_modules(repo).items()):
        layers[classify_source_path(SOURCE_ROOT / Path(rel).relative_to(PACKAGE_DIR))].append(module)
    return layers


def _constant_values(repo: Repo, name: str) -> set[str]:
    """Return the strings a name is bound to in the package, at module or class level, through aliases of constants."""
    modules = package_modules(repo)
    paths = {module: rel for rel, module in modules.items()}
    values: set[str] = set()
    todo = [(rel, name) for rel in modules if name in repo.text(rel)]
    seen: set[tuple[str, str]] = set()
    while todo:
        rel, wanted = todo.pop()
        if (rel, wanted) in seen:
            continue
        seen.add((rel, wanted))
        model = repo.model(rel)
        for scope in model.scopes:
            for binding in scope.bindings.get(wanted, []) if scope.kind in {"module", "class"} else []:
                value = binding.value if binding.kind in ASSIGNS else None
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    values.add(value.value)
                elif value is not None and (origin := model.origin(value)):
                    module, _, leaf = origin.rpartition(".")
                    todo += [(paths[module], leaf)] if module in paths else []
    return values


def attribute_name(repo: Repo, attribute: str, access: Access) -> str:
    """Return the attribute a fact row names as heki names it: a ``__dict__`` key constant by its value."""
    if access is not Access.DICT_KEY or not attribute.lstrip("_").isupper():
        return attribute
    if len(values := _constant_values(repo, attribute)) != 1:
        message = f"{attribute}: a __dict__ key constant must be bound to one string in the package, found {values}"
        raise SystemExit(message)
    return values.pop()


def container(row: AttributeFact) -> str:
    """Return the dict attribute an ``Access.ITEM`` row names an entry of (``extras`` of ``extras["kw_only"]``)."""
    return row.attribute.partition("[")[0]


def package_functions(repo: Repo) -> set[str]:
    """Return the dotted name of every function and method the package defines."""
    return {
        f"{module}.{scope.qualname}"
        for rel, module in package_modules(repo).items()
        for scope in repo.model(rel).scopes
        if scope.kind == "function"
    }


class Classes:
    """The classes of the package by dotted name, each with its bases read by origin, and its functions."""

    def __init__(self, repo: Repo) -> None:
        """Read the class scopes of the package's modules."""
        index = PackageIndex(repo.root / PACKAGE_DIR)
        self.modules: dict[str, list[str]] = {}
        """The classes by the module that defines them, as ``module`` and ``qualname`` joined by a dot."""
        self.bases: dict[str, list[str]] = {}
        self._scopes: dict[str, tuple[SourceModule, Scope]] = {}
        for rel, module in package_modules(repo).items():
            model = repo.model(rel)
            for scope in model.scopes:
                if scope.kind == "class" and "<locals>" not in scope.qualname:
                    self.modules.setdefault(module, []).append(scope.qualname)
                    self._scopes[f"{module}.{scope.qualname}"] = (model, scope)
                    self.bases[f"{module}.{scope.qualname}"] = [
                        index.resolve(o) for base in bases(scope) if (o := model.origin(base))
                    ]
        self.functions = package_functions(repo)

    def lineage(self, name: str) -> list[str]:
        """Return the class ``name`` and every class it derives from, through bases read by origin."""
        todo, seen = [name], []
        while todo:
            if (current := todo.pop()) not in seen:
                seen.append(current)
                todo += self.bases.get(current, [])
        return seen

    def derives(self, name: str, root: str) -> bool:
        """Return whether the class ``name`` is ``root`` or derives from it."""
        return root in self.lineage(name)

    def definers(self, root: str, name: str) -> list[str]:
        """Return the scopes of the methods ``name`` that ``root`` and the classes deriving from it define."""
        return sorted(
            f"{module}.{qualname}.{name}"
            for module, qualnames in self.modules.items()
            for qualname in qualnames
            if f"{module}.{qualname}.{name}" in self.functions and self.derives(f"{module}.{qualname}", root)
        )


class Protocols:
    """The members the Protocols of the package declare, by name, and the classes of the package, by dotted name."""

    def __init__(self, repo: Repo) -> None:
        """Read the class scopes of the package's modules."""
        self.classes: set[str] = set()
        self.members: dict[str, set[str]] = defaultdict(set)
        for rel, module in package_modules(repo).items():
            model = repo.model(rel)
            for scope in model.scopes:
                if scope.kind != "class" or "<locals>" in scope.qualname:
                    continue
                self.classes.add(f"{module}.{scope.qualname}")
                if protocol_bases(model, scope):
                    for name in scope.bindings:
                        self.members[name].add(f"{module}.{scope.qualname}.{name}")

    def targets(self, target: str) -> list[str]:
        """Return a target and, for a member of a class, the same member of every Protocol that declares its name.

        heki judges a call or read through a value typed with a Protocol by the Protocol's declaration, so a host
        Protocol that declares the member reaches it too.
        """
        owner, _, name = target.rpartition(".")
        protocols = self.members.get(name, set()) if owner in self.classes else set()
        return sorted({target, *protocols})
