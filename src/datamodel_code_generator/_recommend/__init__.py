"""Option recommendations: analyse a schema and recommend options on top of the latest dated preset.

The CLI calls ``recommend_options`` once with the configuration it resolved and the requested mode, then renders
the result with ``_report.render_text`` or ``_report.render_json``. Quick mode analyses the schema and applies the
rule data; it never generates code. Full mode also generates candidate configurations in memory, compares their class
names, and recommends the best one; without a mode, schemas small enough are compared.

``load_rules`` loads the rule data and validates it through the preset config model; ``decide`` evaluates it.

``run_trial`` generates candidate configurations up to their model metadata to compare the class names. A candidate is a
complete generation config. It runs generate()'s own pipeline without formatting or output, so its class names are the
names a user gets, and it counts the fields dcg warns it generates without some of their constraints. ``rank`` orders
candidates by the tuned naming benchmark's problem names, with names that carry no meaning first: rejected candidates
last, then fewer numbered or doubled names, fewer other problem names (such as names over 40 characters), fewer renamed
locations against a previous version of the input, and a shorter median name; only then fewer fields without their
constraints. Only candidates that generate exactly the same class names are then ordered by fewer added options and the
option spelling; other ties keep the given order.
"""

from __future__ import annotations

import io
import json
import operator
import re
from collections.abc import Mapping
from contextlib import redirect_stderr, suppress
from dataclasses import dataclass, field, replace
from functools import cache, partial
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal, TypeAlias, TypeVar, cast

from pydantic import BaseModel, ConfigDict, Field

from datamodel_code_generator._config_export import _shareable_values
from datamodel_code_generator._document_reader import nesting_limit
from datamodel_code_generator._format_types import PythonVersion
from datamodel_code_generator._generation import _collect_model_metadata, _infer_input
from datamodel_code_generator._message_text import for_count
from datamodel_code_generator._name_words import pascal_words
from datamodel_code_generator._option_names import CONFIG_TABLE, configured_value, option_flag
from datamodel_code_generator._option_stages import _resolve_preset
from datamodel_code_generator._parsed_roots import parsed_roots_recorded
from datamodel_code_generator._recommend._metrics import (
    location_changes,
    name_metrics,
    name_records,
    name_stability,
    schema_vocabulary,
)
from datamodel_code_generator._recommend._signals import (
    FACT_NAMES,
    SIGNAL_NAMES,
    SignalName,
    measure_signals,
    normalize_name,
)
from datamodel_code_generator._shared_types import DefaultPutDict, Error
from datamodel_code_generator._source import decoding_from, enable_parsed_source_cache, is_swagger_2, load_data
from datamodel_code_generator._warning_control import quiet
from datamodel_code_generator.base_config import BaseGenerateConfig
from datamodel_code_generator.cli_options import _option_arguments, _values_arguments
from datamodel_code_generator.enums import InputFileType, _openapi_scopes_or_default
from datamodel_code_generator.preset import PresetConfig, _pyproject_values, latest_preset_name
from datamodel_code_generator.remote_lock import RemoteLockError
from datamodel_code_generator.util import _load_config_toml, get_yaml_parse_errors

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence
    from collections.abc import Set as AbstractSet
    from urllib.parse import ParseResult

    from datamodel_code_generator._parsed_roots import ParsedRoot
    from datamodel_code_generator._recommend._metrics import (
        NameChanges,
        NameMetrics,
        NameRecord,
        NameStability,
        SchemaVocabulary,
    )
    from datamodel_code_generator._recommend._signals import Signals
    from datamodel_code_generator._recommend_vocabulary import DisagreementKind, InputSource, OptionValue, RecommendMode
    from datamodel_code_generator._source import DecodedInput
    from datamodel_code_generator.config import GenerateConfig
    from datamodel_code_generator.parser.schema_version import SchemaKind

    TrialInput: TypeAlias = Path | str | ParseResult | Mapping[str, Any]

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
_ANALYSED_TYPES: dict[str, SchemaKind] = {"openapi": "openapi", "jsonschema": "jsonschema", "asyncapi": "asyncapi"}
_DOCUMENT_NAMES: dict[SchemaKind, str] = {
    "openapi": "an OpenAPI",
    "jsonschema": "a JSON Schema",
    "asyncapi": "an AsyncAPI",
}
_MAX_CANDIDATES = 8
_CandidateKey: TypeAlias = tuple[bool, frozenset[str]]
_Pair: TypeAlias = "tuple[Option, tuple[Option, ...], tuple[Option, ...]]"
_TrialRun: TypeAlias = "tuple[tuple[CandidateOutcome, ...], InputFileType | None]"
_LOWER_BOUND = re.compile(r"(?:>=|~=|==)\s*3\.(\d+)(?:\.\d+)*(?:\.\*)?")
_UPPER_BOUND = re.compile(r"(?:<|<=|!=)\s*\d+(?:\.\d+)*(?:\.\*)?")
_T = TypeVar("_T")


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
    resource = files("datamodel_code_generator.resources").joinpath(RULES_RESOURCE)
    data = RulesData.model_validate_json(resource.read_text(encoding="utf-8"))
    return LoadedRules(data, {rule.id: _rule_values(rule) for rule in data.rules})


