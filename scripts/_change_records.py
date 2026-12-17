"""The change records of `docs/data/migration`: their schema, the rule of each category, and their `covers` block.

A record is one `[[change]]` table: an upgrade-guide entry, or a record of a stored-output change that needs no entry.
Its `category` says why the stored output changed and decides what the record must hold (`RULES`): the guide `kind`
and `action` it may have, the facts it names (`refs`, `decision`, `surface`, `affects.experimental`) and the kinds of
stored output its `covers` may list. Entries of released changes may lack a category; they are guide entries.

A record names the comparator cells its change moves with `[[change.cells]]` selectors (`CellSelector`), a selector of
paths with the exact versions of other packages its cells run with where only those versions show the change
(`requires`); the `cells` of its category's rule (`CellRule`) say whether it must, may or must not name cells and
which kinds of a cell's difference it admits, and `scripts/_behaviour_classify.py` judges a differing cell by them.
The behaviour gate (`scripts/behaviour_diff.py`) judges its cells by the records and asks `rule_problems` for the
cells the records a change adds must name (see "Cells" below).

`scripts/build_migration_docs.py` reads every entry through `parse_entry`, and `scripts/declared_changes.py` reads the
records of any revision the same way. Standard library only, so the static check needs no environment.
"""

from __future__ import annotations

import fnmatch
import json
import re
from dataclasses import dataclass, replace
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, TypeGuard

import tomllib

from scripts._newest_preset_runs import PRESET_NAMES, preset_names
from scripts.compare_release import DEFAULT_TYPES, normalized_name

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping
    from pathlib import Path


class Category(StrEnum):
    """Why a stored output changed."""

    NEW_SURFACE = "new-surface"
    EXPERIMENTAL = "experimental"
    CRASH_FIX = "crash-fix"
    OUTPUT_TEXT = "output-text"
    DEFAULT_FIX = "default-fix"
    DECIDED_CHANGE = "decided-change"
    NOTICE = "notice"
    API = "api"
    DOCS_TEXT = "docs-text"
    INTERNAL = "internal"
    HARNESS = "harness"


class Kind(StrEnum):
    """What a guide entry changes; the release notes group breaking changes by it."""

    DEFAULT_OUTPUT = "default-output"
    OUTPUT_TEXT = "output-text"
    EXPERIMENTAL = "experimental"
    TEMPLATE = "template"
    REMOVAL = "removal"
    CLI = "cli"
    PYTHON_API = "python-api"
    WARNING = "warning"
    RUNTIME = "runtime"
    ERROR = "error"
    PRESET = "preset"


class Action(StrEnum):
    """What a user of an earlier release does about a guide entry."""

    REQUIRED = "required"
    KEEP = "keep"
    REVIEW = "review"
    WARN = "warn"
    NONE = "none"


class Source(StrEnum):
    """Where a guide entry's claim comes from."""

    RUN = "run"
    RELEASE_NOTE = "release-note"
    REGISTRY = "registry"
    SURFACE = "surface"


class Owner(StrEnum):
    """The kind of a stored output, as far as a category may cover it."""

    MODELS = "models"
    LISTING = "listing"
    NOTICE = "notice"
    API = "api"
    INTERNAL = "internal"


class CellKind(StrEnum):
    """What a comparator cell's difference is in: its output (files, or outputs elsewhere), exit, warnings, messages."""

    OUTPUT = "output"
    EXIT = "exit"
    WARNINGS = "warnings"
    MESSAGES = "messages"


class Need(StrEnum):
    """Whether a record of a category must, may or must not name cells."""

    REQUIRED = "required"
    OPTIONAL = "optional"
    FORBIDDEN = "forbidden"


ASPECTS = frozenset({
    "alias",
    "bases",
    "config",
    "constraints",
    "constructor-order",
    "default",
    "enum-base",
    "enum-member-added",
    "enum-member-removed",
    "enum-value",
    "exit",
    "field-added",
    "field-removed",
    "generation",
    "import-path-removed",
    "kind",
    "message",
    "module-added",
    "module-removed",
    "name-added",
    "name-removed",
    "numbered-name-removed",
    "parsed-value",
    "payload-verdict",
    "probe",
    "readonly",
    "required",
    "serialization_alias",
    "signature",
    "type",
    "validation_alias",
    "warning",
})
"""The aspects of a cell's change lines: those of the behaviour classifier's changes (`_behaviour_classify.Change`,
which refuses any other) and `exit`, `warning` and `message` for the other kinds of a cell's difference."""
SELECTOR_KEYS = frozenset({"input", "backends", "options", "input_file_type", "aspects", "match", "requires"})
REQUIREMENT_PIN = re.compile(
    r"(?P<name>[a-z0-9]+(?:-[a-z0-9]+)*)==(?P<version>(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*))*"
    r"(?:(?:a|b|rc)(?:0|[1-9]\d*))?(?:\.post(?:0|[1-9]\d*))?(?:\.dev(?:0|[1-9]\d*))?)"
)
"""An exact pin of a selector's `requires`: a normalized name (PEP 503) and a normalized public version (PEP 440)."""
GENERATOR_DISTRIBUTION = "datamodel-code-generator"
EVERY = "*"
"""A selector's `backends` or `options` that names every output model type or option set of its inputs' cells."""
FIXTURE_SPACE = "fixture"
PAYLOAD_SPACE, PROJECT_SPACE, FAMILY_SPACE, COMPOSITION_SPACE = "payload:", "project:", "family:", "composition:"
LABEL_SPACES = (PAYLOAD_SPACE, PROJECT_SPACE, FAMILY_SPACE, COMPOSITION_SPACE)
"""The prefixes of the cell labels that name no path of the head tree, each a label space of its own: payload cases,
the projects tier's jobs, family shapes and the random tier's compositions. Every other label is a path of the head
tree, in `FIXTURE_SPACE`."""
AFFECTS_KEYS = ("output_model_types", "input_file_types", "options", "python_api", "templates", "experimental")
GUIDE_TEXT_KEYS = ("title", "summary", "before", "after", "migrate", "reverts")
RECORD_TEXT_KEYS = ("extends",)
GUIDE_KEYS = frozenset({
    "kind",
    "action",
    "affects",
    "before",
    "after",
    "keep",
    "migrate",
    "supersedes",
    "reverts",
    "source",
    "verify",
})
"""The keys only a guide entry has; a record of a category without a guide entry holds none of them."""
RECORD_KEYS = frozenset({
    "id",
    "category",
    "title",
    "summary",
    "refs",
    "covers",
    "decision",
    "surface",
    "extends",
    "cells",
})
LIST_KEYS = ("refs", "supersedes", "covers", "decision", "surface")
REF_KEYS = ("refs", "decision")
REQUIRED_KEYS = ("kind", "action", "title", "summary", "source")
KEEP_KEYS = frozenset({"flags", "note"})
VERIFY_KEYS = frozenset({"schema", "args"})
REF_PATTERN = re.compile(r"#[1-9]\d*")
ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9.:_-]*")
DERIVED_PREFIXES = ("deprecation:", "removal:", "experimental:", "preset:", "option:")
PRESET_SURFACE = "preset:"
PRESET_OPTION = "--preset"
CHANGE_HEADER = re.compile(r"\[\[\s*change\s*\]\]\s*(#.*)?")
CELLS_HEADER = re.compile(r"\[\[\s*change\s*\.\s*cells\s*\]\]\s*(#.*)?")
CLIENT_SERVER_FEATURES = frozenset({"cli-option.generate-client", "cli-option.generate-server"})
"""Experimental features whose output changes need no owner decision (owner, 2026-10-19)."""
COVERS_INDENT = "    "


