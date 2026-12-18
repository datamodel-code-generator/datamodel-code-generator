"""Central registry for deprecated and scheduled-breaking behavior."""

from __future__ import annotations

import inspect
import os
import sys
import warnings
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass
from functools import lru_cache
from operator import attrgetter
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from datamodel_code_generator._context_scope import context_values

if TYPE_CHECKING:
    from collections.abc import Generator
    from types import FrameType

    from datamodel_code_generator._registry_render import _RegistryPage

DeprecationKind = Literal["cli-option", "python-api", "config", "behavior", "schema", "dependency"]
DeprecationStatus = Literal["active", "scheduled"]
DeprecationFormat = Literal["table", "json", "markdown"]
_COLUMNS = ("ID", "Status", "Kind", "Target", "Since", "Removal", "Replacement")
DeprecationId = Literal[
    "behavior.inflect-singular-names",
    "behavior.pydantic-v2-use-annotated-default",
    "behavior.remote-ref-default",
    "cli.allow-extra-fields",
    "cli.parent-scoped-naming",
    "cli.set-default-enum-member",
    "cli.validation",
    "config.yaml-non-lowercase-bool",
    "config.json-config-strict-validation",
    "dependency.external-formatters-optional",
    "dependency.jinja2-optional",
    "dependency.genson-optional",
    "dependency.argcomplete-optional",
    "dependency.black-minimum",
    "dependency.isort-minimum",
    "dependency.pydantic-runtime-minimum",
    "dependency.python-310-runtime",
    "format.default-formatters",
    "python-api.python-version-has-type-alias",
    "schema.jsonschema-items-array",
    "schema.openapi-nullable",
]


@dataclass(frozen=True)
class Deprecation:
    """Structured metadata for a deprecation entry."""

    id: DeprecationId
    kind: DeprecationKind
    target: str
    message: str
    warning_since: str
    removal_version: str | None
    replacement: str | None = None
    status: DeprecationStatus = "active"
    warning_category: str = "DeprecationWarning"
    note: str | None = None


