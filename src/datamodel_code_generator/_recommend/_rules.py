"""Recommendation rule data: loading, validation through the preset config model, and evaluation."""

from __future__ import annotations

import operator
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from typing import TYPE_CHECKING, Annotated, Any, Literal, TypeAlias

from pydantic import BaseModel, ConfigDict, Field

from datamodel_code_generator._name_words import pascal_words
from datamodel_code_generator._option_names import configured_value
from datamodel_code_generator._recommend._signals import (
    FACT_NAMES,
    SIGNAL_NAMES,
    SignalName,
    normalize_name,
)
from datamodel_code_generator.preset import PresetConfig, _pyproject_values

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from collections.abc import Set as AbstractSet

    from datamodel_code_generator._recommend._signals import Signals
    from datamodel_code_generator._recommend_vocabulary import OptionValue

RULES_RESOURCE = "recommender_rules.json"
Operator: TypeAlias = Literal[">=", ">", "<=", "<", "==", "!="]
Category: TypeAlias = Literal[
    "io",
    "target",
    "preset",
    "style",
    "runtime-behaviour",
    "formatting",
    "compat",
    "debug",
    "platform",
    "command",
    "pending",
]
OutputModelTypeName: TypeAlias = Literal[
    "pydantic_v2.BaseModel", "pydantic_v2.dataclass", "dataclasses.dataclass", "typing.TypedDict", "msgspec.Struct"
]
RuleId: TypeAlias = Annotated[str, Field(pattern=r"^[a-z0-9-]+\.[a-z0-9-]+$")]
OptionalSection: TypeAlias = Literal["validation", "policy"]

_OPERATORS: dict[str, Callable[[float, float], bool]] = {
    ">=": operator.ge,
    ">": operator.gt,
    "<=": operator.le,
    "<": operator.lt,
    "==": operator.eq,
    "!=": operator.ne,
}