@dataclass(frozen=True)
class Keep:
    """How to keep the previous output: option flags, or a note outside the command line."""

    flags: tuple[str, ...] | None = None
    note: str | None = None


@dataclass(frozen=True)
class Verify:
    """The minimal fixture of an entry whose claims are proven by runs."""

    schema: str | None = None
    args: tuple[Any, ...] | None = None


@dataclass(frozen=True)
class CellSelector:
    """One `[[change.cells]]` table: the comparator cells a record names.

    `input`: globs over the head tree's paths (`*` within a path part, `**` across parts), each naming input files or
    directories, or globs over the labels of one other label space (`LABEL_SPACES`, with an `input_file_type`): a
    selector names the cells of one space, which the runs that build that space judge; `backends`: output model types,
    None for every one (`"*"`); `options`: option sets, None for every
    option set the run has for the inputs (`"*"`), each in the spelling the runs use (`split_options`);
    `input_file_type`: the input type the cells run with, None for the folder under `tests/data/` (a cell that runs
    its input with another type needs it named); `aspects` and `match`: the change lines of a covered cell a decision's
    selector (any aspect) or a notice's (warning and message lines) explains, by their aspect and a regular expression
    they hold (searched); `requires`: the exact pins (`name==version`, sorted by name) both sides generate the
    selector's cells with, in an environment of the candidate's packages with those versions, empty for the locked
    environment. Only a selector of paths has them, as only its cells are built from the selector.
    """

    input: tuple[str, ...]
    backends: tuple[str, ...] | None = None
    options: tuple[tuple[str, ...], ...] | None = None
    input_file_type: str | None = None
    aspects: tuple[str, ...] | None = None
    match: str | None = None
    requires: tuple[str, ...] = ()

    @property
    def spaces(self) -> frozenset[str]:
        """The label spaces its input globs name (`label_space`); a valid selector names one."""
        return frozenset(map(label_space, self.input))


def label_space(label: str) -> str:
    """Return the label space of a cell label or a selector's glob: its prefix of `LABEL_SPACES`, else a path's."""
    return next((prefix for prefix in LABEL_SPACES if label.startswith(prefix)), FIXTURE_SPACE)


@dataclass(frozen=True)
class Record:
    """One `[[change]]` table, typed; `keys` are the keys the table writes, so `guide_fields` returns only those."""

    id: str
    keys: frozenset[str]
    category: Category | None = None
    title: str | None = None
    summary: str | None = None
    refs: tuple[str, ...] = ()
    covers: tuple[str, ...] = ()
    decision: tuple[str, ...] = ()
    surface: tuple[str, ...] = ()
    extends: str | None = None
    kind: Kind | None = None
    action: Action | None = None
    source: Source | None = None
    affects: tuple[tuple[str, tuple[str, ...]], ...] = ()
    before: str | None = None
    after: str | None = None
    keep: Keep | None = None
    migrate: str | None = None
    supersedes: tuple[str, ...] = ()
    reverts: str | None = None
    verify: Verify | None = None
    cells: tuple[CellSelector, ...] = ()

    @property
    def derived(self) -> bool:
        """Return whether the record extends an entry a registry or the surface comparison gives, by its id."""
        return self.id.startswith(DERIVED_PREFIXES)

    @property
    def guide(self) -> bool:
        """Return whether the record is an upgrade-guide entry: no category, or a category with guide entries."""
        return self.extends is None and (self.category is None or RULES[self.category].guide is not None)

    @property
    def features(self) -> tuple[str, ...]:
        """Return the experimental features the record names in `affects.experimental`."""
        return dict(self.affects).get("experimental", ())

    def guide_fields(self) -> dict[str, Any]:
        """Return the guide keys and values the table writes, as the TOML reads them (lists and tables)."""
        values: dict[str, Any] = {
            "title": self.title,
            "summary": self.summary,
            "refs": list(self.refs),
            "kind": self.kind,
            "action": self.action,
            "source": self.source,
            "affects": {key: list(values) for key, values in self.affects},
            "before": self.before,
            "after": self.after,
            "migrate": self.migrate,
            "supersedes": list(self.supersedes),
            "reverts": self.reverts,
        }
        if self.keep is not None:
            values["keep"] = {
                name: list(value) if isinstance(value, tuple) else value
                for name, value in (("flags", self.keep.flags), ("note", self.keep.note))
                if value is not None
            }
        if self.verify is not None:
            values["verify"] = {
                name: list(value) if isinstance(value, tuple) else value
                for name, value in (("schema", self.verify.schema), ("args", self.verify.args))
                if value is not None
            }
        plain = {key: str(value) if isinstance(value, StrEnum) else value for key, value in values.items()}
        return {key: value for key, value in plain.items() if key in self.keys}


@dataclass(frozen=True)
class CellRule:
    """The cells of a category's records.

    `need`: whether a record names cells; `kinds`: the kinds of a cell's difference it admits; `selector_needs`: the
    keys each of its selectors needs one of, non-empty (`aspects` or `match` for a decision, `match` for a notice).
    """

    need: Need
    kinds: frozenset[CellKind] = frozenset()
    selector_needs: tuple[str, ...] = ()


NO_CELLS = CellRule(Need.FORBIDDEN)
DECISION_CELLS = CellRule(Need.OPTIONAL, frozenset(CellKind), ("aspects", "match"))


