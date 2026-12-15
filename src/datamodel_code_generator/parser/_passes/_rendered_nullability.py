"""Render preparation of the None each type hint renders (rows in ``freezes.py``)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from datamodel_code_generator.parser._passes._shared import _context_models

if TYPE_CHECKING:
    from datamodel_code_generator.parser._passes._state import _FinalizeState
    from datamodel_code_generator.parser._passes.render_prep import RenderPrepHost

__all__ = [
    "finalize_rendered_nullability",
]


def finalize_rendered_nullability(parser: RenderPrepHost, state: _FinalizeState[Any]) -> None:
    """Write the None each type hint of every model renders, once per node, before imports and rendering read it.

    It runs after the module bodies: the members' hints read the union operator and the quotes that updating type
    aliases writes (row ``legacy-member-null-from-hint-text``).
    """
    seen: set[int] = set()
    for model in _context_models(state.contexts):
        for field in model.fields:
            for data_type in field.data_type.all_data_types:
                if id(data_type) not in seen:
                    seen.add(id(data_type))
                    parser._graph_builder.write_rendered_null(data_type)