def _condition_signals(condition: Condition) -> frozenset[str]:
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

    A count is missing where the measurement left it out (``Signals.error``).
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
    if not stem or not (name := pascal_words(stem, digit_prefix="Model")):
        return None
    return None if normalize_name(name) in taken else name


def format_text(template: str, signals: Signals) -> str:
    return template.format_map({
        **dict.fromkeys(SIGNAL_NAMES | FACT_NAMES, "not measured"),
        **signals.counts,
        **{name: value or "none" for name, value in signals.facts.items()},
    })


def decide(rules: LoadedRules, signals: Signals, *, scope: RunScope, input_stem: str | None) -> list[Decision]:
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


@dataclass(frozen=True, slots=True)
class TrialCandidate:
    """A labelled generation config, with the options it adds on top of its preset as ``pyproject.toml`` spells them.

    ``preset`` is None for the configuration as set without a preset. A candidate that is not ``selectable`` is
    measured and ranked but never chosen.
    """

    label: str
    config: Any
    preset: str | None
    options: Mapping[str, OptionValue]
    selectable: bool = True


@dataclass(frozen=True, slots=True)
class CandidateOutcome:
    """The class names one candidate generates, or the error that rejects it.

    A candidate that only the earlier version of the input stopped has both, and no metrics. ``dropped_constraints``
    counts the fields dcg warns the candidate generates without some of their constraints.
    """

    candidate: TrialCandidate
    records: tuple[NameRecord, ...]
    metrics: NameMetrics | None
    stability: NameStability | None
    error: str | None
    dropped_constraints: int | None = None


def _score(outcome: CandidateOutcome) -> tuple[int, int, int, int, int, int]:
    if (metrics := outcome.metrics) is None:
        return 1, 0, 0, 0, 0, 0
    return (
        0,
        metrics.numbered + metrics.doubled,
        metrics.other_problems,
        0 if outcome.stability is None else outcome.stability.locations.renamed,
        metrics.median_length,
        outcome.dropped_constraints or 0,
    )


def rank(outcomes: Sequence[CandidateOutcome]) -> tuple[CandidateOutcome, ...]:
    """Return the candidates best first.

    Candidates with equal scores keep the given order, except that among candidates that generate exactly the same
    class names at the same locations, fewer added options and then the option spelling come first.
    """
    first_seen: dict[tuple[tuple[str, str], ...], int] = {}
    names = [
        tuple(sorted((record.path, record.name) for record in (outcome.records if outcome.metrics else ())))
        for outcome in outcomes
    ]
    for index, generated in enumerate(names):
        first_seen.setdefault(generated, index)
    order = {
        id(outcome): (
            first_seen[generated],
            len(options := outcome.candidate.options),
            " ".join(f"{name}={value}" for name, value in sorted(options.items())),
        )
        for outcome, generated in zip(outcomes, names, strict=True)
    }
    return tuple(sorted(outcomes, key=lambda outcome: (_score(outcome), order[id(outcome)])))


def _rejection(error: Exception) -> str:
    message, name = str(error).strip().partition("\n")[0], type(error).__name__
    if isinstance(error, Error):
        return message or name
    return f"{name}: {message}" if message else name


def _attempt(run: Callable[[], _T]) -> _T | str:
    """Return what a generation run returns, printing nothing, or the one-line reason it failed (``_rejection``).

    A remote lock error is no failure of the generation and propagates.
    """
    try:
        with quiet(), redirect_stderr(io.StringIO()):
            return run()
    except RemoteLockError:
        raise
    except Exception as error:  # noqa: BLE001
        return _rejection(error)


def _run_candidate(
    input_: TrialInput,
    candidate: TrialCandidate,
    config: Any,
    *,
    vocabulary: SchemaVocabulary,
    previous_input: Path | None,
    remote_text_cache: DefaultPutDict[str, str],
) -> tuple[CandidateOutcome, InputFileType | None]:

    from datamodel_code_generator.parser.base import dropped_constraints_recorded  # noqa: PLC0415

    def generate(source: TrialInput, run_config: GenerateConfig) -> tuple[tuple[NameRecord, ...], InputFileType | None]:
        metadata, identities, parsed_type = _collect_model_metadata(
            source, run_config, remote_text_cache=remote_text_cache
        )
        return name_records(metadata, identities), parsed_type

    with dropped_constraints_recorded() as dropped:
        generated = _attempt(partial(generate, input_, config))
    if isinstance(generated, str):
        return CandidateOutcome(candidate, (), None, None, generated), None
    records, input_file_type = generated
    stability = None
    if previous_input is not None:
        previous_config = config.model_copy(update={"input_file_type": input_file_type})
        if isinstance(previous := _attempt(partial(generate, previous_input, previous_config)), str):
            return CandidateOutcome(candidate, records, None, None, previous), None
        stability = name_stability(previous[0], records)
    metrics = name_metrics(records, vocabulary)
    return CandidateOutcome(candidate, records, metrics, stability, None, len(dropped.warnings)), input_file_type


def parsed_roots(
    input_: TrialInput, config: Any, *, remote_text_cache: DefaultPutDict[str, str]
) -> list[ParsedRoot] | str:
    """Return the parser's record of the schemas a generation of the config parses (``parsed_roots_recorded``).

    The run prints nothing and shows no warnings; where the generation fails, this is its error as a rejected candidate
    shows it.
    """
    with parsed_roots_recorded() as record:
        failure = _attempt(partial(_collect_model_metadata, input_, config, remote_text_cache=remote_text_cache))
    return failure if isinstance(failure, str) else record