@dataclass(frozen=True)
class Rule:
    """What a record of one category holds.

    `requires`: fields that must not be empty (`affects.experimental` is the experimental features); `guide`: the
    (kind, action) pairs its guide entry may have, or None for a record without a guide entry, which then holds no
    guide key; `owners`: the kinds of stored output its `covers` may list, None for any; `cells`: the cells it names;
    `surface`: whether it may name `surface` items.
    """

    requires: frozenset[str]
    guide: frozenset[tuple[Kind, Action]] | None
    owners: frozenset[Owner] | None
    cells: CellRule = NO_CELLS
    surface: bool = False


def _pairs(kinds: Collection[Kind], actions: Collection[Action]) -> frozenset[tuple[Kind, Action]]:
    return frozenset((kind, action) for kind in kinds for action in actions)


RULES: Mapping[Category, Rule] = MappingProxyType({
    Category.NEW_SURFACE: Rule(
        frozenset({"title", "surface"}), None, frozenset({Owner.LISTING, Owner.MODELS}), surface=True
    ),
    Category.EXPERIMENTAL: Rule(
        frozenset({"refs", "decision", "affects.experimental"}),
        _pairs([Kind.EXPERIMENTAL], [Action.REQUIRED, Action.REVIEW, Action.NONE]),
        None,
        CellRule(Need.OPTIONAL, frozenset(CellKind)),
    ),
    Category.CRASH_FIX: Rule(
        frozenset({"refs"}),
        _pairs([Kind.DEFAULT_OUTPUT, Kind.EXPERIMENTAL], [Action.NONE]),
        frozenset({Owner.MODELS, Owner.NOTICE}),
        CellRule(Need.REQUIRED, frozenset({CellKind.OUTPUT, CellKind.EXIT, CellKind.MESSAGES})),
    ),
    Category.OUTPUT_TEXT: Rule(
        frozenset({"refs"}),
        _pairs([Kind.OUTPUT_TEXT], [Action.NONE]),
        frozenset({Owner.MODELS}),
        CellRule(Need.REQUIRED, frozenset({CellKind.OUTPUT})),
    ),
    Category.DEFAULT_FIX: Rule(
        frozenset({"refs", "decision"}),
        _pairs([Kind.DEFAULT_OUTPUT], [Action.REVIEW, Action.KEEP]),
        frozenset({Owner.MODELS}),
        DECISION_CELLS,
    ),
    Category.DECIDED_CHANGE: Rule(
        frozenset({"refs", "decision", "keep"}),
        _pairs([Kind.DEFAULT_OUTPUT, Kind.TEMPLATE], [Action.KEEP, Action.REVIEW, Action.REQUIRED]),
        None,
        DECISION_CELLS,
    ),
    Category.NOTICE: Rule(
        frozenset({"refs"}),
        _pairs([Kind.WARNING, Kind.ERROR], [Action.WARN, Action.NONE, Action.REQUIRED]),
        frozenset({Owner.NOTICE}),
        CellRule(Need.REQUIRED, frozenset({CellKind.WARNINGS, CellKind.MESSAGES}), ("match",)),
    ),
    Category.API: Rule(
        frozenset({"refs", "decision"}),
        _pairs([Kind.REMOVAL, Kind.CLI, Kind.PYTHON_API, Kind.RUNTIME], [Action.REQUIRED, Action.REVIEW]),
        frozenset({Owner.API, Owner.LISTING}),
        CellRule(Need.OPTIONAL, frozenset({CellKind.OUTPUT, CellKind.EXIT, CellKind.MESSAGES})),
    ),
    Category.DOCS_TEXT: Rule(frozenset({"title"}), None, frozenset({Owner.LISTING})),
    Category.INTERNAL: Rule(frozenset({"title"}), None, frozenset({Owner.INTERNAL})),
    Category.HARNESS: Rule(frozenset({"title", "summary"}), None, None),
})
"""The rule of each category.

`new-surface` covers listings and the model output of runs that set a surface item the latest release lacks: the model
outputs the latest release does not have, and, while that release lacks the newest dated preset, those of the labels
every test item of which runs that preset (`NEWEST_PRESET_TESTS`). A `preset:` item covers listings only: a preset the
latest release lacks may bundle options it lacks too, and the model output that changes where such an option joins the
preset is covered by the `new-surface` record of that option. Stored outputs do not record their arguments, so this
check admits `new-surface` for any model output of those runs; the behaviour gate's cells, run against the tag, hold a
released option's change to its own category.
`notice` covers warnings, standard error and error messages, `api` the public API output and listings; a model change
beside either needs its own record. An `experimental` change of a feature other than the generated clients and
servers, and an `api` change the deprecation registry does not schedule, need the owner's `decision`.

`crash-fix`: the previous package failed generation, import or decoding of the output; for an added stored output, the
previous package fails to generate it or writes a unit the behaviour classifier (`scripts/_behaviour_classify.py`)
calls unusable. `output-text`: the text changes and the models behave the same, that is the modules' syntax trees are
equal apart from docstrings, comments and the order of imports, or else their signatures are equal and no changed node
is in a function body, a decorator or a configuration key the signature does not list.

Cells: an `output-text` record admits an output difference, a `crash-fix` one also an exit difference and messages, a
`notice` warnings and messages, an `api` one the refusal of a removed option (its output, exit and messages), and a
decision (`default-fix`, `decided-change`) or `experimental` record any difference. An added `output-text`,
`crash-fix` or `notice` record must name the cells it covers, unless it covers only outputs the change adds: cells
name the comparator cells a change moves of outputs the base has; for an output the change adds the stored output is
the evidence, and the behaviour gate still refuses a moved cell it runs that no record names (`rule_problems` with
`added`, for the records a change adds that cover an output the base has, so released records need none); the others
may. `new-surface` names none, as no comparator run judges surface the latest release lacks, nor do the categories
without output (`docs-text`, `internal`, `harness`).
"""


