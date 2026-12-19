"""Tests for the central deprecation registry."""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import pytest

from datamodel_code_generator import PythonVersion
from datamodel_code_generator.deprecations import (
    DEPRECATIONS,
    Deprecation,
    deprecation_as_dict,
    deprecation_message,
    iter_deprecations,
    render_deprecations,
    render_deprecations_json,
    render_deprecations_markdown,
    render_deprecations_table,
    render_release_note_deprecations,
    warn_deprecated,
)
from tests.conftest import assert_output, assert_warnings_do_not_contain


def test_deprecation_registry_has_stable_required_metadata() -> None:
    ids = set(DEPRECATIONS)

    for deprecation_id, deprecation in DEPRECATIONS.items():
        assert deprecation.id == deprecation_id
        assert deprecation.target
        assert deprecation.message
        assert deprecation.warning_since
        assert deprecation.warning_category in {"DeprecationWarning", "FutureWarning", "UserWarning"}

    assert len(ids) == len(DEPRECATIONS)


def test_deprecation_json_output_is_machine_readable() -> None:
    payload = json.loads(render_deprecations("json"))

    assert isinstance(payload, list)
    assert {entry["id"] for entry in payload} == set(DEPRECATIONS)
    assert all("removal_version" in entry for entry in payload)
    assert any(entry["removal_version"] is None for entry in payload)


def test_deprecation_format_functions_write_the_listing() -> None:
    assert render_deprecations_json() + "\n" == render_deprecations("json")
    assert render_deprecations_table() == render_deprecations("table")
    assert json.loads(render_deprecations_json()) == [deprecation_as_dict(item) for item in iter_deprecations()]


def test_deprecation_markdown_output_includes_details() -> None:
    output = render_deprecations("markdown")

    assert "| ID | Status | Kind | Target | Since | Removal | Replacement |" in output
    assert "TBD" in output
    assert "## Details" in output
    assert "cli.parent-scoped-naming" in output


def test_deprecation_markdown_output_can_omit_header() -> None:
    output = render_deprecations_markdown(include_header=False)

    assert not output.startswith("# Deprecations")
    assert output.startswith("| ID | Status | Kind | Target | Since | Removal | Replacement |")


def test_release_note_output_filters_by_version() -> None:
    """Release-note snippets include entries that start warning in the requested version."""
    output = render_release_note_deprecations("0.56.0")

    assert "## Deprecations" in output
    assert "Remote $ref fetching" in output
    assert "behavior.remote-ref-default" not in output


def test_release_note_output_includes_scheduled_removals(monkeypatch: pytest.MonkeyPatch) -> None:
    """Release-note snippets include entries that are scheduled for removal."""
    monkeypatch.setitem(
        DEPRECATIONS,
        "test.scheduled-removal",
        Deprecation(
            id="test.scheduled-removal",
            kind="behavior",
            target="Scheduled removal",
            message="Scheduled removal is no longer available.",
            warning_since="8.0.0",
            removal_version="9.0.0",
        ),
    )

    output = render_release_note_deprecations("9.0.0")

    assert "## Removed Deprecated Features" in output
    assert "Scheduled removal" in output


def test_scheduled_deprecation_release_note_and_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    scheduled = Deprecation(
        id="test.scheduled-change",
        kind="cli-option",
        target="--scheduled-change",
        message="--scheduled-change will be deprecated.",
        warning_since="8.0.0",
        removal_version=None,
        replacement="--replacement",
        status="scheduled",
    )
    monkeypatch.setitem(DEPRECATIONS, scheduled.id, scheduled)

    with warnings.catch_warnings(record=True) as recorded_warnings:
        warnings.simplefilter("always")
        warn_deprecated(scheduled.id)

    assert_warnings_do_not_contain(recorded_warnings, scheduled.message)
    assert_output(
        render_release_note_deprecations("8.0.0"),
    )


def test_warn_deprecated_uses_registered_message() -> None:
    with pytest.warns(DeprecationWarning, match=deprecation_message("cli.parent-scoped-naming")):
        warn_deprecated("cli.parent-scoped-naming")


def test_python_version_has_type_alias_warns_and_answers() -> None:
    with pytest.warns(DeprecationWarning, match=deprecation_message("python-api.python-version-has-type-alias")):
        assert PythonVersion.PY_311.has_type_alias is True


def _emit_deprecation_warning() -> None:
    warn_deprecated("cli.parent-scoped-naming")


def test_warn_deprecated_points_to_caller() -> None:
    with warnings.catch_warnings(record=True) as recorded_warnings:
        warnings.simplefilter("always")
        _emit_deprecation_warning()

    assert len(recorded_warnings) == 1
    assert Path(recorded_warnings[0].filename).name == "test_deprecations.py"


def test_warn_deprecated_takes_an_explicit_stacklevel() -> None:
    with warnings.catch_warnings(record=True) as recorded_warnings:
        warnings.simplefilter("always")
        warn_deprecated("cli.parent-scoped-naming", stacklevel=1)

    assert len(recorded_warnings) == 1
    assert Path(recorded_warnings[0].filename).name == "deprecations.py"


def test_dependency_notice_release_comparisons() -> None:
    from datamodel_code_generator.deprecations import _dependency_version_is_legacy

    cases = json.loads(
        (Path(__file__).parent / "data" / "config" / "migration_versions.json").read_text(encoding="utf-8")
    )
    assert_output(
        "\n".join(f"{version}: {_dependency_version_is_legacy(version, tuple(minimum))}" for version, minimum in cases),
    )