def run_trial(
    input_: TrialInput,
    candidates: Sequence[TrialCandidate],
    *,
    vocabulary: SchemaVocabulary,
    previous_input: Path | None,
    remote_text_cache: DefaultPutDict[str, str],
) -> tuple[tuple[CandidateOutcome, ...], InputFileType | None]:
    """Generate every candidate's class names for the input, in the given order, and return the input type parsed.

    ``vocabulary`` comes from the input's loaded document. With ``previous_input``, every candidate also runs on that
    earlier version of the input and records the classes it renames between them. An input type left to detection
    is detected once, by the first generation that succeeds. The runs print nothing and show no warnings; a candidate
    whose generation fails, with any exception, is rejected with a one-line reason, while a remote lock error
    concerns the input, not a candidate, and propagates. The runs share parsed local documents, and runs that share
    ``remote_text_cache`` fetch each remote document once.
    """
    outcomes: list[CandidateOutcome] = []
    detected: InputFileType | None = None
    restore = enable_parsed_source_cache()
    try:
        for candidate in candidates:
            config = candidate.config
            outcome, input_file_type = _run_candidate(
                input_,
                candidate,
                config if detected is None else config.model_copy(update={"input_file_type": detected}),
                vocabulary=vocabulary,
                previous_input=previous_input,
                remote_text_cache=remote_text_cache,
            )
            outcomes.append(outcome)
            detected = detected or input_file_type
    finally:
        restore()
    return tuple(outcomes), detected


@dataclass(frozen=True, slots=True)
class RecommendRequest:
    """The configuration the CLI resolved for one recommendation.

    ``explicit_fields`` are the fields the user set, counted the way ``--preset`` counts them: the command-line
    fields when the preset is on the command line, otherwise the pyproject.toml and command-line fields.
    ``cli_values`` are the command-line options as config values, keyed by field name. ``mode`` is None when the
    command names no mode. ``generation_config`` returns the config a generation of this configuration runs with
    after config updates, applied the way ``--preset`` applies its values. ``target`` is the option that selects a
    server or client target, such as ``--generate-server``. ``project_file`` is the pyproject.toml whose
    ``requires-python`` gives the target Python version when nothing sets it.
    """

    config: Any
    explicit_fields: frozenset[str]
    cli_values: Mapping[str, Any]
    has_project_config: bool
    preset_on_command_line: bool
    read_stdin: Callable[[], str]
    generation_config: Callable[[Mapping[str, Any]], Any]
    table: tuple[str, ...] = CONFIG_TABLE
    selector: tuple[str, ...] = ()
    mode: RecommendMode | None = None
    response_observer: Callable[[str, Any, Any, bytes], None] | None = None
    target: str | None = None
    project_file: Path | None = None


@dataclass(frozen=True, slots=True)
class OptionEffect:
    """What the trial measured for one option: the candidates without and with it, and the classes that change."""

    before: str
    after: str
    before_metrics: NameMetrics
    after_metrics: NameMetrics
    changes: NameChanges


@dataclass(frozen=True, slots=True)
class Option:
    """One rule outcome with the CLI arguments that express it, and its trial measurement in full mode."""

    decision: Decision
    values: Mapping[str, OptionValue]
    arguments: list[str]
    effect: OptionEffect | None = None


@dataclass(frozen=True, slots=True)
class Trial:
    """The compared candidates, their ranking, the selected one, and its changes from the current configuration.

    ``dropped`` counts candidates the limit left out; the last ``remeasured`` outcomes measure options on the selected
    configuration when it is not the rules' recommendation.
    """

    outcomes: tuple[CandidateOutcome, ...]
    ranking: tuple[CandidateOutcome, ...]
    selected: CandidateOutcome | None
    current: CandidateOutcome
    migration: NameChanges | None
    dropped: int
    remeasured: int


@dataclass(frozen=True, slots=True)
class Disagreement:
    """A value the configuration keeps although a rule suggests another one."""

    field: str
    configured: Any
    recommended: OptionValue
    decision: Decision | None
    kind: DisagreementKind


@dataclass(slots=True)
class Recommendation:
    """Everything a recommendation reports, before rendering."""

    rules_revision: str
    calibrated_presets: str
    mode: RecommendMode
    source: InputSource
    input_file_type: str | None
    signals: Signals | None
    output_model_type: str
    target_python_version: str
    preset: str
    family: str
    preset_configured: bool
    covers: list[Option] = field(default_factory=list)
    recommendations: list[Option] = field(default_factory=list)
    optional: list[Option] = field(default_factory=list)
    not_recommended: list[Option] = field(default_factory=list)
    disagreements: list[Disagreement] = field(default_factory=list)
    left_out: list[Option] = field(default_factory=list)
    trial: Trial | None = None
    notes: list[str] = field(default_factory=list)
    runnable: bool = True
    command_values: dict[str, Any] = field(default_factory=dict)
    command_selector: tuple[str, ...] = ()
    config_values: dict[str, Any] | None = None
    config_complete: bool = True
    table: tuple[str, ...] = CONFIG_TABLE