OWNERS: tuple[tuple[str, str, Owner], ...] = (
    ("*", "*.warnings.txt", Owner.NOTICE),
    ("*", "*.stderr.txt", Owner.NOTICE),
    ("*", "*.notices.txt", Owner.NOTICE),
    ("tests/main/test_error_messages.py::*", "*", Owner.NOTICE),
    ("tests/main/test_migration_warnings.py::*", "*", Owner.NOTICE),
    ("tests/main/test_main_general.py::test_show_help*", "*", Owner.LISTING),
    ("tests/main/test_main_general.py::test_list_experimental*", "*", Owner.LISTING),
    ("tests/main/test_main_general.py::test_list_*deprecations*", "*", Owner.LISTING),
    ("tests/main/test_main_general.py::test_invalid_cli_option_suggestions*", "*", Owner.LISTING),
    ("tests/main/test_main_recommend_options.py::*", "*", Owner.LISTING),
    ("tests/main/test_main_search_options.py::*", "*", Owner.LISTING),
    ("tests/main/test_main_write_pyproject_config.py::*", "*", Owner.LISTING),
    ("tests/main/test_option_stage_order.py::test_cli_option_relation_rows*", "*", Owner.LISTING),
    ("tests/main/test_agent_skill.py::*", "*", Owner.LISTING),
    ("tests/skills/*", "*", Owner.LISTING),
    ("tests/test_build_*_script.py::*", "*", Owner.LISTING),
    ("tests/test_generate_changelog_script.py::*", "*", Owner.LISTING),
    ("tests/test_docs_formatting.py::*", "*", Owner.LISTING),
    ("tests/test_recommender_calibrate_script.py::*", "*", Owner.LISTING),
    ("tests/test_prompt.py::*", "*", Owner.LISTING),
    ("tests/test_main_kr.py::*", "*", Owner.LISTING),
    ("tests/test_package_metadata.py::*", "*", Owner.LISTING),
    ("tests/test_input_model.py::test_input_model_config_class*", "*", Owner.LISTING),
    ("tests/parser/test_builtin_formatter_contract.py::*", "*", Owner.LISTING),
    (
        "tests/main/test_payload_validation.py::test_payload_validation_cases_cover_discovered_schema_files",
        "*",
        Owner.LISTING,
    ),
    ("tests/main/test_public_api_signature_baseline.py::*", "*", Owner.API),
    ("tests/parser/test_pipeline.py::*", "*", Owner.INTERNAL),
    ("tests/parser/test_generation_store_usage.py::*", "*", Owner.INTERNAL),
    ("tests/parser/test_fact_finality.py::*", "*", Owner.INTERNAL),
    ("tests/main/test_generation_observation.py::*", "*", Owner.INTERNAL),
    ("tests/main/test_cli_fast_paths.py::test_fast_paths_load_these_modules*", "*", Owner.INTERNAL),
    ("tests/checks/*", "*", Owner.INTERNAL),
    ("tests/test_architecture_boundaries.py::*", "*", Owner.INTERNAL),
    ("tests/test_source_rules.py::*", "*", Owner.INTERNAL),
    ("tests/test_source_model.py::*", "*", Owner.INTERNAL),
    ("tests/test_*_script.py::*", "*", Owner.INTERNAL),
    ("tests/cli_doc/test_cli_options_sync.py::*", "*", Owner.INTERNAL),
    ("tests/test_capabilities.py::*", "*", Owner.INTERNAL),
    ("tests/test_assert_helper_usage.py::*", "*", Owner.INTERNAL),
    ("tests/test_change_records.py::*", "*", Owner.INTERNAL),
    ("tests/test_ci_workflow.py::*", "*", Owner.INTERNAL),
    ("tests/test_checks_are_run.py::*", "*", Owner.INTERNAL),
    ("tests/test_conftest_helpers.py::*", "*", Owner.INTERNAL),
    ("tests/test_docs_python_blocks.py::*", "*", Owner.INTERNAL),
    ("tests/test_legacy_rows.py::*", "*", Owner.INTERNAL),
    ("tests/test_pre_commit_hooks.py::*", "*", Owner.INTERNAL),
    ("tests/test_release_draft_workflow.py::*", "*", Owner.INTERNAL),
    ("tests/test_repository_transfer.py::*", "*", Owner.INTERNAL),
    (
        "tests/model/test_compiled_templates.py::test_template_inventory_is_derived_from_all_builtin_sources*",
        "*",
        Owner.LISTING,
    ),
    ("tests/model/test_compiled_templates.py::test_*match*_jinja*", "*", Owner.INTERNAL),
    ("tests/model_codecs/test_wire_values.py::test_runtime_imports_stay_embeddable", "*", Owner.INTERNAL),
    ("*", "payloads/*", Owner.MODELS),
    ("*", "*native*error*", Owner.MODELS),
    ("*", "*generated*error*", Owner.MODELS),
    ("*", "*warn*.txt", Owner.NOTICE),
    ("*", "*refus*.txt", Owner.NOTICE),
    ("*", "*error*.txt", Owner.NOTICE),
)
"""The stored outputs that are not model output, as (nodeid glob, label glob, kind) rows; the first match decides.

Warnings, standard error and error messages are notices; help, listings, documentation, prompts and recommender
output are listings, and so are the outputs of the tests of the scripts that build documentation
(`tests/test_build_*_script.py`, the changelog's); traces and reports of internals (the modules the CLI's fast paths
import among them), and the checks and tools of the repository, are internal: the tests of every other repository
script (`tests/test_*_script.py`), of the source model and the checks that read the repository's source, of the CI and
release workflows and of the test harness, and the reports on the package's own build: the Jinja oracles that render the
builtin templates from sample contexts, and the imports of each runtime module. The list of the builtin templates is a
listing, since custom templates replace them by name. Every other stored output, the tests of the package's own
modules included, is model output. This table and `RULES` judge the
records, so a change to either is a change of the check.

Notices are told from model output by their labels for now: a text output named for a warning, a refusal or an error
is a notice, except payload outputs and the runtime errors of generated models against the native types, which are
behaviour. The exact kind, the one the ledger captured (warnings, standard error or error text) written into the
`.refs` line, comes with the replay.
"""


def owner_of(nodeid: str, label: str) -> Owner:
    """Return the kind of the stored output a test item compares at a label."""
    return next(
        (
            owner
            for nodes, labels, owner in OWNERS
            if fnmatch.fnmatchcase(nodeid, nodes) and fnmatch.fnmatchcase(label, labels)
        ),
        Owner.MODELS,
    )


NEWEST_PRESET_TESTS: tuple[str, ...] = (
    "tests/api_generation/test_fastapi_cli.py::test_fastapi_cli_nested_models_example",
    "tests/api_generation/test_fastapi_server.py::test_docs_client_howto",
    "tests/api_generation/test_fastapi_server.py::test_docs_project",
    "tests/api_generation/test_fastapi_server.py::test_docs_tutorial_client",
    "tests/main/test_preset_opt_in_options.py::test_preset_option_turned_off",
)
"""The test functions whose runs select the newest dated preset of the tree and hold model output, as `path::name`.

A stored output does not record the arguments of its run, so this table says which runs follow the newest preset: while
the latest release lacks that preset, their model output is surface the release lacks, though the release has their
labels. `tests/test_declared_changes_script.py` checks that it lists exactly the test functions holding model output
that reach a reader of the newest preset (`scripts/_newest_preset_runs.py`). A listed function stores model output only
from runs of the newest preset: a test that also stores the output of another run is split, so the other run keeps the
release's rule.
"""


