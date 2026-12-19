"""Generate server packages from wire plan fixtures, pinning their native plans or reporting each refused rule."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.api_generation.support.model_codec_plans import wire_plan_report
from tests.conftest import assert_generated_modules_output, assert_output

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("name", ["oas30", "oas31", "oas32", "parameters", "directions-accepted"])
def test_wire_plan_bundles_validate(name: str, tmp_path: Path) -> None:
    report, modules = wire_plan_report(name, tmp_path)
    assert_output(report)
    assert_generated_modules_output(modules)


@pytest.mark.parametrize("name", ["dialects", "dialects32", "querystring-version"])
def test_wire_plan_rules(name: str, tmp_path: Path, recwarn: pytest.WarningsRecorder) -> None:
    report = wire_plan_report(name, tmp_path)[0]
    warnings = "".join(f"warning {warning.message}\n" for warning in recwarn if "regex engine" in str(warning.message))
    assert_output(report + warnings)


def test_wire_plan_legacy_scope_declarations(tmp_path: Path) -> None:
    assert_output(wire_plan_report("legacy", tmp_path)[0])