@dataclass(slots=True)
class _Plan:
    """The outcome of starting from one preset."""

    preset: str
    family: str
    baseline: dict[str, Any]
    updates: dict[str, Any]
    delta: list[Option] = field(default_factory=list)
    covers: list[Option] = field(default_factory=list)
    optional: list[Option] = field(default_factory=list)
    not_recommended: list[Option] = field(default_factory=list)
    blocked: list[tuple[Decision, str, OptionValue]] = field(default_factory=list)


def _diff_against_label(config: Any) -> str:
    return f"--diff-against {Path(config.diff_against).name}"


def _read_file(path: Path, encoding: str, what: str) -> str:
    try:
        return path.read_text(encoding=encoding)
    except (OSError, UnicodeError) as e:
        msg = f"Unable to read {what}: {getattr(e, 'strerror', None) or e}"
        raise Error(msg) from e


def _read_input(request: RecommendRequest) -> tuple[str | None, InputSource, str | None]:
    config = request.config
    if config.input_model:
        return None, "input-model", None
    if config.url is not None:
        from datamodel_code_generator.http import _get_configured_body  # noqa: PLC0415

        text = _get_configured_body(config.url.geturl(), config, response_observer=request.response_observer)
        return text, "url", Path(config.url.path).stem
    if config.input is not None:
        path = Path(config.input)
        if path.is_dir():
            return None, "directory", None
        return _read_file(path, config.encoding, f"the input {path.name}"), "file", path.stem
    return request.read_stdin(), "stdin", None


def _input_file_type(config: Any, text: str | None) -> tuple[str | None, DecodedInput | None]:
    if config.input_file_type != InputFileType.Auto:
        return config.input_file_type.value, None
    if text is None:
        return None, None
    file_type, _, decoded = _infer_input(text)
    return file_type.value, decoded


def _load(text: str, decoded: DecodedInput | None = None) -> dict[str, Any]:
    """Load a JSON or YAML mapping, raising the loader's error; the text of ``decoded`` is not decoded again."""
    with decoding_from(decoded):
        return load_data(text)


def _load_errors() -> tuple[type[Exception], ...]:
    return TypeError, ValueError, *get_yaml_parse_errors()


def _document(text: str, kind: SchemaKind, what: str, decoded: DecodedInput | None = None) -> dict[str, Any]:
    try:
        return _load(text, decoded)
    except _load_errors() as e:
        msg = f"Unable to read {what} as {_DOCUMENT_NAMES[kind]} document: {e}"
        raise Error(msg) from e


def _measure(
    request: RecommendRequest, kind: SchemaKind, document: dict[str, Any], input_: TrialInput, analysed: _Input
) -> Signals:
    """Return the signals of a schema document with the parser's record of a generation of the configuration.

    The record gives the roots whose type their const decides and, of OpenAPI and AsyncAPI, the schemas the signals
    measure. Where the generation fails and no preset is configured, the record is that of the generation with the
    first preset the report may start from; the rules that choose between the families read the signals. Where that
    fails too, the signals that read a record are not measured. The generations read ``input_``, which holds the
    document, and share the remote documents of ``analysed``.
    """
    config = request.config

    def generated(updates: Mapping[str, object]) -> list[ParsedRoot] | str:
        run_config = request.generation_config({"input_file_type": InputFileType(kind), **updates})
        return parsed_roots(input_, run_config, remote_text_cache=analysed.remote_text_cache)

    with nesting_limit():
        parsed = generated({})
        error, preset = parsed if isinstance(parsed, str) else "", ""
        if error and config.preset is None:
            first = latest_preset_name(load_rules().data.families[0], _project_target(request)[0])
            updates = _resolve_preset(first, config, request.explicit_fields).updates()
            if not isinstance(with_preset := generated(updates), str):
                parsed, preset = with_preset, first
        signals = measure_signals(
            document,
            kind,
            openapi_scopes=frozenset(scope.value for scope in _openapi_scopes_or_default(config.openapi_scopes)),
            parsed=parsed,
        )
    return replace(signals, error=error, preset=preset)


@dataclass(frozen=True, slots=True)
class _Input:
    """The input as read: its text, where it came from, its type, and the schema document the rules analysed."""

    text: str | None
    source: InputSource
    stem: str | None
    file_type: str | None
    kind: SchemaKind | None
    document: dict[str, Any] | None
    signals: Signals | None
    swagger: bool = False
    remote_text_cache: DefaultPutDict[str, str] = field(default_factory=DefaultPutDict)


def _analyse(request: RecommendRequest) -> _Input:
    text, source, stem = _read_input(request)
    file_type, decoded = _input_file_type(request.config, text)
    if text is None or (kind := _ANALYSED_TYPES.get(file_type or "")) is None:
        return _Input(text, source, stem, file_type, None, None, None)
    document = _document(text, kind, "the input", decoded)
    if kind == "openapi" and is_swagger_2(document):
        return _Input(text, source, stem, file_type, None, document, None, swagger=True)
    analysed = _Input(text, source, stem, file_type, kind, document, None)
    if source == "url":
        analysed.remote_text_cache[request.config.url.geturl()] = text
    return replace(analysed, signals=_measure(request, kind, document, _trial_input(request, analysed), analysed))


def _option(decision: Decision, values: Mapping[str, OptionValue]) -> Option:
    return Option(decision, dict(values), _values_arguments(values.items()))


def _avoided(decision: Decision) -> Option:
    return Option(decision, dict(decision.values), [option_flag(name) for name in decision.values])