@dataclass(frozen=True)
class Facts:
    """What the source tree and the latest release say about the names records give, for the rules that read them.

    `features`: the experimental features a release shipped; `unreleased_features`: those not released yet;
    `scheduled`: the targets whose removal the deprecation registry schedules; `new_surface`: the surface items
    (`--name`, `--name value`, public names, `preset:<date>`) this tree has and the latest release lacks; `surface`:
    every surface item this tree has; `preset_options`: each option a preset date adds (`--name` or `--name value`, as
    its group lists it) with the id of that date's entry.
    """

    features: frozenset[str] = frozenset()
    unreleased_features: frozenset[str] = frozenset()
    scheduled: frozenset[str] = frozenset()
    new_surface: frozenset[str] = frozenset()
    surface: frozenset[str] = frozenset()
    preset_options: frozenset[tuple[str, str]] = frozenset()


def _strings(value: object) -> TypeGuard[list[str]]:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _enum_problem(where: str, key: str, value: object, enum: type[StrEnum]) -> str | None:
    if isinstance(value, str) and value in enum.__members__.values():
        return None
    return f"{where}: {key} {value!r} is not one of {', '.join(enum)}"


def _shape_problems(where: str, entry: Mapping[str, Any]) -> list[str]:
    """Return why a table is not a record, in the order the keys are checked."""
    problems = [f"{where}: unknown key {key}" for key in sorted(set(entry) - GUIDE_KEYS - RECORD_KEYS)]
    problems.extend(
        f"{where}: {key} is not a string"
        for key in (*GUIDE_TEXT_KEYS, *RECORD_TEXT_KEYS)
        if key in entry and not isinstance(entry[key], str)
    )
    for key, enum in (("kind", Kind), ("action", Action), ("source", Source), ("category", Category)):
        if key in entry and (problem := _enum_problem(where, key, entry[key], enum)):
            problems.append(problem)
    affects = entry.get("affects", {})
    if not isinstance(affects, dict):
        problems.append(f"{where}: affects is not a table")
    else:
        problems.extend(f"{where}: unknown affects key {key}" for key in sorted(set(affects) - set(AFFECTS_KEYS)))
        problems.extend(
            f"{where}: affects.{key} is not a list of strings"
            for key, values in affects.items()
            if not _strings(values)
        )
    for key, allowed in (("keep", KEEP_KEYS), ("verify", VERIFY_KEYS)):
        if not isinstance(table := entry.get(key, {}), dict):
            problems.append(f"{where}: {key} is not a table")
            continue
        problems.extend(f"{where}: unknown {key} key {name}" for name in sorted(set(table) - allowed))
    keep, verify = entry_table(entry, "keep"), entry_table(entry, "verify")
    if "flags" in keep and not _strings(keep["flags"]):
        problems.append(f"{where}: keep.flags is not a list of strings")
    if "note" in keep and not isinstance(keep["note"], str):
        problems.append(f"{where}: keep.note is not a string")
    if "schema" in verify and not isinstance(verify["schema"], str):
        problems.append(f"{where}: verify.schema is not a string")
    if "args" in verify and not isinstance(verify["args"], list):
        problems.append(f"{where}: verify.args is not a list")
    problems.extend(f"{where}: {key} is not a list of strings" for key in LIST_KEYS if not _strings(entry.get(key, [])))
    problems.extend(
        f"{where}: {'ref' if key == 'refs' else key} {ref!r} is not #<number>"
        for key in REF_KEYS
        if isinstance(values := entry.get(key, []), list)
        for ref in values
        if not REF_PATTERN.fullmatch(str(ref))
    )
    cells = entry.get("cells", [])
    if not isinstance(cells, list) or not all(isinstance(cell, dict) for cell in cells):
        return [*problems, f"{where}: cells are not [[change.cells]] tables"]
    for index, cell in enumerate(cells, 1):
        problems += _selector_problems(f"{where}: cells {index}", cell)
    return problems


def _selector_problems(where: str, cell: Mapping[str, object]) -> list[str]:
    """Return why a `[[change.cells]]` table is not a selector: keys, globs, backends, options, match, requires."""
    problems = [f"{where}: unknown key {key}" for key in sorted(set(cell) - SELECTOR_KEYS)]
    problems += [f"{where}: missing {key}" for key in ("input", "backends", "options") if key not in cell]
    globs = cell.get("input")
    if "input" in cell and not (_strings(globs) and globs):
        problems.append(f"{where}: input is not a non-empty list of path globs")
    elif _strings(globs):
        spaces = sorted(set(map(label_space, globs)))
        if len(spaces) > 1:
            problems.append(f"{where}: input names cells of {' and '.join(spaces)}; a selector names one label space")
        elif spaces != [FIXTURE_SPACE] and "input_file_type" not in cell:
            problems.append(f"{where}: input names {spaces[0]} cells, which need input_file_type")
    if _strings(backends := cell.get("backends", EVERY)) and backends:
        problems += [
            f"{where}: backend {name!r} is not one of {', '.join(DEFAULT_TYPES)}"
            for name in backends
            if name not in DEFAULT_TYPES
        ]
    elif backends != EVERY:
        problems.append(f"{where}: backends is neither {EVERY!r} nor a non-empty list of output model types")
    options = cell.get("options", EVERY)
    if options != EVERY and not (isinstance(options, list) and options and all(map(_strings, options))):
        problems.append(f"{where}: options is neither {EVERY!r} nor a non-empty list of option sets (lists of strings)")
    if "input_file_type" in cell and not isinstance(cell["input_file_type"], str):
        problems.append(f"{where}: input_file_type is not a string")
    if _strings(aspects := cell.get("aspects")) and aspects:
        problems += [
            f"{where}: aspect {aspect!r} is not an aspect of a change line"
            for aspect in aspects
            if aspect not in ASPECTS
        ]
    elif "aspects" in cell:
        problems.append(f"{where}: aspects is not a non-empty list of strings")
    if "match" in cell:
        problems += _match_problems(where, cell["match"])
    if "requires" in cell:
        problems += _requires_problems(where, cell)
    return problems