DEPRECATIONS: dict[DeprecationId, Deprecation] = {
    "cli.allow-extra-fields": Deprecation(
        id="cli.allow-extra-fields",
        kind="cli-option",
        target="--allow-extra-fields",
        message="--allow-extra-fields is deprecated. Use --extra-fields=allow instead.",
        warning_since="0.31.0",
        removal_version=None,
        replacement="--extra-fields=allow",
        note="The replacement supports allow, forbid, and ignore modes.",
    ),
    "cli.parent-scoped-naming": Deprecation(
        id="cli.parent-scoped-naming",
        kind="cli-option",
        target="--parent-scoped-naming",
        message="--parent-scoped-naming is deprecated. Use --naming-strategy parent-prefixed instead.",
        warning_since="0.48.0",
        removal_version=None,
        replacement="--naming-strategy parent-prefixed",
    ),
    "cli.set-default-enum-member": Deprecation(
        id="cli.set-default-enum-member",
        kind="cli-option",
        target="--set-default-enum-member",
        message=("--set-default-enum-member is deprecated. Use --deserialize-default-values enum instead."),
        warning_since="0.76.0",
        removal_version=None,
        replacement="--deserialize-default-values enum",
        status="scheduled",
    ),
    "cli.validation": Deprecation(
        id="cli.validation",
        kind="cli-option",
        target="--validation",
        message=(
            "The `--validation` option is deprecated and will be removed in a future release. "
            "Use --field-constraints instead."
        ),
        warning_since="0.24.0",
        removal_version=None,
        replacement="--field-constraints",
    ),
    "behavior.inflect-singular-names": Deprecation(
        id="behavior.inflect-singular-names",
        kind="behavior",
        target="Item model names from the installed inflect",
        message=(
            "Item model names will no longer come from the installed inflect: from the first release on or after "
            "2027-02-12 the built-in rules of inflect 7.5.0 name them. --keep-singular-words-in-item-names keeps the "
            "names inflect 7.6.0 gives a word with no plural form, --model-name-map keeps any other name, and "
            "--no-keep-singular-words-in-item-names writes the new names now."
        ),
        warning_since="0.110.0",
        removal_version=None,
        replacement="Pass --keep-singular-words-in-item-names or --no-keep-singular-words-in-item-names.",
        warning_category="FutureWarning",
        note=(
            "Only a generation that names an item model otherwise than the built-in rules warns, with inflect 7.6.0 or "
            "later or before 5.6.2 installed, and the warning lists those names. inflect stays a dependency until then."
        ),
    ),
    "behavior.pydantic-v2-use-annotated-default": Deprecation(
        id="behavior.pydantic-v2-use-annotated-default",
        kind="behavior",
        target="Pydantic v2 default for --use-annotated",
        message=(
            "Pydantic v2 with --use-annotated is recommended for correct type annotations. "
            "In a future version, --use-annotated will be enabled by default for Pydantic v2."
        ),
        warning_since="0.52.1",
        removal_version=None,
        replacement="Explicitly pass --use-annotated or --no-use-annotated.",
    ),
    "behavior.remote-ref-default": Deprecation(
        id="behavior.remote-ref-default",
        kind="behavior",
        target="Remote $ref fetching without --allow-remote-refs",
        message="Remote $ref fetching without --allow-remote-refs is deprecated.",
        warning_since="0.56.0",
        removal_version=None,
        replacement=(
            "Pass --allow-remote-refs for trusted remote schemas, or --no-allow-remote-refs to block HTTP(S) "
            "$ref fetching."
        ),
        warning_category="FutureWarning",
        note=(
            "The current default allows remote fetching for compatibility; the scheduled default is disabled. "
            "Private, loopback, link-local, and otherwise non-public network targets require --allow-private-network."
        ),
    ),
    "format.default-formatters": Deprecation(
        id="format.default-formatters",
        kind="behavior",
        target="Default formatters",
        message=(
            "Default formatters will change to builtin no earlier than three months after 0.92.0. "
            'Set --formatters or --preset explicitly; see "Dependency migration notices" in the documentation. '
            "Run datamodel-codegen with --recommend-options on one schema to pick a preset and options for it "
            "(experimental)."
        ),
        warning_since="0.52.0",
        removal_version=None,
        replacement="Set formatters explicitly, for example black and isort or builtin.",
        warning_category="FutureWarning",
        note="Black and isort stay the default in 0.92.0; the default changes no earlier than three months later.",
    ),
    "dependency.external-formatters-optional": Deprecation(
        id="dependency.external-formatters-optional",
        kind="dependency",
        target="Black/isort installation",
        message="Black/isort will become optional. Declare the corresponding extras; see --help.",
        warning_since="0.78.0",
        removal_version=None,
        replacement="Declare the black/isort extras for the external formatters you select.",
        warning_category="FutureWarning",
        note="This is advance notice only. Current dependency ranges and compatibility remain unchanged.",
    ),
    "dependency.jinja2-optional": Deprecation(
        id="dependency.jinja2-optional",
        kind="dependency",
        target="Jinja2 installation",
        message="Jinja2 will become optional. Declare the jinja2 extra for --custom-template-dir; see --help.",
        warning_since="0.95.0",
        removal_version=None,
        replacement="Declare the jinja2 extra if you use custom templates.",
        warning_category="FutureWarning",
        note="This is advance notice only. Current dependency ranges and compatibility remain unchanged.",
    ),
    "dependency.genson-optional": Deprecation(
        id="dependency.genson-optional",
        kind="dependency",
        target="Genson installation",
        message=(
            "Genson will become optional. Declare the genson extra for JSON, YAML, CSV and dict input; see --help."
        ),
        warning_since="0.95.0",
        removal_version=None,
        replacement="Declare the genson extra if you generate from JSON, YAML, CSV or dict data.",
        warning_category="FutureWarning",
        note="This is advance notice only. Current dependency ranges and compatibility remain unchanged.",
    ),
    "dependency.argcomplete-optional": Deprecation(
        id="dependency.argcomplete-optional",
        kind="dependency",
        target="argcomplete installation",
        message=(
            "argcomplete will become optional. Declare the argcomplete extra for shell completion; "
            'see "Dependency migration notices" in the documentation.'
        ),
        warning_since="0.95.0",
        removal_version=None,
        replacement="Declare the argcomplete extra if you use shell completion.",
        status="scheduled",
        warning_category="FutureWarning",
        note=(
            "This is advance notice only, registered without a runtime warning: a shell discards the error output of "
            "completion, and a warning turned into an error would break it. "
            "Current dependency ranges and compatibility remain unchanged."
        ),
    ),
    "dependency.black-minimum": Deprecation(
        id="dependency.black-minimum",
        kind="dependency",
        target="Black <24.3.0",
        message="Support for Black <24.3.0 will end in a future release.",
        warning_since="0.78.0",
        removal_version=None,
        replacement="Upgrade Black to >=24.3.0 before the later support change.",
        warning_category="FutureWarning",
        note="This is advance notice only. Current dependency ranges and compatibility remain unchanged.",
    ),
    "dependency.isort-minimum": Deprecation(
        id="dependency.isort-minimum",
        kind="dependency",
        target="isort <6",
        message="Support for isort <6 will end in a future release.",
        warning_since="0.78.0",
        removal_version=None,
        replacement="Upgrade isort to >=6,<9 before the later support change.",
        warning_category="FutureWarning",
        note="This is advance notice only. Current dependency ranges and compatibility remain unchanged.",
    ),
    "dependency.pydantic-runtime-minimum": Deprecation(
        id="dependency.pydantic-runtime-minimum",
        kind="dependency",
        target="Running datamodel-code-generator on Pydantic <2.8.2",
        message=(
            "Running datamodel-code-generator on Pydantic <2.8.2 was removed in 0.106.0; install Pydantic 2.8.2 or "
            "newer. --target-pydantic-version 2 is unaffected."
        ),
        warning_since="0.78.0",
        removal_version="0.106.0",
        replacement="Run datamodel-code-generator with Pydantic 2.8.2 or newer.",
        warning_category="FutureWarning",
        note="Generating code for Pydantic 2 with --target-pydantic-version 2 is unchanged.",
    ),
    "dependency.python-310-runtime": Deprecation(
        id="dependency.python-310-runtime",
        kind="dependency",
        target="Running datamodel-code-generator on Python 3.10",
        message=(
            "Running datamodel-code-generator on Python 3.10 was removed in 0.93.0; run it on Python 3.11 or newer, "
            "for example with `uvx datamodel-code-generator` (uv fetches a supported Python). "
            "--target-python-version 3.10 is unaffected."
        ),
        warning_since="0.84.0",
        removal_version="0.93.0",
        replacement="Run datamodel-code-generator on Python 3.11 or newer.",
        warning_category="FutureWarning",
        note="Generating code for Python 3.10 with --target-python-version 3.10 is unchanged.",
    ),
    "config.yaml-non-lowercase-bool": Deprecation(
        id="config.yaml-non-lowercase-bool",
        kind="config",
        target="YAML bool values True, False, TRUE, FALSE",
        message="Non-lowercase YAML bool values are deprecated. Use lowercase true or false instead.",
        warning_since="0.48.0",
        removal_version=None,
        replacement="Use lowercase true or false.",
    ),
    "config.json-config-strict-validation": Deprecation(
        id="config.json-config-strict-validation",
        kind="config",
        target="JSON configuration values accepted by legacy validation",
        message=(
            "JSON configuration values that do not match the documented schema are deprecated and will become "
            "validation errors in a future release."
        ),
        warning_since="0.65.0",
        removal_version=None,
        replacement="Update the JSON configuration to match --output-format-json-schema config.",
        warning_category="FutureWarning",
    ),
    "python-api.python-version-has-type-alias": Deprecation(
        id="python-api.python-version-has-type-alias",
        kind="python-api",
        target="PythonVersion.has_type_alias",
        message="has_type_alias is deprecated and will be removed in a future version.",
        warning_since="0.52.1",
        removal_version=None,
        replacement=None,
        note="The project minimum Python version already supports TypeAlias.",
    ),
    "schema.openapi-nullable": Deprecation(
        id="schema.openapi-nullable",
        kind="schema",
        target="OpenAPI 3.1 nullable keyword",
        message='nullable keyword is deprecated in OpenAPI 3.1, use type: ["string", "null"] instead.',
        warning_since="0.53.0",
        removal_version=None,
        replacement='Use type arrays such as type: ["string", "null"].',
    ),
    "schema.jsonschema-items-array": Deprecation(
        id="schema.jsonschema-items-array",
        kind="schema",
        target="JSON Schema Draft 2020-12 items array tuple validation",
        message="items as array tuple validation is deprecated in Draft 2020-12. Use prefixItems instead.",
        warning_since="0.53.0",
        removal_version=None,
        replacement="Use prefixItems.",
        warning_category="UserWarning",
    ),
}