def _plan(
    preset: str,
    family: str,
    decisions: Sequence[Decision],
    request: RecommendRequest,
    *,
    configured: bool,
) -> _Plan:
    """Compare the decisions with what a preset already gives the configuration.

    A preset that is not the configured one is resolved here, once, for the fields the user left unset, the way
    ``--preset`` does; the plan keeps the config updates it makes for the trial. An optional rule lists the values the
    user did not set and the preset does not give, for the user to decide.
    """
    config = request.config
    resolved = None if configured else _resolve_preset(preset, config, request.explicit_fields)
    preset_values = {} if resolved is None else _pyproject_values(resolved.items)
    baseline = {
        name: preset_values[name] if name in preset_values else configured_value(config, name)
        for decision in decisions
        for name in decision.values
    }
    plan = _Plan(preset, family, baseline, {} if resolved is None else resolved.updates())
    for decision in decisions:
        changes = {
            name: value
            for name, value in decision.values.items()
            if name not in request.explicit_fields and baseline[name] != value
        }
        if decision.rule.optional is not None:
            if changes:
                plan.optional.append(_option(decision, changes))
            continue
        if blocked := [
            (decision, name, value) for name, value in changes.items() if _option_arguments(name, value) is None
        ]:
            plan.blocked.extend(blocked)
        elif changes:
            plan.delta.append(_option(decision, changes))
        elif request.explicit_fields & decision.values.keys():
            continue
        elif decision.avoids:
            plan.not_recommended.append(_avoided(decision))
        else:
            plan.covers.append(_option(decision, decision.values))
    return plan


def _start(decisions: Sequence[Decision], request: RecommendRequest, recommendation: Recommendation) -> _Plan:
    """Choose the preset to start from: the configured one, else the first family whose presets express every rule.

    The families are tried in rule-data order (standard first), so another family is only chosen when a rule value
    has no option on the families before it; the notes say which value that is.
    """
    config = request.config
    target = PythonVersion(recommendation.target_python_version)
    if (configured := config.preset) is not None:
        family = configured.partition("-")[0]
        plan = _plan(configured, family, decisions, request, configured=True)
        if (latest := latest_preset_name(family, target)) != configured:
            recommendation.disagreements.append(Disagreement("preset", configured, latest, None, "newer-preset"))
        return plan
    plans = [
        _plan(latest_preset_name(family, target), family, decisions, request, configured=False)
        for family in load_rules().data.families
    ]
    chosen = next((plan for plan in plans if not plan.blocked), plans[0])
    recommendation.notes.extend(
        f"Starting from {chosen.preset}: no option sets {option_flag(name)} to {json.dumps(value)} on "
        f"{plan.preset} [{decision.rule.id}]."
        for plan in plans[: plans.index(chosen)]
        for decision, name, value in plan.blocked
    )
    return chosen


def _disagreements(decisions: Sequence[Decision], request: RecommendRequest) -> list[Disagreement]:
    config = request.config
    return [
        Disagreement(name, configured, value, decision, "explicit")
        for decision in decisions
        if decision.rule.optional is None
        for name, value in decision.values.items()
        if name in request.explicit_fields and (configured := configured_value(config, name)) != value
    ]


def _mode(request: RecommendRequest, analysed: _Input, previous: str | None) -> tuple[RecommendMode, list[str]]:
    """Return the mode to run and the notes on the default: how it was estimated and why it compares no candidates.

    Without a mode, candidates are compared while the input, with ``previous`` (the text of --diff-against), is
    estimated at no more models than the rule data's ``full_trial_max_models``: each candidate generates every input.
    """
    notes: list[str] = []
    if request.mode is not None:
        return request.mode, notes
    limit = load_rules().data.full_trial_max_models
    if analysed.signals is None or analysed.kind is None or "estimated_models" not in analysed.signals.counts:
        reason = "the size of this input cannot be estimated"
    else:
        estimates = [analysed.signals.counts["estimated_models"]]
        if previous is not None:
            what = _diff_against_label(request.config)
            document = _document(previous, analysed.kind, what)
            measured = _measure(request, analysed.kind, document, Path(request.config.diff_against), analysed)
            if measured.error and not measured.preset:
                msg = f"Generation of {what} failed: {measured.error}"
                raise Error(msg)
            if measured.error:
                notes.append(f"{what}: {_preset_note(measured)}")
            estimates.append(measured.counts["estimated_models"])
        if sum(estimates) <= limit:
            return "full", notes
        inputs = for_count(len(estimates), "the schema is", "the input and --diff-against are")
        reason = f"{inputs} estimated at {sum(estimates)} models, more than the {limit} compared by default"
    notes.append(
        f"Candidates were not compared: {reason}. Run --recommend-options full to generate each candidate "
        "configuration in memory and compare their class names."
    )
    return "quick", notes


def _preset_note(signals: Signals) -> str:
    return (
        f"The counts that read a generation come from one with --preset {signals.preset}, as one of the configuration "
        f"failed ({signals.error})."
    )


def _trial_input(request: RecommendRequest, analysed: _Input) -> TrialInput:
    config = request.config
    if analysed.source == "input-model":
        from datamodel_code_generator.input_model import _load_config_input_model  # noqa: PLC0415

        return _load_config_input_model(config)
    if analysed.source == "stdin":
        return cast("str", analysed.text)
    return config.url if analysed.source == "url" else config.input