def _requires_problems(where: str, cell: Mapping[str, object]) -> list[str]:
    """Return why a selector's `requires` is not a sorted set of exact pins (`REQUIREMENT_PIN`) of a path selector.

    The generator is the side under test, so no set pins it.
    """
    pins = cell["requires"]
    if not (_strings(pins) and pins):
        return [f"{where}: requires is not a non-empty list of exact pins"]
    found = [REQUIREMENT_PIN.fullmatch(pin) for pin in pins]
    problems = [_pin_problem(where, pin) for pin, match in zip(pins, found, strict=True) if match is None]
    names = [match["name"] for match in found if match is not None]
    if names != sorted(set(names)):
        problems.append(f"{where}: requires is not sorted by name with one pin per name")
    if GENERATOR_DISTRIBUTION in names:
        problems.append(f"{where}: requires pins {GENERATOR_DISTRIBUTION}, the side under test")
    if _strings(globs := cell.get("input")) and any(label_space(glob) != FIXTURE_SPACE for glob in globs):
        problems.append(f"{where}: requires is for a selector of paths only, whose cells are built from the selector")
    return problems


def _pin_problem(where: str, pin: str) -> str:
    """Return why a `requires` item is no exact pin, with the spelling to write where only its name is unnormalized."""
    name, equals, version = pin.partition("==")
    spelled = f"{normalized_name(name)}=={version}"
    hint = f"; write {spelled!r}" if equals and spelled != pin and REQUIREMENT_PIN.fullmatch(spelled) else ""
    return f"{where}: requires item {pin!r} is not an exact pin name==version (normalized name, release version){hint}"


def _match_problems(where: str, match: object) -> list[str]:
    if not isinstance(match, str):
        return [f"{where}: match is not a string"]
    try:
        re.compile(match)
    except re.error as error:
        return [f"{where}: match {match!r} does not compile: {error}"]
    return []


def entry_table(entry: Mapping[str, Any], key: str) -> dict[str, Any]:
    """Return a table of an entry, or an empty one where the entry holds something else (a reported problem)."""
    return value if isinstance(value := entry.get(key), dict) else {}


def parse_entry(entry: Mapping[str, Any], where: str) -> tuple[Record | None, list[str]]:
    """Return the record a `[[change]]` table holds, or None with every reason it holds none.

    `where` names the file in the messages. The id must be a lower-case slug or a derived entry's id; which derived
    ids exist is the build's to check.
    """
    entry_id = entry.get("id")
    if not isinstance(entry_id, str) or not (entry_id.startswith(DERIVED_PREFIXES) or ID_PATTERN.fullmatch(entry_id)):
        return None, [f"{where}: id {entry_id!r} is not a lower-case slug"]
    if problems := _shape_problems(f"entry {entry_id}", entry):
        return None, problems
    keep, verify = entry_table(entry, "keep"), entry_table(entry, "verify")
    record = Record(
        id=entry_id,
        keys=frozenset(entry) - {"id"},
        category=Category(entry["category"]) if "category" in entry else None,
        title=entry.get("title"),
        summary=entry.get("summary"),
        refs=tuple(entry.get("refs", ())),
        covers=tuple(entry.get("covers", ())),
        decision=tuple(entry.get("decision", ())),
        surface=tuple(entry.get("surface", ())),
        extends=entry.get("extends"),
        kind=Kind(entry["kind"]) if "kind" in entry else None,
        action=Action(entry["action"]) if "action" in entry else None,
        source=Source(entry["source"]) if "source" in entry else None,
        affects=tuple((key, tuple(values)) for key, values in entry.get("affects", {}).items()),
        before=entry.get("before"),
        after=entry.get("after"),
        keep=Keep(tuple(keep["flags"]) if "flags" in keep else None, keep.get("note")) if "keep" in entry else None,
        migrate=entry.get("migrate"),
        supersedes=tuple(entry.get("supersedes", ())),
        reverts=entry.get("reverts"),
        verify=(
            Verify(verify.get("schema"), tuple(verify["args"]) if "args" in verify else None)
            if "verify" in entry
            else None
        ),
        cells=tuple(_selector(cell) for cell in entry.get("cells", ())),
    )
    return record, []


def _selector(cell: Mapping[str, object]) -> CellSelector:
    """Return the selector of a `[[change.cells]]` table that `_selector_problems` accepts: `"*"` reads None."""
    globs, backends, options, aspects = (cell.get(key) for key in ("input", "backends", "options", "aspects"))
    file_type, match, requires = cell.get("input_file_type"), cell.get("match"), cell.get("requires")
    return CellSelector(
        input=tuple(globs) if _strings(globs) else (),
        backends=tuple(backends) if _strings(backends) else None,
        options=tuple(split_options(item) for item in options if _strings(item)) if isinstance(options, list) else None,
        input_file_type=file_type if isinstance(file_type, str) else None,
        aspects=tuple(aspects) if _strings(aspects) else None,
        match=match if isinstance(match, str) else None,
        requires=tuple(requires) if _strings(requires) else (),
    )


def split_options(options: Iterable[str]) -> tuple[str, ...]:
    """Return an option set in the spelling the gate's runs use: `--name=value` as `--name`, `value`.

    The command line reads both spellings alike, so a selector covers, and a cell runs, the same invocation either way.
    A value that starts with `-` keeps `--name=value`, the only spelling that reads it as a value.
    """
    split: list[str] = []
    for item in options:
        name, equals, value = item.partition("=")
        split += [name, value] if item.startswith("--") and equals and not value.startswith("-") else [item]
    return tuple(split)


def _filled(record: Record, name: str) -> bool:
    if name == "affects.experimental":
        return bool(record.features)
    if name == "keep":
        return record.keep is not None and bool(record.keep.flags or record.keep.note)
    return bool(getattr(record, name))


def _decision_needed(record: Record, facts: Facts | None) -> bool:
    """Return whether a record needs the owner's decision; without facts, only the build knows an `api` record's."""
    match record.category:
        case Category.EXPERIMENTAL:
            return not set(record.features) <= CLIENT_SERVER_FEATURES
        case Category.API:
            named = {value for _, values in record.affects for value in values}
            return facts is not None and not (named and named <= facts.scheduled)
    return True


def resolved_record(record: Record, records: Mapping[str, Record]) -> tuple[Record | None, list[str]]:
    """Return the record a rule or a judge reads for one record, and why there is none.

    A record takes the category of the record it extends: that record with the extending record's own id, covers and
    cells. That record must be an unreleased record of its own with a category, so a chain of extends and an extended
    derived entry are refused. Any other record is its own.
    """
    if record.extends is None:
        return record, []
    target = records.get(record.extends)
    if target is None or target.extends is not None or target.derived or target.category is None:
        return None, [f"entry {record.id}: extends {record.extends}, which is not an unreleased record of its own"]
    return replace(target, id=record.id, covers=record.covers, cells=record.cells), []


