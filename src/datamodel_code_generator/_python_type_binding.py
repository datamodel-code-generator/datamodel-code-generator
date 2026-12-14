"""Immutable binding between Python type expressions and generated imports."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Final

from datamodel_code_generator._container_kinds import GIVEN_CONTAINERS
from datamodel_code_generator._python_type_annotation import (
    PythonTypeBoundName,
    PythonTypeEllipsis,
    PythonTypeExpr,
    PythonTypeName,
    PythonTypeRuntimeSymbol,
    iter_python_type_expr_built_leaves,
    iter_union_choices,
    literal_values_beside_none,
    rewrite_python_type_expr,
)
from datamodel_code_generator.imports import _import_key

if TYPE_CHECKING:
    from collections.abc import Callable, Hashable, Mapping

    from datamodel_code_generator.imports import Import, _ImportKey

_KNOWN_TYPING_MODULES: Final[frozenset[str]] = frozenset({"collections.abc", "typing", "typing_extensions"})
_KNOWN_TYPING_NAMES: Final[frozenset[str]] = frozenset({
    *GIVEN_CONTAINERS,
    "Annotated",
    "Any",
    "Callable",
    "Optional",
    "Type",
    "Union",
})
"""The container classes an ``x-python-type`` names (``GIVEN_CONTAINERS``) and the typing forms that Pydantic builds,
which ``_KNOWN_TYPING_MODULES`` bind (``BoundPythonType.names_class_outside``)."""


@dataclass(frozen=True, slots=True)
class BoundPythonType:
    """A semantic annotation and the ordered imports that bind its names.

    Rendered text is intentionally not cached here. The expression remains the
    source of truth until the final DataType string boundary, preventing a later
    code-generation phase from reparsing output produced by an earlier phase.

    ``definitions`` are the bare names that name a definition of the document, each with the path of the Reference of
    its model, in the order they were bound: the type names those models as a ``$ref`` to them does, and writes each
    name as the model is named where the type is written (``bound_python_type_data_type``).
    """

    expression: PythonTypeExpr
    imports: tuple[Import, ...]
    definitions: tuple[tuple[str, str], ...] = ()

    def __deepcopy__(self, _memo: Mapping[int, object]) -> BoundPythonType:
        """Share the immutable binding across copied model graphs."""
        return self

    def names_class_outside(self, is_builtin: Callable[[str], bool]) -> bool:
        """Return whether the annotation names a class other than the builtins and the known typing classes and forms.

        A bare name is known where ``is_builtin`` accepts it, a bound name by the import that binds it
        (``_KNOWN_TYPING_NAMES`` from ``_KNOWN_TYPING_MODULES``: ``typing.List``, never ``ast.List``), and ``...`` names
        no class. The leaves read are those Pydantic builds (``iter_python_type_expr_built_leaves``).
        """

        def known(leaf: PythonTypeExpr) -> bool:
            if isinstance(leaf, PythonTypeName):
                return is_builtin(leaf.value)
            if isinstance(leaf, PythonTypeBoundName):
                return leaf.import_from in _KNOWN_TYPING_MODULES and leaf.import_name in _KNOWN_TYPING_NAMES
            return isinstance(leaf, PythonTypeEllipsis)

        return not all(known(leaf) for leaf in iter_python_type_expr_built_leaves(self.expression))

    def literal_values_beside_none(self) -> tuple[object, ...] | None:
        """Return the values other than None of the ``Literal`` the annotation is, where it holds None beside them."""
        return literal_values_beside_none(self.expression)

    def union_choices(self) -> tuple[Hashable, ...]:
        """Return the types other than None the annotation joins in its unions (``iter_union_choices``)."""
        return (*iter_union_choices(self.expression),)

    def builtin_name(self) -> str | None:
        """Return the name of the builtin the annotation is, written bare (``float``) or bound (``builtins.float``)."""
        expression = self.expression
        if isinstance(expression, PythonTypeName):
            return expression.value
        if isinstance(expression, PythonTypeBoundName) and expression.import_from == "builtins":
            return expression.import_name
        return None


def alias_bound_python_type(
    bound_type: BoundPythonType,
    aliases: dict[_ImportKey, Import],
) -> BoundPythonType:
    """Alias imports and their semantic leaves together without a text round trip."""
    module_aliases: dict[str, str] = {}
    imports: list[Import] = []
    changed = False
    for import_ in bound_type.imports:
        if (aliased_import := aliases.get(_import_key(import_))) is None:
            imports.append(import_)
            continue
        changed = True
        imports.append(aliased_import)
        if import_.from_ is None:
            module_aliases[import_.alias or import_.import_] = aliased_import.alias or aliased_import.import_

    if not changed:
        return bound_type

    def alias_leaf(expression: PythonTypeExpr) -> PythonTypeExpr:
        match expression:
            case PythonTypeBoundName() as bound_name:
                if aliased_import := aliases.get((bound_name.import_from, bound_name.import_name)):
                    return PythonTypeBoundName(
                        aliased_import.alias or aliased_import.import_,
                        bound_name.import_from,
                        bound_name.import_name,
                    )
            case PythonTypeRuntimeSymbol() as runtime_symbol:
                if alias := module_aliases.get(runtime_symbol.module):
                    return PythonTypeRuntimeSymbol(alias, runtime_symbol.qualname_parts)
        return expression

    return replace(
        bound_type, expression=rewrite_python_type_expr(bound_type.expression, alias_leaf), imports=tuple(imports)
    )


__all__ = [
    "BoundPythonType",
    "alias_bound_python_type",
]
