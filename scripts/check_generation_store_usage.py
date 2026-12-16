"""Check the attribute-to-fact table against the sources.

The checker imports the attribute-to-fact table (``ATTRIBUTE_FACTS`` in ``scripts/fact_tables.py``) and reads the
store mutation API (``GENERATION_STORE_MUTATION_METHODS``, the names of ``SITE_EFFECTS`` and ``NO_SITE_EFFECT`` in
``parser/generation.py``) and the declarations of the model graph through ``scripts/_source_model.py``. It refuses a
row that names a store operation the store does not have and a second row of one attribute, and reports an attribute
a model-graph class declares without a row: heki can judge a write only of an attribute some row names. A row whose
kind, facts or access contradict each other is refused when ``scripts/fact_tables.py`` builds it, and its freeze
point is derived there.

heki checks the writes themselves: the ``graph-writes`` contract of ``scripts/heki_contracts/store.toml`` names the
attributes of the rows, and ``scripts/heki_baseline.toml`` records the writes outside store operations that
exist today. A row that names nothing its owner declares is heki's (``unmatched-contract-entries``). The project checks
of tests/test_build_heki_contracts_script.py hold the rest over ``heki inspect --project``: a row that names an
attribute only a base class declares, a write of a ``__dict__`` key no row names, and a ``cached_property``, which
writes its own name into ``__dict__``, on a class the table describes or one deriving from it that no cache row names.
"""

from __future__ import annotations

import argparse
import ast
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from scripts._source_model import Reference
    from scripts._source_model import Scope as ModelScope
    from scripts.fact_tables import AttributeFact

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts._source_model import SourceModelError, SourceModule, Unreadable
from scripts.fact_tables import ATTRIBUTE_FACTS as TABLE_ROWS
from scripts.fact_tables import Access

ROOT = Path(__file__).resolve().parents[1]

SOURCE_ROOT = Path("src/datamodel_code_generator")
GENERATION_STORE_MODULE = SOURCE_ROOT / "parser" / "generation.py"
FACTS_MODULE = Path("scripts/fact_tables.py")
DECLARATION_MODULES = (SOURCE_ROOT / "types.py", SOURCE_ROOT / "reference.py", SOURCE_ROOT / "model")
COMPILED_TEMPLATE_DIRECTORY = "_compiled_templates"

SETATTR_ORIGINS = frozenset({"builtins.setattr", "builtins.object.__setattr__"})
"""What a call writes an attribute through, by origin: aliases of them, at any level, are the same call."""

PARSER_STATE_OWNERS = frozenset({"ModuleContext", "Parser"})
"""Owners whose rows describe parser run state: the declarations of the model graph skip them."""

GRAPH_ROOT_CLASSES = frozenset({"DataModel", "DataModelFieldBase", "DataType", "Reference"})
PACKAGE = "datamodel_code_generator"


_MODELS: dict[tuple[Path, str], SourceModule] = {}


def _display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def _module_name(path: Path) -> str:
    """Return the dotted name of a repository module (``src/`` dropped), or none for a file outside the repository."""
    try:
        relative = path.resolve().relative_to(ROOT)
    except ValueError:
        return ""
    parts = relative.with_suffix("").parts
    parts = parts[1:] if parts[:1] == ("src",) else parts
    return ".".join(parts[:-1] if parts[-1:] == ("__init__",) else parts)


def read_model(path: Path) -> SourceModule:
    """Return the source model of a file; it raises `SourceModelError` for a module the model cannot read."""
    text = path.read_text(encoding="utf-8")
    key = (path.resolve(), text)
    if (model := _MODELS.get(key)) is None:
        model = _MODELS[key] = SourceModule(text, _display_path(path), _module_name(path))
    return model


def _model_or_error(path: Path) -> SourceModule | SourceModelError:
    try:
        return read_model(path)
    except SourceModelError as error:
        return error


def _literal_names(model: SourceModule, name: str) -> frozenset[str]:
    """Return the strings of the literal set, or the keys of the literal dict, that a module binds ``name`` to once.

    The literal may be built with ``frozenset(...)``, ``dict(...)`` or ``MappingProxyType(...)``.
    """
    if isinstance(value := model.constant(name), Unreadable) and not model.bindings(name, model.module_scope):
        msg = f"{name} was not found"
        raise RuntimeError(msg)
    if isinstance(value, Unreadable) or not isinstance(value, (set, frozenset, Mapping)):
        msg = f"{name} must be a literal set or dict of strings"
        raise TypeError(msg)
    if not all(isinstance(item, str) for item in value):
        msg = f"{name} must contain only literal strings"
        raise TypeError(msg)
    return frozenset(value)


