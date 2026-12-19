"""Tests for the list of the tests of scripts/ that a pull request leaves out on most Pythons."""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from scripts import tests_of_scripts
from scripts.os_selection import Selection
from tests.conftest import assert_output

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("python", ["3.11", "3.13", "3.14", "3.15"])
def test_other_pythons_keep_the_tests_one_python_skips(
    python: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A test that Python 3.14 skips and this one runs is kept, whole for one parameter; one both skip is not."""
    path = tmp_path / "tests" / "test_tool_script.py"
    path.parent.mkdir()
    path.write_text(
        textwrap.dedent("""
        import pytest
        from tests.capabilities import needs

        def test_everywhere(): ...
        @needs("sys-monitoring")
        def test_monitoring(): ...
        @needs("posix", "no-sys-monitoring")
        def test_no_monitoring(): ...
        @needs("lazy-imports")
        def test_lazy(): ...
        @needs("windows", "no-sys-monitoring")
        def test_windows(): ...
        @pytest.mark.parametrize("case", [1, pytest.param(2, marks=needs("no-branch-events"))])
        def test_parameter(case): ...
        """),
        encoding="utf-8",
    )
    facts = {**tests_of_scripts.expected_environment_facts(), "python": python, "platform": "linux"}
    monkeypatch.setattr(tests_of_scripts, "expected_environment_facts", lambda: facts)
    selection = tmp_path / "selection.toml"
    selection.write_text('scripts = ["tests/test_*_script.py"]\n', encoding="utf-8")
    assert_output("".join(f"{line}\n" for line in tests_of_scripts.left_out(Selection.load(selection, tmp_path))))


@pytest.mark.allow_direct_assert("the list grows with each test of scripts/: its members are checked, not stored")
def test_prints_the_modules_and_the_tests_to_keep() -> None:
    command = [sys.executable, str(ROOT / "scripts" / "tests_of_scripts.py")]
    printed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", check=True).stdout.splitlines()
    modules = {line for line in printed if not line.startswith("!")}
    assert "tests/test_tests_of_scripts_script.py" in modules
    assert {line[1:].partition("::")[0] for line in printed if line.startswith("!")} <= modules