_PACKAGE_DIR = f"{Path(__file__).parent}{os.sep}"
_WARNING_CATEGORIES: dict[str, type[Warning]] = {
    "DeprecationWarning": DeprecationWarning,
    "FutureWarning": FutureWarning,
    "UserWarning": UserWarning,
}


_MIGRATION_WARNINGS = frozenset({
    "behavior.inflect-singular-names",
    "format.default-formatters",
    "dependency.external-formatters-optional",
    "dependency.jinja2-optional",
    "dependency.genson-optional",
    "dependency.black-minimum",
    "dependency.isort-minimum",
})
_CLI_MIGRATION_WARNINGS: ContextVar[set[tuple[DeprecationId, str | None]] | None] = ContextVar(
    "cli_migration_warnings", default=None
)


@contextmanager
def cli_migration_warning_scope() -> Generator[None]:
    """Deduplicate migration notices within one CLI invocation, including batch/watch, and keep them at the package.

    A notice is the same when its id and its ``details`` are, so one that names other words is shown again.
    """
    with context_values({_CLI_MIGRATION_WARNINGS: set()}):
        yield


@lru_cache(maxsize=16)
def _dependency_version_is_legacy(version: str, minimum: tuple[int, int, int]) -> bool:
    """Compare release numbers and prereleases without a transitive packaging dependency."""
    import re  # ruff: ignore[import-outside-top-level]

    if (match := re.fullmatch(r"(\d+)\.(\d+)(?:\.(\d+))?(.*)", version.partition("+")[0])) is None:
        return False
    major, minor, patch, suffix = match.groups(default="0")
    release = (int(major), int(minor), int(patch))
    return release < minimum or (release == minimum and re.match(r"(?:a|b|rc|\.?dev)", suffix) is not None)


