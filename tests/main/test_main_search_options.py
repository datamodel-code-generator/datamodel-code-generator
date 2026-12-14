"""Tests for --search-options, the lookup of the command line's own options."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from datamodel_code_generator.cli_options import get_all_argparse_options
from tests.conftest import assert_output
from tests.main.conftest import run_main_with_args, run_main_with_system_exit

if TYPE_CHECKING:
    from pathlib import Path


def test_search_options_finds_an_option_by_each_spelling(capsys: pytest.CaptureFixture[str]) -> None:
    """A flag, the --no- form of a toggle, the config field and its hyphenated form find one option; so do aliases."""
    for query in ("--use-annotated", "--no-use-annotated", "use_annotated", "use-annotated"):
        run_main_with_args([f"--search-options={query}"])
        assert_output(capsys.readouterr().out, name="stdout")
    for query in ("-h", "--help"):
        run_main_with_args([f"--search-options={query}"])
        assert_output(capsys.readouterr().out, name="help")


def test_search_options_by_config_field_set_by_two_flags(capsys: pytest.CaptureFixture[str]) -> None:
    """A config field that two options set finds both; each of their flags finds its own option only."""
    run_main_with_args(["--search-options", "formatters"])
    assert_output(capsys.readouterr().out, name="field")
    run_main_with_args(["--search-options=--formatters"])
    assert_output(capsys.readouterr().out, name="flag")


@pytest.mark.parametrize(
    "output_format", [pytest.param([], id="text"), pytest.param(["--output-format", "json"], id="json")]
)
def test_search_options_by_words(output_format: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    """Words find the options whose flags, config field, category, group, help or choices hold all of them."""
    run_main_with_args(
        ["--search-options", "xml schema", *output_format], capsys=capsys, derived_stdout=True, assert_no_stderr=True
    )


def test_search_options_text_names_the_condition_of_a_relation(capsys: pytest.CaptureFixture[str]) -> None:
    """A relation that holds for one value of its flag says so, and the message that explains it follows."""
    run_main_with_args(["--search-options=--output-model-type"])
    assert_output(capsys.readouterr().out, name="when")
    run_main_with_args(["--search-options=--use-missing-sentinel"])
    assert_output(capsys.readouterr().out, name="message")


def test_search_options_lists_the_options_in_the_order_of_the_help(capsys: pytest.CaptureFixture[str]) -> None:
    """The help sorts the options of each section by their option strings; the search lists the options so."""
    run_main_with_args(["--search-options", "http"])
    blocks = capsys.readouterr().out.split("\n\n")
    assert_output("\n".join(block.partition("\n")[0] for block in blocks), name="flags")


@pytest.mark.parametrize(
    "flag",
    [
        pytest.param("--snake-case-field", id="conditional-preset-groups"),
        pytest.param("--use-specialized-enum", id="python-preset-group"),
        pytest.param("--collapse-root-models-name-strategy", id="relation-with-value"),
        pytest.param("--server-include-request", id="relation-from-the-no-form"),
        pytest.param("--no-treat-dot-as-module", id="documented-no-form-and-rules"),
        pytest.param("--set-default-enum-member", id="deprecated-and-dropped-by-the-presets"),
        pytest.param("--collapse-shared-parent-wrappers", id="decided-by-the-presets"),
        pytest.param("--client-tools", id="choices-and-not-set-by-rules"),
    ],
)
def test_search_options_json(flag: str, capsys: pytest.CaptureFixture[str]) -> None:
    """Print the JSON items of an option: its relations, the presets that set it and the recommender's decision."""
    run_main_with_args(
        [f"--search-options={flag}", "--output-format", "json"],
        capsys=capsys,
        derived_stdout=True,
        assert_no_stderr=True,
    )


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["--search-options", "zzzz-absent"], id="text"),
        pytest.param(["--search-options", "zzzz-absent", "--output-format", "json"], id="json"),
        pytest.param(["--search-options=--use-anotated"], id="misspelled-flag"),
    ],
)
def test_search_options_no_match(args: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    """A query that finds nothing says so and exits 0; a misspelled flag is not searched for as words."""
    run_main_with_args(args, capsys=capsys, derived_stdout=True, assert_no_stderr=True)


@pytest.mark.parametrize(
    ("args", "expected_stderr"),
    [
        pytest.param(["--search-options", ""], "give a flag, a config field or words to search for", id="empty"),
        pytest.param(["--search-options", "   "], "give a flag, a config field or words to search for", id="blank"),
        pytest.param(["--search-options"], "expected one argument", id="missing"),
        pytest.param(["--search-options", "--client-tools"], "expected one argument", id="flag-without-equals"),
    ],
)
def test_search_options_rejects_a_query_argparse_cannot_read(
    args: list[str], expected_stderr: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Refuse a blank query and a missing one; a flag as the value needs the = spelling."""
    run_main_with_system_exit(args, expected_code=2, capsys=capsys, expected_stderr_contains=expected_stderr)


def test_search_options_reads_no_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The search reads no pyproject.toml and no input: it runs beside a broken one and a missing input."""
    (tmp_path / "pyproject.toml").write_text("[tool.datamodel-codegen\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    run_main_with_args(
        ["--input", "absent.json", "--search-options", "client_tools"],
        capsys=capsys,
        derived_stdout=True,
        assert_no_stderr=True,
    )


def test_every_flag_finds_its_own_option(capsys: pytest.CaptureFixture[str]) -> None:
    """Every flag of the command line finds one option, the one whose flags hold it."""
    missed = []
    for flag in sorted(get_all_argparse_options()):
        run_main_with_args([f"--search-options={flag}"])
        blocks = capsys.readouterr().out.rstrip("\n").split("\n\n")
        missed += [] if len(blocks) == 1 and flag in blocks[0].partition("\n")[0].split(", ") else [flag]
    assert_output("\n".join(missed) or "none")
