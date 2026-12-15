"""Where the finality check (``finality.py``) freezes each row of ``ATTRIBUTE_FACTS``, and who may still write it then.

A row this list does not name freezes at B1, when ``RENDER_PREPARATION`` begins; from then on a pass that changes it is
``frozen``. A row named here freezes at its ``point`` (B1, B2 when ``IMPORTS`` begins, or render when ``RENDER``
begins), and a pass whose code lives in one of its ``writers`` (the module below the package, as ``parse.run_pass``
finds it) may still change it after that point, until render. Render changes only the rows that freeze at render, and
only from their writers. The groups below are the writes after B1 of today's pipeline, measured over the e2e suite; a
change that needs a new late writer adds its module here, with the reason of its group.

``ORDERING_READS`` lists the facts constructor ordering reads from the fields of the bases of a model, which must not
change between the ordering and B2 (``ordering-input``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from typing_extensions import final

from scripts.fact_tables import Fact, FreezePoint, RenderFact

__all__ = ["FREEZES", "ORDERING_READS", "Freeze"]

_RENDER_PREP: Final = "parser._passes.render_prep"
_TYPE_ALIASES: Final = "parser._passes._type_aliases"
_DEFAULTS: Final = "parser._passes._defaults"
_CONSTRUCTOR_ORDER: Final = "parser._passes._constructor_order"
_BACKEND_CONFIG: Final = "parser._passes._backend_config"
_RENDERED_NULLABILITY: Final = "parser._passes._rendered_nullability"
_IMPORT_ALIASES: Final = "parser._passes._import_aliases"
_IMPORTS: Final = "parser._passes.imports"
_PARSER: Final = "parser.base"


@final
@dataclass(frozen=True, slots=True)
class Freeze:
    """Where a row freezes, and the modules whose passes may still write it after that point."""

    point: FreezePoint
    writers: frozenset[str] = frozenset()


def _group(point: FreezePoint, writers: tuple[str, ...], *rows: str) -> dict[str, Freeze]:
    freeze = Freeze(point, frozenset(writers))
    return dict.fromkeys(rows, freeze)


FREEZES: Final[dict[str, Freeze]] = {
    # Render preparation writes rendered nullability once.
    **_group(FreezePoint.B1, (_RENDERED_NULLABILITY,), "DataType.is_optional"),
    # Constructor ordering orders the fields, and lets a model write fields by assignment.
    **_group(FreezePoint.B1, (_CONSTRUCTOR_ORDER,), "DataModel.fields", "DataModelFieldBase.use_annotated"),
    # Type alias updates write alias bodies and quote forward references, with the presentation they need.
    **_group(
        FreezePoint.B1,
        (_TYPE_ALIASES,),
        "DataType.use_standard_collections",
        "DataType.use_union_operator",
        "DataModel.has_forward_reference",
        "DataModelFieldBase.data_type",
    ),
    # The structured imports of the parser and the decided import aliases rewrite the types that name an import.
    **_group(FreezePoint.B1, (_IMPORT_ALIASES, _PARSER), "DataType.import_", "DataType.python_type", "DataType.type"),
    # Defaults and keyword arguments that name an import follow its alias; render preparation validates (in
    # ``render_prep``), converts and builds the defaults.
    **_group(
        FreezePoint.B1,
        (_IMPORT_ALIASES, _PARSER, _RENDER_PREP, _DEFAULTS),
        "DataType.kwargs",
        "DataModelFieldBase.default",
    ),
    # The imports a model adds follow the decided aliases; the backend adds those its hints and interfaces name.
    **_group(FreezePoint.B1, (_IMPORT_ALIASES, _PARSER, _BACKEND_CONFIG), "DataModel._additional_imports"),
    # The alias a type is written under: decided aliases, type alias bodies and the import collection's renames.
    **_group(FreezePoint.B1, (_IMPORT_ALIASES, _TYPE_ALIASES, _IMPORTS), "DataType.alias"),
    # Import collection names enum member classes and builtins that a submodule hides.
    **_group(FreezePoint.B1, (_IMPORTS,), "DataType.enum_member_literals", "DataModel._builtin_name_bindings"),
    # The module render binds the field names that hide an import on the text it writes (#6526).
    **_group(FreezePoint.RENDER, (_IMPORTS,), "DataModel._field_name_bindings"),
}
"""The rows that freeze later than B1 or have late writers, by ``Owner.attribute``."""

ORDERING_READS: Final = frozenset({
    Fact.DEFAULTS,
    Fact.FIELD_NAMES,
    Fact.FIELD_SET,
    Fact.FIELD_TYPES,
    Fact.MODEL_KIND,
    Fact.NULLABLE,
    Fact.REQUIRED,
    RenderFact.ASSIGNMENT_FORM,
    RenderFact.BACKEND_CONFIG,
    RenderFact.CLASS_NAMES,
    RenderFact.FIELD_ORDER,
    RenderFact.FORCED_ASSIGNMENT,
    RenderFact.KEYWORD_ONLY,
    RenderFact.MODULE_IMPORTS,
})
"""The facts constructor ordering reads from the fields of the bases of a model."""
