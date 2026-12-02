"""The decision phase (L6, ``DECIDE``): the decisions of the parser's registry over the facts final at B1.

``decide`` is called from the pipeline tables of ``parser/_passes/_tables.py`` once the generic base class is
applied; the parser comes in through ``DecideHost``, which ``Parser`` satisfies structurally.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from typing_extensions import Protocol

from datamodel_code_generator.parser._passes._shared import (
    GenerationStoreHost,
    ReplacedRootsHost,
    TargetPythonVersionHost,
    run_unused_models,
)
from datamodel_code_generator.parser._phases import DecisionOptions, _DecisionWriter

if TYPE_CHECKING:
    from collections.abc import Callable

    from datamodel_code_generator.config import ParserConfig
    from datamodel_code_generator.enums import TargetPydanticVersion
    from datamodel_code_generator.parser._passes._state import FinishRun
    from datamodel_code_generator.parser._phases import DecisionPass
    from datamodel_code_generator.parser._pipeline import Runner
    from datamodel_code_generator.types import DataType, DataTypeManager

__all__ = ["DecideHost", "decide"]


class DecideHost(ReplacedRootsHost, GenerationStoreHost, TargetPythonVersionHost, Protocol):
    """The decision registry, the generation store and the type manager of the parser that the decision phase reads."""

    @property
    def _DECISION_PASSES(self) -> tuple[DecisionPass, ...]:  # noqa: N802
        """The decision passes of the parser class, in registry order."""

    @property
    def _copy_model_type(self) -> Callable[[DataType], DataType]:
        """The function that copies a data type tree; every decision copies through it."""

    @property
    def data_type_manager(self) -> DataTypeManager:
        """The type manager of the output model."""

    @property
    def use_tuple_for_closed_arrays(self) -> bool:
        """Whether a closed array is written as a tuple."""

    @property
    def config(self) -> ParserConfig:
        """The configuration of the parser."""

    @property
    def use_annotated(self) -> bool:
        """Whether constraints are written inside ``Annotated``."""

    @property
    def target_pydantic_version(self) -> TargetPydanticVersion | None:
        """The Pydantic version the output targets."""


def decide(parser: DecideHost, runner: Runner, run: FinishRun[Any, Any, Any]) -> None:
    """Seal the facts final at B1 and run the decisions of the registry on them in its order, when it holds any."""
    if not (decisions := tuple(d for d in parser._DECISION_PASSES if d.when is None or d.when(parser))):
        return
    unused = run_unused_models(parser, run)
    modules = [(ctx.module_key, unused.written(ctx.models)) for ctx in run.contexts]
    manager = parser.data_type_manager
    keywords = manager.member_constraint_keywords
    version = parser.target_python_version.version_key
    member_options = {"use_annotated": parser.use_annotated, "target_pydantic_version": parser.target_pydantic_version}
    facts = parser.generation_store.seal_facts(
        modules,
        lambda data_type, model_of: keywords(data_type, version, model_of),
        DecisionOptions(
            keeps_tuples=parser.use_tuple_for_closed_arrays,
            user_imports=bool(parser.config.additional_imports),
            kept_rows=frozenset()
            if parser.config.read_set_item_fields_in_class_order
            else frozenset({"legacy-unique-sets-class-fields-unread"}),
        ),
        lambda member, member_keywords: manager.constrained_string_member(member, member_keywords, **member_options),
    )
    writer = _DecisionWriter(parser._graph_builder, parser._copy_model_type)
    for decision in decisions:
        runner.run_decision(decision, facts, writer)
    run.decisions = writer.outcome(model for _, models in modules for model in models)