def rule_problems(
    record: Record,
    *,
    fragment: bool,
    facts: Facts | None = None,
    added: bool = False,
    records: Mapping[str, Record] | None = None,
) -> list[str]:
    """Return how a record breaks the rule of its category; `fragment` for an unreleased fragment.

    Every fragment has a category except one that extends a derived entry (it only adds text to the registry's entry)
    or another record (`extends`: the same change, more covers and cells). Released entries without a category are
    guide entries that need `refs`; no released entry names cells, as the stamp drops them. The facts, when given,
    check the features, surface items and scheduled removals the record names, and that its cells name no surface the
    latest release lacks. `added` for a record the change adds that covers an output the base has, which has comparator
    cells to name (`declared_changes.cells_required`): a category whose cells are required needs them. `records`, the
    fragments by id, resolve an extending record (`resolved_record`): the rule of the category it takes then applies to
    its own covers and cells.
    """
    where = f"entry {record.id}"
    if record.cells and not fragment:
        return [f"{where}: a released entry names no cells; the stamp drops them"]
    if record.extends is not None or record.derived or record.category is None:
        problems = _uncategorized_problems(record, fragment=fragment, facts=facts)
        if record.extends is None or records is None:
            return problems
        resolved, found = resolved_record(record, records)
        if resolved is not None:
            found = rule_problems(resolved, fragment=fragment, added=added)  # its facts are its target's own
        return [*problems, *found]
    rule = RULES[record.category]
    problems = [f"{where} has no {name}" for name in sorted(rule.requires - {"decision"}) if not _filled(record, name)]
    problems += _cells_problems(record, rule.cells, added=added)
    if "decision" in rule.requires and not record.decision and _decision_needed(record, facts):
        problems.append(f"{where} has no decision")
    if rule.guide is None:
        if extra := sorted(record.keys & GUIDE_KEYS):
            problems.append(f"{where}: category {record.category} has no guide entry, so no {', '.join(extra)}")
    elif record.kind and record.action and (record.kind, record.action) not in rule.guide:
        problems.append(
            f"{where}: category {record.category} has no kind {record.kind} with action {record.action}, only "
            + ", ".join(f"{kind}/{action}" for kind, action in sorted(rule.guide))
        )
    if record.surface and not rule.surface:
        problems.append(f"{where}: only category {Category.NEW_SURFACE} names surface items")
    if facts is not None:
        problems += _fact_problems(record, facts)
    return problems


def _uncategorized_problems(record: Record, *, fragment: bool, facts: Facts | None) -> list[str]:
    """Return how a record without a category of its own breaks its rule: an extending, derived or released entry."""
    where = f"entry {record.id}"
    if record.extends is not None:
        if extra := sorted(record.keys - {"extends", "covers", "refs", "cells"}):
            return [f"{where}: an extending record holds only extends, covers, refs and cells, not {', '.join(extra)}"]
        return _surface_problems(record, facts) if facts is not None else []
    if record.derived:
        extending = record.category or record.cells
        return [f"{where}: an entry that extends a derived entry has no category and no cells"] if extending else []
    if fragment:
        return [f"{where}: a fragment needs a category ({', '.join(Category)})"]
    return [] if record.refs else [f"{where} has no refs"]


def _fact_problems(record: Record, facts: Facts) -> list[str]:
    where = f"entry {record.id}"
    problems = []
    for feature in record.features if record.category == Category.EXPERIMENTAL else ():
        if feature in facts.unreleased_features:
            problems.append(f"{where}: {feature} is not released yet; its output is new surface")
        elif feature not in facts.features:
            problems.append(f"{where}: {feature} is not an experimental feature")
    for item in record.surface:
        if item not in facts.surface:
            problems.append(f"{where}: surface item {item} is not in this source tree")
        elif item not in facts.new_surface:
            problems.append(f"{where}: surface item {item} is not new: the latest release has it")
    return problems + _surface_problems(record, facts)


def _cells_problems(record: Record, rule: CellRule, *, added: bool) -> list[str]:
    """Return how a record's cells break its category's: none where forbidden, some where required, the keys needed."""
    where = f"entry {record.id}"
    if rule.need == Need.FORBIDDEN:
        return [f"{where}: category {record.category} names no cells"] if record.cells else []
    if added and rule.need == Need.REQUIRED and not record.cells:
        return [f"{where}: category {record.category} names the cells it covers ([[change.cells]])"]
    needs = " or ".join(rule.selector_needs)
    return [
        f"{where}: cells {index} of category {record.category} needs {needs}"
        for index, selector in enumerate(record.cells, 1)
        if rule.selector_needs and not any(getattr(selector, key) for key in rule.selector_needs)
    ]


def selector_surface(selector: CellSelector) -> list[str]:
    """Return the surface items a selector names: its input file type, each option, option value and preset date.

    The input file type is the value of `--input-file-type`. An option is `--name`, a value `--name value` (written
    as the next item or as `--name=value`), and a `--preset` value also names its date as `preset:<date>`.
    """
    items = [f"--input-file-type {selector.input_file_type}"] if selector.input_file_type else []
    for option_set in selector.options or ():
        for index, item in enumerate(option_set):
            if not item.startswith("--"):
                continue
            name, equals, value = item.partition("=")
            if not equals and index + 1 < len(option_set) and not option_set[index + 1].startswith("--"):
                value = option_set[index + 1]
            items.append(name)
            if value:
                items.append(f"{name} {value}")
                if name == PRESET_OPTION:
                    items.append(f"{PRESET_SURFACE}{value.rpartition('-')[2]}")
    return items


def _surface_problems(record: Record, facts: Facts) -> list[str]:
    """Return the surface items a record's cells name that the latest release lacks: R2's stored outputs judge them."""
    return [
        f"entry {record.id}: cells {index} name {item}, which the latest release lacks; unreleased surface is judged "
        "by the stored outputs only"
        for index, selector in enumerate(record.cells, 1)
        for item in dict.fromkeys(selector_surface(selector))
        if item in facts.new_surface
    ]