def warn_legacy_dependency(deprecation_id: DeprecationId, version: str, minimum: tuple[int, int, int]) -> None:
    """Warn only when the dependency actually used is below its future runtime floor."""
    if _dependency_version_is_legacy(version, minimum):
        warn_deprecated(deprecation_id)


@lru_cache(maxsize=1)
def _declared_extras(path: tuple[str, ...]) -> frozenset[str]:
    """Return the dcg extras that packages on ``path`` require without an environment marker.

    Evaluating a marker needs ``packaging``, so a requirement with one, including one limited to the package's own
    extra, never hides a notice. A package whose metadata can't be read or decoded is skipped.
    """
    import re  # ruff: ignore[import-outside-top-level]
    from importlib.metadata import distributions  # ruff: ignore[import-outside-top-level]

    requirement = re.compile(r"datamodel[-_.]+code[-_.]+generator\s*\[([^\]]*)\][^;]*$", re.IGNORECASE)
    extras: set[str] = set()
    for distribution in distributions(path=list(path)):
        try:
            requires = distribution.requires or ()
        except (OSError, ValueError):
            continue
        for match in filter(None, map(requirement.match, requires)):
            extras.update(re.sub(r"[-_.]+", "-", extra.strip()).lower() for extra in match[1].split(","))
    return frozenset(extras)