def _vocabulary_document(analysed: _Input, trial_input: TrialInput) -> Mapping[str, Any] | None:
    if analysed.document is not None:
        return analysed.document
    if isinstance(trial_input, Mapping):
        return dict(trial_input)
    if analysed.text is not None:
        with suppress(*_load_errors()):
            return _load(analysed.text)
    return None


def _merged_values(options: Iterable[Option]) -> dict[str, OptionValue]:
    return {name: value for option in options for name, value in option.values.items()}


def _applied(options: Sequence[Option]) -> dict[str, Any]:
    values = _merged_values(options)
    validated = BaseGenerateConfig.model_validate(values)
    return {name: getattr(validated, name) for name in values}


@dataclass(frozen=True, slots=True)
class _Candidate:
    """A candidate to compare: the current configuration or the preset, with options on top."""

    label: str
    on_preset: bool
    options: tuple[Option, ...]
    selectable: bool = True

    @property
    def key(self) -> _CandidateKey:
        return _key(self.options, on_preset=self.on_preset)


def _key(options: Sequence[Option], *, on_preset: bool = True) -> _CandidateKey:
    return on_preset, frozenset(option.decision.rule.id for option in options)


def _label(base: str, option: Option, *, removed: bool) -> str:
    return f"{base} {'-' if removed else '+'} {option.decision.rule.decision}"


def _candidates(delta: Sequence[Option], *, configured: bool) -> tuple[list[_Candidate], int]:
    """Return the candidates to compare and how many the limit of eight left out.

    The current configuration, the preset, the recommendation, and the recommendation without each option it adds;
    with a configured preset, the current configuration is the preset. A configuration is compared once, under its
    first label, and the last candidates are left out first.
    """
    base = "current" if configured else "preset"
    recommended = "recommended" if delta else base
    proposed = [
        *(() if configured else (_Candidate("current", on_preset=False, options=(), selectable=False),)),
        _Candidate(base, on_preset=True, options=()),
        _Candidate(recommended, on_preset=True, options=tuple(delta)),
        *(
            _Candidate(
                _label("recommended", option, removed=True),
                on_preset=True,
                options=tuple(other for other in delta if other is not option),
            )
            for option in delta
        ),
    ]
    unique: dict[_CandidateKey, _Candidate] = {}
    for candidate in proposed:
        unique.setdefault(candidate.key, candidate)
    return list(unique.values())[:_MAX_CANDIDATES], max(len(unique) - _MAX_CANDIDATES, 0)


def _pairs(chosen: Sequence[Option], options: Sequence[Option]) -> list[_Pair]:
    chosen_rules = _key(chosen)[1]
    return [
        (
            option,
            tuple(other for other in chosen if other.decision.rule.id != option.decision.rule.id),
            (*chosen, *(() if option.decision.rule.id in chosen_rules else (option,))),
        )
        for option in options
    ]


def _remeasure(selected: _Candidate, pairs: Sequence[_Pair], known: AbstractSet[_CandidateKey]) -> list[_Candidate]:
    chosen_rules = _key(selected.options)[1]
    missing: dict[_CandidateKey, _Candidate] = {}
    for option, before, after in pairs:
        kept = option.decision.rule.id in chosen_rules
        label = _label(selected.label, option, removed=kept)
        if (key := _key(options := before if kept else after)) not in known:
            missing.setdefault(key, _Candidate(label, on_preset=True, options=options, selectable=False))
    return list(missing.values())


def _measured(
    option: Option,
    outcomes: Mapping[_CandidateKey, CandidateOutcome],
    before: Sequence[Option],
    after: Sequence[Option],
) -> Option:
    without, with_ = outcomes.get(_key(before)), outcomes.get(_key(after))
    if without is None or with_ is None or without.metrics is None or with_.metrics is None:
        return option
    effect = OptionEffect(
        without.candidate.label,
        with_.candidate.label,
        without.metrics,
        with_.metrics,
        location_changes(without.records, with_.records),
    )
    return replace(option, effect=effect)


def _trial_candidates(
    request: RecommendRequest,
    recommendation: Recommendation,
    candidates: Sequence[_Candidate],
    input_file_type: InputFileType | None,
    preset: Mapping[str, Any],
) -> list[TrialCandidate]:
    """Return each candidate's generation config: the configuration, the preset, and its options.

    ``preset`` holds the config updates ``--preset`` makes for the recommended preset, including the target and forced
    field constraints, and nothing for a configured preset, which the configuration already has.
    """
    config = request.config
    common = (
        {"input_file_type": input_file_type}
        if config.input_file_type == InputFileType.Auto and input_file_type is not None
        else {}
    )
    configured = config.preset is not None
    return [
        TrialCandidate(
            candidate.label,
            request.generation_config({
                **common,
                **(preset if candidate.on_preset else {}),
                **_applied(candidate.options),
            }),
            recommendation.preset if candidate.on_preset or configured else None,
            _merged_values(candidate.options),
            selectable=candidate.selectable,
        )
        for candidate in candidates
    ]


def _known_type(analysed: _Input) -> InputFileType | None:
    known = analysed.file_type or ("jsonschema" if analysed.source == "input-model" else None)
    return None if known is None else InputFileType(known)