class _Data(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SignalCondition(_Data):
    """Compare one signal count with a threshold."""

    signal: SignalName
    op: Operator
    value: float


class RatioCondition(_Data):
    """Compare the ratio of two signal counts with a threshold; a zero denominator never matches."""

    ratio: tuple[SignalName, SignalName]
    op: Operator
    value: float


class AllCondition(_Data):
    """Match when every nested condition matches."""

    all: tuple[Condition, ...]


class AnyCondition(_Data):
    """Match when at least one nested condition matches."""

    any: tuple[Condition, ...]


class NotCondition(_Data):
    """Match when the nested condition does not match."""

    not_: Condition = Field(alias="not")


Condition: TypeAlias = SignalCondition | RatioCondition | AllCondition | AnyCondition | NotCondition
AllCondition.model_rebuild()
AnyCondition.model_rebuild()
NotCondition.model_rebuild()


class AppliesTo(_Data):
    """Input and output model types, and the ``--target-pydantic-version`` values, a rule applies to.

    An empty list means all; a rule that lists target Pydantic versions applies only when the run sets one of them.
    """

    input_file_types: tuple[Literal["openapi", "jsonschema", "asyncapi"], ...] = ()
    output_model_types: tuple[OutputModelTypeName, ...] = ()
    target_pydantic_versions: tuple[Literal["2", "2.11", "2.12", "2.14"], ...] = ()


class Rule(_Data):
    """One recommendation: config values to use when a schema condition holds.

    An ``optional`` rule lists its values in that section of the report for the user to decide; they never join the
    command, the configuration, or the compared candidates.
    """

    id: RuleId
    decision: Annotated[str, Field(pattern=r"^[a-z0-9-]+$")]
    optional: OptionalSection | None = None
    applies_to: AppliesTo = AppliesTo()
    when: Condition
    set: dict[str, Any] = Field(default_factory=dict)
    value_from: dict[str, Literal["pascal_case_input_stem"]] = Field(default_factory=dict)
    reason: str
    caveats: tuple[str, ...] = ()
    evidence: tuple[str, ...]


class RuleOption(_Data):
    """A registered option that rules decide."""

    rules: tuple[RuleId, ...] = Field(min_length=1)


class NotRecommendedOption(_Data):
    """A registered option the recommender never sets, with the reason."""

    not_recommended: Category
    reason: str
    follow_up: str | None = None
    release: str | None = None


class RulesData(_Data):
    """The recommender rule file."""

    format_version: Literal[1]
    rules_revision: str
    calibrated_presets: str
    families: tuple[Literal["standard", "practical"], ...] = Field(min_length=1)
    full_trial_max_models: int = Field(
        gt=0, description="The estimated model count up to which the command without a mode compares candidates."
    )
    rules: tuple[Rule, ...]
    options: dict[str, RuleOption | NotRecommendedOption]


@dataclass(frozen=True, slots=True)
class LoadedRules:
    """Rule data with each rule's values as pyproject.toml spells them."""

    data: RulesData
    values: Mapping[str, Mapping[str, OptionValue]]


@dataclass(frozen=True, slots=True)
class RunScope:
    """The input file type, output model type and ``--target-pydantic-version`` of a run, which a rule may require."""

    input_file_type: str
    output_model_type: str
    target_pydantic_version: str | None

    def admits(self, rule: Rule) -> bool:
        """Return whether ``rule`` applies to the run: each list of its ``applies_to`` is empty or names the run's."""
        applies_to = rule.applies_to
        return (
            (not applies_to.input_file_types or self.input_file_type in applies_to.input_file_types)
            and (not applies_to.output_model_types or self.output_model_type in applies_to.output_model_types)
            and (
                not applies_to.target_pydantic_versions
                or self.target_pydantic_version in applies_to.target_pydantic_versions
            )
        )


@dataclass(frozen=True, slots=True)
class Decision:
    """A rule that fired, with the values it decides."""

    rule: Rule
    values: Mapping[str, OptionValue]

    @property
    def avoids(self) -> bool:
        """Return whether the rule only turns options off."""
        return all(value is False for value in self.values.values())


def _rule_values(rule: Rule) -> dict[str, OptionValue]:
    """Return a rule's values as pyproject.toml spells them, validated through the model of where they go.

    Values the command applies on top of a preset are validated like preset values; an optional rule's values are
    only shown, so any generation option may be one.
    """
    if rule.optional is None:
        return _pyproject_values(PresetConfig(**rule.set).items())
    from datamodel_code_generator.config import GenerateConfig  # noqa: PLC0415

    validated = GenerateConfig.model_validate(rule.set)
    return {name: configured_value(validated, name) for name in rule.set}


@cache
def load_rules() -> LoadedRules:
    """Load the shipped rule file, validating each rule's values through the preset or generation config model."""
    resource = files("datamodel_code_generator.resources").joinpath(RULES_RESOURCE)
    data = RulesData.model_validate_json(resource.read_text(encoding="utf-8"))
    return LoadedRules(data, {rule.id: _rule_values(rule) for rule in data.rules})


def _condition_signals(condition: Condition) -> frozenset[str]:
    """Return the signals a rule condition reads."""
    if isinstance(condition, SignalCondition):
        return frozenset({condition.signal})
    if isinstance(condition, RatioCondition):
        return frozenset(condition.ratio)
    if isinstance(condition, AllCondition | AnyCondition):
        return frozenset().union(
            *map(_condition_signals, condition.all if isinstance(condition, AllCondition) else condition.any)
        )
    return _condition_signals(condition.not_)


def matches(condition: Condition, counts: Mapping[str, int]) -> bool:
    """Evaluate a rule condition against signal counts; one that reads a count ``counts`` lacks does not match.

    A count is missing where the measurement left it out (``Signals.not_measured``).
    """
    if not _condition_signals(condition) <= counts.keys():
        return False
    if isinstance(condition, SignalCondition):
        return _OPERATORS[condition.op](counts[condition.signal], condition.value)
    if isinstance(condition, RatioCondition):
        numerator, denominator = (counts[name] for name in condition.ratio)
        return bool(denominator) and _OPERATORS[condition.op](numerator / denominator, condition.value)
    if isinstance(condition, AllCondition):
        return all(matches(item, counts) for item in condition.all)
    if isinstance(condition, AnyCondition):
        return any(matches(item, counts) for item in condition.any)
    return not matches(condition.not_, counts)


def pascal_case_input_stem(stem: str | None, taken: AbstractSet[str]) -> str | None:
    """Return a class name made of the words of an input file name, unless a named schema already has that name."""
    if not stem or not (name := pascal_words(stem, digit_prefix="Model")):
        return None
    return None if normalize_name(name) in taken else name


def format_text(template: str, signals: Signals) -> str:
    """Fill a rule text with signal counts and facts: none for an empty fact, not measured for a missing one."""
    return template.format_map({
        **dict.fromkeys(SIGNAL_NAMES | FACT_NAMES, "not measured"),
        **signals.counts,
        **{name: value or "none" for name, value in signals.facts.items()},
    })


def decide(rules: LoadedRules, signals: Signals, *, scope: RunScope, input_stem: str | None) -> list[Decision]:
    """Return one decision per decision group: the first of its rules that applies, fires, and has its values."""
    decided: set[str] = set()
    decisions: list[Decision] = []
    for rule in rules.data.rules:
        if rule.decision in decided or not scope.admits(rule) or not matches(rule.when, signals.counts):
            continue
        if (name := pascal_case_input_stem(input_stem, signals.component_names) if rule.value_from else "") is None:
            continue
        decided.add(rule.decision)
        decisions.append(
            Decision(
                rule=rule,
                values={**rules.values[rule.id], **dict.fromkeys(rule.value_from, name)},
            )
        )
    return decisions