def _load_generation_store_mutation_methods() -> frozenset[str]:
    """Return the store mutations: the keys of ``SITE_EFFECTS`` and the names of ``NO_SITE_EFFECT``."""
    model = read_model(ROOT / GENERATION_STORE_MODULE)
    return _literal_names(model, "SITE_EFFECTS") | _literal_names(model, "NO_SITE_EFFECT")


GENERATION_STORE_MUTATION_METHODS = _load_generation_store_mutation_methods()


def _ensure_generation_store_api(method_name: str) -> str:
    if method_name not in GENERATION_STORE_MUTATION_METHODS:
        msg = f"{method_name!r} is not a registered GenerationStore mutation API"
        raise RuntimeError(msg)
    return method_name


def checked_rows(rows: tuple[AttributeFact, ...]) -> tuple[AttributeFact, ...]:
    """Return the rows; refuse a row naming an operation the store does not have, or a second row of one attribute."""
    seen: set[tuple[str, str]] = set()
    for row in rows:
        for store_op in row.store_ops:
            _ensure_generation_store_api(store_op)
        if (row.owner, row.attribute) in seen:
            msg = f"ATTRIBUTE_FACTS has two rows for {row.owner}.{row.attribute}"
            raise ValueError(msg)
        seen.add((row.owner, row.attribute))
    return rows


ATTRIBUTE_FACTS = checked_rows(TABLE_ROWS)


def _declared_name(row: AttributeFact) -> str:
    """Return the attribute a class declares for a row: the dict of a ``name["key"]`` row, else the attribute."""
    return row.attribute.partition("[")[0] if row.access is Access.ITEM else row.attribute


@dataclass(frozen=True)
class Violation:
    """A problem of the table: a row the sources contradict, or a declaration without a row."""

    path: Path
    line: int
    column: int
    message: str
    function: str = "<module>"
    target: str = ""

    def format(self) -> str:
        """Format violation for CLI output."""
        return f"{self.path.as_posix()}:{self.line}:{self.column}: {self.message} (in {self.function})"


def _attribute_chain(node: ast.AST) -> tuple[str, ...]:
    names: list[str] = []
    current = node
    while isinstance(current, ast.Attribute):
        names.append(current.attr)
        current = current.value
    if isinstance(current, ast.Name):
        names.append(current.id)
    names.reverse()
    return tuple(names)


def _bound_targets(target: ast.AST) -> Iterator[ast.AST]:
    """Yield the targets an assignment binds, looking into tuple, list and starred targets only."""
    match target:
        case ast.Tuple(elts=items) | ast.List(elts=items):
            for item in items:
                yield from _bound_targets(item)
        case ast.Starred(value=starred):
            yield from _bound_targets(starred)
        case _:
            yield target


def _type_names(model: SourceModule, node: ast.expr | None) -> set[str]:
    """Return the names an annotation gives in its type positions: each name, and the last part of each chain."""
    return set() if node is None else {ast.unparse(item).rpartition(".")[2] for item in model.type_expressions(node)}


@cache
def _spellings(model: SourceModule) -> dict[ast.AST, Reference]:
    """Return the name occurrence of each name node of a model's tree."""
    return {reference.node: reference for reference in model.references}


def _spelled(model: SourceModule, node: ast.AST) -> str | None:
    """Return the name a node spells when it is a name, else None."""
    return reference.name if (reference := _spellings(model).get(node)) is not None else None


def iter_python_files(paths: Iterable[Path]) -> list[Path]:
    """Return the Python files below ``paths``, without the compiled templates."""
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files.extend(sorted(path.rglob("*.py")))
        elif path.suffix == ".py":
            files.append(path)
    return [path for path in files if COMPILED_TEMPLATE_DIRECTORY not in path.parts]


def _unreadable(path: Path, error: SourceModelError) -> Violation:
    return Violation(path, 0, 0, f"the source model cannot read this module: {error}", target="unreadable-source")


@dataclass(frozen=True)
class _ClassDeclaration:
    path: Path
    model: SourceModule
    scope: ModelScope
    bases: tuple[str, ...]


def _scope_chain(scope: ModelScope | None) -> Iterator[ModelScope]:
    """Yield ``scope`` and the scopes around it, innermost first."""
    current = scope
    while current is not None:
        yield current
        current = current.parent


def _imported_names(model: SourceModule, declared: ModelScope) -> tuple[set[str], dict[str, str]]:
    """Return the names a class sees imported from outside the package, and package imports by local name.

    The bases of a class are read where the class is declared: the imports of the scopes around it count, an import
    inside one of its methods binds no name there.
    """
    visible = {id(item) for item in _scope_chain(declared.parent)}
    external: set[str] = set()
    internal: dict[str, str] = {}
    for item in model.imports:
        if id(item.scope) not in visible or item.bound is None:
            continue
        if item.kind == "import":
            external.add(item.bound)
        elif item.kind == "from" and item.alias is not None:
            if not item.level and not str(item.source).startswith(PACKAGE):
                external.add(item.bound)
            else:
                internal[item.bound] = item.alias.name
    return external, internal