def _runner(request: RecommendRequest, analysed: _Input) -> Callable[[Sequence[TrialCandidate]], _TrialRun]:
    config = request.config
    trial_input = _trial_input(request, analysed)
    return partial(
        run_trial,
        trial_input,
        vocabulary=schema_vocabulary(_vocabulary_document(analysed, trial_input)),
        previous_input=None if config.diff_against is None else Path(config.diff_against),
        remote_text_cache=analysed.remote_text_cache,
    )


def _compare(
    request: RecommendRequest, recommendation: Recommendation, analysed: _Input, preset: Mapping[str, Any]
) -> None:
    """Generate the candidates, rank their class names, and recommend the options of the best one.

    When the best candidate is not the rules' recommendation, the configurations next to it that the first candidates
    did not cover are generated too, so each option is measured on the selected configuration. ``preset`` holds the
    config updates of the recommended preset, and nothing for a configured one.
    """
    run = _runner(request, analysed)
    delta = recommendation.recommendations
    candidates, dropped = _candidates(delta, configured=request.config.preset is not None)
    known = _known_type(analysed)
    outcomes, detected = run(_trial_candidates(request, recommendation, candidates, known, preset))
    by_key = {candidate.key: outcome for candidate, outcome in zip(candidates, outcomes, strict=True)}
    selected = next(
        (outcome for outcome in rank(outcomes) if outcome.error is None and outcome.candidate.selectable), None
    )
    center = next((candidate for candidate in candidates if by_key[candidate.key] is selected), None)
    chosen = delta if center is None else center.options
    pairs = _pairs(chosen, delta)
    extra = [] if center is None or center.key == _key(delta) else _remeasure(center, pairs, by_key.keys())
    if extra:
        more, _ = run(_trial_candidates(request, recommendation, extra, detected, preset))
        by_key.update((candidate.key, outcome) for candidate, outcome in zip(extra, more, strict=True))
        outcomes = (*outcomes, *more)
    _select(
        recommendation,
        pairs,
        by_key,
        Trial(outcomes, (), selected, outcomes[0], None, dropped, len(extra)),
        _key(chosen)[1],
    )
    _trial_notes(request, recommendation, None if known is not None else detected)


def _select(
    recommendation: Recommendation,
    pairs: Sequence[_Pair],
    by_key: Mapping[_CandidateKey, CandidateOutcome],
    trial: Trial,
    chosen: frozenset[str],
) -> None:
    measured = [_measured(option, by_key, before, after) for option, before, after in pairs]
    recommendation.recommendations = [option for option in measured if option.decision.rule.id in chosen]
    recommendation.left_out = [option for option in measured if option.decision.rule.id not in chosen]
    current = next(outcome for outcome in trial.outcomes if outcome.candidate.label == "current")
    selected = trial.selected
    migration = (
        location_changes(current.records, selected.records)
        if selected is not None and selected is not current and (current.error is None or current.records)
        else None
    )
    recommendation.trial = replace(trial, ranking=rank(trial.outcomes), current=current, migration=migration)


def _trial_notes(request: RecommendRequest, recommendation: Recommendation, detected: InputFileType | None) -> None:
    trial = cast("Trial", recommendation.trial)
    if trial.dropped:
        recommendation.notes.append(
            f"The trial compares at most {_MAX_CANDIDATES} candidates, so {trial.dropped} "
            f"{for_count(trial.dropped, 'was', 'were')} left out; the options they would measure show no trial result."
        )
    if trial.selected is None:
        recommendation.notes.append(
            "Every candidate on the preset failed to generate, so the options are the rules' recommendation alone."
        )
    if detected is not None:
        recommendation.notes.append(
            f"The trial read the input as {detected.value}; set --input-file-type to choose the input file type."
        )
    if request.target is not None:
        recommendation.notes.append(
            f"The trial compares the models only; the package {request.target} generates is not generated here."
        )


def _set_command(
    request: RecommendRequest, recommendation: Recommendation, command_values: dict[str, Any], *, project_target: bool
) -> None:
    """Set the command and the pyproject.toml keys that carry the recommendation.

    A target Python version taken from ``requires-python`` is set beside the preset.
    """
    additions: dict[str, Any] = {} if request.config.preset is not None else {"preset": recommendation.preset}
    if project_target:
        additions["target_python_version"] = recommendation.target_python_version
    additions.update(_merged_values(recommendation.recommendations))
    if request.has_project_config and not request.preset_on_command_line:
        recommendation.command_values = command_values
        recommendation.config_values = additions
        recommendation.config_complete = False
    elif request.has_project_config:
        recommendation.command_values = {**command_values, **additions}
        recommendation.config_values = None
    else:
        recommendation.command_values = {**command_values, **additions}
        recommendation.config_values = dict(recommendation.command_values)


def _requires_python_minor(specifier: str) -> int | None:
    """Return the Python 3 minor version a ``requires-python`` specifier starts at, or None for an uncommon form.

    The common forms only: one lower bound (``>=3.12``, ``~=3.12``, ``==3.12.*``) with any upper bounds and
    exclusions (``<4``, ``!=3.13.1``); anything else, such as ``>3.11`` or two lower bounds, gives None.
    """
    bounds: list[int] = []
    for clause in map(str.strip, specifier.split(",")):
        if match := _LOWER_BOUND.fullmatch(clause):
            bounds.append(int(match.group(1)))
        elif not _UPPER_BOUND.fullmatch(clause):
            return None
    return bounds[0] if len(bounds) == 1 else None