def warn_undeclared_extra(deprecation_id: DeprecationId, extra: str) -> None:
    """Warn unless an installed package already requires the ``extra`` (or ``all``) extra the notice asks for."""
    if _declared_extras(tuple(sys.path)).isdisjoint({extra, "all"}):
        warn_deprecated(deprecation_id)


def iter_deprecations() -> tuple[Deprecation, ...]:
    """Return all deprecations in stable display order."""
    return tuple(sorted(DEPRECATIONS.values(), key=lambda item: (item.removal_version or "", item.kind, item.target)))


def get_deprecation(deprecation_id: DeprecationId) -> Deprecation:
    """Return a registered deprecation by id."""
    return DEPRECATIONS[deprecation_id]


def warn_deprecated(
    deprecation_id: DeprecationId, *, stacklevel: int | None = None, details: str | None = None
) -> None:
    """Emit a warning from the central registry.

    The warning names the code that called the package (``_stacklevel_at_caller``), or the frame ``stacklevel`` gives
    as ``warnings.warn`` counts it when a caller passes one. In a CLI invocation (``cli_migration_warning_scope``) it
    names this function in the package: the console script and the ``__main__.py`` of ``python -m`` both run as
    ``__main__``, and Python's default filters show a ``DeprecationWarning`` raised from ``__main__`` that they hide
    when it is raised from the package.
    """
    if (deprecation := get_deprecation(deprecation_id)).status == "scheduled":
        return
    cli_seen = _CLI_MIGRATION_WARNINGS.get()
    seen = cli_seen if deprecation_id in _MIGRATION_WARNINGS else None
    if seen is not None and (deprecation_id, details) in seen:
        return
    message = deprecation.message if details is None else f"{deprecation.message} {details}"
    if stacklevel is None:
        stacklevel = 1 if cli_seen is not None else _stacklevel_at_caller()
    warnings.warn(message, _WARNING_CATEGORIES[deprecation.warning_category], stacklevel=stacklevel)
    if seen is not None:
        seen.add((deprecation_id, details))


def _stacklevel_at_caller() -> int:
    """Return the ``stacklevel`` that makes a ``warn()`` in the calling function name the caller of the package.

    That caller is the frame that called the outermost frame of a file of the package: the code that called the
    library however deep in it, past the third-party code the package calls back through (a Pydantic validator, a YAML
    constructor), so a ``module=`` filter matches the caller's module. A CLI invocation does not use it (see
    ``warn_deprecated``). Frames are counted as ``warn()`` counts them, past the import machinery's own. The caller
    is read without keeping this function's frame in a local, which would be a reference cycle until the next
    collection.
    """
    frame: FrameType | None = attrgetter("f_back")(inspect.currentframe())
    level = outermost = 1
    while frame is not None:
        if frame.f_code.co_filename.startswith(_PACKAGE_DIR):
            outermost = level
        frame = frame.f_back
        while frame is not None and _is_import_machinery(frame):
            frame = frame.f_back
        level += 1
    return outermost + 1


def _is_import_machinery(frame: FrameType) -> bool:
    """Return whether ``frame`` runs in the import machinery, which ``warn()`` skips as it counts a stacklevel."""
    return "importlib" in (filename := frame.f_code.co_filename) and "_bootstrap" in filename


def deprecation_message(deprecation_id: DeprecationId) -> str:
    """Return the user-facing message for a deprecation."""
    return get_deprecation(deprecation_id).message


def cli_deprecations() -> dict[str, str]:
    """Return the message of each deprecated CLI option, by the flag its entry targets."""
    return {item.target: item.message for item in DEPRECATIONS.values() if item.kind == "cli-option"}