def _class_declarations(models: Iterable[tuple[Path, SourceModule]]) -> dict[str, list[_ClassDeclaration]]:
    declarations: dict[str, list[_ClassDeclaration]] = {}
    for path, model in models:
        for scope in model.scopes:
            if scope.kind == "class":
                external, internal = _imported_names(model, scope)
                bases = tuple(
                    internal.get(chain[-1], chain[-1])
                    for base in scope.node.bases
                    if (chain := _attribute_chain(base)) and chain[0] not in external
                )
                declarations.setdefault(scope.code_name, []).append(_ClassDeclaration(path, model, scope, bases))
    return declarations


def _graph_ancestry(name: str, declarations: dict[str, list[_ClassDeclaration]]) -> tuple[str, ...]:
    ancestry: list[str] = []
    pending = [name]
    while pending:
        if (current := pending.pop()) in ancestry:
            continue
        ancestry.append(current)
        for declaration in declarations.get(current, ()):
            pending.extend(declaration.bases)
    return tuple(ancestry) if GRAPH_ROOT_CLASSES & set(ancestry) else ()


def _declared_attributes(declaration: _ClassDeclaration) -> Iterator[tuple[str, ast.AST]]:
    model = declaration.model
    for statement in declaration.scope.node.body:
        match statement:
            case ast.AnnAssign(target=target, annotation=annotation) if (
                (name := _spelled(model, target)) is not None
                and not name.isupper()
                and "ClassVar" not in _type_names(model, annotation)
            ):
                yield name, statement
            case ast.FunctionDef() | ast.AsyncFunctionDef():
                yield from _self_attribute_writes(model, statement)


def _self_attribute_writes(model: SourceModule, function: ast.AST) -> Iterator[tuple[str, ast.AST]]:
    """Yield the attributes a method sets on ``self`` by assignment or by ``setattr`` with a literal name."""
    for child in ast.walk(function):
        targets: list[ast.AST] = []
        match child:
            case ast.Assign(targets=assigned):
                targets = [node for target in assigned for node in _bound_targets(target)]
            case ast.AnnAssign(target=annotated) | ast.AugAssign(target=annotated):
                targets = [annotated]
            case ast.Call(func=func, args=[receiver, ast.Constant(value=str() as name), *_]) if (
                _spelled(model, receiver) == "self" and model.origin(func) in SETATTR_ORIGINS
            ):
                yield name, child
        for target in targets:
            if isinstance(target, ast.Attribute) and _attribute_chain(target.value) == ("self",):
                yield target.attr, target


def table_problems(
    *, rows: tuple[AttributeFact, ...] | None = None, declaration_paths: Iterable[Path] | None = None
) -> list[Violation]:
    """Report model-graph attributes without a row.

    A row that names nothing its owner declares is heki's: ``unmatched-contract-entries`` reports it.
    """
    table = ATTRIBUTE_FACTS if rows is None else rows
    paths = [ROOT / path for path in DECLARATION_MODULES] if declaration_paths is None else declaration_paths
    read = [(path, _model_or_error(path)) for path in iter_python_files(paths)]
    problems = [_unreadable(path, model) for path, model in read if isinstance(model, SourceModelError)]
    declarations = _class_declarations((path, model) for path, model in read if isinstance(model, SourceModule))
    rows_by_owner: dict[str, set[str]] = {}
    for row in table:
        rows_by_owner.setdefault(row.owner, set()).add(_declared_name(row))
    for name, entries in sorted(declarations.items()):
        ancestry = _graph_ancestry(name, declarations)
        for declaration in entries:
            for attribute, node in _declared_attributes(declaration):
                if ancestry and not any(attribute in rows_by_owner.get(owner, ()) for owner in ancestry):
                    problems.append(
                        Violation(
                            path=declaration.path,
                            line=getattr(node, "lineno", 0),
                            column=getattr(node, "col_offset", 0) + 1,
                            message=f"{name}.{attribute} has no ATTRIBUTE_FACTS row in {FACTS_MODULE.as_posix()}",
                            function=name,
                            target=attribute,
                        )
                    )
    return problems


def check_default_targets() -> list[Violation]:
    """Check the table against the declarations of the package."""
    return table_problems()


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    if violations := check_default_targets():
        print("ATTRIBUTE_FACTS problems found:", file=sys.stderr)
        for violation in violations:
            print(violation.format(), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
