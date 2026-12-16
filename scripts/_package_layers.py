"""The architecture layers of the package's modules.

`classify_source_path` gives each module of ``src/datamodel_code_generator`` its layer: the callers of a decision home
may name one (``scripts/decision_homes.py``). ``scripts/heki_contracts/layers.toml`` holds the modules of each layer
and its imports and reads. `PackageIndex` reads the package's modules once.
"""

from __future__ import annotations

import contextlib
import sys
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Final, Literal, TypeAlias, get_args

import tomllib

if TYPE_CHECKING:
    import ast

    from scripts._source_model import Scope

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts._source_model import SourceModelError, SourceModule, bases

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = ROOT / "src" / "datamodel_code_generator"
LAYERS_FILE = ROOT / "scripts" / "heki_contracts" / "layers.toml"

Layer: TypeAlias = Literal[
    "entrypoint",
    "parser",
    "parser-passes",
    "parser-core",
    "facts",
    "schema-graph",
    "json-pointer",
    "python-syntax",
    "free-names",
    "name-words",
    "naming",
    "graph-links",
    "container-kinds",
    "context-scope",
    "json-schema",
    "warning-control",
    "message-text",
    "module-paths",
    "openapi-paths",
    "config",
    "input-model",
    "reference",
    "model-composition",
    "output-model",
    "shared-model",
    "target",
    "requirements",
    "constraints",
    "regex",
    "runtime",
    "shared",
]

ROOT_PACKAGE: Final = "datamodel_code_generator"
_PROTOCOL_ORIGINS: Final = frozenset({"typing.Protocol", "typing_extensions.Protocol"})


class PackageIndex:
    """The models of the package's modules, read once, and the names a module takes from another one."""

    def __init__(self, source_root: Path = SOURCE_ROOT) -> None:
        """Start with no module read, in the package directory ``source_root``."""
        self._source_root = source_root.resolve()
        self._models: dict[str, SourceModule | None] = {}
        self._resolved: dict[str, str] = {}

    def file(self, module: str) -> Path | None:
        """Return the file of a module of the package, None for any other module."""
        package, *parts = module.split(".")
        relative = self._source_root.joinpath(*parts)
        paths = (relative.with_name(f"{relative.name}.py"), relative / "__init__.py")
        return next((path for path in paths if package == ROOT_PACKAGE and path.is_file()), None)

    def model(self, module: str) -> SourceModule | None:
        """Return the model of a module of the package, read once; None for any other module or one it refuses."""
        if module not in self._models:
            self._models[module] = None
            if (path := self.file(module)) is not None:
                display = path.resolve().relative_to(self._source_root.parents[1]).as_posix()
                with contextlib.suppress(SourceModelError):
                    self._models[module] = SourceModule(path.read_text(encoding="utf-8"), display, module)
        return self._models[module]

    def resolve(self, origin: str) -> str:
        """Follow a dotted path through the names a module of the package imports from another module.

        ``from datamodel_code_generator.format import import_module`` is ``importlib.import_module``, as the module
        ``format`` binds it; a path that leads nowhere in the package stays as it is.
        """
        if origin not in self._resolved:
            self._resolved[origin] = origin
            parts = origin.split(".")
            for count in range(len(parts) - 1, 0, -1):
                if (model := self.model(".".join(parts[:count]))) is None:
                    continue
                bindings = model.module_scope.bindings.get(parts[count], []) if count == len(parts) - 1 else []
                if len(bindings) == 1 and bindings[0].kind == "import-from" and bindings[0].origin:
                    self._resolved[origin] = self.resolve(bindings[0].origin)
                break
        return self._resolved[origin]


def protocol_bases(model: SourceModule, scope: Scope) -> list[ast.expr]:
    """Return the bases of a class scope that are ``Protocol`` (``Protocol[T]`` too), read by origin."""
    return [base for base in bases(scope) if model.origin(base) in _PROTOCOL_ORIGINS]


@cache
def _layer_patterns() -> tuple[tuple[str, bool, Layer], ...]:
    """Return ``(module, below, layer)`` for each module pattern of ``layers.toml``, most specific first.

    A layer is named by the group ``<layer>-modules`` or, where there is none, by the importers of its
    ``<layer>-import`` table; ``shared`` has no pattern, and the model package is the two layers no contract names.
    A pattern is a module, or ``<module>.*`` for the module and every module below it (``below``): the longer module
    wins, and a module alone wins over ``<module>.*``.
    """
    document = tomllib.loads(LAYERS_FILE.read_text(encoding="utf-8"))
    tables = {table["name"]: table["importers"] for table in document["import-boundaries"]}
    patterns = [
        (pattern.removesuffix(".*"), pattern.endswith(".*"), layer)
        for layer in get_args(Layer)
        for pattern in document["groups"].get(f"{layer}-modules", tables.get(f"{layer}-import", []))
    ]
    patterns += [(f"{ROOT_PACKAGE}.model", False, "model-composition"), (f"{ROOT_PACKAGE}.model", True, "output-model")]
    return tuple(sorted(patterns, key=lambda item: (len(item[0]), not item[1]), reverse=True))


def classify_source_path(path: Path) -> Layer:
    """Return the layer ``layers.toml`` names for the module at ``path``; a module it does not name is ``shared``."""
    parts = path.resolve().relative_to(SOURCE_ROOT).with_suffix("").parts
    module = ".".join((ROOT_PACKAGE, *parts[: len(parts) - (parts[-1] == "__init__")]))
    return next(
        (
            layer
            for name, below, layer in _layer_patterns()
            if module == name or (below and module.startswith(f"{name}."))
        ),
        "shared",
    )