def _format_removal_version(deprecation: Deprecation) -> str:
    return deprecation.removal_version or "TBD"


def deprecation_as_dict(deprecation: Deprecation) -> dict[str, str | None]:
    """Serialize a deprecation entry to primitive values."""
    return asdict(deprecation)


def render_deprecations_json() -> str:
    """Render all deprecations as JSON."""
    from datamodel_code_generator._registry_render import _render_registry_entries_json  # noqa: PLC0415

    return _render_registry_entries_json(iter_deprecations())


def _cells(item: Deprecation) -> list[str]:
    """Return the summary table cells of a deprecation."""
    return [
        item.id,
        item.status,
        item.kind,
        item.target,
        item.warning_since,
        _format_removal_version(item),
        item.replacement or "-",
    ]


def _details(item: Deprecation) -> list[tuple[str, str | None]]:
    """Return the detail bullets of a deprecation."""
    return [
        ("Status", item.status),
        ("Kind", item.kind),
        ("Target", f"`{item.target}`"),
        ("Since", item.warning_since),
        ("Planned removal", _format_removal_version(item)),
        ("Warning category", f"`{item.warning_category}`"),
        ("Replacement", item.replacement or None),
    ]


def _registry_page() -> _RegistryPage:
    from datamodel_code_generator._registry_render import _RegistryPage  # noqa: PLC0415

    return _RegistryPage(
        title="Deprecations",
        script="build_deprecation_docs.py",
        intro="This page lists deprecations and scheduled breaking changes.",
        columns=_COLUMNS,
        cells=_cells,
        details=_details,
    )


def render_deprecations_table() -> str:
    """Render all deprecations as a plain text table."""
    from datamodel_code_generator._registry_render import _render_registry_table  # noqa: PLC0415

    return _render_registry_table(iter_deprecations(), _registry_page())


def render_deprecations_markdown(*, include_header: bool = True) -> str:
    """Render all deprecations as Markdown."""
    from datamodel_code_generator._registry_render import _render_registry_markdown  # noqa: PLC0415

    return _render_registry_markdown(iter_deprecations(), _registry_page(), include_header=include_header)


def render_deprecations(format_: DeprecationFormat) -> str:
    """Render deprecations in the requested format."""
    from datamodel_code_generator._registry_render import _render_registry  # noqa: PLC0415

    return _render_registry(iter_deprecations(), _registry_page(), format_)


def _release_note_line(item: Deprecation) -> str:
    """Return the release-note line of a deprecation in the release where its warning or scheduled change starts."""
    started = (
        "is registered without a runtime warning"
        if item.status == "scheduled"
        else f"now emits `{item.warning_category}`"
    )
    return f"`{item.target}` {started}. Planned removal: {_format_removal_version(item)}. {item.message}"


def _removal_release_note_line(item: Deprecation) -> str:
    """Return the release-note line of a deprecation in the release that removes it."""
    return f"`{item.target}` was scheduled for removal in {item.removal_version}. {item.message}"


def render_release_note_deprecations(version: str) -> str:
    """Render release-note text for deprecations that start or end in a version."""
    warning_started: list[Deprecation] = []
    scheduled_changes: list[Deprecation] = []
    removals: list[Deprecation] = []
    for item in iter_deprecations():
        if item.warning_since == version:
            match item.status:
                case "active":
                    warning_started.append(item)
                case "scheduled":  # pragma: no branch - DeprecationStatus is exhaustive
                    scheduled_changes.append(item)
        if item.removal_version == version:
            removals.append(item)

    from datamodel_code_generator._registry_render import _render_release_notes  # noqa: PLC0415

    return _render_release_notes((
        ("Deprecations", map(_release_note_line, warning_started)),
        ("Scheduled Breaking Changes", map(_release_note_line, scheduled_changes)),
        ("Removed Deprecated Features", map(_removal_release_note_line, removals)),
    ))