def guide_problems(entry: Mapping[str, Any]) -> list[str]:
    """Return what a guide entry lacks, once a hand entry has extended the derived entry of its id."""
    where = f"entry {entry['id']}"
    problems = [f"{where}: missing {key}" for key in REQUIRED_KEYS if not entry.get(key)]
    keep = entry_table(entry, "keep")
    if entry.get("action") == Action.KEEP and not (keep.get("flags") or keep.get("note")):
        problems.append(f"{where}: action keep needs keep.flags or keep.note")
    if keep.get("flags") and entry.get("action") != Action.KEEP:
        problems.append(f"{where}: keep.flags belong to an entry with action keep")
    if entry.get("action") == Action.REQUIRED and not entry.get("migrate"):
        problems.append(f"{where}: action required needs migrate")
    verify = entry_table(entry, "verify")
    if entry.get("source") == Source.RUN and not (
        isinstance(verify.get("schema"), str) and isinstance(verify.get("args"), list)
    ):
        problems.append(f"{where}: source run needs verify.schema and verify.args")
    return problems


def version_key(version: str) -> tuple[int, ...]:
    """Return a sort key for a release version such as 0.86.0."""
    return tuple(int(part) for part in re.findall(r"\d+", version))


def stamp_pending(latest_tag: str, released: Collection[str]) -> str | None:
    """Return why the release table lags the latest tag, or None: a tag newer than every row needs `--stamp`."""
    if released and version_key(latest_tag) <= max(map(version_key, released)):
        return None
    return (
        f"stamp pending: {latest_tag} is tagged but docs/data/migration/releases.toml does not list it; run "
        f"'python scripts/build_migration_docs.py --stamp {latest_tag} --tag-tree <checkout of {latest_tag}>'"
    )


COVERS_BLOCK = re.compile(r'^covers = \[\n(?:    "(?:[^"\\\n]|\\.)*",\n)*\]\n', re.MULTILINE)


def covers_block(labels: Collection[str]) -> str:
    """Return the `covers` key as `declared_changes.py declare` writes it: one label a line, sorted, unique."""
    rows = "".join(f"{COVERS_INDENT}{json.dumps(label, ensure_ascii=False)},\n" for label in sorted(set(labels)))
    return f"covers = [\n{rows}]\n"


def covers_written(text: str, record: Record) -> bool:
    """Return whether a fragment writes its `covers` as `covers_block` does, or has none."""
    blocks = COVERS_BLOCK.findall(text)
    return blocks == [covers_block(record.covers)] if "covers" in record.keys else not blocks


def with_covers(text: str, labels: Collection[str]) -> str:
    """Return a fragment's text with its `covers` block replaced by one of the labels (dropped for no labels).

    The block goes after the keys of the `[[change]]` table, before its first sub-table, or right after the table's
    header where a line of a multi-line string looks like a header. The text must write its `covers`, if any, as
    `covers_block` does; raises ValueError otherwise.
    """
    wanted = tomllib.loads(text)
    stripped = COVERS_BLOCK.sub("", text, count=1)
    if "covers" in tomllib.loads(stripped)["change"][0]:
        msg = "its covers are not written as declared_changes.py declare writes them"
        raise ValueError(msg)
    wanted["change"][0].pop("covers", None)
    if labels:
        wanted["change"][0]["covers"] = sorted(set(labels))
    lines = stripped.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    if not labels:
        return "".join(lines)
    header = next(index for index, line in enumerate(lines) if CHANGE_HEADER.fullmatch(line.strip())) + 1
    after_keys = next((index for index in range(header, len(lines)) if lines[index].startswith("[")), len(lines))
    while after_keys > header and not lines[after_keys - 1].strip():
        after_keys -= 1
    block = [covers_block(labels)]
    candidates = ("".join([*lines[:position], *block, *lines[position:]]) for position in (after_keys, header))
    return next(candidate for candidate in candidates if tomllib.loads(candidate) == wanted)


def _parses(text: str) -> bool:
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return False
    return True


def without_cells(text: str) -> str:
    """Return a fragment's text without its `[[change.cells]]` tables, as `--stamp` moves it to a release's changes.

    Each table runs from its header to the next table header or the end. A table header is a line that starts with
    `[` where no value is open (the text before it parses), so neither an array element nor a line of a multi-line
    string. Raises ValueError where the text writes its cells otherwise (an inline array).
    """
    wanted = tomllib.loads(text)
    for entry in wanted.get("change", []):
        entry.pop("cells", None)
    lines = text.splitlines(keepends=True)
    kept, dropping = [], False
    for index, line in enumerate(lines):
        if line.lstrip().startswith("[") and _parses("".join(lines[:index])):
            dropping = bool(CELLS_HEADER.fullmatch(line.strip()))
        if not dropping:
            kept.append(line)
    stripped = "".join(kept)
    if not _parses(stripped) or tomllib.loads(stripped) != wanted:
        msg = "its cells are not written as [[change.cells]] tables"
        raise ValueError(msg)
    return stripped


def cells_written(text: str) -> bool:
    """Return whether a fragment writes its cells, if any, as `[[change.cells]]` tables that `without_cells` drops."""
    try:
        without_cells(text)
    except ValueError:
        return False
    return True


def read_records(data: Path) -> list[Record]:
    """Return the records of a migration data folder (`docs/data/migration`): the releases' changes, then the fragments.

    Raises ValueError with every problem of a table that holds no record; `scripts/build_migration_docs.py --check`
    reports the rest.
    """
    found: list[Record] = []
    problems: list[str] = []
    for path in [*sorted(data.glob("changes/*.toml")), *sorted(data.glob("unreleased/*.toml"))]:
        where = f"{path.parent.name}/{path.name}"
        for entry in tomllib.loads(path.read_text(encoding="utf-8")).get("change", []):
            record, entry_problems = parse_entry(entry, where)
            problems += entry_problems
            found += [record] if record is not None else []
    if problems:
        raise ValueError("\n".join(problems))
    return found


__all__ = [
    "AFFECTS_KEYS",
    "ASPECTS",
    "COMPOSITION_SPACE",
    "EVERY",
    "FAMILY_SPACE",
    "FIXTURE_SPACE",
    "LABEL_SPACES",
    "NEWEST_PRESET_TESTS",
    "OWNERS",
    "PAYLOAD_SPACE",
    "PRESET_NAMES",
    "PRESET_OPTION",
    "PRESET_SURFACE",
    "PROJECT_SPACE",
    "RULES",
    "Action",
    "Category",
    "CellKind",
    "CellRule",
    "CellSelector",
    "Facts",
    "Keep",
    "Kind",
    "Need",
    "Owner",
    "Record",
    "Rule",
    "Source",
    "Verify",
    "cells_written",
    "covers_block",
    "covers_written",
    "guide_problems",
    "label_space",
    "owner_of",
    "parse_entry",
    "preset_names",
    "read_records",
    "resolved_record",
    "rule_problems",
    "selector_surface",
    "split_options",
    "stamp_pending",
    "version_key",
    "with_covers",
    "without_cells",
]