def _project_target(request: RecommendRequest) -> tuple[PythonVersion, str]:
    """Return the target Python version and, where it is the project's ``requires-python``, the note naming its source.

    It is only when no option, pyproject.toml key or preset sets the target. The lower bound is clamped to the supported
    targets and raised to the lowest one a server or client target supports.
    """
    config = request.config
    if (
        "target_python_version" in request.explicit_fields
        or config.preset is not None
        or (path := request.project_file) is None
        or not path.is_file()
    ):
        return config.target_python_version, ""
    project = _load_config_toml(path).get("project")
    specifier = project.get("requires-python") if isinstance(project, Mapping) else None
    if not isinstance(specifier, str) or (minor := _requires_python_minor(specifier)) is None:
        return config.target_python_version, ""
    supported = [version for version in PythonVersion if version.version_key <= (3, minor)]
    target = max((*supported[-1:], config.target_python_version), key=_version_key)
    note = f"Target Python {target.value} comes from requires-python {json.dumps(specifier)} in {path.name}"
    if target.version_key > (3, minor):
        who = "datamodel-codegen" if request.target is None else request.target
        note += f"; 3.{minor} is older than the lowest target {who} supports"
    elif target.version_key < (3, minor):
        note += f"; 3.{minor} is newer than the newest target datamodel-codegen supports"
    return target, f"{note}."


def _version_key(version: PythonVersion) -> tuple[int, int]:
    return version.version_key


def recommend_options(request: RecommendRequest) -> Recommendation:
    rules = load_rules()
    config = request.config
    analysed = _analyse(request)
    signals = analysed.signals
    output_model_type = config.output_model_type.value
    decisions = (
        decide(
            rules,
            signals,
            scope=RunScope(
                analysed.file_type or "",
                output_model_type,
                None if (target := config.target_pydantic_version) is None else target.value,
            ),
            input_stem=analysed.stem,
        )
        if signals is not None
        else []
    )
    previous = (
        None
        if config.diff_against is None
        else _read_file(Path(config.diff_against), config.encoding, _diff_against_label(config))
    )
    mode, mode_notes = _mode(request, analysed, previous)
    project_target = _project_target(request)
    recommendation = Recommendation(
        rules_revision=rules.data.rules_revision,
        calibrated_presets=rules.data.calibrated_presets,
        mode=mode,
        source=analysed.source,
        input_file_type=analysed.file_type,
        signals=signals,
        output_model_type=output_model_type,
        target_python_version=project_target[0].value,
        preset="",
        family="",
        preset_configured=config.preset is not None,
        table=request.table,
        command_selector=request.selector,
    )
    plan = _start(decisions, request, recommendation)
    recommendation.preset = plan.preset
    recommendation.family = plan.family
    recommendation.covers = plan.covers
    recommendation.recommendations = plan.delta
    recommendation.not_recommended = plan.not_recommended
    recommendation.optional = plan.optional
    recommendation.disagreements = [
        *recommendation.disagreements,
        *_disagreements(decisions, request),
        *(Disagreement(name, plan.baseline[name], value, decision, "preset") for decision, name, value in plan.blocked),
    ]
    command_values, notes = _shareable_values(request.cli_values)
    recommendation.notes.extend(notes)
    if project_target[1]:
        recommendation.notes.append(project_target[1])
    elif "target_python_version" not in request.explicit_fields and config.preset is None:
        assumed = "the default" if request.target is None else f"the lowest {request.target} supports"
        recommendation.notes.append(
            f"Target Python is not set: the recommendation assumes {recommendation.target_python_version}, {assumed}. "
            "Set --target-python-version to start from the preset of the Python version the project runs."
        )
    if signals is not None and signals.error:
        recommendation.notes.append(
            _preset_note(signals)
            if signals.preset
            else f"Not measured, as a generation of the configuration failed ({signals.error}): "
            f"{', '.join(sorted(SIGNAL_NAMES - signals.counts.keys()))}. The rules that read them do not apply."
        )
    if signals is None:
        recommendation.notes.append(_unanalysed_note(analysed))
    elif rules.data.calibrated_presets not in plan.preset:
        recommendation.notes.append(f"The rules were calibrated on the {rules.data.calibrated_presets} presets.")
    recommendation.notes.extend(mode_notes)
    if mode == "full":
        _compare(request, recommendation, analysed, plan.updates)
    if analysed.swagger:
        recommendation.runnable = False
    else:
        _set_command(request, recommendation, command_values, project_target=bool(project_target[1]))
    return recommendation


def _unanalysed_note(analysed: _Input) -> str:
    reason = f"schema rules are not available for {analysed.file_type} input"
    match analysed.source:
        case "directory":
            reason = "a directory input is not analysed"
        case "input-model":
            reason = "--input-model inputs are not analysed"
    if analysed.swagger:
        return (
            "Nothing is recommended: this is a Swagger 2.0 document, and with --input-file-type openapi generation "
            "finds no models in it. Generation reads Swagger 2.0 definitions with --input-file-type jsonschema; run "
            "the recommendation with it."
        )
    return f"Only the preset is recommended: {reason}; the rules cover OpenAPI, AsyncAPI, and JSON Schema documents."
