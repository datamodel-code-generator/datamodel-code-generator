"""Tests for shared assertion helpers in tests.conftest."""

from __future__ import annotations

import base64
import json
import re
import shutil
import subprocess
import sys
import textwrap
import zlib
from collections import Counter
from dataclasses import dataclass, replace
from itertools import combinations, permutations, product, starmap
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import call

import pytest

from datamodel_code_generator.__main__ import Exit
from datamodel_code_generator.format import Formatter
from tests import capabilities, units
from tests import conftest as shared_conftest
from tests.capabilities import needs
from tests.conftest import (
    _refuse_home_directory,
    assert_exact_directory_content,
    assert_inputs_not_mutated,
    assert_output,
    home_directory_in,
    shard_units,
    slow_test_durations,
    worksteal_chunk_sizes,
    xdist_group,
)
from tests.main import _builtin_parity
from tests.main import conftest as main_conftest

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from pytest_mock import MockerFixture

HEADER = units.REFS_HEADER
SLOWEST_NODEID = (
    "tests/test_format.py::test_apply_builtin_formatter_matches_black_isort_for_normalized_expected_files[0]"
)


@pytest.mark.parametrize(
    ("stem", "limit", "expected"),
    [
        ("short", 40, "short.part1.py"),
        ("a" * 40, 30, "aaaaaaaaaaaa~a5655941.part1.py"),
        ("a" * 40, 15, "~78c50d32.py"),
    ],
)
def test_split_name(stem: str, limit: int, expected: str) -> None:
    """Split names over the limit replace the end of the stem by a digest and fit the limit."""
    assert units.split_name(stem, ".part1", ".py", limit) == expected


def _runtime_copy(root: Path, files: dict[str, str]) -> Path:
    """Write files into a ``_runtime`` directory below a root, as generation copies the package runtime."""
    copy = root / "_runtime"
    copy.mkdir(parents=True)
    for name, text in files.items():
        (copy / name).write_text(text, encoding="utf-8")
    return copy


def test_assert_exact_directory_content_reports_diff(tmp_path: Path) -> None:
    """A comparison with another copy of the runtime names each changed, missing and extra file."""
    output_dir = _runtime_copy(tmp_path / "output", {"sample.py": "value = 1\n", "extra.py": "value = 2\n"})
    other = _runtime_copy(tmp_path / "other", {"sample.py": "value = 2\n", "missing.py": "value = 3\n"})

    with pytest.raises(pytest.fail.Exception, match="Content mismatch") as exc_info:
        assert_exact_directory_content(output_dir, against=other)

    message = str(exc_info.value)
    assert "missing: missing.py\nnew: extra.py\nsample.py:" in message


def test_against_compares_runtime_copies_and_tracked_documents(tmp_path: Path) -> None:
    """Equal copies of the runtime pass, and a value that differs from a tracked document names that document."""
    files = {"sample.py": "value = 1\n", "notes.md": "skip\n"}
    assert_exact_directory_content(
        _runtime_copy(tmp_path / "output", files), pattern="*", against=_runtime_copy(tmp_path / "other", files)
    )
    document = Path(__file__).parents[1] / "skills" / "datamodel-code-generator" / "SKILL.md"

    with pytest.raises(pytest.fail.Exception, match="Content mismatch for") as exc_info:
        assert_output("changed\n", against=document)

    assert str(document) in str(exc_info.value)


@pytest.mark.parametrize("case", ["untracked-file", "untracked-tree", "one-runtime-copy", "tests-root"])
def test_against_refuses_what_is_not_a_document_or_runtime_copy(case: str, tmp_path: Path) -> None:
    """A run's output, a tree beside one runtime copy, or a file below the tests root is compared under a name."""
    output_dir = _runtime_copy(tmp_path / "output", {"a.py": "A = 1\n"})
    other = tmp_path / "other"
    other.mkdir()
    (other / "a.py").write_text("A = 1\n", encoding="utf-8")

    compare = {
        "untracked-file": lambda: assert_output("A = 1\n", against=other / "a.py"),
        "untracked-tree": lambda: assert_exact_directory_content(other, against=other),
        "one-runtime-copy": lambda: assert_exact_directory_content(other, against=output_dir),
        "tests-root": lambda: assert_output("x\n", against=Path(__file__)),
    }[case]

    with pytest.raises(pytest.fail.Exception, match="against= compares with a tracked document or another copy"):
        compare()


def test_against_without_git_compares_documents_on_disk(ledger: LedgerProject, tmp_path: Path) -> None:
    """Where git cannot tell, as in a source distribution, an existing file below the root is a document.

    Once the root is a git checkout, only a file git tracks is one.
    """
    (ledger.pytester.path / "doc.md").write_text("doc\n", encoding="utf-8")
    outside = tmp_path / "doc.md"
    outside.write_text("doc\n", encoding="utf-8")
    ledger.write(
        "test_m.py",
        f"""
        from pathlib import Path

        import pytest

        from tests.conftest import assert_output

        ROOT = Path(__file__).parents[1]


        def test_document():
            assert_output("doc\\n", against=ROOT / "doc.md")


        def test_refused():
            for path in (ROOT / "missing.md", Path({str(outside)!r})):
                with pytest.raises(pytest.fail.Exception, match="against= compares with a tracked document"):
                    assert_output("doc\\n", against=path)
        """,
    )
    ledger.run("suite").assert_outcomes(passed=2)
    subprocess.run(["git", "init", "-q"], cwd=ledger.pytester.path, check=True)
    untracked = ledger.run("suite")
    untracked.assert_outcomes(failed=1, passed=1)
    assert "against= compares with a tracked document or another copy of the package runtime" in untracked.stdout.str()
    subprocess.run(["git", "add", "doc.md"], cwd=ledger.pytester.path, check=True)
    ledger.run("suite").assert_outcomes(passed=2)
    assert ledger.files() == {}
    (ledger.pytester.path / "doc.md").unlink()
    deleted = ledger.run("suite")
    deleted.assert_outcomes(failed=1, passed=1)
    assert "Expected file not found" in deleted.stdout.str()


def test_assert_inputs_not_mutated_allows_unchanged_nested_values() -> None:
    """Mutation guard accepts unchanged dict/list inputs and ignores immutable labels."""
    schema = {"properties": {"name": {"type": "string"}}, "required": ["name"]}

    with assert_inputs_not_mutated({"schema": schema, "description": "ignored"}):
        assert schema["properties"]["name"]["type"] == "string"


def test_assert_inputs_not_mutated_reports_nested_mutation() -> None:
    """Mutation guard reports the label for nested dict/list mutations."""
    schema = {"properties": {"name": {"type": "string"}}, "required": ["name"]}

    with (
        pytest.raises(pytest.fail.Exception, match="schema was mutated"),
        assert_inputs_not_mutated({"schema": schema}),
    ):
        schema["required"].append("age")


def test_assert_path_cache_evicts_lru_entries_reports_first_mismatch(tmp_path: Path) -> None:
    """LRU helper fails when the first path value is unstable."""
    first_path = tmp_path / "first.json"
    second_path = tmp_path / "second.json"
    first_path.write_text("first", encoding="utf-8")
    second_path.write_text("second", encoding="utf-8")
    calls = 0

    def load_unstable_first(path: Path, encoding: str) -> object:  # noqa: ARG001
        nonlocal calls
        if path == first_path:
            calls += 1
            return calls
        return "stable"

    assert load_unstable_first(second_path, "utf-8") == "stable"
    with pytest.raises(pytest.fail.Exception, match=r"Expected cached value .* to stay stable"):
        main_conftest.assert_path_cache_evicts_lru_entries(load_unstable_first, first_path, second_path)


def test_assert_path_cache_evicts_lru_entries_reports_second_mismatch(tmp_path: Path) -> None:
    """LRU helper fails when the second path value is unstable."""
    first_path = tmp_path / "first.json"
    second_path = tmp_path / "second.json"
    first_path.write_text("first", encoding="utf-8")
    second_path.write_text("second", encoding="utf-8")
    calls = 0

    def load_unstable_second(path: Path, encoding: str) -> object:  # noqa: ARG001
        nonlocal calls
        if path == second_path:
            calls += 1
            return calls
        return "stable"

    with pytest.raises(pytest.fail.Exception, match=r"Expected cached value .* to stay stable"):
        main_conftest.assert_path_cache_evicts_lru_entries(load_unstable_second, first_path, second_path)


def test_builtin_parity_mock_call_preservation(mocker: MockerFixture) -> None:
    """Mock call history is restored after parity-only calls."""
    mocked_callable = mocker.Mock()
    mocked_callable("before")

    with _builtin_parity._preserve_mock_calls([mocked_callable, object()]):
        mocked_callable("during")

    assert mocked_callable.call_args == call("before")
    assert mocked_callable.call_args_list == [call("before")]
    assert mocked_callable.mock_calls == [call("before")]
    assert mocked_callable.call_count == 1


def test_builtin_parity_prance_mock_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prance parser mocks are preserved only when prance is imported."""
    monkeypatch.delitem(sys.modules, "prance", raising=False)
    assert _builtin_parity._parity_mocked_callables_to_preserve() == []

    base_parser = object()
    monkeypatch.setitem(sys.modules, "prance", SimpleNamespace(BaseParser=base_parser))

    assert _builtin_parity._parity_mocked_callables_to_preserve() == [base_parser]


def test_builtin_parity_cli_formatter_helpers(tmp_path: Path) -> None:
    """Pure CLI formatter parity helpers keep default formatter semantics."""
    assert _builtin_parity._extract_cli_formatters(None) is None
    assert _builtin_parity._extract_cli_formatters(["--formatters", "black", "isort", "--check"]) == [
        "black",
        "isort",
    ]
    assert _builtin_parity._uses_default_cli_formatters(None)
    assert _builtin_parity._uses_default_cli_formatters(["--formatters", "black", "isort"])
    assert not _builtin_parity._uses_default_cli_formatters(["--custom-formatters", "tests.custom"])
    assert not _builtin_parity._uses_default_cli_formatters(["--formatters", "builtin"])
    assert _builtin_parity._uses_virtual_output_mode(["--check"])
    assert _builtin_parity._uses_virtual_output_mode(["--diff-against", "previous.json"])
    assert not _builtin_parity._uses_virtual_output_mode(None)
    assert _builtin_parity._uses_default_api_formatters({})
    assert _builtin_parity._uses_default_api_formatters({"formatters": [Formatter.BLACK, Formatter.ISORT]})
    assert not _builtin_parity._uses_default_api_formatters({"formatters": [Formatter.BUILTIN]})
    assert not _builtin_parity._uses_default_api_formatters({"custom_formatters": ["tests.custom"]})
    assert _builtin_parity._builtin_formatter_extra_args(None) == ["--formatters", "builtin"]
    assert _builtin_parity._builtin_formatter_extra_args(["--disable-timestamp"]) == [
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ]

    output_dir = tmp_path / "model"
    output_dir.mkdir()
    assert _builtin_parity._builtin_formatter_parity_output_path(output_dir) == tmp_path / "model_builtin_parity"
    output_file = tmp_path / "output.py"
    assert _builtin_parity._builtin_formatter_parity_output_path(output_file) == tmp_path / "output.builtin-parity.py"


def test_builtin_parity_clear_output_path(tmp_path: Path) -> None:
    """Stale parity output paths are removed for files and directories."""
    stale_file = tmp_path / "output.py"
    stale_file.write_text("stale\n", encoding="utf-8")
    _builtin_parity._clear_builtin_formatter_parity_output(stale_file)
    assert not stale_file.exists()

    stale_dir = tmp_path / "model"
    stale_dir.mkdir()
    (stale_dir / "output.py").write_text("stale\n", encoding="utf-8")
    _builtin_parity._clear_builtin_formatter_parity_output(stale_dir)
    assert not stale_dir.exists()


def test_default_formatter_cli_args(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Builtin formatter defaults apply only to generation commands without formatter settings."""
    monkeypatch.delenv("DATAMODEL_CODE_GENERATOR_TEST_DEFAULT_FORMATTER", raising=False)
    assert main_conftest._default_formatter_cli_args(["--input", "schema.json"]) == ["--input", "schema.json"]

    monkeypatch.setenv("DATAMODEL_CODE_GENERATOR_TEST_DEFAULT_FORMATTER", "builtin")
    assert main_conftest._default_formatter_cli_args(["--input", "schema.json"]) == [
        "--input",
        "schema.json",
        "--formatters",
        "builtin",
    ]
    assert main_conftest._default_formatter_cli_args(
        ["--input", "schema.json"],
        output_path=tmp_path / "output.py",
    ) == [
        "--input",
        "schema.json",
        "--formatters",
        "builtin",
    ]
    assert not (tmp_path / "pyproject.toml").exists()
    assert main_conftest._default_formatter_cli_args(["--input", "schema.json", "--formatters=isort"]) == [
        "--input",
        "schema.json",
        "--formatters=isort",
    ]
    assert main_conftest._default_formatter_cli_args(["--input", "schema.json"], is_generation_command=False) == [
        "--input",
        "schema.json",
    ]
    assert main_conftest._default_formatter_cli_args(
        ["--input", "schema.json"],
        copy_files=[(tmp_path / "source.toml", tmp_path / "pyproject.toml")],
        output_path=tmp_path / "output.py",
    ) == ["--input", "schema.json"]
    (tmp_path / "pyproject.toml").write_text("[tool.black]\nline-length = 60\n", encoding="utf-8")
    assert main_conftest._default_formatter_cli_args(
        ["--input", "schema.json"],
        output_path=tmp_path / "output.py",
    ) == ["--input", "schema.json"]


def test_builtin_default_formatter_config(tmp_path: Path) -> None:
    """Builtin formatter config is present only while the generation helper runs."""
    output_file = tmp_path / "output.py"
    with main_conftest._builtin_default_formatter_config(output_file, enabled=True):
        assert (tmp_path / "pyproject.toml").read_text(encoding="utf-8") == (
            "[tool.datamodel-codegen]\nbuiltin-format-line-length = 88\n"
        )
    assert not (tmp_path / "pyproject.toml").exists()

    with main_conftest._builtin_default_formatter_config(tmp_path, enabled=True):
        assert (tmp_path / "pyproject.toml").is_file()
    assert not (tmp_path / "pyproject.toml").exists()

    existing_config = "[tool.black]\nline-length = 60\n"
    (tmp_path / "pyproject.toml").write_text(existing_config, encoding="utf-8")
    with main_conftest._builtin_default_formatter_config(output_file, enabled=True):
        assert (tmp_path / "pyproject.toml").read_text(encoding="utf-8") == existing_config
    assert (tmp_path / "pyproject.toml").read_text(encoding="utf-8") == existing_config


def test_default_formatter_main_generation_detection() -> None:
    """Raw main helpers identify only generation commands for builtin defaults."""
    assert main_conftest._is_main_generation_command(["--input", "schema.json"])
    assert main_conftest._is_main_generation_command(["--url=https://example.com/schema.json"])
    assert not main_conftest._is_main_generation_command(["--input", "schema.json", "--generate-prompt"])
    assert not main_conftest._is_main_generation_command(["--input", "schema.json", "--output-format=json"])
    assert not main_conftest._is_main_generation_command(["--version"])
    assert main_conftest._get_cli_output_path(["--output", "model.py"]) == Path("model.py")
    assert main_conftest._get_cli_output_path(["--output=model.py"]) == Path("model.py")
    assert main_conftest._get_cli_output_path(["--input", "schema.json"]) is None


def test_default_formatter_generate_options(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """API generation helpers add builtin only when formatter settings are absent."""
    generate_kwargs: dict[str, object] = {}
    monkeypatch.delenv("DATAMODEL_CODE_GENERATOR_TEST_DEFAULT_FORMATTER", raising=False)
    assert main_conftest._default_formatter_generate_options(generate_kwargs) == generate_kwargs

    monkeypatch.setenv("DATAMODEL_CODE_GENERATOR_TEST_DEFAULT_FORMATTER", "builtin")
    assert main_conftest._default_formatter_generate_options(generate_kwargs) == {
        "formatters": [Formatter.BUILTIN],
        "builtin_format_line_length": 88,
    }

    explicit_kwargs = {"formatters": [Formatter.BLACK]}
    assert main_conftest._default_formatter_generate_options(explicit_kwargs) == explicit_kwargs

    (tmp_path / "pyproject.toml").write_text("[tool.black]\nline-length = 60\n", encoding="utf-8")
    assert main_conftest._default_formatter_generate_options({}, output_path=tmp_path / "output.py") == {}


def test_builtin_parity_generated_python_comparison(tmp_path: Path) -> None:
    """Generated Python comparison ignores command header differences."""
    expected_file = tmp_path / "expected.py"
    actual_file = tmp_path / "actual.py"
    expected_file.write_text("#   command:   datamodel-codegen expected\nvalue = 1\n", encoding="utf-8")
    actual_file.write_text("#   command:   datamodel-codegen actual\nvalue = 1\n", encoding="utf-8")

    _builtin_parity._assert_same_generated_python(expected_file, actual_file)

    expected_dir = tmp_path / "expected"
    actual_dir = tmp_path / "actual"
    expected_dir.mkdir()
    actual_dir.mkdir()
    (expected_dir / "model.py").write_text("#   command:   datamodel-codegen expected\nvalue = 1\n", encoding="utf-8")
    (actual_dir / "model.py").write_text("#   command:   datamodel-codegen actual\nvalue = 1\n", encoding="utf-8")

    _builtin_parity._assert_same_generated_python(expected_dir, actual_dir)


def test_builtin_cli_formatter_parity_file_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """CLI parity reruns file input with the builtin formatter."""
    monkeypatch.setenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", "1")
    output_path = tmp_path / "output.py"
    output_path.write_text("#   command:   datamodel-codegen expected\nvalue = 1\n", encoding="utf-8")

    def fake_run_main(
        input_path: Path,
        builtin_output_path: Path,
        input_file_type: str | None,
        *,
        extra_args: list[str] | None = None,
        copy_files: list[tuple[Path, Path]] | None = None,
    ) -> Exit:
        assert input_path == tmp_path / "schema.json"
        assert input_file_type is None
        assert extra_args == ["--formatters", "builtin"]
        assert copy_files is None
        builtin_output_path.write_text("#   command:   datamodel-codegen actual\nvalue = 1\n", encoding="utf-8")
        return Exit.OK

    monkeypatch.setattr(main_conftest, "_run_main", fake_run_main)

    _builtin_parity._assert_builtin_cli_formatter_parity(
        input_path=tmp_path / "schema.json",
        output_path=output_path,
        input_file_type=None,
        extra_args=None,
        copy_files=None,
        stdin_path=None,
        monkeypatch=None,
        context=main_conftest._builtin_cli_formatter_parity_context(),
    )

    assert not (tmp_path / "output.builtin-parity.py").exists()


def test_builtin_cli_formatter_parity_stdin_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """CLI parity supports stdin-based tests without changing output."""
    monkeypatch.setenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", "1")
    stdin_path = tmp_path / "schema.json"
    stdin_path.write_text("{}\n", encoding="utf-8")
    output_path = tmp_path / "output.py"
    output_path.write_text("#   command:   datamodel-codegen expected\nvalue = 1\n", encoding="utf-8")

    def fake_main(args: list[str]) -> Exit:
        output_index = args.index("--output") + 1
        Path(args[output_index]).write_text("#   command:   datamodel-codegen actual\nvalue = 1\n", encoding="utf-8")
        return Exit.OK

    monkeypatch.setattr(_builtin_parity, "main", fake_main)

    _builtin_parity._assert_builtin_cli_formatter_parity(
        input_path=None,
        output_path=output_path,
        input_file_type=None,
        extra_args=None,
        copy_files=None,
        stdin_path=stdin_path,
        monkeypatch=monkeypatch,
        context=main_conftest._builtin_cli_formatter_parity_context(),
    )

    assert not (tmp_path / "output.builtin-parity.py").exists()


def test_builtin_generate_formatter_parity(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Generate parity reruns API output with the builtin formatter."""
    monkeypatch.setenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", "1")
    input_path = tmp_path / "schema.json"
    output_path = tmp_path / "output.py"
    output_path.write_text("#   command:   datamodel-codegen expected\nvalue = 1\n", encoding="utf-8")

    def fake_generate(input_: Path, **options: object) -> None:
        assert input_ == input_path
        assert options["formatters"] == [Formatter.BUILTIN]
        output = options["output"]
        assert isinstance(output, Path)
        output.write_text("#   command:   datamodel-codegen actual\nvalue = 1\n", encoding="utf-8")

    monkeypatch.setattr(_builtin_parity, "generate", fake_generate)

    _builtin_parity._assert_builtin_generate_formatter_parity(
        input_=input_path,
        output_path=output_path,
        generate_options={"output": output_path},
    )

    assert not (tmp_path / "output.builtin-parity.py").exists()


def test_builtin_generate_formatter_parity_preserves_warnings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Generate parity preserves expected warning assertions."""
    monkeypatch.setenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", "1")
    input_path = tmp_path / "schema.json"
    output_path = tmp_path / "output.py"
    output_path.write_text("#   command:   datamodel-codegen expected\nvalue = 1\n", encoding="utf-8")

    def fake_generate(input_: Path, **options: object) -> None:
        import warnings

        assert input_ == input_path
        output = options["output"]
        assert isinstance(output, Path)
        output.write_text("#   command:   datamodel-codegen actual\nvalue = 1\n", encoding="utf-8")
        warnings.warn("expected warning", UserWarning, stacklevel=2)

    monkeypatch.setattr(_builtin_parity, "generate", fake_generate)

    _builtin_parity._assert_builtin_generate_formatter_parity(
        input_=input_path,
        output_path=output_path,
        generate_options={"output": output_path},
        expected_warnings=["expected warning"],
    )

    assert not (tmp_path / "output.builtin-parity.py").exists()


@pytest.mark.parametrize(
    ("tests", "estimates", "total"),
    [
        pytest.param([("a", None), ("b", None), ("c", None)], {"a": 1, "b": 1, "c": 1}, 2, id="ungrouped"),
        pytest.param(
            [("a", "g"), ("b", "g"), ("c", None), ("d", None)],
            {"a": 1, "b": 1, "c": 1, "d": 1},
            2,
            id="group-of-a-share",
        ),
        pytest.param(
            [("a", "g"), ("b", "g"), ("c", None), ("d", None)],
            {"a": 3, "b": 3, "c": 1, "d": 1},
            2,
            id="group-heavier-than-a-share",
        ),
        pytest.param([("a", None), ("b", "g"), ("c", "g")], {"a": 10, "b": 1, "c": 1}, 3, id="fewer-units-than-parts"),
    ],
)
def test_shard_units_keep_a_group_of_at_most_a_share(
    tests: list[tuple[str, str | None]], estimates: dict[str, int], total: int
) -> None:
    """A group up to a part's share is one unit; a heavier group, or one that would leave a part empty, goes by test."""
    assert_output(json.dumps(shard_units(tests, estimates, total)) + "\n")


def test_collection_runs_measured_slow_tests_first(request: pytest.FixtureRequest) -> None:
    """Every initial xdist chunk of the session starts with its measured slow tests, longest first."""
    durations = slow_test_durations()
    items = request.session.items
    workers = getattr(request.config, "workerinput", {}).get("workercount", 1)
    chunks: list[list[int]] = []
    chunks_of_group: dict[str | None, set[int]] = {}
    start = 0
    for index, size in enumerate(worksteal_chunk_sizes(len(items), workers)):
        chunks.append([durations.get(item.nodeid, 0) for item in items[start : start + size]])
        for item in items[start : start + size]:
            chunks_of_group.setdefault(xdist_group(item), set()).add(index)
        start += size
    groups = Counter(group for item in items if (group := xdist_group(item)) is not None)
    # The groups are placed before every other test, so when one is placed the others have taken at most their own
    # size: some chunk still has an even share of the rest, and a group no larger than that share gets one chunk.
    others = sum(groups.values())
    assert_output(
        json.dumps(
            {
                "chunks_cover_session": start == len(items),
                "groups_that_fit_share_a_chunk": all(
                    len(indexes) == 1
                    for group, indexes in chunks_of_group.items()
                    if group and groups[group] <= (len(items) - others + groups[group]) // workers
                ),
                "measured_files_exist": all(Path(nodeid.partition("::")[0]).is_file() for nodeid in durations),
                "parity_measured": SLOWEST_NODEID in durations,
                "slow_first_per_chunk": all(chunk == sorted(chunk, reverse=True) for chunk in chunks),
            },
            sort_keys=True,
        )
        + "\n"
    )


pytest_plugins = ("pytester",)

_ISOLATED_VARIABLES = (
    *units.CI_VARIABLES,
    units.SNAPSHOT_FLAGS_ENV,
    "DATAMODEL_CODE_GENERATOR_TEST_DEFAULT_FORMATTER",
    "GITHUB_RUN_ID",
    "PYCHARM_HOSTED",
    "PYTEST_ADDOPTS",
    "PYTEST_XDIST_WORKER",
    "TOX_ENV_NAME",
)


@dataclass
class LedgerProject:
    """A test project in a temporary directory whose suite uses the shared helpers and their ``.refs`` index."""

    pytester: pytest.Pytester
    monkeypatch: pytest.MonkeyPatch
    modules: ImportedModules

    @property
    def suite(self) -> Path:
        """The project's tests root."""
        return self.pytester.path / "suite"

    @property
    def expected(self) -> Path:
        """The project's expected output directory."""
        return self.suite / "data" / "expected"

    def write(self, name: str, source: str) -> Path:
        """Write a module or file of the suite, dropping stale bytecode."""
        path = self.suite / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        shutil.rmtree(path.parent / "__pycache__", ignore_errors=True)
        return path

    def store(self, label: str, text: str) -> Path:
        """Write a stored expected file by hand."""
        path = self.expected / label
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
        return path

    def refs(self, module: str = "test_m") -> str:
        """Return a module's sidecar text, or an empty string."""
        path = self.suite / f"{module}.refs"
        return path.read_text(encoding="utf-8") if path.is_file() else ""

    def files(self) -> dict[str, str]:
        """Return every stored expected file by label."""
        return {
            path.relative_to(self.expected).as_posix(): path.read_text(encoding="utf-8")
            for path in sorted(self.expected.rglob("*"))
            if path.is_file()
        }

    def run(self, *args: str, env: dict[str, str] | None = None) -> pytest.RunResult:
        """Run pytest in the project with extra environment variables, keeping the modules the run imports."""
        with self.monkeypatch.context() as context:
            for name, value in (env or {}).items():
                context.setenv(name, value)
            result = self.pytester.runpytest_inprocess(
                "-p", "no:cacheprovider", "-p", "no:randomly", *args, plugins=[self.modules]
            )
        _put_back(self.modules.kept)
        return result


@dataclass(eq=False)
class ImportedModules:
    """The modules a ledger test imports from outside its project, which stay imported for the rest of the process.

    Pytester restores ``sys.modules`` after each in-process run and when the test ends: every module first imported
    meanwhile goes, while the modules imported before still hold its objects. The next import of such a module would
    run it a second time, with classes of its own: a second ``datamodel_code_generator.model.typed_dict`` made the
    models a later generation builds unknown to the target binder, which keys the first one. Only the project's own
    modules (its conftest and test modules) are dropped.
    """

    project: Path
    before: frozenset[str]
    kept: dict[str, ModuleType]

    def keep(self) -> None:
        """Remember the modules imported since the test started from outside the project."""
        project = self.project.resolve()
        self.kept.update(
            (name, module)
            for name, module in sys.modules.items()
            if name not in self.before
            and isinstance(module, ModuleType)
            and not any(Path(location).resolve().is_relative_to(project) for location in _module_locations(module))
        )

    @pytest.hookimpl(trylast=True)
    def pytest_unconfigure(self) -> None:
        """Remember the modules of a run before pytester drops them."""
        self.keep()


def _module_locations(module: ModuleType) -> list[str]:
    """Return the file and the package directories a module was loaded from."""
    file = getattr(module, "__file__", None)
    return [*([file] if isinstance(file, str) else []), *getattr(module, "__path__", ())]


def _put_back(kept: dict[str, ModuleType]) -> None:
    """Import again, as the same objects, the kept modules that pytester dropped."""
    for name, module in kept.items():
        sys.modules.setdefault(name, module)


@pytest.fixture
def kept_modules() -> Generator[dict[str, ModuleType], None, None]:
    """Hold the modules a ledger test keeps; set up before ``pytester``, it puts them back after pytester's teardown."""
    kept: dict[str, ModuleType] = {}
    yield kept
    _put_back(kept)


BUILTIN_FORMATTER_CAPABILITY = (("formatter==builtin",), "the built-in formatter lays out output its own way")
"""A capability the project's tests may name in ``varies_with=``: a run's variable switches the fact it reads."""
BUILTIN = {"DATAMODEL_CODE_GENERATOR_TEST_DEFAULT_FORMATTER": "builtin"}


@pytest.fixture
def ledger(
    kept_modules: dict[str, ModuleType], pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> Generator[LedgerProject, None, None]:
    """Yield an empty project whose conftest is the shared one and whose tests live in suite/."""
    for name in _ISOLATED_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setitem(capabilities.CAPABILITIES, "builtin-formatter", BUILTIN_FORMATTER_CAPABILITY)
    pytester.makepyprojecttoml(
        """
        [tool.pytest.ini_options]
        expected_tests_root = "suite"

        [tool.inline-snapshot]
        default-flags = ["short-report", "create"]
        default-flags-tui = ["short-report", "create"]
        """
    )
    pytester.makeconftest(
        "from tests.conftest import *  # noqa: F403\nfrom tests import capabilities\n\n"
        f"capabilities.CAPABILITIES.setdefault('builtin-formatter', {BUILTIN_FORMATTER_CAPABILITY!r})\n"
    )
    (pytester.path / "suite" / "data" / "expected").mkdir(parents=True)
    modules = ImportedModules(pytester.path, frozenset(sys.modules), kept_modules)
    yield LedgerProject(pytester, monkeypatch, modules)
    modules.keep()


SHARED = """
import pytest

from tests.conftest import assert_output


@pytest.mark.parametrize("case", ["a", "b"])
def test_y(case):
    assert_output(OUTPUTS.get(case, "old\\n"))


def test_z():
    assert_output(OUTPUTS.get("z", "old\\n"))
"""


def _shared(ledger: LedgerProject, **outputs: str) -> None:
    ledger.write("test_m.py", f"OUTPUTS = {outputs!r}\n{SHARED}")


def test_test_part_and_shard_options_partition_collection(ledger: LedgerProject) -> None:
    """The --test-part parts of a node id and the --test-shard shards each select every test once."""
    ledger.write(
        "test_m.py",
        """
        import pytest


        @pytest.mark.parametrize("case", range(6))
        def test_heavy(case):
            pass


        def test_heavy_other():
            pass
        """,
    )

    def collected(*args: str) -> list[str]:
        result = ledger.run("--collect-only", "-q", "suite", *args)
        return [line for line in result.stdout.lines if "::" in line]

    heavy = "suite/test_m.py::test_heavy"
    parts = [collected(f"--test-part={heavy}@{index}/2") for index in (1, 2)]
    shards = [collected(f"--test-shard={index}/2") for index in (1, 2)]
    every = collected()
    assert all(f"{heavy}_other" in part for part in parts)
    assert sorted(nodeid for part in parts for nodeid in part if nodeid.startswith(f"{heavy}[")) == sorted(
        nodeid for nodeid in every if nodeid.startswith(f"{heavy}[")
    )
    assert all(len(part) == 4 for part in parts)
    assert sorted(nodeid for shard in shards for nodeid in shard) == sorted(every)


def test_test_part_and_shard_options_keep_a_group_in_one_part(ledger: LedgerProject) -> None:
    """Parts and shards keep each xdist_group up to a part's share in one part and still select every test once.

    Each test weighs the same: the three groups of four tests fit a part's share of 13, the group of 14 does not.
    """
    ledger.write(
        "test_m.py",
        """
        import pytest

        CASES = [pytest.param(case, marks=pytest.mark.xdist_group(f"case-{case % 3}")) for case in range(6)]
        HEAVY = [pytest.param(case, marks=pytest.mark.xdist_group("heavy")) for case in range(14)]


        @pytest.mark.parametrize("case", CASES[::2] + CASES[1::2])
        def test_accepts(case):
            pass


        @pytest.mark.parametrize("case", CASES)
        def test_dumps(case):
            pass


        @pytest.mark.parametrize("case", HEAVY)
        def test_heavy(case):
            pass
        """,
    )

    def collected(*args: str) -> list[str]:
        result = ledger.run("--collect-only", "-q", "suite", *args)
        return [line for line in result.stdout.lines if "::" in line]

    every = collected()
    for selections in (
        [collected(f"--test-part=suite/test_m.py@{index}/2") for index in (1, 2)],
        [collected(f"--test-shard={index}/2") for index in (1, 2)],
    ):
        assert sorted(nodeid for selection in selections for nodeid in selection) == sorted(every)
        for case in range(3):
            members = {nodeid for nodeid in every if "::test_heavy" not in nodeid and int(nodeid[-2]) % 3 == case}
            assert sum(bool(members & set(selection)) for selection in selections) == 1
        assert all(any("::test_heavy" in nodeid for nodeid in selection) for selection in selections)


@pytest.mark.parametrize("narrow_first", [True, False])
def test_test_part_gives_each_test_to_its_most_specific_part(ledger: LedgerProject, narrow_first: bool) -> None:
    """Nested --test-part node ids select each test under the longest one, whatever the option order."""
    ledger.write(
        "test_m.py",
        """
        import pytest


        @pytest.mark.parametrize("case", range(4))
        def test_heavy(case):
            pass


        def test_light():
            pass
        """,
    )
    broad, narrow = "--test-part=suite/test_m.py@1/2", "--test-part=suite/test_m.py::test_heavy@2/2"
    result = ledger.run("--collect-only", "-q", "suite", *((narrow, broad) if narrow_first else (broad, narrow)))
    selected = sorted(line for line in result.stdout.lines if "::" in line)
    assert selected == [
        "suite/test_m.py::test_heavy[1]",
        "suite/test_m.py::test_heavy[3]",
        "suite/test_m.py::test_light",
    ]


OS_SELECTION = """
ubuntu-only = ["suite/test_tool_script.py"]

[select]
facts = ["platform"]
source = ['sys\\.platform']
modules = ["suite/whole/**/test_*.py"]
tests = ["suite/test_m.py::test_named", "suite/test_m.py::TestGroup::test_method"]
"""


def _os_selection_project(ledger: LedgerProject) -> None:
    """Write a suite with a test module for each reason a selection keeps tests, and modules it leaves out."""
    ledger.write(
        "test_m.py",
        """
        import pytest


        @pytest.mark.parametrize("case", range(2))
        def test_named(case):
            pass


        def test_other():
            pass


        class TestGroup:
            def test_method(self):
                pass

            def test_other_method(self):
                pass
        """,
    )
    ledger.write("whole/deep/test_whole.py", "def test_a():\n    pass\n\n\ndef test_b():\n    pass\n")
    ledger.write(
        "test_needs.py",
        'from tests.capabilities import needs\n\n\n@needs("type-statements", "posix")\n'
        "def test_posix():\n    pass\n\n\ndef test_beside():\n    pass\n",
    )
    ledger.write(
        "test_varies.py",
        "from tests.conftest import assert_output\n\n\ndef test_varies():\n"
        '    assert_output("x\\n", varies_with=("windows",))\n',
    )
    ledger.write("test_branch.py", "import sys\n\n\ndef test_branch():\n    assert sys.platform\n")
    ledger.write("test_keyed.py", "def test_keyed():\n    pass\n")
    ledger.write("test_keyed.refs", f"{HEADER}[test_keyed]\n\tkeyed/test.txt\t@platform==win32\t= keyed/test.txt\n")
    ledger.write("test_tool_script.py", "import sys\n\n\ndef test_tool():\n    assert sys.platform\n")
    ledger.write(
        "test_plain.py", 'from tests.capabilities import needs\n\n\n@needs("heki")\ndef test_plain():\n    pass\n'
    )
    ledger.write("os_selection.toml", OS_SELECTION)


def test_os_selection_keeps_the_tests_its_file_selects(ledger: LedgerProject) -> None:
    """--os-selection keeps each test its file selects, never one other options leave out, and skips other modules.

    A module the file keeps no test of is not even collected, so naming it alone collects nothing.
    """
    _os_selection_project(ledger)

    def collected(*args: str) -> list[str]:
        result = ledger.run("--collect-only", "-q", "suite", "--os-selection=suite/os_selection.toml", *args)
        return sorted(line for line in result.stdout.lines if "::" in line)

    assert collected() == [
        "suite/test_branch.py::test_branch",
        "suite/test_keyed.py::expected_refs",
        "suite/test_keyed.py::test_keyed",
        "suite/test_m.py::TestGroup::test_method",
        "suite/test_m.py::test_named[0]",
        "suite/test_m.py::test_named[1]",
        "suite/test_needs.py::test_beside",
        "suite/test_needs.py::test_posix",
        "suite/test_varies.py::test_varies",
        "suite/whole/deep/test_whole.py::test_a",
        "suite/whole/deep/test_whole.py::test_b",
    ]
    assert collected("-k", "named or tool or plain") == [
        "suite/test_m.py::test_named[0]",
        "suite/test_m.py::test_named[1]",
    ]
    result = ledger.run("--collect-only", "-q", "--os-selection=suite/os_selection.toml", "suite/test_plain.py")
    assert result.ret == pytest.ExitCode.NO_TESTS_COLLECTED


def test_os_selection_shards_split_the_selected_tests(ledger: LedgerProject) -> None:
    """--test-shard splits the tests --os-selection keeps, each into one shard."""
    _os_selection_project(ledger)

    def collected(*args: str) -> list[str]:
        result = ledger.run("--collect-only", "-q", "suite", *args)
        return [line for line in result.stdout.lines if "::" in line]

    selection = "--os-selection=suite/os_selection.toml"
    shards = [collected(selection, f"--test-shard={index}/3") for index in (1, 2, 3)]
    assert all(shards)
    assert sorted(nodeid for shard in shards for nodeid in shard) == sorted(collected(selection))


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (None, "cannot read the selection"),
        ("[select]\nfiles = []\n", "unknown keys"),
        ("select = 1\n", "select is not a table"),
        ("ubuntu-only = 'x'\n", "ubuntu-only is not a list of strings"),
        ("[select]\nfacts = ['os']\n", "names no fact"),
        ("[select]\nsource = ['(']\n", "does not compile"),
    ],
)
def test_os_selection_refuses_an_unknown_or_malformed_file(
    ledger: LedgerProject, text: str | None, problem: str
) -> None:
    """A missing or malformed --os-selection file fails the run before collection."""
    ledger.write("test_m.py", "def test_m():\n    pass\n")
    if text is not None:
        ledger.write("os_selection.toml", text)
    result = ledger.run("--collect-only", "-q", "suite", "--os-selection=suite/os_selection.toml")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert problem in result.stderr.str()


def test_ledger_creates_derived_output_and_records_it(ledger: LedgerProject) -> None:
    """A local run stores output under the test's name and records it; later runs only compare it."""
    ledger.write(
        "test_m.py",
        """
        from tests.conftest import assert_output


        def test_m_new():
            assert_output("hello\\n")
            assert_output("warn\\n", name="warnings")
        """,
    )
    result = ledger.run("suite")
    result.assert_outcomes(passed=1)
    assert "expected: created m/new.txt; recorded in suite/test_m.refs" in result.stdout.str()
    assert ledger.files() == {"m/new.txt": "hello\n", "m/new.warnings.txt": "warn\n"}
    assert ledger.refs() == HEADER + "[test_m_new]\n\tm/new.txt\n\tm/new.warnings.txt\n"
    again = ledger.run("suite")
    again.assert_outcomes(passed=1)
    assert "expected output" not in again.stdout.str()


@pytest.mark.parametrize(
    ("env", "message"),
    [
        pytest.param(
            {"PYTEST_XDIST_WORKER": "gw0"},
            "Expected output for suite/test_m.py::test_new was not created because pytest ran with -n.\n"
            "Fix: pytest suite/test_m.py::test_new",
            id="xdist",
        ),
        pytest.param(
            {"CI": "1"},
            "No expected output recorded for suite/test_m.py::test_new; expected files are not written while CI is "
            "set.\nFix: CI= pytest suite/test_m.py::test_new",
            id="ci-mode",
        ),
        pytest.param(
            {"CI": "true", "GITHUB_ACTIONS": "true", "GITHUB_RUN_ID": "42"},
            "No expected output recorded for suite/test_m.py::test_new.\n"
            "Fix: pytest suite/test_m.py::test_new && git add -A suite\n"
            "dcg-expected-fix: ",
            id="github",
        ),
    ],
)
def test_ledger_reports_unrecorded_output(ledger: LedgerProject, env: dict[str, str], message: str) -> None:
    """Without create, an unrecorded comparison fails with one command that records it; CI adds its payload."""
    ledger.write(
        "test_m.py", "from tests.conftest import assert_output\n\n\ndef test_new():\n    assert_output('x\\n')\n"
    )
    result = ledger.run("suite", env=env)
    result.assert_outcomes(failed=1)
    output = result.stdout.str()
    assert message in output
    assert ledger.files() == {}
    assert ("dcg-expected-fix: " in output) is ("CI" in env)
    assert "\nOr" not in output


def test_ledger_reports_missing_line_for_existing_file(ledger: LedgerProject) -> None:
    """A committed expected file without its .refs line names the sidecar to add."""
    _shared(ledger, a="a\n", b="b\n", z="z\n")
    for name, text in (("m/y[a].txt", "a\n"), ("m/y[b].txt", "b\n"), ("m/z.txt", "z\n")):
        ledger.store(name, text)
    result = ledger.run("suite/test_m.py::test_z", "--inline-snapshot=disable")
    result.assert_outcomes(failed=1)
    assert "suite/test_m.refs has no line for suite/test_m.py::test_z.\n" in result.stdout.str()
    recorded = ledger.run("suite")
    recorded.assert_outcomes(passed=3)
    assert "expected: recorded 3 tests in suite/test_m.refs (their files already existed)" in recorded.stdout.str()


NEW_VARYING_TEST = (
    "from tests.conftest import assert_output\n\n\n"
    "def test_new():\n    assert_output('x\\n', varies_with=('builtin-formatter',))\n"
)
"""A new test whose output varies with the formatter: CI's payload for it applies from the built-in class."""
VARYING_TEST = """
import os

from tests.conftest import assert_output

FORMATTER = os.environ.get("DATAMODEL_CODE_GENERATOR_TEST_DEFAULT_FORMATTER", "external")


def test_new():
    assert_output(f"{FORMATTER}\\n", varies_with=("builtin-formatter",))
"""


def test_ledger_payload_round_trip(ledger: LedgerProject, tmp_path: Path) -> None:
    """A CI payload applied locally records CI's output for its class: the declared clauses that hold on its lane."""
    ledger.write("test_m.py", VARYING_TEST)
    ledger.run("suite").assert_outcomes(passed=1)
    failure = ledger.run("suite", env={"CI": "true", "GITHUB_ACTIONS": "true", **BUILTIN}).stdout.str()
    payload = next(line for line in failure.splitlines() if line.startswith("dcg-expected-fix: "))
    decoded = units.decode_payload(payload)
    assert (decoded["item"], decoded["label"], decoded["value"], decoded["clauses"]) == (
        "suite/test_m.py::test_new",
        "m/new.txt",
        "builtin\n",
        ["formatter==builtin"],
    )
    apply_file = tmp_path / "apply.json"
    apply_file.write_text(json.dumps({"payloads": [decoded]}), encoding="utf-8")
    ledger.run(f"--expected-apply={apply_file}", "suite").assert_outcomes()
    assert ledger.refs() == HEADER + (
        "[test_new]\n\tm/new.txt\n\tm/new.txt\t@formatter==builtin\t= m/new@formatter-eq-builtin.txt\n"
    )
    assert ledger.files() == {"m/new.txt": "external\n", "m/new@formatter-eq-builtin.txt": "builtin\n"}
    ledger.run("suite", env={"CI": "true"}).assert_outcomes(passed=1)
    ledger.run("suite", env={"CI": "true", **BUILTIN}).assert_outcomes(passed=1)


def test_ledger_keys_lines_on_the_declared_class(ledger: LedgerProject) -> None:
    """A fix run in a class writes that class's line beside the base line, never the base line itself.

    A line keyed on a clause the comparison no longer declares fails other runs, saying so, and goes in a fix run.
    """
    ledger.write("test_m.py", VARYING_TEST.replace("test_new", "test_a"))
    ledger.run("suite").assert_outcomes(passed=1)
    ledger.run("suite", "--inline-snapshot=fix", env=BUILTIN).assert_outcomes(passed=1)
    storage = "m/a@formatter-eq-builtin.txt"
    assert ledger.refs() == HEADER + f"[test_a]\n\tm/a.txt\n\tm/a.txt\t@formatter==builtin\t= {storage}\n"
    assert ledger.files() == {"m/a.txt": "external\n", storage: "builtin\n"}
    ledger.run("suite", "--inline-snapshot=disable").assert_outcomes(passed=1)
    ledger.run("suite", "--inline-snapshot=disable", env=BUILTIN).assert_outcomes(passed=1)
    ledger.write("test_m.py", ONE_TEST.replace("OUT = 'x\\n'", "OUT = 'external\\n'"))
    failing = ledger.run("suite", "--inline-snapshot=disable")
    failing.assert_outcomes(failed=1)
    assert (
        "suite/test_m.refs records m/a.txt for suite/test_m.py::test_a under @formatter==builtin, which its comparison "
        "no longer declares (no varies_with).\nFix: pytest suite/test_m.py::test_a --inline-snapshot=fix && git add -A "
        "suite"
    ) in failing.stdout.str()
    ledger.run("suite", "--inline-snapshot=fix").assert_outcomes(passed=1)
    assert (ledger.refs(), ledger.files()) == (HEADER + "[test_a]\n\tm/a.txt\n", {"m/a.txt": "external\n"})


@pytest.mark.parametrize(
    ("output", "suffix", "stored", "written"),
    [
        pytest.param("'z\\n'", ".txt", ("x\n", "y\n"), "z\n", id="text"),
        pytest.param("1", ".json", ("1", "true"), "1", id="json-kinds"),
    ],
)
def test_ledger_records_a_class_no_line_records(
    ledger: LedgerProject,
    monkeypatch: pytest.MonkeyPatch,
    output: str,
    suffix: str,
    stored: tuple[str, str],
    written: str,
) -> None:
    """Lines of as many clauses that all hold here and store different outputs leave this class unrecorded.

    Other runs fail saying so, CI with a payload for the class; a fix run writes the line of the class, which holds both
    clauses. JSON values of different kinds are different outputs, although Python finds ``1 == True``.
    """
    everywhere = "platform==darwin|platform==linux|platform==win32"
    monkeypatch.setitem(capabilities.CAPABILITIES, "any-platform", ((everywhere,), "every platform"))
    ledger.write(
        "test_m.py",
        "from tests.conftest import assert_output\n\n\ndef test_a():\n"
        f"    assert_output({output}, suffix={suffix!r}, varies_with=('builtin-formatter', 'any-platform'))\n",
    )
    label = f"m/a{suffix}"
    ledger.store(builtin := f"m/a@builtin{suffix}", stored[0])
    ledger.store(anywhere := f"m/a@any{suffix}", stored[1])
    lines = [
        units.RefLine("test_a", "", label, predicate=("formatter==builtin",), storage=builtin),
        units.RefLine("test_a", "", label, predicate=(everywhere,), storage=anywhere),
    ]
    (ledger.suite / "test_m.refs").write_text(units.format_refs(lines), encoding="utf-8")
    failing = ledger.run("suite", "--inline-snapshot=disable", env=BUILTIN)
    failing.assert_outcomes(failed=1)
    assert (
        f"suite/test_m.py::test_a reads {label} under @formatter==builtin and @{everywhere}, which store different "
        f"outputs: this environment's class (formatter==builtin,{everywhere}) has no line of its own.\n"
        "Fix: record this environment's class: pytest suite/test_m.py::test_a --inline-snapshot=fix && git add -A suite"
    ) in failing.stdout.str()
    ci = ledger.run("suite", env=GITHUB | BUILTIN)
    ci.assert_outcomes(failed=1)
    payload = next(line for line in ci.stdout.str().splitlines() if line.startswith("dcg-expected-fix: "))
    assert units.decode_payload(payload)["clauses"] == ["formatter==builtin", everywhere]
    ledger.run("suite", "--inline-snapshot=fix", env=BUILTIN).assert_outcomes(passed=1)
    recorded = {line.predicate: line.stored for line in units.parse_refs(ledger.refs())[0]}
    assert sorted(recorded) == [("formatter==builtin",), ("formatter==builtin", everywhere), (everywhere,)]
    assert ledger.files()[recorded["formatter==builtin", everywhere]] == written
    ledger.run("suite", "--inline-snapshot=disable", env=BUILTIN).assert_outcomes(passed=1)


def test_ledger_refuses_observations_no_declared_fact_explains(ledger: LedgerProject, tmp_path: Path) -> None:
    """Environments of one class that stored different outputs refuse the merge, which names the facts they differ in.

    Observations recorded before comparisons declared what they vary with are refused too; nothing is written.
    """
    ledger.write("test_m.py", ENVIRONMENT_TESTS.replace(', varies_with=("builtin-formatter",)', ""))
    external, builtin = tmp_path / "external", tmp_path / "builtin"
    ledger.run(f"--expected-observe={external}", "suite").assert_outcomes(passed=5)
    ledger.run(f"--expected-observe={builtin}", "suite", env=BUILTIN).assert_outcomes(passed=5, skipped=1)
    apply_file = tmp_path / "apply.json"
    apply_file.write_text(json.dumps({"observations": [str(external), str(builtin)]}), encoding="utf-8")
    refused = ledger.run(f"--expected-apply={apply_file}")
    assert refused.ret == pytest.ExitCode.USAGE_ERROR
    assert (
        f"environments {external} and {builtin} are in the same class for m/content.txt of suite/test_m.py::"
        "test_content but stored different outputs; they differ in formatter (external vs builtin): name the fact the "
        "output depends on with varies_with="
    ) in refused.stderr.str()
    for path in external.glob("observed-*.jsonl"):
        header, *entries = (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines())
        for entry in entries:
            entry["compared"] = [compared[:4] for compared in entry["compared"]]
        path.write_text("".join(f"{json.dumps(line)}\n" for line in (header, *entries)), encoding="utf-8")
    old = ledger.run(f"--expected-apply={apply_file}")
    assert old.ret == pytest.ExitCode.USAGE_ERROR
    assert (
        f"{external}: it was observed before comparisons declared what they vary with; observe it again"
        in old.stderr.str()
    )
    assert (ledger.refs(), ledger.files()) == ("", {})


def test_ledger_varies_with_names_capabilities(ledger: LedgerProject) -> None:
    """``varies_with=`` names capabilities of tests/capabilities.py; ``against=``, which stores nothing, takes none."""
    ledger.write(
        "test_m.py",
        """
        from pathlib import Path

        from tests.conftest import assert_output


        def test_against():
            assert_output("x\\n", against=Path(__file__), varies_with=("windows",))


        def test_unknown():
            assert_output("x\\n", varies_with=("no-such-fact",))
        """,
    )
    result = ledger.run("suite", "--inline-snapshot=disable")
    result.assert_outcomes(failed=2)
    assert "against= stores nothing, so it takes no varies_with=" in result.stdout.str()
    assert "unknown capabilities ['no-such-fact']" in result.stdout.str()


def test_ledger_shares_equal_output_and_reports_mismatch(ledger: LedgerProject) -> None:
    """Equal outputs share one file, and a mismatch fails with the fix and restore commands and the diff."""
    _shared(ledger)
    ledger.run("suite").assert_outcomes(passed=3)
    ledger.write(
        "test_n.py",
        "from tests.conftest import assert_output\n\n\ndef test_same():\n    assert_output('old\\n')\n",
    )
    same = ledger.run("suite/test_n.py")
    assert (
        "expected: test_same has the same output as m/y[a].txt; no new file; recorded in suite/test_n.refs"
        in same.stdout.str()
    )
    assert ledger.refs("test_n") == HEADER + "[test_same]\n\tn/same.txt\t= m/y[a].txt\n"
    _shared(ledger, a="new\n")
    result = ledger.run("suite/test_m.py")
    result.assert_outcomes(failed=1, passed=2)
    output = result.stdout.str()
    assert "Content mismatch: suite/test_m.py::test_y[a] expects m/y[a].txt (used by 4 tests).\n" in output
    assert (
        "If the new output is intended: pytest 'suite/test_m.py::test_y[a]' --inline-snapshot=fix && git add -A suite\n"
        in output
    )
    assert "Otherwise: git checkout HEAD -- suite/data/expected/m/y[a].txt\n" in output


def test_ledger_fix_splits_then_merges_back(ledger: LedgerProject) -> None:
    """Fixing one sharer splits it off; fixing the others changes the file they still share in place."""
    _shared(ledger)
    ledger.run("suite").assert_outcomes(passed=3)
    _shared(ledger, z="new\n", a="new\n", b="new\n")
    split = ledger.run("suite/test_m.py::test_z", "--inline-snapshot=fix")
    split.assert_outcomes(passed=1)
    assert (
        "expected: test_z split from 2 tests that share m/y[a].txt (their files are unchanged); stored at m/z.txt"
        in split.stdout.str()
    )
    assert "If they should change too: pytest 'suite/test_m.py::test_y[a]' 'suite/test_m.py::test_y[b]'" in (
        split.stdout.str()
    )
    assert ledger.files() == {"m/y[a].txt": "old\n", "m/z.txt": "new\n"}
    assert (
        units.RefsIndex(ledger.suite).stored_path(ledger.expected / "m" / "y[a].txt")
        == ledger.expected / "m" / "y[a].txt"
    )
    merged = ledger.run("suite/test_m.py::test_y", "--inline-snapshot=fix")
    merged.assert_outcomes(passed=2)
    assert "expected: fixed m/y[a].txt in place (2 tests)" in merged.stdout.str()
    assert ledger.files() == {"m/y[a].txt": "new\n", "m/z.txt": "new\n"}
    assert ledger.refs() == HEADER + "[test_y]\na\tm/y[a].txt\nb\tm/y[b].txt\t= m/y[a].txt\n[test_z]\n\tm/z.txt\n"


def test_ledger_fix_reruns_sharing_siblings(ledger: LedgerProject) -> None:
    """Fixing one parameter re-runs the parameters that share its file, so the file changes in place."""
    _shared(ledger)
    ledger.run("suite/test_m.py::test_y").assert_outcomes(passed=2)
    _shared(ledger, a="new\n", b="new\n")
    result = ledger.run("suite/test_m.py::test_y[a]", "--inline-snapshot=fix")
    result.assert_outcomes(passed=2, deselected=1)
    assert "expected: fixed m/y[a].txt in place (2 tests)" in result.stdout.str()
    assert "expected: re-ran 1 tests that share a changed file" in result.stdout.str()
    assert ledger.files() == {"m/y[a].txt": "new\n"}


def test_ledger_drops_lines_of_renamed_tests(ledger: LedgerProject) -> None:
    """Lines of a renamed test fail CI with the module command, which records the new name and drops the old."""
    ledger.write(
        "test_m.py", "from tests.conftest import assert_output\n\n\ndef test_old():\n    assert_output('x\\n')\n"
    )
    ledger.run("suite").assert_outcomes(passed=1)
    ledger.write(
        "test_m.py", "from tests.conftest import assert_output\n\n\ndef test_new():\n    assert_output('x\\n')\n"
    )
    failing = ledger.run("suite", "--inline-snapshot=disable")
    failing.assert_outcomes(failed=2)
    assert (
        "suite/test_m.refs has lines for suite/test_m.py::test_old, which no longer exists.\n"
        "Fix: pytest suite/test_m.py --collect-only -q && git add -A suite"
    ) in failing.stdout.str()
    fixed = ledger.run("suite/test_m.py::test_new")
    fixed.assert_outcomes(passed=1)
    assert "expected: removed the lines of suite/test_m.py::test_old from suite/test_m.refs" in fixed.stdout.str()
    assert "expected: deleted m/old.txt (no test uses it)" in fixed.stdout.str()
    assert ledger.refs() == HEADER + "[test_new]\n\tm/new.txt\n"
    assert ledger.files() == {"m/new.txt": "x\n"}


def test_ledger_rejects_hand_edited_refs(ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch) -> None:
    """A sidecar that differs from what pytest writes fails its module with the restore command."""
    ledger.write(
        "test_m.py", "from tests.conftest import assert_output\n\n\ndef test_a():\n    assert_output('x\\n')\n"
    )
    ledger.run("suite").assert_outcomes(passed=1)
    (ledger.suite / "test_m.refs").write_bytes((HEADER + "[test_a]\n\tm/a.txt\n").replace("\n", "\r\n").encode())
    ledger.run("suite").assert_outcomes(passed=1)
    (ledger.suite / "test_m.refs").write_text(HEADER + "[test_a]\n\tm/a.txt\t!\n", encoding="utf-8")
    result = ledger.run("suite")
    result.assert_outcomes(failed=2)
    assert (
        "suite/test_m.refs was edited by hand (line 4: unexpected column '!'); pytest writes this file.\n"
        "Fix: python scripts/fix_expected.py --repair suite/test_m.refs"
    ) in result.stdout.str()
    assert _fix_expected(ledger, monkeypatch, "--repair", "suite/test_m.refs") == 0
    assert ledger.refs() == HEADER + "[test_a]\n\tm/a.txt\n"


UNSORTED = "lines are not sorted, or the file differs from what pytest writes"


def test_stored_path_of_another_drive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A path on another Windows drive than the expected root is not in the index and stays as it is."""

    def other_drive(*_: object) -> str:
        msg = "path is on mount 'C:', start on mount 'D:'"
        raise ValueError(msg)

    monkeypatch.setattr(units.os.path, "relpath", other_drive)
    assert units.RefsIndex(tmp_path).stored_path(tmp_path / "x.txt") == tmp_path / "x.txt"


def test_ledger_repairs_a_label_listed_twice_that_is_no_longer_compared(ledger: LedgerProject) -> None:
    """A creating run drops both lines a merge left for a label the test no longer compares."""
    ledger.write("test_m.py", ONE_TEST)
    ledger.store("m/a.txt", "x\n")
    ledger.store("m/old.txt", "o\n")
    ledger.store("m/b.txt", "o\n")
    (ledger.suite / "test_m.refs").write_text(
        HEADER + "[test_a]\n\tm/a.txt\n\tm/old.txt\n\tm/old.txt\t= m/b.txt\n", encoding="utf-8"
    )
    ledger.run("suite").assert_outcomes(passed=1)
    assert ledger.refs() == HEADER + "[test_a]\n\tm/a.txt\n"


def test_ledger_tree_compares_only_the_files_its_pattern_selects(ledger: LedgerProject) -> None:
    """Generated files outside the pattern are neither compared nor stored, so a second run passes."""
    ledger.write(
        "test_m.py",
        "from tests.conftest import assert_generated_modules_output\n\n\n"
        "def test_g():\n"
        "    modules = {('pkg', '__init__.py'): 'a = 1\\n', ('pkg', 'py.typed'): ''}\n"
        "    assert_generated_modules_output(modules)\n",
    )
    ledger.run("suite").assert_outcomes(passed=1)
    assert ledger.files() == {"m/g/pkg/__init__.py": "a = 1\n"}
    ledger.run("suite").assert_outcomes(passed=1)


def test_format_refs_writes_each_line_once() -> None:
    """A test comparing one label several times records one line for it."""
    line = units.RefLine("test_p", "case", "m/shared.txt")
    assert units.format_refs([line, line, line]) == HEADER + "[test_p]\ncase\tm/shared.txt\n"


@pytest.mark.parametrize(
    ("text", "reason", "kind"),
    [
        ("\tm/a.txt\n", "line 1: the line is outside a [test] section", units.BROKEN),
        ("[]\n", "line 1: a section names no test", units.BROKEN),
        ("[test_a]\n\n", "line 2: expected a parameter id and a label separated by a tab", units.BROKEN),
        ("[test_a]\n\tm/a.txt\t= m/a.txt\n", "line 2: the storage repeats the label", units.BROKEN),
        (
            "[test_a]\n\tm/a/\t= m/b.txt\n",
            "line 2: a file label needs file storage and a tree label tree storage",
            units.BROKEN,
        ),
        ("[test_a]\n\tm/a.txt\t?\t?\n", "line 2: unexpected column '?'", units.BROKEN),
        (
            "[test_a]\n\tm/a.txt\t@os==nt\n",
            (
                "line 2: unknown predicate 'os==nt': 'os==nt' is not <fact><op><value> with a fact of python, "
                "formatter, black, isort, platform, pydantic, heki, httpx2"
            ),
            units.BROKEN,
        ),
        pytest.param(
            "[test_a]\n\tm/a.txt\t@black=22\n",
            "line 2: unknown predicate 'black=22': 'black=22' is not <fact><op><value> with a fact of python, "
            "formatter, black, isort, platform, pydantic, heki, httpx2",
            units.BROKEN,
            id="fact-value-override",
        ),
        (
            "[test_a]\n\t/etc/a.txt\n",
            "line 2: '/etc/a.txt' is not a relative path below tests/data/expected",
            units.BROKEN,
        ),
        (
            "[test_a]\n\tm/a.txt\t= ../a.txt\n",
            "line 2: '../a.txt' is not a relative path below tests/data/expected",
            units.BROKEN,
        ),
        ("[test_a]\n\t../a.txt\n", "line 2: '../a.txt' is not a relative path below tests/data/expected", units.BROKEN),
        ("[test_a]\n\tm//\n", "line 2: 'm//' is not a relative path below tests/data/expected", units.BROKEN),
        pytest.param(
            HEADER + "[test_a]\n\tm/a.txt\n\tm/a.txt\t= m/b.txt\n",
            "test_a[] lists m/a.txt twice",
            units.CONFLICT,
            id="conflict",
        ),
        pytest.param(HEADER + "[test_a]\n\tm/a.txt\n\tm/a.txt\n", f"line 5: {UNSORTED}", units.ORDER, id="repeated"),
        pytest.param(HEADER + "[test_a]\n\tm/b.txt\n\tm/a.txt\n", f"line 4: {UNSORTED}", units.ORDER, id="unsorted"),
        pytest.param(HEADER + "[test_a]\n\tm/a.txt", f"line 5: {UNSORTED}", units.ORDER, id="no-final-newline"),
        pytest.param("[test_a]\n\tm/a.txt\n", f"line 1: {UNSORTED}", units.ORDER, id="no-header"),
        pytest.param(
            HEADER.replace("Do not edit by hand", "Edit freely") + "[test_a]\n\tm/a.txt\n",
            f"line 1: {UNSORTED}",
            units.ORDER,
            id="edited-header",
        ),
        pytest.param(HEADER + HEADER + "[test_a]\n\tm/a.txt\n", f"line 3: {UNSORTED}", units.ORDER, id="header-twice"),
        pytest.param(HEADER, f"line 1: {UNSORTED}", units.ORDER, id="header-only"),
        pytest.param(
            HEADER + "[test_a]\n# note\n\tm/a.txt\n",
            "line 4: expected a parameter id and a label separated by a tab",
            units.BROKEN,
            id="comment-in-section",
        ),
        pytest.param(
            HEADER + "[test_a]\n\tm/a.txt\u2028[test_b]\n",
            "line 4: 'm/a.txt\\u2028[test_b]' is not a relative path below tests/data/expected",
            units.BROKEN,
            id="line-separator",
        ),
        pytest.param(
            HEADER + "[test_a]\n\tm/a\x85.txt\n",
            "line 4: 'm/a\\x85.txt' is not a relative path below tests/data/expected",
            units.BROKEN,
            id="next-line",
        ),
        pytest.param(
            HEADER + f"[test_a]\n\tm/{'x' * 252}.txt\n",
            f"line 4: 'm/{'x' * 252}.txt' is not a relative path below tests/data/expected",
            units.BROKEN,
            id="long-name",
        ),
    ],
)
def test_ledger_refs_parse_problems(text: str, reason: str, kind: str) -> None:
    """Every sidecar that pytest would not write reports where and why, and whether a local run can repair it."""
    lines, problems = units.parse_refs(text)
    assert [
        (f"line {problem.number}: {problem.reason}" if problem.number else problem.reason) for problem in problems
    ] == [reason]
    assert [problem.kind for problem in problems] == [kind]
    assert isinstance(lines, list)


def test_ledger_missing_storage(ledger: LedgerProject) -> None:
    """A deleted stored file fails runs that cannot write, and a local run stores the output again."""
    ledger.write(
        "test_m.py", "from tests.conftest import assert_output\n\n\ndef test_a():\n    assert_output('x\\n')\n"
    )
    ledger.run("suite").assert_outcomes(passed=1)
    (ledger.expected / "m" / "a.txt").unlink()
    failing = ledger.run("suite", "--inline-snapshot=disable")
    failing.assert_outcomes(failed=2)
    output = failing.stdout.str()
    assert "suite/test_m.refs stores test_a at m/a.txt, but suite/data/expected/m/a.txt does not exist.\n" in output
    assert "Expected output for suite/test_m.py::test_a is missing: suite/data/expected/m/a.txt.\n" in output
    ledger.run("suite").assert_outcomes(passed=1)
    assert ledger.files() == {"m/a.txt": "x\n"}


def test_ledger_requires_every_recorded_comparison(ledger: LedgerProject) -> None:
    """A test that stops comparing a recorded label fails; a fix run drops the line and the unused file."""
    ledger.write(
        "test_m.py",
        """
        from tests.conftest import assert_output


        def test_a():
            assert_output("x\\n")
            assert_output("w\\n", name="warnings")
        """,
    )
    ledger.run("suite").assert_outcomes(passed=1)
    ledger.write(
        "test_m.py", "from tests.conftest import assert_output\n\n\ndef test_a():\n    assert_output('x\\n')\n"
    )
    local = ledger.run("suite", "--inline-snapshot=disable")
    local.assert_outcomes(failed=1)
    assert (
        "suite/test_m.py::test_a did not compare m/a.warnings.txt, which suite/test_m.refs records for it.\n"
        "If it no longer should: pytest suite/test_m.py::test_a --inline-snapshot=fix"
    ) in local.stdout.str()
    failing = ledger.run("suite", env={"CI": "true", "GITHUB_ACTIONS": "true"})
    failing.assert_outcomes(failed=1)
    output = failing.stdout.str()
    assert (
        "does not compare m/a.warnings.txt, which suite/test_m.refs records for suite/test_m.py::test_a.\n"
        "Fix, if pytest suite/test_m.py::test_a compares them on your machine: python scripts/fix_expected.py --apply"
    ) in output
    assert "Or, if it should no longer compare them: pytest suite/test_m.py::test_a --inline-snapshot=fix" in output
    payload = next(line for line in output.splitlines() if line.startswith("dcg-expected-fix: "))
    assert units.decode_payload(payload)["missing"] is True
    fixed = ledger.run("suite", "--inline-snapshot=fix")
    fixed.assert_outcomes(passed=1)
    assert "expected: deleted m/a.warnings.txt (no test uses it)" in fixed.stdout.str()
    assert ledger.refs() == HEADER + "[test_a]\n\tm/a.txt\n"


@pytest.mark.parametrize(
    ("body", "message"),
    [
        pytest.param(
            'assert_generated_modules_output({("a.py",): "x\\n"}, name="n")\n'
            '    assert_generated_modules_output({("a.py",): "y\\n"}, name="n")',
            "suite/test_m.py::test_a compares two different outputs against m/a.n/ (diff below).\n"
            'If they should be equal, fix the code; otherwise name the second: name="second"',
            id="conflict",
        ),
        pytest.param(
            'assert_output("x\\n", name="n")\n    assert_output("y\\n", name="n")',
            "suite/test_m.py::test_a compares two different outputs against m/a.n.txt (diff below).\n"
            'If they should be equal, fix the code; otherwise name the second: assert_output(text, name="second")',
            id="conflict-named",
        ),
        pytest.param(
            'assert_output("x\\n")\n    assert_output("y\\n")',
            "suite/test_m.py::test_a compares several outputs; name each one after the first: "
            'assert_output(text, name="warnings")',
            id="unnamed",
        ),
    ],
)
def test_ledger_rejects_ambiguous_outputs(ledger: LedgerProject, body: str, message: str) -> None:
    """Two outputs for one label and several unnamed outputs fail clearly."""
    ledger.write(
        "test_m.py",
        f"from tests.conftest import assert_generated_modules_output, assert_output\n\n\ndef test_a():\n    {body}\n",
    )
    result = ledger.run("suite")
    result.assert_outcomes(failed=1)
    assert message in result.stdout.str()


def test_ledger_compares_trees(ledger: LedgerProject) -> None:
    """Tree helpers store directories, compare patterns or whole trees, and treat a missing directory as empty."""
    ledger.write(
        "test_m.py",
        """
        from tests.conftest import (
            assert_directory_content,
            assert_generated_modules_output,
        )

        MODULES = {("pkg", "__init__.py"): "", ("pkg", "a.py"): "A = 1\\n", ("README.md",): "# pkg\\n"}


        def test_pattern(tmp_path):
            files = {"a.py": "A = 1\\n", ".b.py": "B = 1\\n", "notes.txt": "skip\\n"}
            files |= {".cache/c.py": "x", "__pycache__/a.pyc": "x"}
            for name, text in files.items():
                (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
                (tmp_path / name).write_text(text)
            assert_directory_content(tmp_path)


        def test_whole():
            assert_generated_modules_output(MODULES, pattern="*")


        def test_empty(tmp_path):
            assert_directory_content(tmp_path, pattern="*.md")
        """,
    )
    ledger.run("suite").assert_outcomes(passed=3)
    assert ledger.files() == {
        "m/pattern/.b.py": "B = 1\n",
        "m/pattern/a.py": "A = 1\n",
        "m/whole/README.md": "# pkg\n",
        "m/whole/pkg/__init__.py": "",
        "m/whole/pkg/a.py": "A = 1\n",
    }
    assert (
        ledger.refs() == HEADER + "[test_empty]\n\tm/empty/\n[test_pattern]\n\tm/pattern/\n[test_whole]\n\tm/whole/\n"
    )
    ledger.store("m/whole/pkg/b.py", "B = 2\n")
    result = ledger.run("suite")
    result.assert_outcomes(failed=1, passed=2)
    assert "missing: pkg/b.py" in result.stdout.str()
    fixed = ledger.run("suite", "--inline-snapshot=fix")
    fixed.assert_outcomes(passed=3)
    assert "m/whole/pkg/b.py" not in ledger.files()


def test_ledger_json_values(ledger: LedgerProject) -> None:
    """JSON files hold encoded values."""
    ledger.write(
        "test_m.py",
        """
        from tests.conftest import assert_output


        def test_json():
            assert_output({"b": [1, "x"]}, name="value", suffix=".json")
            assert_output("text\\r\\n", name="text", suffix=".json")
        """,
    )
    ledger.run("suite").assert_outcomes(passed=1)
    assert ledger.files() == {
        "m/json.text.json": '"text\\n"',
        "m/json.value.json": '{\n  "b": [\n    1,\n    "x"\n  ]\n}',
    }
    ledger.run("suite").assert_outcomes(passed=1)


ENVIRONMENT_TESTS = """
import os
import pytest

from tests.conftest import assert_output

FORMATTER = os.environ.get("DATAMODEL_CODE_GENERATOR_TEST_DEFAULT_FORMATTER", "external")


def test_same():
    assert_output("same\\n")


def test_label():
    assert_output("x\\n", name=FORMATTER)


def test_content():
    assert_output(f"{FORMATTER}\\n", varies_with=("builtin-formatter",))


@pytest.mark.parametrize("case", ["both", *(["builtin-only"] if FORMATTER == "builtin" else [])])
def test_present(case):
    assert_output("p\\n")


def test_skipped():
    if FORMATTER == "builtin":
        pytest.skip("only checked with the external formatter")
    assert_output("s\\n")
"""


def test_ledger_merges_observations_from_environments(ledger: LedgerProject, tmp_path: Path) -> None:
    """Observations of several environments give conditional lines for their labels and a line per declared class.

    ``test_content`` declares that its output varies with the formatter, so the builtin environment's output becomes
    the line of its class; where no clause holds the base line applies.
    """
    ledger.write("test_m.py", ENVIRONMENT_TESTS)
    external, builtin = tmp_path / "external", tmp_path / "builtin"
    ledger.run(f"--expected-observe={external}", "suite").assert_outcomes(passed=5)
    builtin_env = {"DATAMODEL_CODE_GENERATOR_TEST_DEFAULT_FORMATTER": "builtin"}
    ledger.run(f"--expected-observe={builtin}", "suite", env=builtin_env).assert_outcomes(passed=5, skipped=1)
    apply_file = tmp_path / "apply.json"
    apply_file.write_text(json.dumps({"observations": [str(external), str(builtin)]}), encoding="utf-8")
    ledger.run(f"--expected-apply={apply_file}").assert_outcomes()
    assert ledger.refs() == HEADER + (
        "[test_content]\n"
        "\tm/content.txt\n"
        "\tm/content.txt\t@formatter==builtin\t= m/content@formatter-eq-builtin.txt\n"
        "[test_label]\n"
        "\tm/label.builtin.txt\t?\n"
        "\tm/label.external.txt\t?\t= m/label.builtin.txt\n"
        "[test_present]\n"
        "both\tm/present[both].txt\n"
        "builtin-only\tm/present[builtin-only].txt\t?\t= m/present[both].txt\n"
        "[test_same]\n"
        "\tm/same.txt\n"
        "[test_skipped]\n"
        "\tm/skipped.txt\n"
    )
    assert ledger.files()["m/content@formatter-eq-builtin.txt"] == "builtin\n"
    ledger.run("suite", "--inline-snapshot=disable").assert_outcomes(passed=5)
    ledger.run("suite", "--inline-snapshot=disable", env=builtin_env).assert_outcomes(passed=5, skipped=1)


UNCOLLECTED_TESTS = """
import pytest

from tests.conftest import assert_output


@pytest.mark.parametrize("case", ["kept"])
def test_case(case):
    assert_output(f"{case}\\n")
"""


def test_ledger_drops_items_no_environment_collects(ledger: LedgerProject, tmp_path: Path) -> None:
    """Lines of an item no observed environment collects go, conditional ones too, with the files only they used.

    Only modules some environment collected count: the lines of ``test_o.py``, which no observation collected, stay,
    and so do the lines of an item an environment collected.
    """
    ledger.write("test_m.py", UNCOLLECTED_TESTS)
    ledger.write("test_o.py", UNCOLLECTED_TESTS)
    ledger.run("suite").assert_outcomes(passed=2)
    kept = {module: ledger.refs(module) for module in ("test_m", "test_o")}
    for module, prefix in (("test_m", "m"), ("test_o", "o")):
        gone = [
            units.RefLine("test_case", "gone", f"{prefix}/gone@{python}.txt", conditional=True)
            for python in ("py310", "py314")
        ]
        for line in gone:
            ledger.store(line.label, "gone\n")
        lines = [*units.parse_refs(kept[module])[0], *gone]
        (ledger.suite / f"{module}.refs").write_text(units.format_refs(lines), encoding="utf-8")
    other = ledger.refs("test_o")
    first, second = tmp_path / "first", tmp_path / "second"
    for directory in (first, second):
        ledger.run(f"--expected-observe={directory}", "suite/test_m.py").assert_outcomes(passed=1)
    apply_file = tmp_path / "apply.json"
    apply_file.write_text(
        json.dumps({"observations": [str(first), str(second)], "merge": False, "drop_uncollected": True}),
        encoding="utf-8",
    )
    result = ledger.run(f"--expected-apply={apply_file}")
    result.assert_outcomes()
    assert "expected: removed the lines of suite/test_m.py::test_case[gone] from suite/test_m.refs" in (
        result.stdout.str()
    )
    assert (ledger.refs(), ledger.refs("test_o")) == (kept["test_m"], other)
    assert sorted(ledger.files()) == ["m/case[kept].txt", "o/gone@py310.txt", "o/gone@py314.txt"]
    ledger.run("suite/test_m.py", env=GITHUB).assert_outcomes(passed=1)


def test_ledger_applies_foreign_payloads(ledger: LedgerProject, tmp_path: Path) -> None:
    """A payload of another class adds the line of its class, and marks the labels its lane skips conditional.

    A label no line records gets the line of the payload's class, conditional since the item has other lines; the line
    of a class that stores what the class would read without it goes again. A payload that replaces the line this
    environment's class reads leaves that class what it read, under a line of its own.
    """
    ledger.write(
        "test_m.py",
        """
        from tests.conftest import assert_output


        def test_a():
            assert_output("x\\n", varies_with=("builtin-formatter",))
            assert_output("y\\n", name="extra")
        """,
    )
    ledger.run("suite").assert_outcomes(passed=1)
    facts = {
        "python": "3.10",
        "formatter": "builtin",
        "black": "22.1.0",
        "isort": "5.13.2",
        "platform": "linux",
        "pydantic": "2.14.1",
        "heki": "",
        "httpx2": "",
    }
    item = "suite/test_m.py::test_a"
    payloads = [
        {
            "facts": facts,
            "item": item,
            "label": "m/a.txt",
            "digest": units.unit_digest("m/a.txt", "x22\n"),
            "value": "x22\n",
            "clauses": ["formatter==builtin"],
        },
        {"facts": facts, "item": item, "label": "m/a.extra.txt", "missing": True},
        {
            "facts": facts,
            "item": item,
            "label": "m/a.only.txt",
            "digest": units.unit_digest("m/a.only.txt", "o\n"),
            "value": "o\n",
            "clauses": ["formatter==builtin"],
        },
    ]
    apply_file = tmp_path / "apply.json"
    apply_file.write_text(json.dumps({"payloads": payloads}), encoding="utf-8")
    ledger.run(f"--expected-apply={apply_file}", "suite").assert_outcomes()
    storage = "m/a@formatter-eq-builtin.txt"
    assert ledger.refs() == HEADER + (
        "[test_a]\n\tm/a.extra.txt\t?\n\tm/a.only.txt\t?\t@formatter==builtin\n\tm/a.txt\n"
        f"\tm/a.txt\t@formatter==builtin\t= {storage}\n"
    )
    assert ledger.files()[storage] == "x22\n"
    payloads[0] |= {"value": "x\n", "digest": units.unit_digest("m/a.txt", "x\n")}
    apply_file.write_text(json.dumps({"payloads": payloads[:1]}), encoding="utf-8")
    ledger.run(f"--expected-apply={apply_file}", "suite").assert_outcomes()
    assert "m/a.txt\t@" not in ledger.refs()
    assert storage not in ledger.files()
    ledger.run("suite").assert_outcomes(passed=1)
    external = payloads[0] | {
        "facts": facts | {"formatter": "external"},
        "value": "z\n",
        "digest": units.unit_digest("m/a.txt", "z\n"),
    }
    apply_file.write_text(json.dumps({"payloads": [external]}), encoding="utf-8")
    ledger.run(f"--expected-apply={apply_file}", "suite", env=BUILTIN).assert_outcomes()
    recorded = {line.predicate: line.stored for line in units.parse_refs(ledger.refs())[0] if line.label == "m/a.txt"}
    assert {predicate: ledger.files()[stored] for predicate, stored in recorded.items()} == {
        (): "z\n",
        ("formatter==builtin",): "x\n",
    }
    ledger.run("suite", env=BUILTIN).assert_outcomes(passed=1)


@pytest.mark.parametrize("reverse", [False, True], ids=["missing-first", "value-first"])
def test_ledger_applies_payloads_in_any_order(ledger: LedgerProject, tmp_path: Path, *, reverse: bool) -> None:
    """The lines a batch of payloads writes do not depend on the order of the payloads.

    A lane that reads the base line and compares nothing makes it conditional; the line another class's payload adds
    takes the flag of the line its class read before the batch.
    """
    ledger.write(
        "test_m.py",
        """
        from tests.conftest import assert_output


        def test_a():
            assert_output("x\\n", varies_with=("builtin-formatter",))
            assert_output("y\\n", name="extra")
        """,
    )
    ledger.run("suite").assert_outcomes(passed=1)
    lane = {
        "python": "3.10",
        "black": "22.1.0",
        "isort": "5.13.2",
        "platform": "linux",
        "pydantic": "2.14.1",
        "heki": "",
        "httpx2": "",
    }
    item = "suite/test_m.py::test_a"
    payloads = [
        {"facts": lane | {"formatter": "external"}, "item": item, "label": "m/a.txt", "missing": True},
        {
            "facts": lane | {"formatter": "builtin"},
            "item": item,
            "label": "m/a.txt",
            "digest": units.unit_digest("m/a.txt", "b\n"),
            "value": "b\n",
            "clauses": ["formatter==builtin"],
        },
    ]
    apply_file = tmp_path / "apply.json"
    apply_file.write_text(json.dumps({"payloads": payloads[::-1] if reverse else payloads}), encoding="utf-8")
    ledger.run(f"--expected-apply={apply_file}", "suite").assert_outcomes()
    assert ledger.refs() == HEADER + (
        "[test_a]\n\tm/a.extra.txt\n\tm/a.txt\t?\n\tm/a.txt\t@formatter==builtin\t= m/a@formatter-eq-builtin.txt\n"
    )


@pytest.mark.parametrize(
    ("other", "recorded", "outcome"),
    [
        pytest.param("x\n", {"builtin": "x\n", "anywhere": "y\n", "both": "x\n"}, "passed", id="agreeing"),
        pytest.param("z\n", {"builtin": "x\n", "anywhere": "y\n"}, "failed", id="disagreeing"),
    ],
)
def test_ledger_applies_a_payload_that_breaks_a_tie(
    ledger: LedgerProject,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    other: str,
    recorded: dict[str, str],
    outcome: str,
) -> None:
    """A payload that breaks a tie this environment's class reads leaves the class the output its tied lines agree on.

    The kept line holds both clauses, so the next local run passes; lines that already stored different outputs keep
    nothing, since they recorded no output for this class, which the next local run still reports.
    """
    everywhere = "platform==darwin|platform==linux|platform==win32"
    monkeypatch.setitem(capabilities.CAPABILITIES, "any-platform", ((everywhere,), "every platform"))
    ledger.write(
        "test_m.py",
        "from tests.conftest import assert_output\n\n\ndef test_a():\n"
        "    assert_output('x\\n', varies_with=('builtin-formatter', 'any-platform'))\n",
    )
    ledger.store(builtin := "m/a@builtin.txt", "x\n")
    ledger.store(anywhere := "m/a@any.txt", other)
    lines = [
        units.RefLine("test_a", "", "m/a.txt", predicate=("formatter==builtin",), storage=builtin),
        units.RefLine("test_a", "", "m/a.txt", predicate=(everywhere,), storage=anywhere),
    ]
    (ledger.suite / "test_m.refs").write_text(units.format_refs(lines), encoding="utf-8")
    facts = {
        "python": "3.10",
        "formatter": "external",
        "black": "22.1.0",
        "isort": "5.13.2",
        "platform": "linux",
        "heki": "",
        "httpx2": "",
    }
    payload = {
        "facts": facts | {"pydantic": "2.14.1"},
        "item": "suite/test_m.py::test_a",
        "label": "m/a.txt",
        "digest": units.unit_digest("m/a.txt", "y\n"),
        "value": "y\n",
        "clauses": ["formatter==builtin", everywhere],
    }
    apply_file = tmp_path / "apply.json"
    apply_file.write_text(json.dumps({"payloads": [payload]}), encoding="utf-8")
    ledger.run(f"--expected-apply={apply_file}", "suite", env=BUILTIN).assert_outcomes()
    names = {("formatter==builtin",): "builtin", (everywhere,): "anywhere", ("formatter==builtin", everywhere): "both"}
    stored = ledger.files()
    assert {names[line.predicate]: stored[line.stored] for line in units.parse_refs(ledger.refs())[0]} == recorded
    ledger.run("suite", "--inline-snapshot=disable", env=BUILTIN).assert_outcomes(**{outcome: 1})


def test_ledger_refuses_a_batch_a_class_never_recorded(ledger: LedgerProject, tmp_path: Path) -> None:
    """A batch that would give a class it does not come from another class's output, where it read none, is refused.

    Nothing is written; ``--from-ci`` skips the batch's payloads and says why.
    """
    ledger.write(
        "test_m.py",
        "from tests.conftest import assert_output\n\n\ndef test_a():\n"
        "    assert_output('x\\n', varies_with=('builtin-formatter', 'linux'))\n",
    )
    ledger.store(builtin := "m/a@builtin.txt", "x\n")
    line = units.RefLine("test_a", "", "m/a.txt", predicate=("formatter==builtin",), storage=builtin)
    (ledger.suite / "test_m.refs").write_text(units.format_refs([line]), encoding="utf-8")
    recorded = (ledger.refs(), ledger.files())
    facts = {
        "python": "3.10",
        "formatter": "external",
        "black": "22.1.0",
        "isort": "5.13.2",
        "platform": "darwin",
        "heki": "",
        "httpx2": "",
    }
    payload = {
        "facts": facts | {"pydantic": "2.14.1"},
        "item": "suite/test_m.py::test_a",
        "label": "m/a.txt",
        "digest": units.unit_digest("m/a.txt", "y\n"),
        "value": "y\n",
        "clauses": ["formatter==builtin", "platform==linux"],
    }
    problem = (
        "suite/test_m.py::test_a m/a.txt: these payloads would give the class platform==linux, which records no output "
        "of its own, the output of another class; apply them with a payload of that class, or run the test there with "
        "--inline-snapshot=fix"
    )
    apply_file = tmp_path / "apply.json"
    apply_file.write_text(json.dumps({"payloads": [payload]}), encoding="utf-8")
    refused = ledger.run(f"--expected-apply={apply_file}", "suite", env=BUILTIN)
    assert refused.ret == pytest.ExitCode.USAGE_ERROR
    assert f"nothing was written:\npayload 1: {problem}" in refused.stderr.str()
    apply_file.write_text(json.dumps({"payloads": [payload], "skip_rejected": True}), encoding="utf-8")
    skipped = ledger.run(f"--expected-apply={apply_file}", "suite", env=BUILTIN)
    assert f"expected: skipped a payload: {problem}" in skipped.stdout.str()
    assert (ledger.refs(), ledger.files()) == recorded


def test_ledger_from_ci_refusal_skips_the_whole_item(ledger: LedgerProject, tmp_path: Path) -> None:
    """A refusal skips every payload of its item, so its stale payloads cannot drop lines the refused value kept.

    A stale payload of an item no lane collects still cleans its lines.
    """
    ledger.write(
        "test_m.py",
        "from tests.conftest import assert_output\n\n\ndef test_a():\n"
        "    assert_output('x\\n', varies_with=('builtin-formatter', 'linux'))\n",
    )
    ledger.store(builtin := "m/a@builtin.txt", "x\n")
    line = units.RefLine("test_a", "", "m/a.txt", predicate=("formatter==builtin",), storage=builtin)
    gone = units.RefLine("test_gone", "", "m/g.txt")
    ledger.store("m/g.txt", "g\n")
    (ledger.suite / "test_m.refs").write_text(units.format_refs([line, gone]), encoding="utf-8")
    facts = {
        "python": "3.10",
        "formatter": "external",
        "black": "22.1.0",
        "isort": "5.13.2",
        "platform": "darwin",
        "heki": "",
        "httpx2": "",
    }
    value = {
        "facts": facts | {"pydantic": "2.14.1"},
        "item": "suite/test_m.py::test_a",
        "label": "m/a.txt",
        "digest": units.unit_digest("m/a.txt", "y\n"),
        "value": "y\n",
        "clauses": ["formatter==builtin", "platform==linux"],
    }
    stale = {"facts": facts | {"pydantic": "2.14.1"}, "item": "suite/test_m.py::test_a", "stale": True}
    cleanup = {"facts": facts | {"pydantic": "2.14.1"}, "item": "suite/test_m.py::test_gone", "stale": True}
    apply_file = tmp_path / "apply.json"
    apply_file.write_text(json.dumps({"payloads": [value, stale], "skip_rejected": True}), encoding="utf-8")
    skipped = ledger.run(f"--expected-apply={apply_file}", "suite", env=BUILTIN)
    assert skipped.stdout.str().count("expected: skipped a payload") == 2
    assert units.parse_refs(ledger.refs())[0] == [line, gone]
    apply_file.write_text(json.dumps({"payloads": [cleanup]}), encoding="utf-8")
    ledger.run(f"--expected-apply={apply_file}", "suite", env=BUILTIN)
    assert [entry.item for entry in units.parse_refs(ledger.refs())[0]] == ["test_a"]


def test_ledger_payload_too_large(ledger: LedgerProject) -> None:
    """Output too large for a payload names the lane to run locally instead."""
    ledger.write(
        "test_m.py",
        "import random\nimport string\nfrom tests.conftest import assert_output\n\n\ndef test_big():\n"
        "    assert_output(''.join(random.Random(1).choices(string.ascii_letters, k=100_000)))\n",
    )
    result = ledger.run("suite", env={"CI": "true", "GITHUB_ACTIONS": "true", "TOX_ENV_NAME": "py312-black22-parallel"})
    result.assert_outcomes(failed=1)
    assert (
        "The output is too large for a payload; run this lane locally: "
        "tox run -e py312-black22-parallel -- suite/test_m.py::test_big --inline-snapshot=fix"
    ) in result.stdout.str()


def test_ledger_resolves_cli_doc_paths(ledger: LedgerProject) -> None:
    """CLI documentation collection reads expected output from where the index stores it.

    The item's own labels follow its lines; a label or tree directory of another test follows the whole index, and
    paths stored where they are named, or not named at all, stay as written.
    """
    ledger.write(
        "test_m.py",
        """
        import pytest

        from tests.conftest import assert_generated_modules_output, assert_output


        @pytest.mark.cli_doc(
            options=["--x"], option_description="x", cli_args=["--x"], golden_output="m/doc.txt",
            version_outputs={"3.10": "m/doc.txt", "3.11": "m/tree", "3.12": "m/tree/a.py"},
            extra_outputs=[{"title": "t", "path": "m/doc.txt"}], comparison_output="m/copy", input_schema="s.json",
            model_outputs={"dataclass": "m/same.txt", "msgspec": "missing.txt"},
        )
        def test_doc():
            assert_output("doc\\n")


        def test_same():
            assert_output("doc\\n")


        def test_tree():
            assert_generated_modules_output({("a.py",): "A = 1\\n"})


        def test_copy():
            assert_generated_modules_output({("a.py",): "A = 1\\n"})
        """,
    )
    ledger.store("m/same.txt", "doc\n")
    ledger.run("suite/test_m.py::test_same").assert_outcomes(passed=1)
    ledger.run("suite/test_m.py::test_tree").assert_outcomes(passed=1)
    ledger.run("suite").assert_outcomes(passed=4)
    assert "[test_copy]\n\tm/copy/\t= m/tree/\n" in ledger.refs()
    config = ledger.pytester.parseconfigure("suite", "--collect-cli-docs")
    session = pytest.Session.from_config(config)
    config.hook.pytest_sessionstart(session=session)
    session.perform_collect()
    kwargs = next(
        item["marker_kwargs"]
        for item in config.stash[shared_conftest.CLI_DOC_ITEMS]
        if item["node_id"].endswith("test_doc")
    )
    assert kwargs | {"options": None, "option_description": None, "cli_args": None} == {
        "options": None,
        "option_description": None,
        "cli_args": None,
        "input_schema": "s.json",
        "golden_output": "m/same.txt",
        "version_outputs": {"3.10": "m/same.txt", "3.11": "m/tree", "3.12": "m/tree/a.py"},
        "extra_outputs": [{"title": "t", "path": "m/same.txt"}],
        "comparison_output": "m/tree",
        "model_outputs": {"dataclass": "m/same.txt", "msgspec": "missing.txt"},
    }
    config._ensure_unconfigure()


def test_fix_expected_script(
    ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The script applies payloads printed in CI logs and shows where an item's expected output lives."""
    from scripts import fix_expected

    ledger.write("test_m.py", NEW_VARYING_TEST)
    log = ledger.run("suite", env={"CI": "true", "GITHUB_ACTIONS": "true"}).stdout.str()
    payloads = fix_expected.payloads_in(f"{log}\n{log}")
    assert len(payloads) == 1
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).parents[1]))
    assert fix_expected.main(["--root", str(ledger.pytester.path), "--apply", _foreign(payloads[0])]) == 0
    assert ledger.refs() == HEADER + "[test_new]\n\tm/new.txt\t@formatter==builtin\n"
    assert fix_expected.main(["--root", str(ledger.pytester.path), "--where", "suite/test_m.py::test_new"]) == 0
    assert "m/new.txt -> suite/data/expected/m/new.txt" in capsys.readouterr().out
    assert fix_expected.main(["--root", str(ledger.pytester.path), "--where", "suite/test_m.py::test_other"]) == 1
    assert (
        "suite/test_m.py::test_other has no expected output recorded. "
        "Run: pytest 'suite/test_m.py::test_other' && git add -A suite"
    ) in capsys.readouterr().out


def test_ledger_fix_selection_shapes(ledger: LedgerProject) -> None:
    """Fix runs that select several or all parameters of a test run exactly those, with nothing to re-run."""
    _shared(ledger)
    ledger.run("suite").assert_outcomes(passed=3)
    _shared(ledger, a="new\n", b="new\n")
    both = ledger.run("suite/test_m.py::test_y[a]", "suite/test_m.py::test_y[b]", "--inline-snapshot=fix")
    both.assert_outcomes(passed=2)
    assert "re-ran" not in both.stdout.str()
    assert ledger.files() == {"m/y[a]~y[a].txt": "new\n", "m/z.txt": "old\n"}


def test_ledger_skips_rerun_beyond_budget(ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch) -> None:
    """Siblings are re-run only within the time budget; past it, the fixed test splits off instead."""
    monkeypatch.setattr(shared_conftest, "SIBLING_RERUN_SECONDS", -1)
    _shared(ledger)
    ledger.run("suite").assert_outcomes(passed=3)
    _shared(ledger, a="new\n", b="new\n")
    result = ledger.run("suite/test_m.py::test_y[a]", "--inline-snapshot=fix")
    result.assert_outcomes(passed=1, deselected=1)
    assert "expected: test_y[a] split from 2 tests that share m/y[a].txt" in result.stdout.str()


def test_ledger_unreferenced_file_at_label(ledger: LedgerProject) -> None:
    """A file at a new label that no test records is compared; only a fix run overwrites it."""
    ledger.write(
        "test_m.py", "from tests.conftest import assert_output\n\n\ndef test_a():\n    assert_output('x\\n')\n"
    )
    ledger.store("m/a.txt", "stale\n")
    failing = ledger.run("suite")
    failing.assert_outcomes(failed=1)
    assert "Content mismatch: suite/test_m.py::test_a expects m/a.txt." in failing.stdout.str()
    fixed = ledger.run("suite", "--inline-snapshot=fix")
    fixed.assert_outcomes(passed=1)
    assert "expected: fixed m/a.txt in place (1 tests)" in fixed.stdout.str()
    assert ledger.files() == {"m/a.txt": "x\n"}


def test_ledger_drops_empty_sidecar(ledger: LedgerProject) -> None:
    """When a fix run drops a module's last line, its sidecar and stored file are deleted."""
    ledger.write(
        "test_m.py", "from tests.conftest import assert_output\n\n\ndef test_a():\n    assert_output('x\\n')\n"
    )
    ledger.run("suite").assert_outcomes(passed=1)
    ledger.write("test_m.py", "def test_a():\n    pass\n")
    ledger.run("suite/test_m.py::test_a", "--inline-snapshot=fix").assert_outcomes(passed=1)
    assert not (ledger.suite / "test_m.refs").exists()
    assert ledger.files() == {}
    assert not (ledger.expected / "m").exists()


def test_ledger_groups_many_sharers_in_commands(ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch) -> None:
    """The command for sharers that did not run names their tests, or functions and modules when there are many."""
    functions = "".join(f"\n\ndef test_f{n}():\n    assert_output('old\\n')\n" for n in range(6))
    source = (
        "import pytest\n\nfrom tests.conftest import assert_output\n\nNEW = set()\n\n\n"
        '@pytest.mark.parametrize("case", [str(number) for number in range(8)])\n'
        "def test_y(case):\n"
        '    assert_output("new\\n" if case in NEW else "old\\n")\n'
        f"{functions}"
    )
    ledger.write("test_m.py", source)
    ledger.run("suite").assert_outcomes(passed=14)
    ledger.write("test_m.py", source.replace("NEW = set()", "NEW = {'0'}"))
    split = ledger.run("suite/test_m.py::test_y[0]", "--inline-snapshot=fix", env={"PYTHONHASHSEED": "0"})
    assert "If they should change too: pytest suite/test_m.py --inline-snapshot=fix" in split.stdout.str()
    ledger.write("test_m.py", source.replace("NEW = set()", "NEW = {'0', '1'}").replace(functions, ""))
    with monkeypatch.context() as context:
        context.setattr(shared_conftest, "SIBLING_RERUN_SECONDS", -1)
        second = ledger.run("suite/test_m.py::test_y[1]", "--inline-snapshot=fix", env={"PYTHONHASHSEED": "0"})
    assert "If they should change too: pytest suite/test_m.py::test_y --inline-snapshot=fix" in second.stdout.str()
    ledger.write("test_m.py", source.replace("NEW = set()", "NEW = {'0', '1', '2'}").replace(functions, ""))
    third = ledger.run("suite/test_m.py::test_y[2]", "--inline-snapshot=fix", env={"PYTHONHASHSEED": "0"})
    assert "expected: re-ran 5 tests that share a changed file" in third.stdout.str()
    assert "If they should change too" not in third.stdout.str()


def test_ledger_class_tests_and_long_names(ledger: LedgerProject) -> None:
    """Class tests and long parameter ids get short derived names, and removed methods drop their lines."""
    long_id = "x" * 150
    ledger.write(
        "test_m.py",
        f"""
        import pytest

        from tests.conftest import assert_output


        class TestGroup:
            def test_one(self):
                assert_output("1\\n")

            @pytest.mark.parametrize("case", ["x"], ids=[{long_id!r}])
            def test_long(self, case):
                assert_output("2\\n")


        def test_{"n" * 130}():
            assert_output("3\\n")
        """,
    )
    ledger.run("suite").assert_outcomes(passed=3)
    names = sorted(ledger.files())
    assert names[1] == "m/TestGroup.one.txt"
    assert names[0].startswith("m/TestGroup.long[" + "x" * 80 + "~")
    assert names[2].startswith("m/" + "n" * 80 + "~")
    assert all(len(Path(name).name) <= 125 for name in names)
    source = (ledger.suite / "test_m.py").read_text(encoding="utf-8")
    ledger.write("test_m.py", source.replace("def test_one(self):", "def test_two(self):"))
    result = ledger.run("suite/test_m.py::TestGroup::test_two")
    assert "expected: removed the lines of suite/test_m.py::TestGroup::test_one from suite/test_m.refs" in (
        result.stdout.str()
    )


def test_ledger_refuses_a_plan_the_write_check_refuses(ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch) -> None:
    """A run whose plan the write check refuses writes nothing and fails; planned paths never trip it here."""

    def refuse(*_: object) -> None:
        msg = "test_m.refs: it resolves outside the tests root"
        raise units.UnsafeWriteError(msg)

    monkeypatch.setattr(shared_conftest, "write_files", refuse)
    ledger.write("test_m.py", ONE_TEST)
    result = ledger.run("suite")
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    output = result.stdout.str()
    assert "expected: test_m.refs: it resolves outside the tests root" in output
    assert (ledger.files(), (ledger.suite / "test_m.refs").exists()) == ({}, False)


def test_ledger_file_inside_shared_tree(ledger: LedgerProject) -> None:
    """A unit inside another test's stored tree is split off outside that tree, and is not deleted while covered."""
    ledger.write(
        "test_m.py",
        """
        from tests.conftest import assert_generated_modules_output, assert_output

        X = "x\\n"


        def test_tree():
            assert_generated_modules_output({("x.txt",): "x\\n", ("y.txt",): "y\\n"}, pattern="*")


        def test_file():
            assert_output(X)
        """,
    )
    ledger.store("m/tree/x.txt", "x\n")
    ledger.store("m/tree/y.txt", "y\n")
    (ledger.suite / "test_m.refs").write_text(
        HEADER + "[test_file]\n\tm/file.txt\t= m/tree/x.txt\n[test_tree]\n\tm/tree/\n", encoding="utf-8"
    )
    ledger.run("suite").assert_outcomes(passed=2)
    source = (ledger.suite / "test_m.py").read_text(encoding="utf-8")
    ledger.write("test_m.py", source.replace('X = "x\\n"', 'X = "x2\\n"'))
    split = ledger.run("suite/test_m.py::test_file", "--inline-snapshot=fix")
    assert "stored at m/file.txt" in split.stdout.str()
    assert ledger.files() == {"m/tree/x.txt": "x\n", "m/tree/y.txt": "y\n", "m/file.txt": "x2\n"}
    ledger.write("test_m.py", source.replace('X = "x\\n"', 'X = "x\\n"'))
    ledger.run("suite/test_m.py::test_file", "--inline-snapshot=fix").assert_outcomes(passed=1)
    assert ledger.files() == {"m/tree/x.txt": "x\n", "m/tree/y.txt": "y\n", "m/file.txt": "x\n"}
    ledger.write("test_m.py", source.replace('{("x.txt",): "x\\n", ("y.txt",): "y\\n"}', '{("y.txt",): "y\\n"}'))
    ledger.run("suite/test_m.py::test_tree", "--inline-snapshot=fix").assert_outcomes(passed=1)
    assert ledger.files() == {"m/tree/y.txt": "y\n", "m/file.txt": "x\n"}
    ledger.run("suite", env=GITHUB).assert_outcomes(passed=2)


TREE_IN_GLOB = """
    from tests.conftest import assert_generated_modules_output

    X = "x\\n"
    EXTRA = {{}}


    def test_tree():
        assert_generated_modules_output({{("x.txt",): X, ("y.txt",): "y\\n"}}, pattern="*")


    def test_glob():
        assert_generated_modules_output({{("sub", "x.txt"): X, **EXTRA}}, pattern="*")
    """


def _tree_in_glob(ledger: LedgerProject) -> str:
    """Write a tree stored inside the directory of a pattern unit, as sidecars named such units before."""
    source = TREE_IN_GLOB.format()
    ledger.write("test_m.py", source)
    ledger.store("m/g/sub/x.txt", "x\n")
    ledger.store("m/g/sub/y.txt", "y\n")
    (ledger.suite / "test_m.refs").write_text(
        HEADER + "[test_glob]\n\tm/glob/\t= m/g//sub/x.txt\n[test_tree]\n\tm/tree/\t= m/g/sub/\n", encoding="utf-8"
    )
    ledger.run("suite").assert_outcomes(passed=2)
    return source


def test_ledger_fix_rewrites_overlapping_units_that_change_alike(ledger: LedgerProject) -> None:
    """Units that overlap stay shared and stored in place when a run gives their common file one new content.

    The overlapping units come from sidecars that name a unit of files by a pattern, which no test writes any more.
    """
    source = _tree_in_glob(ledger)
    ledger.write("test_m.py", source.replace('X = "x\\n"', 'X = "x2\\n"'))
    fixed = ledger.run("suite", "--inline-snapshot=fix")
    fixed.assert_outcomes(passed=2)
    assert "split" not in fixed.stdout.str()
    assert ledger.files() == {"m/glob/sub/x.txt": "x2\n", "m/tree/x.txt": "x2\n", "m/tree/y.txt": "y\n"}
    assert ledger.refs() == HEADER + "[test_glob]\n\tm/glob/\n[test_tree]\n\tm/tree/\n"
    ledger.run("suite", env=GITHUB).assert_outcomes(passed=2)


def test_ledger_fix_keeps_a_pattern_unit_to_its_pattern(ledger: LedgerProject) -> None:
    """A pattern unit that would gain a file its pattern does not select is not rewritten in place."""
    source = _tree_in_glob(ledger)
    ledger.write("test_m.py", source.replace("EXTRA = {}", 'EXTRA = {("sub", "z.txt"): "z\\n"}'))
    ledger.run("suite", "--inline-snapshot=fix").assert_outcomes(passed=2)
    ledger.run("suite", env=GITHUB).assert_outcomes(passed=2)


@pytest.mark.parametrize("depth", [90, 150])
def test_ledger_long_split_names_fit_the_path_limit(ledger: LedgerProject, depth: int) -> None:
    """A split of a test with a long name gets a name that keeps its stored path within the path limit.

    The name budget counts the path below the directory: a digest replaces the end of the name (90), or the name and
    the split mark when the mark alone does not fit (150).
    """
    function = "f" * depth
    ledger.write(
        "test_m.py",
        f"""
        from tests.conftest import assert_output

        X = "x\\n"


        def test_{function}():
            assert_output(X)


        def test_other():
            assert_output("x\\n")
        """,
    )
    ledger.run("suite").assert_outcomes(passed=2)
    source = (ledger.suite / "test_m.py").read_text(encoding="utf-8")
    ledger.write("test_m.py", source.replace('X = "x\\n"', 'X = "x2\\n"'))
    ledger.run(f"suite/test_m.py::test_{function}", "--inline-snapshot=fix").assert_outcomes(passed=1)
    split = next(name for name, text in ledger.files().items() if text == "x2\n")
    assert len(f"suite/data/expected/{split}") <= 200
    assert split.startswith(f"m/{'f' * 80}")


def test_ledger_tree_pattern_and_taken_names(ledger: LedgerProject) -> None:
    """A whole tree sharing a pattern tree splits when it gains other files; taken names get a number."""
    ledger.write(
        "test_m.py",
        """
        from tests.conftest import assert_generated_modules_output

        MODULES = {("a.py",): "A = 1\\n"}


        def test_py():
            assert_generated_modules_output({("a.py",): "A = 1\\n"})


        def test_whole():
            assert_generated_modules_output(MODULES, pattern="*")
        """,
    )
    ledger.run("suite").assert_outcomes(passed=2)
    assert ledger.refs() == HEADER + "[test_py]\n\tm/py/\n[test_whole]\n\tm/whole/\t= m/py/\n"
    source = (ledger.suite / "test_m.py").read_text(encoding="utf-8")
    without_py = source.replace('def test_py():\n    assert_generated_modules_output({("a.py",): "A = 1\\n"})\n', "")
    ledger.write(
        "test_m.py",
        without_py.replace(
            'MODULES = {("a.py",): "A = 1\\n"}', 'MODULES = {("a.py",): "A = 1\\n", ("README.md",): "r\\n"}'
        ),
    )
    fixed = ledger.run("suite", "--inline-snapshot=fix")
    fixed.assert_outcomes(passed=1)
    assert ledger.refs() == HEADER + "[test_whole]\n\tm/whole/\n"
    assert ledger.files() == {"m/whole/README.md": "r\n", "m/whole/a.py": "A = 1\n"}


def test_ledger_numbers_taken_derived_names(ledger: LedgerProject) -> None:
    """A derived name that another file already takes gets a number."""
    _shared(ledger)
    ledger.run("suite").assert_outcomes(passed=3)
    ledger.store("m/z.txt", "someone else's\n")
    ledger.store("m/z~z.txt", "someone else's\n")
    _shared(ledger, z="new\n")
    ledger.run("suite/test_m.py::test_z", "--inline-snapshot=fix").assert_outcomes(passed=1)
    assert ledger.files()["m/z~z-2.txt"] == "new\n"


def test_ledger_other_items_and_nested_modules(ledger: LedgerProject) -> None:
    """Items that are not Python tests are left alone, and sidecars in subdirectories are found."""
    ledger.write(
        "conftest.py",
        """
        import pytest


        class CheckItem(pytest.Item):
            def runtest(self):
                pass


        class CheckFile(pytest.File):
            def collect(self):
                yield CheckItem.from_parent(self, name="check")


        def pytest_collect_file(file_path, parent):
            return CheckFile.from_parent(parent, path=file_path) if file_path.suffix == ".check" else None
        """,
    )
    (ledger.suite / "data.check").write_text("", encoding="utf-8")
    (ledger.suite / ".hidden").mkdir()
    (ledger.suite / ".hidden" / "test_h.refs").write_text("", encoding="utf-8")
    ledger.write(
        "sub/test_s.py", "from tests.conftest import assert_output\n\n\ndef test_a():\n    assert_output('x\\n')\n"
    )
    ledger.run("suite").assert_outcomes(passed=2)
    assert ledger.files() == {"sub/s/a.txt": "x\n"}
    index = units.RefsIndex(ledger.suite)
    assert index.sidecars() == index.sidecars() == [ledger.suite / "sub" / "test_s.refs"]
    assert index.stored_path(ledger.expected / "sub" / "s" / "a.txt") == ledger.expected / "sub" / "s" / "a.txt"
    assert index.stored_path(ledger.suite / "input.json") == ledger.suite / "input.json"


def test_ledger_reapplies_observations_and_payloads(ledger: LedgerProject, tmp_path: Path) -> None:
    """Applying observations or a payload again over existing lines changes nothing."""
    ledger.write("test_m.py", ENVIRONMENT_TESTS)
    external, builtin = tmp_path / "external", tmp_path / "builtin"
    builtin_env = {"DATAMODEL_CODE_GENERATOR_TEST_DEFAULT_FORMATTER": "builtin"}
    apply_file = tmp_path / "apply.json"
    apply_file.write_text(json.dumps({"observations": [str(external), str(builtin)]}), encoding="utf-8")
    for _ in range(2):
        ledger.run(f"--expected-observe={external}", "suite")
        ledger.run(f"--expected-observe={builtin}", "suite", env=builtin_env)
        applied = ledger.run(f"--expected-apply={apply_file}")
    assert "expected output" not in applied.stdout.str()
    refs = ledger.refs()
    payload = {
        "facts": _foreign_facts(shared_conftest.expected_environment_facts()),
        "item": "suite/test_m.py::test_content",
        "label": "m/content.txt",
        "digest": units.unit_digest("m/content.txt", "builtin\n"),
        "value": "builtin\n",
        "clauses": ["formatter==builtin"],
    }
    apply_file.write_text(json.dumps({"payloads": [payload]}), encoding="utf-8")
    ledger.run(f"--expected-apply={apply_file}", "suite").assert_outcomes()
    assert ledger.refs() == refs


PY311 = {
    "python": "3.11",
    "formatter": "builtin",
    "black": "26.1.0",
    "isort": "7.0.0",
    "platform": "linux",
    "pydantic": "2.14.1",
    "heki": "",
    "httpx2": "",
}
PY314 = {**PY311, "python": "3.14"}
WINDOWS = {**PY311, "platform": "win32"}
BLACK22 = {**PY311, "python": "3.12", "formatter": "external", "black": "22.1.0", "isort": ""}
DIFFERENT_CODE = "their lanes ran different test code"


@pytest.mark.parametrize(
    ("text", "parsed"),
    [
        pytest.param("python>=3.14", ("python>=3.14",), id="one"),
        pytest.param("python>=3.14,black<24", ("black<24", "python>=3.14"), id="sorted"),
        pytest.param("platform==win32,platform==win32", ("platform==win32",), id="unique"),
        pytest.param("formatter==builtin|black>=24", ("formatter==builtin|black>=24",), id="alternatives"),
    ],
)
def test_parse_clauses(text: str, parsed: tuple[str, ...]) -> None:
    """An override's ``@`` column is condition clauses joined by ``,``, read back sorted and once each."""
    assert units.parse_clauses(text) == parsed
    assert units.predicate_text(parsed) == ",".join(parsed)


@pytest.mark.parametrize(
    ("clauses", "problem"),
    [
        pytest.param(["black<24"], None, id="well-formed"),
        pytest.param("black<24", "its clauses are not a list of conditions", id="not-a-list"),
        pytest.param([24], "its clauses are not a list of conditions", id="not-strings"),
        pytest.param(["black=22"], "'black=22' is not <fact><op><value>", id="fact-value"),
        pytest.param(["platform<linux"], "'platform<linux' orders a fact that is not a version", id="order"),
    ],
)
def test_clauses_problem(clauses: object, problem: str | None) -> None:
    """Clauses a payload or observation carries must be a list of well-formed conditions."""
    found = units.clauses_problem(clauses)
    assert found == problem if problem is None else found is not None and found.startswith(problem)


@pytest.mark.parametrize(
    ("clauses", "facts", "holding"),
    [
        pytest.param(("python>=3.14",), PY314, ("python>=3.14",), id="holds"),
        pytest.param(("python>=3.14",), PY311, (), id="base-class"),
        pytest.param(("python<3.12", "python>=3.12"), PY311, ("python<3.12",), id="one-of-two"),
        pytest.param(("black<24", "platform==win32"), WINDOWS, ("platform==win32",), id="platform"),
        pytest.param(("black<24", "isort<6"), BLACK22, ("black<24",), id="tool-not-installed"),
    ],
)
def test_holding_clauses(clauses: tuple[str, ...], facts: dict[str, str], holding: tuple[str, ...]) -> None:
    """An environment's class for a comparison is the declared clauses that hold there."""
    assert units.holding_clauses(clauses, facts) == holding
    assert units.clauses_hold(holding, facts)


@pytest.mark.parametrize(
    ("predicates", "facts", "read"),
    [
        pytest.param([(), ("python>=3.14",)], PY314, [("python>=3.14",)], id="override"),
        pytest.param([(), ("python>=3.14",)], PY311, [()], id="base"),
        pytest.param([("python>=3.14",)], PY311, [], id="none"),
        pytest.param(
            [(), ("python>=3.12",), ("formatter==builtin",)],
            PY314,
            [("python>=3.12",), ("formatter==builtin",)],
            id="unrecorded-class",
        ),
        pytest.param(
            [("python>=3.12",), ("formatter==builtin",), ("formatter==builtin", "python>=3.12")],
            PY314,
            [("formatter==builtin", "python>=3.12")],
            id="recorded-class",
        ),
    ],
)
def test_applicable_lines(
    predicates: list[tuple[str, ...]], facts: dict[str, str], read: list[tuple[str, ...]]
) -> None:
    """An environment reads the most specific lines of a label whose clauses all hold; a tie is an unrecorded class."""
    lines = [units.RefLine("test_a", "", "m/a.txt", predicate=predicate) for predicate in predicates]
    assert [line.predicate for line in units.applicable_lines(lines, facts)] == read


@pytest.mark.parametrize(
    ("predicate", "slug"),
    [
        pytest.param(("black<24.3",), "black-lt-24.3", id="lt"),
        pytest.param(("platform==win32",), "platform-eq-win32", id="eq"),
        pytest.param(("python>=3.14",), "python-ge-3.14", id="ge"),
        pytest.param(("black<=24", "python>3.12"), "black-le-24_python-gt-3.12", id="two"),
        pytest.param(("platform!=win32|black>=24",), "platform-ne-win32-or-black-ge-24", id="alternatives"),
    ],
)
def test_override_storage_names(predicate: tuple[str, ...], slug: str) -> None:
    """An override's storage name spells its operators as words, since ``<``, ``>`` and ``|`` are invalid on Windows."""
    assert units._environment_slug(predicate) == slug


def test_fact_difference() -> None:
    """A refusal names the facts two environments differ in, with both values."""
    assert units.fact_difference(PY311, BLACK22) == (
        "python (3.11 vs 3.12), formatter (builtin vs external), black (26.1.0 vs 22.1.0), isort (7.0.0 vs none)"
    )
    assert units.fact_difference(PY311, PY311) == "no fact"


def _observations(
    facts: dict[str, str], compared: dict[str, list[list[object]]], collected: list[str] | None = None
) -> units.Observations:
    items = [units.ObservedItem(item=item, outcome="passed", compared=entries) for item, entries in compared.items()]
    return units.Observations(facts=facts, collected=collected or list(compared), items=items)


def _compared(label: str, value: str, clauses: list[str]) -> list[object]:
    return [label, units.unit_digest(label, value), label, value, clauses]


def test_merge_environments_writes_a_line_per_class(tmp_path: Path) -> None:
    """Environments of one class that agree give its line; the class where no declared clause holds is the base line.

    A label one environment that passed the item did not compare is conditional.
    """
    declared = ["python>=3.14"]
    environments = [
        _observations(PY311, {"t.py::test_a": [_compared("m/a.txt", "old\n", declared)]}),
        _observations(
            PY314, {"t.py::test_a": [_compared("m/a.txt", "new\n", declared), _compared("m/b.txt", "b\n", [])]}
        ),
        _observations({**PY314, "platform": "darwin"}, {"t.py::test_a": [_compared("m/a.txt", "new\n", declared)]}),
    ]
    merged = units.merge_environments(environments, tmp_path, ["py311", "py314", "py314-mac"])
    assert merged == {
        "t.py::test_a": [
            units.Desired("m/a.txt", False, (), "old\n", units.unit_digest("m/a.txt", "old\n")),
            units.Desired("m/a.txt", False, ("python>=3.14",), "new\n", units.unit_digest("m/a.txt", "new\n")),
            units.Desired("m/b.txt", True, (), "b\n", units.unit_digest("m/b.txt", "b\n")),
        ]
    }


@pytest.mark.parametrize(
    ("first", "second", "message"),
    [
        pytest.param(
            ("old\n", ["python>=3.14"]),
            ("new\n", ["python>=3.14"]),
            "environments py311 and py311-win are in the same class for m/a.txt of t.py::test_a but stored different "
            "outputs; they differ in platform (linux vs win32): name the fact the output depends on with varies_with=",
            id="same-class",
        ),
        pytest.param(
            ("old\n", []),
            ("old\n", ["platform==win32"]),
            "t.py::test_a m/a.txt: py311 declares nothing and py311-win declares platform==win32; they ran different "
            "test code: observe every environment again",
            id="declarations",
        ),
    ],
)
def test_merge_environments_refuses_an_unexplained_difference(
    tmp_path: Path, first: tuple[str, list[str]], second: tuple[str, list[str]], message: str
) -> None:
    """Only a declared fact explains a difference: one class with two outputs, or two declarations, refuse a merge."""
    environments = [
        _observations(PY311, {"t.py::test_a": [_compared("m/a.txt", *first)]}),
        _observations(WINDOWS, {"t.py::test_a": [_compared("m/a.txt", *second)]}),
    ]
    with pytest.raises(ValueError, match=r"\Aenvironments|declares") as refused:
        units.merge_environments(environments, tmp_path, ["py311", "py311-win"])
    assert str(refused.value) == message


def _value_payload(facts: dict[str, str], value: str, clauses: list[str], label: str = "m/a.txt") -> units.Payload:
    return units.Payload(
        facts=facts,
        item="t.py::test_a",
        label=label,
        digest=units.unit_digest(label, value),
        value=value,
        clauses=clauses,
    )


def test_apply_payloads_write_the_line_of_their_class() -> None:
    """A value payload writes or replaces its class's line and drops lines of clauses the comparison no longer declares.

    One of this environment's class raises; stale and missing payloads mark the lines their lane reads conditional,
    and a stale one drops an item that exists nowhere.
    """
    base = [units.Desired("m/a.txt"), units.Desired("m/a.txt", predicate=("black<24",))]
    windows = _value_payload(WINDOWS, "w\n", ["platform==win32"])
    added = units.apply_payloads(base, [windows], PY311, exists=True)
    assert added == [
        units.Desired("m/a.txt"),
        units.Desired("m/a.txt", False, ("platform==win32",), "w\n", windows["digest"]),
    ]
    again = units.apply_payloads(added, [_value_payload(WINDOWS, "v\n", ["platform==win32"])], PY311, exists=True)
    assert [(want.predicate, want.value) for want in again] == [((), units.KEEP), (("platform==win32",), "v\n")]
    with pytest.raises(ValueError, match="this environment's class"):
        units.apply_payloads(base, [_value_payload(PY311, "x\n", ["platform==win32"])], PY311, exists=True)
    new = units.apply_payloads([], [windows], PY311, exists=False)
    assert [(want.predicate, want.conditional) for want in new] == [(("platform==win32",), True)]
    stale = units.Payload(facts=WINDOWS, item="t.py::test_a", stale=True)
    assert units.apply_payloads(added, [stale], PY311, exists=True) == [
        units.Desired("m/a.txt", conditional=True),
        replace(added[1], conditional=True),
    ]
    assert units.apply_payloads(added, [stale], PY311, exists=False) == []
    missing = units.Payload(facts=PY311, item="t.py::test_a", label="m/a.txt", missing=True)
    assert units.apply_payloads(added, [missing], WINDOWS, exists=True) == [
        units.Desired("m/a.txt", conditional=True),
        added[1],
    ]


@pytest.mark.parametrize(
    ("clauses", "facts", "local", "wanted"),
    [
        pytest.param(
            ["formatter==builtin"],
            BLACK22,
            PY311,
            [((), "y\n"), (("formatter==builtin",), units.KEEP)],
            id="replacing-the-line-it-reads",
        ),
        pytest.param(
            ["black<24", "platform==win32"],
            WINDOWS,
            {**BLACK22, "platform": "win32"},
            [((), units.KEEP), (("platform==win32",), "y\n"), (("black<24", "platform==win32"), units.KEEP)],
            id="adding-a-line-it-would-read",
        ),
        pytest.param(
            ["black<24", "platform==win32"],
            WINDOWS,
            BLACK22,
            [((), units.KEEP), (("platform==win32",), "y\n"), (("black<24", "platform==win32"), units.KEEP)],
            id="adding-a-line-another-class-would-read",
        ),
        pytest.param(
            ["black<24", "platform==win32"],
            PY311,
            WINDOWS,
            [((), "y\n"), (("black<24",), units.KEEP), (("platform==win32",), units.KEEP)],
            id="replacing-the-line-other-classes-read",
        ),
    ],
)
def test_apply_payloads_keep_what_this_class_reads(
    clauses: list[str],
    facts: dict[str, str],
    local: dict[str, str],
    wanted: list[tuple[tuple[str, ...], object]],
) -> None:
    """A payload that would change what a class it does not come from reads leaves that class its line.

    That holds for this environment's class and every other one: the kept line has the contents and storage the
    class read, under the class's own clauses.
    """
    current = units.RefLine("test_a", "", "m/a.txt", storage="m/shared.txt")
    applied = units.apply_payloads(
        [units.Desired("m/a.txt", current=current)], [_value_payload(facts, "y\n", clauses)], local, exists=True
    )
    assert [(want.predicate, want.value) for want in applied] == wanted
    assert all(want.current is current for want in applied if want.value is units.KEEP)


DOMAIN = {
    "python": ["3.11", "3.12", "3.14"],
    "formatter": ["builtin", "external"],
    "black": ["", "22.1.0", "24.1.0", "24.3.0", "26.1.0"],
    "platform": ["linux", "darwin", "win32"],
    "pydantic": ["2", "2.0.3", "2.4.2", "2.5.0", "2.14.1"],
}
"""Fact values on every side of the clauses the exhaustive resolver test declares."""
ANY_PLATFORM = "platform==darwin|platform==linux|platform==win32"


def test_apply_payloads_refuse_an_output_a_class_never_recorded() -> None:
    """A batch that would give a class that read no output another class's output is refused: no line can keep none."""
    start = [units.Desired("m/a.txt", predicate=("platform==win32",))]
    payload = _value_payload(PY311, "y\n", ["black<24", "platform==win32"])
    with pytest.raises(ValueError, match="no output") as refused:
        units.apply_payloads(start, [payload], WINDOWS, exists=True)
    assert str(refused.value) == (
        "t.py::test_a m/a.txt: these payloads would give the class black<24, which records no output of its own, the "
        "output of another class; apply them with a payload of that class, or run the test there with "
        "--inline-snapshot=fix"
    )


@pytest.mark.parametrize(
    ("declared", "classes"),
    [
        pytest.param(
            ("black<24", "platform==win32"),
            [(), ("black<24",), ("platform==win32",), ("black<24", "platform==win32")],
            id="independent",
        ),
        pytest.param(("python<3.12", "python>=3.12"), [("python<3.12",), ("python>=3.12",)], id="exclusive"),
        pytest.param(("black<24", "black<24.3"), [(), ("black<24.3",), ("black<24", "black<24.3")], id="nested"),
        pytest.param(
            ("formatter==builtin", ANY_PLATFORM),
            [(ANY_PLATFORM,), ("formatter==builtin", ANY_PLATFORM)],
            id="one-always-holds",
        ),
        pytest.param(
            ("pydantic==2.0", "pydantic<2.5"), [(), ("pydantic<2.5",), ("pydantic<2.5", "pydantic==2.0")], id="series"
        ),
    ],
)
def test_apply_payloads_keep_what_every_other_class_reads(
    declared: tuple[str, ...], classes: list[tuple[str, ...]]
) -> None:
    """Only the classes a batch's payloads come from change what they read, whatever the records and the order.

    The records of a label are every choice of no line, output a or output b for each set of the declared clauses;
    a batch is value payloads of any classes, each with a new output or a, in every order, applied in an environment
    of a class none comes from. Every environment of another class reads the output it read before (one digest, or
    none when its lines lack or disagree), or the batch is refused because one that read none would read another's.
    The classes the resolver checks (`declared_classes`) are the ones environments have.
    """
    named = [fact for fact in DOMAIN if any(fact in clause for clause in declared)]
    environments = [PY311 | dict(zip(named, values, strict=True)) for values in product(*(DOMAIN[f] for f in named))]
    witnesses: dict[tuple[str, ...], dict[str, str]] = {}
    for facts in environments:
        witnesses.setdefault(units.holding_clauses(declared, facts), facts)
    assert units.declared_classes(declared) == classes == sorted(witnesses, key=lambda held: (len(held), held))
    sets = [held for size in range(len(declared) + 1) for held in combinations(sorted(declared), size)]
    batches = [
        dict(zip(sources, values, strict=True))
        for size in range(1, len(classes))
        for sources in combinations(classes, size)
        for values in product(["a\n", "n\n"], repeat=size)
    ]
    failures = [
        f"{contents} {sent}: {failure}"
        for contents in product([None, "a\n", "b\n"], repeat=len(sets))
        for sent in batches
        for failure in _batch_failures(
            list(declared),
            [_line(held, value) for held, value in zip(sets, contents, strict=True) if value is not None],
            sent,
            witnesses,
            environments,
        )
    ]
    assert not failures, failures[:5]


def _line(held: tuple[str, ...], value: str) -> units.Desired:
    return units.Desired("m/a.txt", predicate=held, digest=units.unit_digest("m/a.txt", value))


def _batch_failures(
    declared: list[str],
    start: list[units.Desired],
    sent: dict[tuple[str, ...], str],
    witnesses: dict[tuple[str, ...], dict[str, str]],
    environments: list[dict[str, str]],
) -> list[str]:
    """Return how value payloads from the classes in ``sent`` break the resolver's invariant over ``start``.

    The payloads apply in an environment of a class none comes from, the first of ``witnesses``.
    """
    local = next(facts for held, facts in witnesses.items() if held not in sent)
    payloads = [_value_payload(witnesses[held], value, declared) for held, value in sent.items()]
    applied = _applied(start, payloads, local)
    orders = [
        f"order {order} differs" for order in permutations(payloads) if _applied(start, list(order), local) != applied
    ]
    if isinstance(applied, str):
        written = [want for want in start if want.predicate not in sent] + list(starmap(_line, sent.items()))
        protected = any(
            not _read_output(start, facts) and _read_output(written, facts)
            for held, facts in witnesses.items()
            if held not in sent
        )
        return [*orders, *([] if protected else [f"refused without a class to protect: {applied}"])]
    return orders + [
        f"{facts} reads {_read_output(applied, facts)}"
        for facts in environments
        if _read_output(applied, facts)
        != (
            {units.unit_digest("m/a.txt", sent[held])}
            if (held := units.holding_clauses(declared, facts)) in sent
            else _read_output(start, facts)
        )
    ]


def _applied(
    start: list[units.Desired], payloads: list[units.Payload], local: dict[str, str]
) -> list[units.Desired] | str:
    try:
        return units.apply_payloads(start, payloads, local, exists=True)
    except ValueError as error:
        return str(error)


def _read_output(lines: list[units.Desired], facts: dict[str, str]) -> set[str | None]:
    digests = {want.digest for want in units.applicable_lines(lines, facts)}
    return digests if len(digests) == 1 else set()


@pytest.mark.parametrize(
    ("clauses", "stored", "wanted"),
    [
        pytest.param(
            ["formatter==builtin", "platform==win32"],
            "x\n",
            [
                (("formatter==builtin",), "y\n"),
                (("platform==win32",), units.KEEP),
                (("formatter==builtin", "platform==win32"), units.KEEP),
            ],
            id="a-tie-that-agrees",
        ),
        pytest.param(
            ["formatter==builtin", "platform==win32"],
            "z\n",
            [(("formatter==builtin",), "y\n"), (("platform==win32",), units.KEEP)],
            id="a-tie-that-disagrees",
        ),
    ],
)
def test_apply_payloads_keep_a_tie_this_class_reads(
    clauses: list[str], stored: str, wanted: list[tuple[tuple[str, ...], object]]
) -> None:
    """A payload that breaks a tie this environment's class reads keeps the tie's output when its lines agree.

    The kept line holds the class's own clauses; lines that already disagreed tell no output, so nothing is kept.
    """
    start = [
        units.Desired("m/a.txt", predicate=("formatter==builtin",), digest=units.unit_digest("m/a.txt", "x\n")),
        units.Desired("m/a.txt", predicate=("platform==win32",), digest=units.unit_digest("m/a.txt", stored)),
    ]
    applied = units.apply_payloads(start, [_value_payload(PY311, "y\n", clauses)], WINDOWS, exists=True)
    assert [(want.predicate, want.value) for want in applied] == wanted
    assert all(want.digest == start[0].digest for want in applied if len(want.predicate) == len(clauses))


@pytest.mark.parametrize(
    ("start", "payloads", "local", "exists", "wanted"),
    [
        pytest.param(
            [units.Desired("m/a.txt"), units.Desired("m/a.extra.txt")],
            [
                units.Payload(facts=PY311, item="t.py::test_a", label="m/a.txt", missing=True),
                _value_payload(WINDOWS, "w\n", ["platform==win32"]),
            ],
            BLACK22,
            True,
            [("m/a.txt", (), True), ("m/a.extra.txt", (), False), ("m/a.txt", ("platform==win32",), False)],
            id="missing-and-value",
        ),
        pytest.param(
            [units.Desired("m/a.extra.txt")],
            [
                _value_payload(WINDOWS, "w\n", ["black<24", "platform==win32"]),
                _value_payload(BLACK22, "b\n", ["black<24", "platform==win32"]),
            ],
            {**BLACK22, "platform": "win32"},
            True,
            [("m/a.extra.txt", (), False), ("m/a.txt", ("black<24",), True), ("m/a.txt", ("platform==win32",), True)],
            id="two-classes-this-class-read-none-of",
        ),
        pytest.param(
            [units.Desired("m/a.txt")],
            [
                units.Payload(facts=WINDOWS, item="t.py::test_a", stale=True),
                _value_payload(BLACK22, "b\n", ["black<24"]),
            ],
            PY311,
            False,
            [("m/a.txt", (), True), ("m/a.txt", ("black<24",), False)],
            id="stale-and-value-of-an-item-absent-here",
        ),
    ],
)
def test_apply_payloads_do_not_depend_on_their_order(
    start: list[units.Desired],
    payloads: list[units.Payload],
    local: dict[str, str],
    *,
    exists: bool,
    wanted: list[tuple[str, tuple[str, ...], bool]],
) -> None:
    """What a batch decides comes from the item's lines before the payloads and the whole batch, in either order.

    A missing payload, from a lane that reads the base line and compares nothing, marks the base line conditional and
    not the line of a class it is not in; a line a value payload adds takes its flag from the lines before the batch.
    Lines one payload writes are no read of this environment's class for another payload, so a class that read
    nothing gets no line. A value payload shows the item still runs on its lane, so a stale payload of another lane
    marks lines conditional instead of dropping the item that does not exist here.
    """
    applied = [units.apply_payloads(start, order, local, exists=exists) for order in (payloads, payloads[::-1])]
    assert applied[0] == applied[1]
    assert [(want.label, want.predicate, want.conditional) for want in applied[0]] == wanted


@pytest.mark.parametrize(
    ("payloads", "problems"),
    [
        pytest.param(
            [
                _value_payload(WINDOWS, "w\n", ["platform==win32"]),
                _value_payload({**WINDOWS, "python": "3.14"}, "w\n", ["platform==win32"]),
            ],
            [],
            id="one-class-agrees",
        ),
        pytest.param(
            [
                _value_payload(WINDOWS, "w\n", ["platform==win32"]),
                _value_payload({**WINDOWS, "python": "3.14"}, "v\n", ["platform==win32"]),
            ],
            [
                (
                    "two lanes of one class sent different outputs for m/a.txt of t.py::test_a; they differ in python "
                    "(3.11 vs 3.14): name the fact the output depends on with varies_with="
                )
            ],
            id="one-class-differs",
        ),
        pytest.param(
            [_value_payload(WINDOWS, "w\n", ["platform==win32"]), _value_payload(BLACK22, "b\n", ["black<24"])],
            [f"t.py::test_a m/a.txt: payloads declare platform==win32 and black<24; {DIFFERENT_CODE}"],
            id="declarations",
        ),
        pytest.param(
            [units.Payload(facts=WINDOWS, item="t.py::test_a", stale=True), _value_payload(WINDOWS, "w\n", [])],
            [],
            id="stale",
        ),
    ],
)
def test_conflicting_payloads(payloads: list[units.Payload], problems: list[str]) -> None:
    """Payloads of one apply must agree: one declaration per label, one output per class."""
    assert units.conflicting_payloads(payloads) == problems


@pytest.mark.parametrize(
    ("contents", "kept", "optional"),
    [
        pytest.param({(): "x\n", ("black<24",): "x\n"}, [()], (), id="equal-to-base"),
        pytest.param({(): "x\n", ("black<24",): "y\n"}, [(), ("black<24",)], (), id="different"),
        pytest.param({("black<24",): "y\n"}, [("black<24",)], (), id="no-base"),
        pytest.param(
            {(): "x\n", ("black<24",): "x\n", ("platform==win32",): "y\n"},
            [(), ("black<24",), ("platform==win32",)],
            (),
            id="keeps-an-unrecorded-class-ambiguous",
        ),
        pytest.param(
            {(): "x\n", ("black<24",): "y\n", ("black<24", "platform==win32"): "y\n"},
            [(), ("black<24",)],
            (),
            id="equal-to-a-broader-override",
        ),
        pytest.param(
            {(): "x\n", ("platform==win32",): "x\n"},
            [(), ("platform==win32",)],
            ((),),
            id="keeps-a-comparison-the-base-makes-optional",
        ),
        pytest.param(
            {(): "x\n", ("platform==win32",): "x\n"}, [()], (("platform==win32",),), id="optional-under-a-required-base"
        ),
    ],
)
def test_collapse_drops_overrides_no_class_needs(
    tmp_path: Path,
    contents: dict[tuple[str, ...], str],
    kept: list[tuple[str, ...]],
    optional: tuple[tuple[str, ...], ...],
) -> None:
    """An override goes only when every class of the label's clauses compares the same contents without it.

    Every class must also compare the label exactly where it had to: a class compares it when one of its lines is not
    conditional (``optional`` lists the conditional ones).
    """
    sidecar = tmp_path / "test_m.refs"
    storages = {predicate: f"m/a@{index}.txt" for index, predicate in enumerate(contents)}
    for predicate, text in contents.items():
        (tmp_path / storages[predicate]).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / storages[predicate]).write_text(text, encoding="utf-8")
    lines = [
        units.RefLine("test_a", "", "m/a.txt", predicate in optional, predicate, storages[predicate])
        for predicate in contents
    ]
    updates = {
        sidecar: {
            ("test_a", ""): [
                units.Desired("m/a.txt", line.conditional, predicate, current=line)
                for predicate, line in zip(contents, lines, strict=True)
            ]
        }
    }
    plan = units.resolve({sidecar: lines}, updates, tmp_path)
    assert [
        line.predicate for line in units.parse_refs(plan.sidecars.get(sidecar, units.format_refs(lines)))[0]
    ] == kept


GENERATION_TESTS = """
from pathlib import Path

from datamodel_code_generator import InputFileType
from tests.main.conftest import run_generate_and_assert, run_generate_file_and_assert, run_main_and_assert

SCHEMA = Path(__file__).parent / "schema.json"
ARGS = ["--disable-timestamp", "--input-file-type", "jsonschema"]


def test_file(tmp_path):
    run_main_and_assert(input_path=SCHEMA, output_path=tmp_path / "model.py", extra_args=ARGS)
    run_main_and_assert(input_path=SCHEMA, output_path=tmp_path / "model.py", extra_args=[*ARGS, "--class-name", "B"])


def test_directory(tmp_path):
    run_main_and_assert(
        input_path=MODULAR, output_path=tmp_path / "out", extra_args=["--disable-timestamp"], transform=str.upper
    )


def test_unwritten(tmp_path):
    run_main_and_assert(input_path=SCHEMA, output_path=tmp_path / "unwritten.py", extra_args=["--generate-prompt"])


def test_stdout():
    run_main_and_assert(input_path=SCHEMA, extra_args=ARGS)


def test_stdout_capsys(capsys):
    run_main_and_assert(input_path=SCHEMA, extra_args=ARGS, capsys=capsys)


def test_generate():
    run_generate_and_assert(input_=SCHEMA, input_file_type=InputFileType.JsonSchema, disable_timestamp=True)


def test_generate_twice():
    options = {"input_file_type": InputFileType.JsonSchema, "disable_timestamp": True}
    run_generate_and_assert(input_=SCHEMA, **options)
    run_generate_and_assert(input_=SCHEMA, class_name="B", **options)


def test_stdout_twice(capsys):
    run_main_and_assert(input_path=SCHEMA, extra_args=ARGS, capsys=capsys)
    run_main_and_assert(input_path=SCHEMA, extra_args=[*ARGS, "--class-name", "B"], capsys=capsys)


def test_generate_file(tmp_path):
    run_generate_file_and_assert(
        input_path=SCHEMA,
        output_path=tmp_path / "m.py",
        input_file_type=InputFileType.JsonSchema,
        disable_timestamp=True,
    )
"""


def test_ledger_generation_helpers_name_outputs(ledger: LedgerProject) -> None:
    """Generation helpers compare the output under the test's name, numbering later ones."""
    ledger.write("schema.json", '{"title": "A", "type": "object", "properties": {"x": {"type": "string"}}}')
    modular = Path(__file__).parent / "data" / "openapi" / "modular.yaml"
    ledger.write("test_main.py", GENERATION_TESTS.replace("SCHEMA = ", f"MODULAR = Path({str(modular)!r})\nSCHEMA = "))
    first = ledger.run("suite", "--inline-snapshot=fix")
    first.assert_outcomes(passed=9)
    files = ledger.files()
    assert sorted(name for name in files if not name.startswith("main/directory/")) == [
        "main/file.2.py",
        "main/file.py",
        "main/generate.py",
        "main/generate_twice.2.py",
        "main/stdout.stdout.txt",
        "main/stdout_twice.2.stdout.txt",
    ]
    refs = ledger.refs("test_main")
    assert "[test_file]\n\tmain/file.2.py\n\tmain/file.py\n[" in refs
    assert "[test_generate]\n\tmain/generate.py\n[" in refs
    assert "[test_generate_file]\n\tmain/generate_file.py\t= main/file.py\n" in refs
    assert "[test_generate_twice]\n\tmain/generate_twice.2.py\n\tmain/generate_twice.py\t= main/generate.py\n" in refs
    assert "[test_stdout_capsys]\n\tmain/stdout_capsys.stdout.txt\t= main/stdout.stdout.txt\n" in refs
    assert "\tmain/stdout_twice.2.stdout.txt\n\tmain/stdout_twice.stdout.txt\t= main/stdout.stdout.txt\n" in refs
    assert "test_unwritten" not in refs
    assert "CLASS PET(BASEMODEL)" in files["main/directory/models.py"]
    ledger.run("suite", "--inline-snapshot=disable").assert_outcomes(passed=9)


NAMED_OUTPUT_TESTS = """
from pathlib import Path

from datamodel_code_generator import Error, InputFileType
from tests.conftest import (
    MockHttpxResponse,
    assert_directory_content,
    assert_exact_directory_content,
    assert_generated_modules_output,
    assert_output,
    assert_parser_modules,
    assert_parser_results,
)
from tests.main.conftest import (
    run_generate_and_assert,
    run_generate_file_and_assert,
    run_main_and_assert,
    run_main_url_and_assert,
    run_main_with_args,
)

SCHEMA = Path(__file__).parent / "schema.json"
ARGS = ["--disable-timestamp", "--input-file-type", "jsonschema"]
OPTIONS = {"input_file_type": InputFileType.JsonSchema, "disable_timestamp": True}
MODULES = {("pkg", "__init__.py"): "", ("pkg", "a.py"): "A = 1\\n", ("README.md",): "# pkg\\n"}
MISSING = '{"type": "object", "properties": {"a": {"$ref": "#/definitions/missing"}}}'


def test_runs(tmp_path):
    run_main_and_assert(input_path=SCHEMA, output_path=tmp_path / "a.py", extra_args=ARGS, name="model")
    run_generate_file_and_assert(input_path=SCHEMA, output_path=tmp_path / "b.py", name="model", **OPTIONS)
    run_generate_and_assert(input_=SCHEMA, name="returned", **OPTIONS)


def test_runs_differ(tmp_path):
    run_main_and_assert(input_path=SCHEMA, output_path=tmp_path / "a.py", extra_args=ARGS, name="model")
    run_main_and_assert(
        input_path=SCHEMA, output_path=tmp_path / "b.py", extra_args=[*ARGS, "--class-name", "B"], name="model"
    )


def test_error():
    run_generate_and_assert(input_=MISSING, expected_error=Error, strict_refs=True, **OPTIONS)


def test_url(mock_httpx_get, tmp_path):
    mock_httpx_get(*(MockHttpxResponse("https://example.com/schema.json", SCHEMA) for _ in range(2)))
    run_main_url_and_assert(
        url="https://example.com/schema.json",
        output_path=tmp_path / "m.py",
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp"],
    )
    run_main_url_and_assert(
        url="https://example.com/schema.json",
        output_path=tmp_path / "n.py",
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp", "--class-name", "B"],
        name="renamed",
    )


def test_stdout_beside_file(tmp_path, capsys):
    run_main_and_assert(
        input_path=SCHEMA, output_path=tmp_path / "m.py", extra_args=ARGS, capsys=capsys, derived_stdout=True
    )


def test_stdout_suffix(capsys):
    run_main_and_assert(input_path=SCHEMA, extra_args=ARGS, stdout_suffix=".py")
    run_main_and_assert(input_path=SCHEMA, extra_args=ARGS, capsys=capsys, stdout_suffix=".py", name="captured")
    run_main_with_args(["--input", str(SCHEMA), *ARGS], capsys=capsys, derived_stdout=True, stdout_suffix=".py")


def test_suffix():
    assert_output("A = 1\\n", suffix=".py")
    assert_output({"b": [1, "x"]}, name="value", suffix=".json")


def test_trees(tmp_path):
    for name, text in {"a.py": "A = 1\\n", "notes.txt": "skip\\n"}.items():
        (tmp_path / name).write_text(text)
    assert_directory_content(tmp_path)
    assert_exact_directory_content(tmp_path, pattern="*.txt", name="notes")
    assert_generated_modules_output(MODULES, pattern="*", name="whole")
    assert_parser_modules(MODULES, name="modules")
    assert_parser_results({"pkg/a.py": "A = 1\\n", "README.md": "# pkg\\n"}, name="results")
"""


def test_ledger_helpers_store_named_outputs_without_paths(ledger: LedgerProject) -> None:
    """Helpers store outputs under ``name``, ``suffix`` and stdout roles of their own.

    Two runs under one name compare one stored output and must be equal; an expected error without a match pattern
    stores its text, and a tree helper without a directory stores the files its pattern selects as the test's tree.
    """
    ledger.write("schema.json", '{"title": "A", "type": "object", "properties": {"x": {"type": "string"}}}')
    ledger.write("test_named.py", NAMED_OUTPUT_TESTS)
    first = ledger.run("suite", "--inline-snapshot=fix")
    first.assert_outcomes(passed=7, failed=1)
    assert "test_runs_differ compares two different outputs against named/runs_differ.model.py" in first.stdout.str()
    files = ledger.files()
    assert files["named/error.txt"] == "Unresolved local $ref targets:\n- <input>: #/definitions/missing\n"
    assert files["named/suffix.py"] == "A = 1\n"
    assert files["named/suffix.value.json"] == '{\n  "b": [\n    1,\n    "x"\n  ]\n}'
    assert not files["named/stdout_beside_file.stdout.txt"]
    assert "class B(BaseModel)" in files["named/url.renamed.py"]
    assert {name: text for name, text in files.items() if name.startswith("named/trees")} == {
        "named/trees.modules/pkg/__init__.py": "",
        "named/trees.modules/pkg/a.py": "A = 1\n",
        "named/trees.notes/notes.txt": "skip\n",
        "named/trees.results/pkg/a.py": "A = 1\n",
        "named/trees.whole/README.md": "# pkg\n",
        "named/trees.whole/pkg/__init__.py": "",
        "named/trees.whole/pkg/a.py": "A = 1\n",
        "named/trees/a.py": "A = 1\n",
    }
    refs = ledger.refs("test_named")
    assert "[test_runs]\n\tnamed/runs.model.py\n\tnamed/runs.returned.py\n" in refs
    assert (
        "[test_stdout_beside_file]\n\tnamed/stdout_beside_file.py\t= named/runs.model.py\n"
        "\tnamed/stdout_beside_file.stdout.txt\n"
    ) in refs
    assert (
        "[test_stdout_suffix]\n\tnamed/stdout_suffix.2.stdout.py\t= named/runs.model.py\n"
        "\tnamed/stdout_suffix.captured.stdout.py\t= named/runs.model.py\n"
        "\tnamed/stdout_suffix.stdout.py\t= named/runs.model.py\n"
    ) in refs
    assert (
        "[test_trees]\n\tnamed/trees.modules/\n\tnamed/trees.notes/\n\tnamed/trees.results/\n\tnamed/trees.whole/\n"
        "\tnamed/trees/\n"
    ) in refs
    assert "[test_url]\n\tnamed/url.py\n\tnamed/url.renamed.py\n" in refs
    again = ledger.run("suite", "--inline-snapshot=disable", "--deselect", "suite/test_named.py::test_runs_differ")
    again.assert_outcomes(passed=7)


KEPT_MODULE_TESTS = """
from tests.test_conftest_helpers import kept_modules, ledger


def test_import_in_a_run(ledger):
    ledger.write("test_m.py", "import ledger_kept\\n\\n\\ndef test_a():\\n    pass\\n")
    ledger.run("suite").assert_outcomes(passed=1)


def test_import_after_the_run():
    import ledger_kept
"""


def test_ledger_runs_keep_the_modules_they_import(
    ledger: LedgerProject, kept_modules: dict[str, ModuleType], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A module a ledger run imports runs once: a later test of the process imports the same module, not a copy."""
    (tmp_path / "ledger_kept.py").write_text(
        "from pathlib import Path\n\n"
        "with (Path(__file__).parent / 'runs.txt').open('a', encoding='utf-8') as runs:\n"
        "    runs.write('run\\n')\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(tmp_path)
    ledger.write("test_keep.py", KEPT_MODULE_TESTS)
    try:
        ledger.run("-p", "pytester", "suite").assert_outcomes(passed=2)
        assert (tmp_path / "runs.txt").read_text(encoding="utf-8") == "run\n"
    finally:  # the kept module goes away even when the run fails, so it leaks into no later test
        kept_modules.pop("ledger_kept", None)
        sys.modules.pop("ledger_kept", None)


def test_ledger_observe_ignores_failures(ledger: LedgerProject, tmp_path: Path) -> None:
    """Observations of failing tests record nothing for them."""
    ledger.write(
        "test_m.py",
        "from tests.conftest import assert_output\n\n\n"
        "def test_a():\n    assert_output('x\\n')\n    raise ValueError\n",
    )
    ledger.run(f"--expected-observe={tmp_path / 'env'}", "suite").assert_outcomes(failed=1)
    apply_file = tmp_path / "apply.json"
    apply_file.write_text(json.dumps({"observations": [str(tmp_path / "env")]}), encoding="utf-8")
    ledger.run(f"--expected-apply={apply_file}")
    assert not ledger.refs()


def test_ledger_merges_and_moves_shared_units(ledger: LedgerProject) -> None:
    """A changed copy equal to another unit uses that unit; a unit left to one label moves to that label's path."""
    _shared(ledger)
    ledger.store("n/other.txt", "new\n")
    ledger.write(
        "test_n.py",
        """
        from tests.conftest import assert_output

        SAME = "old\\n"


        def test_other():
            assert_output("new\\n")


        def test_same():
            assert_output(SAME)
        """,
    )
    ledger.run("suite").assert_outcomes(passed=5)
    assert "[test_same]\n\tn/same.txt\t= m/y[a].txt\n" in ledger.refs("test_n")
    source = (ledger.suite / "test_n.py").read_text(encoding="utf-8").replace('SAME = "old\\n"', 'SAME = "new\\n"')
    ledger.write("test_m.py", "def test_none():\n    pass\n")
    ledger.write("test_n.py", source)
    merged = ledger.run("suite", "--inline-snapshot=fix")
    assert "expected: test_same now has the same output as n/other.txt; it uses that file" in merged.stdout.str()
    assert "[test_same]\n\tn/same.txt\t= n/other.txt\n" in ledger.refs("test_n")
    assert "m/y[a].txt" not in ledger.files()
    without_other = source.replace('def test_other():\n    assert_output("new\\n")\n', "")
    ledger.store("n/same.txt", "orphan\n")
    ledger.write("test_n.py", without_other)
    ledger.run("suite").assert_outcomes(passed=2)
    assert "[test_same]\n\tn/same.txt\t= n/other.txt\n" in ledger.refs("test_n")
    (ledger.expected / "n" / "same.txt").unlink()
    ledger.write("test_n.py", without_other + "\n\ndef test_more():\n    assert_output('more\\n')\n")
    ledger.run("suite").assert_outcomes(passed=3)
    assert "[test_same]\n\tn/same.txt\n" in ledger.refs("test_n")
    assert ledger.files()["n/same.txt"] == "new\n"
    assert "n/other.txt" not in ledger.files()


def test_fix_expected_from_ci_and_all_environments(
    ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Payloads are collected from a pull request's failed runs, and observations from each lane's environment.

    gh and tox are external tools: the fake answers gh's queries with a CI log and creates tox environments whose
    Python is this one; pytest itself runs for real.
    """
    import subprocess

    from scripts import fix_expected

    ledger.write("test_m.py", NEW_VARYING_TEST)
    failure = ledger.run("suite", env={"CI": "true", "GITHUB_ACTIONS": "true"}).stdout.str()
    log = f"dcg-expected-fix: {_foreign(fix_expected.payloads_in(failure)[0])}\n"
    in_progress = "run 9 is still in progress; logs will be available when it is complete"
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).parents[1]))
    real_run = subprocess.run
    commands: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        commands.append(list(command))
        result: tuple[int, str] | None = None
        match command:
            case [_, "pr", "view", *_]:
                result = (0, "abc123\n")
            case [_, "run", "list", *_]:
                result = (
                    0,
                    json.dumps([{"databaseId": 7, "conclusion": "failure"}, {"databaseId": 8, "conclusion": "ok"}]),
                )
            case [_, "run", "view", "9", "--log-failed"]:
                return subprocess.CompletedProcess(command, 1, stdout="", stderr=f"{in_progress}\n")
            case [_, "run", "view", run_id, "--log-failed"]:
                result = (0, log if run_id == "7" else "no payloads here\n")
            case ["tox", "run", "-q", "-e", environment, "--notest"]:
                result = (int(environment == "pydantic212"), "")
            case ["tox", "run", "-e", _]:
                addopts = str(kwargs["env"]["PYTEST_ADDOPTS"])  # type: ignore[index]
                command = [sys.executable, "-m", "pytest", *addopts.split(), "suite"]
            case _:
                command = [sys.executable, *command[1:]]
        if result is None:
            return real_run(command, **kwargs)
        return subprocess.CompletedProcess(command, result[0], stdout=result[1])

    tox_command = fix_expected.tox_command
    monkeypatch.setattr(fix_expected.subprocess, "run", fake_run)
    monkeypatch.setattr(fix_expected, "tox_command", lambda: ["tox"])
    root = ["--root", str(ledger.pytester.path)]
    assert fix_expected.main([*root, "--from-ci", "#42"]) == 0
    assert ledger.refs() == HEADER + "[test_new]\n\tm/new.txt\t@formatter==builtin\n"
    assert any(command[1:4] == ["run", "view", "7"] for command in commands)
    assert fix_expected.main([*root, "--from-ci", "99"]) == 1
    assert "No dcg-expected-fix payloads to apply." in capsys.readouterr().out
    assert fix_expected.main([*root, "--from-ci", "9"]) == 2
    assert capsys.readouterr().out == (
        f"gh could not read the failed-job logs of 9: {in_progress}\n"
        "If the run is still in progress, wait for it to finish and run this command again, or paste the "
        "dcg-expected-fix: lines of its log into: python scripts/fix_expected.py --apply '<payload>' ...\n"
    )
    assert ledger.refs() == HEADER + "[test_new]\n\tm/new.txt\t@formatter==builtin\n"
    output = ledger.pytester.path / "observed"
    environments = ["--environment", "py314", "--environment", "pydantic214", "--environment", "pydantic212"]
    assert (
        fix_expected.main([
            *root,
            "--all-environments",
            *environments,
            "--observe-only",
            "--output",
            str(output),
            "--workers",
            "0",
            "suite",
        ])
        == 0
    )
    assert "pydantic212: tox could not create pydantic212; skipped" in capsys.readouterr().out
    assert sorted(path.name for path in output.iterdir()) == ["py314", "pydantic214"]
    lane = ["--environment", "pydantic214", "--observe-only", "--output", str(output / "lane")]
    assert fix_expected.main([*root, "--all-environments", *lane]) == 0
    assert list((output / "lane" / "pydantic214").glob("observed-*.jsonl"))
    (ledger.suite / "test_m.refs").unlink()
    assert fix_expected.main([*root, "--observations", str(output / "py314")]) == 0
    assert ledger.refs() == HEADER + "[test_new]\n\tm/new.txt\t@formatter==builtin\n"
    (ledger.suite / "test_m.refs").unlink()
    assert (
        fix_expected.main([
            *root,
            "--all-environments",
            "--environment",
            "py314",
            "--output",
            str(output),
            "--workers",
            "0",
            "suite",
        ])
        == 0
    )
    assert ledger.refs() == HEADER + "[test_new]\n\tm/new.txt\t@formatter==builtin\n"
    monkeypatch.setattr(fix_expected.shutil, "which", lambda name: f"/bin/{name}" if name == "tox" else None)
    assert tox_command() == ["/bin/tox"]
    monkeypatch.setattr(fix_expected.shutil, "which", lambda _name: None)
    assert tox_command()[:3] == ["uvx", "--from", "tox>=4.32"]


def test_fix_expected_drops_tests_no_environment_collects(
    ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run over every environment drops the lines of tests none collects; ``--drop-uncollected`` does only that.

    tox is an external tool: the fake creates environments whose Python is this one, and pytest runs for real.
    """
    import subprocess

    from scripts import fix_expected

    ledger.write("test_m.py", UNCOLLECTED_TESTS)
    ledger.run("suite").assert_outcomes(passed=1)
    recorded = ledger.refs()
    gone = [
        units.RefLine("test_case", "gone", f"m/gone@{python}.txt", conditional=True) for python in ("py310", "py314")
    ]

    def record_gone() -> None:
        for line in gone:
            ledger.store(line.label, "gone\n")
        lines = [*units.parse_refs(recorded)[0], *gone]
        (ledger.suite / "test_m.refs").write_text(units.format_refs(lines), encoding="utf-8")

    real_run = subprocess.run

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if command[:2] == ["tox", "run"]:
            return subprocess.CompletedProcess(command, 0, stdout="")
        return real_run([sys.executable, *command[1:]], **kwargs)

    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).parents[1]))
    monkeypatch.setattr(fix_expected.subprocess, "run", fake_run)
    monkeypatch.setattr(fix_expected, "tox_command", lambda: ["tox"])
    monkeypatch.setattr(fix_expected, "ENVIRONMENTS", {"py314": fix_expected.ENVIRONMENTS["py314"]})
    root, output = ["--root", str(ledger.pytester.path)], ledger.pytester.path / "observed"
    record_gone()
    assert fix_expected.main([*root, "--all-environments", "--workers", "0", "suite"]) == 0
    assert (ledger.refs(), sorted(ledger.files())) == (recorded, ["m/case[kept].txt"])
    record_gone()
    observe = ["--all-environments", "--observe-only", "--output", str(output), "--workers", "0", "suite"]
    assert fix_expected.main([*root, *observe]) == 0
    assert fix_expected.main([*root, "--drop-uncollected", str(output / "py314")]) == 0
    assert (ledger.refs(), sorted(ledger.files())) == (recorded, ["m/case[kept].txt"])


ONE_TEST = "from tests.conftest import assert_output\n\nOUT = 'x\\n'\n\n\ndef test_a():\n    assert_output(OUT)\n"
GITHUB = {"CI": "true", "GITHUB_ACTIONS": "true", "GITHUB_RUN_ID": "7"}
LANE = {
    "python": "3.10",
    "formatter": "external",
    "black": "22.1.0",
    "isort": "5.13.2",
    "platform": "linux",
    "pydantic": "2.14.1",
    "heki": "",
    "httpx2": "",
}


def _fix_expected(ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch, *arguments: str) -> int:
    """Run scripts/fix_expected.py in the project, the way a contributor pastes it."""
    from scripts import fix_expected

    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).parents[1]))
    return fix_expected.main(["--root", str(ledger.pytester.path), *arguments])


def _message(output: str, start: str) -> list[str]:
    """Return the lines of the first failure message that starts with ``start``, up to its payload line."""
    lines = output.splitlines()
    first = next(index for index, line in enumerate(lines) if line.startswith(start))
    return lines[first : next(index for index in range(first, len(lines)) if lines[index].startswith("dcg-"))]


@pytest.mark.parametrize(
    ("args", "env", "flags"),
    [
        pytest.param(("--inline-snapshot=create",), GITHUB, "create", id="create"),
        pytest.param(("--inline-snapshot=fix",), GITHUB, "fix", id="fix"),
        pytest.param((), {**GITHUB, units.SNAPSHOT_FLAGS_ENV: "short-report,create"}, "create", id="env-create"),
    ],
)
def test_ledger_ci_refuses_update_flags(
    ledger: LedgerProject, args: tuple[str, ...], env: dict[str, str], flags: str
) -> None:
    """CI neither creates nor fixes expected output or inline snapshots: a run that asks to is a usage error."""
    ledger.write(
        "test_m.py",
        """
        from inline_snapshot import snapshot

        from tests.conftest import assert_output


        def test_a():
            assert_output("x\\n")


        def test_snapshot():
            assert 1 == snapshot(2)
        """,
    )
    source = (ledger.suite / "test_m.py").read_text(encoding="utf-8")
    result = ledger.run("suite", *args, env=env)
    assert (result.ret, result.stderr.str().strip()) == (
        pytest.ExitCode.USAGE_ERROR,
        (
            f"ERROR: CI is set: the inline-snapshot flags {flags} write expected output, which CI never does. "
            "Run it on your machine."
        ),
    )
    assert (ledger.files(), ledger.refs()) == ({}, "")
    assert (ledger.suite / "test_m.py").read_text(encoding="utf-8") == source
    assert shared_conftest._ci_environment() == shared_conftest.CiEnvironment(None, False, None)


_DEFAULT_FLAGS = ("short-report", "create")
_ALL_UPDATES = sorted(units.SNAPSHOT_UPDATE_FLAGS)
_LOCAL = (["create", "short-report"], None, None, True, ["create"], False)


@pytest.mark.parametrize(
    ("option", "environ", "xdist", "expected"),
    [
        pytest.param(None, {}, False, _LOCAL, id="local"),
        pytest.param("", {}, False, _LOCAL, id="empty-option"),
        pytest.param(",", {}, False, ([], None, None, True, [], False), id="comma-only"),
        pytest.param("fix", {}, False, (["fix"], None, None, True, ["fix"], False), id="local-fix"),
        pytest.param("review", {}, False, (["review"], None, None, True, _ALL_UPDATES, False), id="review"),
        pytest.param("disable", {}, False, (["disable"], None, None, False, [], False), id="disable"),
        pytest.param(
            None, {units.SNAPSHOT_FLAGS_ENV: "report"}, False, (["report"], None, None, True, [], False), id="env-flags"
        ),
        pytest.param(
            "fix",
            {units.SNAPSHOT_FLAGS_ENV: "report"},
            False,
            (["fix"], None, None, True, ["fix"], False),
            id="option-wins",
        ),
        pytest.param(None, {"CI": "true"}, False, (["disable"], "ci", "CI", False, [], True), id="ci"),
        pytest.param(
            None,
            {"BUILD_ID": "1", "GITHUB_ACTIONS": "true"},
            False,
            (["disable"], "ci", "BUILD_ID", False, [], True),
            id="ci-first-variable",
        ),
        pytest.param(
            "disable",
            {"GITHUB_ACTIONS": "true"},
            False,
            (["disable"], None, "GITHUB_ACTIONS", False, [], True),
            id="ci-disable",
        ),
        pytest.param(
            None,
            {"CI": "1", units.SNAPSHOT_FLAGS_ENV: "short-report"},
            False,
            (["short-report"], "ci", "CI", True, [], True),
            id="ci-env-report",
        ),
        pytest.param(None, {"TEAMCITY_VERSION": "1", "PYCHARM_HOSTED": "1"}, False, _LOCAL, id="pycharm"),
        pytest.param(None, {"CI": ""}, False, _LOCAL, id="ci-empty"),
        pytest.param(None, {}, True, (["disable"], "xdist", None, False, [], False), id="xdist"),
        pytest.param("disable", {}, True, (["disable"], None, None, False, [], False), id="xdist-disable"),
        pytest.param(None, {"CI": "1"}, True, (["disable"], "ci", "CI", False, [], False), id="xdist-ci"),
        pytest.param("fix", {"CI": "1"}, False, "CI is set: the inline-snapshot flags fix write", id="ci-fix"),
        pytest.param(
            "create,trim",
            {"CI": "1"},
            True,
            "CI is set: the inline-snapshot flags create,trim write",
            id="xdist-ci-create",
        ),
        pytest.param(
            "review",
            {"GITHUB_ACTIONS": "1"},
            False,
            f"GITHUB_ACTIONS is set: the inline-snapshot flags {','.join(_ALL_UPDATES)} write",
            id="ci-review",
        ),
        pytest.param(
            None,
            {"CI": "1", units.SNAPSHOT_FLAGS_ENV: "update"},
            False,
            "CI is set: the inline-snapshot flags update",
            id="ci-env-update",
        ),
    ],
)
def test_snapshot_mode(
    option: str | None, environ: dict[str, str], xdist: bool, expected: tuple[object, ...] | str
) -> None:
    """The flags, why inline-snapshot is off, the CI variable, what the run may write and whether the flags are written.

    Every flag that writes is refused on CI, wherever it comes from, instead of being dropped.
    """
    if isinstance(expected, str):
        with pytest.raises(units.SnapshotModeError, match=re.escape(expected)):
            units.snapshot_mode(option, environ, _DEFAULT_FLAGS, xdist=xdist)
        return
    mode = units.snapshot_mode(option, environ, _DEFAULT_FLAGS, xdist=xdist)
    assert (
        sorted(mode.flags),
        mode.reason,
        mode.ci_variable,
        mode.active,
        sorted(mode.updates),
        mode.written,
    ) == expected


@pytest.mark.parametrize(
    ("pyproject", "expected"),
    [
        pytest.param(None, ("short-report",), id="no-file"),
        pytest.param("[tool.other]\nx = 1\n", ("short-report",), id="no-section"),
        pytest.param('[tool.inline-snapshot]\ndefault-flags = ["create"]\n', ("create",), id="flags"),
        pytest.param(
            '[tool.inline-snapshot]\ndefault-flags = ["create"]\ndefault-flags-tui = ["create"]\n',
            ("create",),
            id="tui-equal",
        ),
        pytest.param(
            '[tool.inline-snapshot]\ndefault-flags = ["create"]\ndefault-flags-tui = ["create", "review"]\n',
            "default-flags-tui differs from default-flags",
            id="tui-differs",
        ),
    ],
)
def test_inline_snapshot_default_flags(pyproject: str | None, expected: tuple[str, ...] | str) -> None:
    """A missing pyproject has no defaults; a ``default-flags-tui`` that differs is refused."""
    if isinstance(expected, str):
        with pytest.raises(units.SnapshotModeError, match=re.escape(expected)):
            units.inline_snapshot_default_flags(pyproject)
        return
    assert units.inline_snapshot_default_flags(pyproject) == expected


@pytest.mark.parametrize(
    ("root", "cwd", "found"),
    [
        pytest.param("repo", "repo", "repo", id="rootdir-holds-it"),
        pytest.param("repo/tests", "repo", "repo", id="rootdir-below-the-working-directory"),
        pytest.param("repo/tests", "repo/tests", "repo", id="walks-up-from-the-rootdir"),
        pytest.param("repo", "repo/tests", "repo", id="working-directory-below-the-rootdir"),
        pytest.param("repo/tests", "elsewhere", "repo", id="unrelated-working-directory"),
        pytest.param("other", "other", None, id="no-pyproject"),
    ],
)
def test_find_inline_snapshot_pyproject(tmp_path: Path, root: str, cwd: str, found: str | None) -> None:
    """The pyproject is searched up from the working directory if it holds the rootdir, else from the rootdir."""
    for directory in ("repo/tests", "elsewhere", "other"):
        (tmp_path / directory).mkdir(parents=True, exist_ok=True)
    (tmp_path / "repo" / "pyproject.toml").write_text("", encoding="utf-8")
    result = units.find_inline_snapshot_pyproject(tmp_path / root, tmp_path / cwd)
    if found is None:
        assert result is None or tmp_path not in result.parents
    else:
        assert result == tmp_path / found / "pyproject.toml"


def test_ledger_ci_mismatch_leads_with_the_lane_fix(ledger: LedgerProject) -> None:
    """A CI lane's content mismatch names its environment and how to fix it; colour follows --color.

    A test that declares no fact its output varies with compares one output everywhere: the failure says to name the
    deciding fact. One that declares it puts the payload command first, which stores the output for its class.
    """
    ledger.write("test_m.py", ONE_TEST)
    ledger.run("suite").assert_outcomes(passed=1)
    ledger.write("test_m.py", ONE_TEST.replace("OUT = 'x\\n'", "OUT = 'y\\n'"))
    result = ledger.run("suite", "--color=no", env=GITHUB)
    result.assert_outcomes(failed=1)
    output = result.stdout.str()
    facts = shared_conftest._describe_facts(shared_conftest.expected_environment_facts())
    lines = _message(output, "Content mismatch")
    assert lines[:2] == [
        "Content mismatch: suite/test_m.py::test_a expects m/a.txt.",
        f"This environment ({facts}) produces different output than the stored one.",
    ]
    assert lines[2:] == [
        (
            "suite/test_m.py::test_a declares no fact its output varies with, so every environment compares one "
            "output: if it rightly differs here, name the deciding fact with varies_with= (an entry of "
            "tests/capabilities.py) and run the test again."
        ),
        (
            "Or, if the new output is intended everywhere: pytest suite/test_m.py::test_a --inline-snapshot=fix "
            "&& git add -A suite"
        ),
        "Or, to restore the stored file: git checkout HEAD -- suite/data/expected/m/a.txt",
    ]
    assert "-x" in output
    assert "\x1b[" not in output
    assert "\x1b[" in ledger.run("suite", "--color=yes").stdout.str()
    ledger.write("test_m.py", VARYING_TEST.replace("test_new", "test_a"))
    override = "m/a@formatter-eq-builtin.txt"
    ledger.store(override, "z\n")
    (ledger.suite / "test_m.refs").write_text(
        f"{HEADER}[test_a]\n\tm/a.txt\n\tm/a.txt\t@formatter==builtin\t= {override}\n", encoding="utf-8"
    )
    lines = _message(ledger.run("suite", "--color=no", env=GITHUB | BUILTIN).stdout.str(), "Content mismatch")
    assert lines[0] == f"Content mismatch: suite/test_m.py::test_a expects {override}."
    assert lines[2].startswith(
        "Fix, if pytest suite/test_m.py::test_a passes on your machine (stores this output for the class "
        "formatter==builtin only; other classes keep their stored files): python scripts/fix_expected.py --apply '"
    )
    assert lines[2].endswith("' && git add -A suite  (or --from-ci 7)")


def _foreign_facts(facts: dict[str, str]) -> dict[str, str]:
    """Return an environment's facts with the built-in formatter: a lane of another class for ``builtin-formatter``."""
    return {**facts, "formatter": "builtin"}


def _foreign(line: str) -> str:
    """Return a payload CI printed here (external formatter) as a lane of the built-in formatter prints it."""
    payload = units.decode_payload(line)
    return units.encode_payload({**payload, "facts": _foreign_facts(payload["facts"])}, 1 << 20) or ""


def _encoded(fields: object) -> str:
    return base64.b64encode(zlib.compress(json.dumps(fields).encode())).decode()


def _payload(**fields: object) -> dict[str, object]:
    payload: dict[str, object] = {"facts": LANE, "item": "suite/test_m.py::test_a", "label": "m/a.txt", "value": "y\n"}
    payload |= fields
    if isinstance(payload.get("label"), str) and "value" in payload and "digest" not in payload:
        payload["digest"] = units.unit_digest(str(payload["label"]), payload["value"])
    if payload.get("value") is not None:
        payload.setdefault("clauses", [])
    return {key: value for key, value in payload.items() if value is not None}


BOMB = base64.b64encode(zlib.compress(b'{"value": "' + b"a" * (5 * 1024 * 1024) + b'"}')).decode()


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        pytest.param(_encoded(_payload(label="../../outside.txt")), "is not a relative path below", id="up"),
        pytest.param(_encoded(_payload(label="/etc/a.txt")), "is not a relative path below", id="absolute-label"),
        pytest.param(_encoded(_payload(item="suite/../suite/test_m.py::test_a")), "is not an item", id="up-item"),
        pytest.param(_encoded(_payload(item="/suite/test_m.py::test_a")), "is not an item", id="absolute-item"),
        pytest.param(_encoded(_payload(item="suite/helper.py::test_a")), "is not an item", id="not-a-test"),
        pytest.param(_encoded(_payload(item="suite/test_gone.py::test_a")), "is not an item", id="no-module"),
        pytest.param(_encoded(_payload(item="suite/test_m.py::test_a[\n]")), "is not an item", id="control"),
        pytest.param(_encoded(_payload(digest="0")), "its digest does not match its value", id="digest"),
        pytest.param(_encoded(_payload(label="m/a.json", value={"k": 1}, digest="0")), "its digest", id="json"),
        pytest.param(_encoded(_payload(value=1)), "its value does not fit its label", id="text"),
        pytest.param(_encoded(_payload(label="m/t/", value={"../a.py": ""})), "does not fit its label", id="tree"),
        pytest.param(_encoded(_payload(label=5, digest="0")), "it names no label", id="label-type"),
        pytest.param(_encoded(_payload(path="x")), "it is not a dcg-expected-fix payload", id="keys"),
        pytest.param(_encoded(_payload(item="suite/./test_m.py::test_a")), "is not an item", id="dot-item"),
        pytest.param(_encoded(_payload(item="suite/test_M.py::test_a")), "is not an item", id="case-variant"),
        pytest.param(_encoded(_payload(item="SUITE/test_m.py::test_a")), "is not an item", id="case-variant-dir"),
        pytest.param(_encoded(_payload(item="suite/data/test_d.py::test_a")), "is not an item", id="data-module"),
        pytest.param(_encoded(_payload(item="suite/test_m.py/test_m.py::test_a")), "is not an item", id="file-as-dir"),
        pytest.param(_encoded(_payload(item="suite/test_m.py::test_a[\u2029]")), "is not an item", id="separator-item"),
        pytest.param(_encoded(_payload(item=f"suite/test_{'x' * 250}.py::test_a")), "is not an item", id="long-item"),
        pytest.param(_encoded(_payload(label="m/a\u2028b.txt")), "is not a relative path below", id="separator"),
        pytest.param(_encoded(_payload(label="m/a\x85.txt")), "is not a relative path below", id="next-line"),
        pytest.param(_encoded(_payload(label="m/a\x1e.txt")), "is not a relative path below", id="record-separator"),
        pytest.param(_encoded(_payload(label="m/a\x7f.txt")), "is not a relative path below", id="delete"),
        pytest.param(_encoded(_payload(label=f"m/{'x' * 252}.txt")), "is not a relative path below", id="long-label"),
        pytest.param(
            _encoded(_payload(item="suite//test_m.py::test_a", label=None, value=None, stale=True)),
            "is not an item",
            id="stale-empty-part",
        ),
        pytest.param(_encoded(_payload(facts={"python": "3.10"})), "are malformed", id="facts"),
        pytest.param(_encoded(_payload(facts={**LANE, "python": "3.10/../../x"})), "are malformed", id="python"),
        pytest.param(_encoded(_payload(facts={**LANE, "formatter": "ruff"})), "are malformed", id="formatter"),
        pytest.param(_encoded(_payload(facts={**LANE, "black": "22/../x"})), "are malformed", id="black"),
        pytest.param(_encoded(_payload(facts={**LANE, "platform": "nt"})), "are malformed", id="platform"),
        pytest.param(_encoded(_payload(facts={**LANE, "os": "nt"})), "are malformed", id="unknown-fact"),
        pytest.param(_encoded(_payload(value=None, digest=None, missing="yes")), "are malformed", id="flags"),
        pytest.param(_encoded([1]), "it is not a dcg-expected-fix payload", id="list"),
        pytest.param("!!", "it is not a dcg-expected-fix payload (", id="base64"),
        pytest.param(BOMB, "decodes to more than", id="bomb"),
        pytest.param(_encoded(_payload())[:-12], "it is truncated", id="truncated"),
    ],
)
def test_fix_expected_rejects_untrusted_payloads(
    ledger: LedgerProject,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    text: str,
    reason: str,
) -> None:
    """A payload naming anything but this suite's test items and expected labels writes nothing and exits 2.

    Items name modules as spelled on disk, outside the data directory; names hold no line separators.
    """
    ledger.write("test_m.py", ONE_TEST)
    ledger.write("helper.py", "def test_a():\n    pass\n")
    ledger.write("data/test_d.py", "")
    ledger.run("suite").assert_outcomes(passed=1)
    before = (ledger.files(), ledger.refs())
    capsys.readouterr()
    assert _fix_expected(ledger, monkeypatch, "--apply", text) == 2
    output = capsys.readouterr().out
    assert output.startswith("Rejected; nothing was written:\npayload 1: ")
    assert reason in output
    assert (ledger.files(), ledger.refs()) == before


def test_ledger_apply_session_checks_its_input(ledger: LedgerProject, tmp_path: Path) -> None:
    """An apply session refuses untrusted payloads and observations, and runs only in one process."""
    ledger.write("test_m.py", ONE_TEST)
    apply_file = tmp_path / "apply.json"
    apply_file.write_text(json.dumps({"payloads": [_payload(label="../x.txt")]}), encoding="utf-8")
    rejected = ledger.run(f"--expected-apply={apply_file}", "suite")
    assert rejected.ret == pytest.ExitCode.USAGE_ERROR
    assert (
        "--expected-apply rejected its input; nothing was written:\n"
        "payload 1: '../x.txt' is not a relative path below tests/data/expected"
    ) in rejected.stderr.str()
    observed = tmp_path / "observed"
    observed.mkdir()
    entry = {"item": "../test_x.py::test_a", "outcome": "passed", "compared": []}
    (observed / "observed-main-1.jsonl").write_text(
        f"{json.dumps({'facts': LANE, 'collected': []})}\n{json.dumps(entry)}\n", encoding="utf-8"
    )
    apply_file.write_text(json.dumps({"observations": [str(observed)]}), encoding="utf-8")
    assert "'../test_x.py::test_a' is not an item" in ledger.run(f"--expected-apply={apply_file}").stderr.str()
    entry["item"] = "suite/test_m.py::test_a"
    (observed / "observed-main-1.jsonl").write_text(
        f"{json.dumps({'facts': {**LANE, 'python': '../3'}, 'collected': []})}\n{json.dumps(entry)}\n",
        encoding="utf-8",
    )
    assert f"{observed}: its environment is malformed" in ledger.run(f"--expected-apply={apply_file}").stderr.str()
    entry["compared"] = [["../outside.txt", "0" * 64, "../outside.txt", None, []]]
    (observed / "observed-main-1.jsonl").write_text(
        f"{json.dumps({'facts': LANE, 'collected': []})}\n{json.dumps(entry)}\n", encoding="utf-8"
    )
    assert "suite/test_m.py::test_a: '../outside.txt' is not a relative path below tests/data/expected" in (
        ledger.run(f"--expected-apply={apply_file}").stderr.str()
    )
    apply_file.write_text(json.dumps({"payloads": [_payload()]}), encoding="utf-8")
    parallel = ledger.run(f"--expected-apply={apply_file}", "-n", "2", "suite")
    assert "--expected-apply writes expected files and runs in one process; run it without -n." in (
        parallel.stderr.str()
    )
    assert ledger.files() == {}


def test_ledger_merges_equal_outputs_fixed_in_one_run(ledger: LedgerProject) -> None:
    """Two stored files fixed to the same content in one run become one file; the other test points at it."""
    source = (
        'from tests.conftest import assert_output\n\nA, B = "1\\n", "2\\n"\n\n\n'
        "def test_a():\n    assert_output(A)\n\n\n"
        "def test_b():\n    assert_output(B)\n"
    )
    ledger.write("test_m.py", source)
    ledger.run("suite").assert_outcomes(passed=2)
    ledger.write("test_m.py", source.replace('A, B = "1\\n", "2\\n"', 'A, B = "3\\n", "3\\n"'))
    fixed = ledger.run("suite", "--inline-snapshot=fix")
    fixed.assert_outcomes(passed=2)
    assert ledger.files() == {"m/a.txt": "3\n"}
    assert ledger.refs() == HEADER + "[test_a]\n\tm/a.txt\n[test_b]\n\tm/b.txt\t= m/a.txt\n"
    assert "expected: test_b now has the same output as m/a.txt; it uses that file" in fixed.stdout.str()
    assert "expected: deleted m/b.txt (no test uses it)" in fixed.stdout.str()


def test_ledger_merges_hand_copied_expected_file(ledger: LedgerProject) -> None:
    """A hand-written copy of a stored unit fails CI, and the local run records the test on the original instead."""
    _shared(ledger)
    ledger.run("suite").assert_outcomes(passed=3)
    ledger.store("n/copy.txt", "old\n")
    ledger.write(
        "test_n.py",
        'from tests.conftest import assert_output\n\n\ndef test_copy():\n    assert_output("old\\n")\n',
    )
    ci = ledger.run("suite/test_n.py", env=GITHUB)
    ci.assert_outcomes(failed=1)
    assert _message(ci.stdout.str(), "suite/test_n.refs has no line") == [
        "suite/test_n.refs has no line for suite/test_n.py::test_copy.",
        "Fix: pytest suite/test_n.py::test_copy && git add -A suite",
    ]
    local = ledger.run("suite/test_n.py")
    local.assert_outcomes(passed=1)
    assert "expected: test_copy has the same output as m/y[a].txt; no new file" in local.stdout.str()
    assert "expected: deleted n/copy.txt (no test uses it)" in local.stdout.str()
    assert ledger.refs("test_n") == HEADER + "[test_copy]\n\tn/copy.txt\t= m/y[a].txt\n"
    assert ledger.files() == {"m/y[a].txt": "old\n"}


def test_ledger_leaves_equal_units_outside_the_run(ledger: LedgerProject) -> None:
    """A test first recorded on an existing file equal to two older duplicates moves to one; they stay as they are."""
    two = (
        "from tests.conftest import assert_output\n\n\n"
        "def test_a():\n    assert_output('same\\n')\n\n\n"
        "def test_b():\n    assert_output('same\\n', name='b')\n"
    )
    ledger.write("test_m.py", two)
    ledger.store("m/a.txt", "same\n")
    ledger.store("m/b.b.txt", "same\n")
    (ledger.suite / "test_m.refs").write_text(HEADER + "[test_a]\n\tm/a.txt\n[test_b]\n\tm/b.b.txt\n", encoding="utf-8")
    before = ledger.refs()
    ledger.store("n/c.txt", "same\n")
    ledger.write(
        "test_n.py", "from tests.conftest import assert_output\n\n\ndef test_c():\n    assert_output('same\\n')\n"
    )
    ledger.run("suite/test_n.py").assert_outcomes(passed=1)
    assert ledger.refs() == before
    assert ledger.files() == {"m/a.txt": "same\n", "m/b.b.txt": "same\n"}
    assert ledger.refs("test_n") == HEADER + "[test_c]\n\tn/c.txt\t= m/a.txt\n"


def test_ledger_derived_names_do_not_depend_on_run_order(ledger: LedgerProject) -> None:
    """The module prefix is dropped per class or module, whichever test ran first."""
    ledger.write(
        "test_m.py",
        """
        from tests.conftest import assert_output


        def test_m_a():
            assert_output("1\\n")


        def test_a():
            assert_output("2\\n")


        class TestK:
            def test_m_a(self):
                assert_output("3\\n")


        class TestChild(TestK):
            pass
        """,
    )
    ledger.run("suite/test_m.py::TestK").assert_outcomes(passed=1)
    ledger.run("suite").assert_outcomes(passed=4)
    assert ledger.files() == {"m/TestK.a.txt": "3\n", "m/a.txt": "2\n", "m/m_a.txt": "1\n"}
    again = ledger.run("suite")
    again.assert_outcomes(passed=4)
    assert "expected output" not in again.stdout.str()
    assert "[TestChild::test_m_a]\n\tm/TestChild.a.txt\t= m/TestK.a.txt\n" in ledger.refs()


def test_ledger_canonicalises_merged_sidecars(ledger: LedgerProject) -> None:
    """Local runs rewrite a merged sidecar in the form pytest writes; CI fails it with a fast command that does."""
    ledger.write("test_m.py", ONE_TEST + "\n\ndef test_b():\n    assert_output('y\\n')\n")
    ledger.run("suite").assert_outcomes(passed=2)
    canonical = ledger.refs()
    (ledger.suite / "test_m.refs").write_text(
        HEADER + "[test_b]\n\tm/b.txt\n[test_a]\n\tm/a.txt\n[test_b]\n\tm/b.txt\n", encoding="utf-8"
    )
    ci = ledger.run("suite", env=GITHUB)
    ci.assert_outcomes(failed=1, passed=2)
    assert (
        "suite/test_m.refs is not in the form pytest writes (line 3: lines are not sorted, or the file differs from "
        "what pytest writes); a merge may have joined both sides.\n"
        "Fix: pytest suite/test_m.py --collect-only -q && git add -A suite"
    ) in ci.stdout.str()
    repaired = ledger.run("suite/test_m.py", "--collect-only", "-q")
    assert repaired.ret == 0
    assert "expected: rewrote suite/test_m.refs in the form pytest writes" in repaired.stdout.str()
    assert ledger.refs() == canonical
    ledger.store("m/other.txt", "other\n")
    (ledger.suite / "test_m.refs").write_text(
        canonical.replace("\tm/a.txt\n", "\tm/a.txt\n\tm/a.txt\t= m/other.txt\n"), encoding="utf-8"
    )
    conflict = ledger.run("suite", env=GITHUB)
    conflict.assert_outcomes(failed=1, passed=2)
    assert "suite/test_m.refs has lines pytest would not have written:\n" in conflict.stdout.str()
    assert "  test_a lists one label twice (a merge kept both sides)\n" in conflict.stdout.str()
    assert "Fix: pytest suite/test_m.py::test_a && git add -A suite" in (conflict.stdout.str())
    ledger.run("suite/test_m.py::test_a").assert_outcomes(passed=1)
    assert ledger.refs() == canonical
    assert "m/other.txt" not in ledger.files()


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(lambda text: text.removeprefix(HEADER), id="removed"),
        pytest.param(lambda text: text.replace("Do not edit by hand", "Edit freely"), id="edited"),
    ],
)
def test_ledger_sidecar_header(ledger: LedgerProject, edit: Callable[[str], str]) -> None:
    """Sidecars start with a header saying pytest writes them; local runs restore it, CI fails with the command."""
    ledger.write("test_m.py", ONE_TEST)
    ledger.run("suite").assert_outcomes(passed=1)
    canonical = ledger.refs()
    assert canonical.splitlines() == [
        "# Generated by pytest. Do not edit by hand: run the tests instead (pytest <test>), then git add -A tests.",
        (
            "# Each line records the expected output a test compares; to accept changed output add "
            "--inline-snapshot=fix (see AGENTS.md)."
        ),
        "[test_a]",
        "\tm/a.txt",
    ]
    (ledger.suite / "test_m.refs").write_text(edit(canonical), encoding="utf-8")
    ci = ledger.run("suite", env=GITHUB)
    ci.assert_outcomes(failed=1, passed=1)
    assert (
        "suite/test_m.refs is not in the form pytest writes (line 1: lines are not sorted, or the file differs from "
        "what pytest writes); a merge may have joined both sides.\n"
        "Fix: pytest suite/test_m.py --collect-only -q && git add -A suite"
    ) in ci.stdout.str()
    assert ledger.run("suite/test_m.py", "--collect-only", "-q").ret == 0
    assert ledger.refs() == canonical
    ledger.run("suite", env=GITHUB).assert_outcomes(passed=1)
    (ledger.suite / "test_m.refs").write_text(edit(canonical), encoding="utf-8")
    local = ledger.run("suite")
    local.assert_outcomes(passed=1)
    assert "expected: rewrote suite/test_m.refs in the form pytest writes" in local.stdout.str()
    assert ledger.refs() == canonical


SHARING = """
from tests.conftest import assert_output

OUT = "same\\n"


def test_s():
    assert_output(OUT)


def test_w1():
    assert_output("same\\n")


def test_w2():
    assert_output("same\\n")
"""


def test_ledger_storage_shared_by_other_labels_passes_ci(ledger: LedgerProject) -> None:
    """Storage left to other labels, by a partial fix or a deleted test, is what pytest writes; CI passes."""
    ledger.write("test_m.py", SHARING)
    ledger.run("suite").assert_outcomes(passed=3)
    assert (
        ledger.refs()
        == HEADER + "[test_s]\n\tm/s.txt\n[test_w1]\n\tm/w1.txt\t= m/s.txt\n[test_w2]\n\tm/w2.txt\t= m/s.txt\n"
    )
    ledger.write("test_m.py", SHARING.replace('OUT = "same\\n"', 'OUT = "new\\n"'))
    ledger.run("suite/test_m.py::test_s", "--inline-snapshot=fix").assert_outcomes(passed=1)
    assert ledger.files() == {"m/s.txt": "same\n", "m/s~s.txt": "new\n"}
    ledger.run("suite", env=GITHUB).assert_outcomes(passed=3)
    ledger.write("test_m.py", SHARING.replace("def test_s():\n    assert_output(OUT)\n", ""))
    ledger.run("suite").assert_outcomes(passed=2)
    assert ledger.refs() == HEADER + "[test_w1]\n\tm/w1.txt\t= m/s.txt\n[test_w2]\n\tm/w2.txt\t= m/s.txt\n"
    ledger.run("suite", env=GITHUB).assert_outcomes(passed=2)


def test_ledger_case_only_label_difference_passes_ci(ledger: LedgerProject) -> None:
    """A label differing from another only by case gets a derived name, which CI accepts on every file system."""
    ledger.write(
        "test_m.py",
        """
        from tests.conftest import assert_output


        def test_A():
            assert_output("upper\\n")


        def test_a():
            assert_output("lower\\n")
        """,
    )
    ledger.run("suite").assert_outcomes(passed=2)
    assert ledger.refs() == HEADER + "[test_A]\n\tm/A.txt\n[test_a]\n\tm/a.txt\t= m/a~a.txt\n"
    ledger.run("suite", env=GITHUB).assert_outcomes(passed=2)
    ledger.run("suite").assert_outcomes(passed=2)
    assert ledger.files() == {"m/A.txt": "upper\n", "m/a~a.txt": "lower\n"}


def test_ledger_fix_over_a_module_keeps_lines_of_other_environments(ledger: LedgerProject) -> None:
    """A fix run over a module keeps the lines of a test that compares nothing here; it still fails that test."""
    other = "\n\ndef test_b():\n    pass\n"
    ledger.write("test_m.py", ONE_TEST + other)
    ledger.run("suite").assert_outcomes(passed=2)
    ledger.store("m/b.txt", "other environments\n")
    refs = HEADER + "[test_a]\n\tm/a.txt\n[test_b]\n\tm/b.txt\t?\n"
    (ledger.suite / "test_m.refs").write_text(refs, encoding="utf-8")
    ledger.write("test_m.py", ONE_TEST.replace("OUT = 'x\\n'", "OUT = 'y\\n'") + other)
    fixed = ledger.run("suite", "--inline-snapshot=fix")
    fixed.assert_outcomes(passed=1, failed=1)
    assert "suite/test_m.py::test_b passed without comparing any expected output" in fixed.stdout.str()
    assert (ledger.refs(), ledger.files()) == (refs, {"m/a.txt": "y\n", "m/b.txt": "other environments\n"})


ONE_VARYING_TEST = ONE_TEST.replace("assert_output(OUT)", "assert_output(OUT, varies_with=('builtin-formatter',))")
"""`ONE_TEST` declaring that its output varies with the formatter."""


def test_ledger_payload_from_this_environment_is_refused(
    ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """A payload of this environment's class is refused, and so is a stale one with its facts; another class's applies.

    A comparison that declares nothing has one class, so a payload for it never applies: only a local run changes it.
    """
    from scripts import fix_expected

    ledger.write("test_m.py", ONE_VARYING_TEST)
    ledger.run("suite").assert_outcomes(passed=1)
    ledger.write("test_m.py", ONE_VARYING_TEST.replace("OUT = 'x\\n'", "OUT = 'y\\n'"))
    payload = fix_expected.payloads_in(ledger.run("suite", env=GITHUB).stdout.str())[0]
    ledger.write("test_m.py", ONE_VARYING_TEST)
    refusal = (
        "it comes from the base class, where no declared fact holds, which is this environment's too, so only a local "
        "run changes its output: run: pytest suite/test_m.py::test_a --inline-snapshot=fix && git add -A suite"
    )
    undeclared = units.decode_payload(_foreign(payload)) | {"clauses": []}
    for text in (payload, units.encode_payload(undeclared, 1 << 20) or ""):
        capfd.readouterr()
        assert _fix_expected(ledger, monkeypatch, "--apply", text) == pytest.ExitCode.USAGE_ERROR
        assert f"payload 1: {refusal}" in capfd.readouterr().err
    apply_file = tmp_path / "apply.json"
    local = shared_conftest.expected_environment_facts()
    apply_file.write_text(json.dumps({"payloads": [_payload(facts=local, label=None, value=None, stale=True)]}))
    assert (
        "it comes from this environment, so a local run sees the same: run: pytest suite/test_m.py "
        "--inline-snapshot=fix"
    ) in ledger.run(f"--expected-apply={apply_file}", "suite").stderr.str()
    assert (ledger.refs(), ledger.files()) == (HEADER + "[test_a]\n\tm/a.txt\n", {"m/a.txt": "x\n"})
    skipping = json.loads(apply_file.read_text()) | {"skip_rejected": True}
    apply_file.write_text(json.dumps(skipping))
    skipped = ledger.run(f"--expected-apply={apply_file}", "suite").stdout.str()
    assert "expected: skipped a payload: it comes from this environment" in skipped
    assert (ledger.refs(), ledger.files()) == (HEADER + "[test_a]\n\tm/a.txt\n", {"m/a.txt": "x\n"})
    assert _fix_expected(ledger, monkeypatch, "--apply", _foreign(payload)) == 0
    storage = "m/a@formatter-eq-builtin.txt"
    assert ledger.refs() == HEADER + f"[test_a]\n\tm/a.txt\n\tm/a.txt\t@formatter==builtin\t= {storage}\n"
    assert ledger.files() == {"m/a.txt": "x\n", storage: "y\n"}
    ledger.run("suite", env=GITHUB).assert_outcomes(passed=1)


def test_fix_expected_refuses_lanes_of_one_class_that_disagree(
    ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """Two lanes of one class that sent different outputs refuse the apply: no declared fact explains the difference.

    Lanes of one class that agree write its line once.
    """
    ledger.write("test_m.py", ONE_VARYING_TEST)
    ledger.run("suite").assert_outcomes(passed=1)
    lanes = [
        _foreign_facts({**shared_conftest.expected_environment_facts(), "python": python})
        for python in ("3.11", "3.15")
    ]
    clauses = ["formatter==builtin"]
    disagreeing = [
        _encoded(_payload(facts=facts, value=value, clauses=clauses))
        for facts, value in zip(lanes, ("y\n", "z\n"), strict=True)
    ]
    capfd.readouterr()
    assert _fix_expected(ledger, monkeypatch, "--apply", *disagreeing) == pytest.ExitCode.USAGE_ERROR
    assert (
        "two lanes of one class sent different outputs for m/a.txt of suite/test_m.py::test_a; they differ in python "
        "(3.11 vs 3.15): name the fact the output depends on with varies_with="
    ) in capfd.readouterr().err
    assert ledger.refs() == HEADER + "[test_a]\n\tm/a.txt\n"
    agreeing = [_encoded(_payload(facts=facts, clauses=clauses)) for facts in lanes]
    assert _fix_expected(ledger, monkeypatch, "--apply", *agreeing) == 0
    storage = "m/a@formatter-eq-builtin.txt"
    assert ledger.refs() == HEADER + f"[test_a]\n\tm/a.txt\n\tm/a.txt\t@formatter==builtin\t= {storage}\n"
    assert ledger.files() == {"m/a.txt": "x\n", storage: "y\n"}


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        pytest.param("data/expected/../escape.txt", "outside", id="up"),
        pytest.param("data/expected", "outside", id="expected-root"),
        pytest.param("test_m.py", "outside", id="not-a-sidecar"),
        pytest.param(f"data/expected/m/{'x' * 252}.txt", "longer than 255 bytes", id="long-name"),
        pytest.param("data/expected/file.txt/inner.txt", "in its way", id="file-in-the-way"),
        pytest.param("data/expected/tree", "in its way", id="directory-in-the-way"),
    ],
)
def test_write_files_checks_every_path_first(tmp_path: Path, name: str, reason: str) -> None:
    """One refused path stops the whole plan before any delete; unit-tested since e2e runs never plan such paths."""
    root = tmp_path / "suite"
    expected = root / "data" / "expected"
    (expected / "tree").mkdir(parents=True)
    (expected / "tree" / "a.txt").write_text("a\n", encoding="utf-8")
    (expected / "file.txt").write_text("f\n", encoding="utf-8")
    keep = expected / "keep" / "keep.txt"
    keep.parent.mkdir()
    keep.write_text("kept\n", encoding="utf-8")
    with pytest.raises(units.UnsafeWriteError, match=reason):
        units.write_files(root, {root / name: "x\n", root / "test_m.refs": "refs\n"}, [keep])
    assert (keep.read_text(encoding="utf-8"), (root / "test_m.refs").exists()) == ("kept\n", False)
    units.write_files(root, {expected / "file.txt" / "inner.txt": "x\n"}, [expected / "file.txt", keep])
    assert ((expected / "file.txt" / "inner.txt").read_text(encoding="utf-8"), keep.parent.exists()) == ("x\n", False)


DUPLICATED_M = """
import pytest

from tests.conftest import assert_generated_modules_output, assert_output

SAME = "same\\n"
X = {("x.py",): "X = 1\\n"}
README = {("r.md",): "r\\n"}


def test_a():
    assert_output(SAME)


def test_b():
    assert_output(SAME)


def test_x():
    assert_output(SAME)


def test_y():
    assert_output(SAME)


def test_z():
    assert_output(SAME)


def test_tree1():
    assert_generated_modules_output(X)


def test_tree2():
    assert_generated_modules_output(X)


def test_file():
    assert_output("X = 1\\n", suffix=".py")


def test_inner():
    assert_output("X = 1\\n", suffix=".py")


def test_empty1():
    assert_generated_modules_output(README)


def test_empty2():
    assert_generated_modules_output(README)


@pytest.mark.parametrize("case", ["one", "two"])
def test_p(case):
    assert_output(SAME)


def test_crlf():
    assert_output(SAME)
"""
DUPLICATED_N = """
from tests.conftest import assert_output


def test_d():
    assert_output("same\\n")


def test_e():
    assert_output("same\\n")
"""


def _duplicated(ledger: LedgerProject, capsys: pytest.CaptureFixture[str]) -> None:
    """Store equal outputs several times, as the index held them before every content was stored once."""
    ledger.write("test_m.py", DUPLICATED_M)
    ledger.write("test_n.py", DUPLICATED_N)
    for label in ("m/a.txt", "m/b.txt", "m/p.txt", "m/shared~x.txt", "n/e.txt"):
        ledger.store(label, "same\n")
    ledger.store("m/crlf.txt", "").write_bytes(b"same\r\n")
    for label in ("m/tree1/x.py", "m/tree2/x.py", "m/file.py"):
        ledger.store(label, "X = 1\n")
    line = units.RefLine
    (ledger.suite / "test_m.refs").write_text(
        units.format_refs([
            line("test_a", "", "m/a.txt"),
            line("test_b", "", "m/b.txt"),
            *(line(f"test_{name}", "", f"m/{name}.txt", storage="m/shared~x.txt") for name in "xyz"),
            line("test_tree1", "", "m/tree1/"),
            line("test_tree2", "", "m/tree2/"),
            line("test_file", "", "m/file.py"),
            line("test_inner", "", "m/inner.py", storage="m/tree1/x.py"),
            line("test_empty1", "", "m/empty1/"),
            line("test_empty2", "", "m/empty2/"),
            line("test_p", "one", "m/p[one].txt", storage="m/p.txt"),
            line("test_p", "two", "m/p[two].txt", storage="m/p.txt"),
            line("test_crlf", "", "m/crlf.txt"),
        ]),
        encoding="utf-8",
    )
    (ledger.suite / "test_n.refs").write_text(
        units.format_refs([line("test_d", "", "n/d.txt", storage="m/b.txt"), line("test_e", "", "n/e.txt")]),
        encoding="utf-8",
    )
    ledger.run("suite", env=GITHUB).assert_outcomes(passed=16)
    capsys.readouterr()


def test_fix_expected_deduplicates_stored_units(
    ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Equal units are stored once, area by area, and every test still compares the same content.

    The survivor is stored at a label of its own (``m/shared~x.txt`` has more references but is no test's label),
    then has the most references, then the shortest and first name. A file unit inside a surviving tree stays as part
    of the tree, empty trees store nothing to merge, and ``m/crlf.txt`` compares equal but stores other bytes.
    """
    _duplicated(ledger, capsys)
    assert _fix_expected(ledger, monkeypatch, "--deduplicate", "suite/test_m.py::test_p[one]") == 0
    assert capsys.readouterr().out == (
        "Deduplicated: 1 references in 1 sidecars now use 1 stored units; deleted 0 stored files. "
        "Every line compares the same bytes as before.\nRemaining duplicates in all sidecars: 5 files, 1 trees.\n"
    )
    assert "[test_p]\none\tm/p[one].txt\t= m/b.txt\ntwo\tm/p[two].txt\t= m/p.txt\n" in ledger.refs()
    assert _fix_expected(ledger, monkeypatch, "suite/test_m.py", "--deduplicate") == 0
    assert capsys.readouterr().out == (
        "Deduplicated: 7 references in 1 sidecars now use 3 stored units; deleted 4 stored files. "
        "Every line compares the same bytes as before.\nRemaining duplicates in all sidecars: 1 files, 0 trees.\n"
    )
    assert ledger.refs() == HEADER + (
        "[test_a]\n\tm/a.txt\t= m/b.txt\n[test_b]\n\tm/b.txt\n[test_crlf]\n\tm/crlf.txt\n"
        "[test_empty1]\n\tm/empty1/\n[test_empty2]\n\tm/empty2/\n[test_file]\n\tm/file.py\n"
        "[test_inner]\n\tm/inner.py\t= m/file.py\n"
        "[test_p]\none\tm/p[one].txt\t= m/b.txt\ntwo\tm/p[two].txt\t= m/b.txt\n[test_tree1]\n\tm/tree1/\n"
        "[test_tree2]\n\tm/tree2/\t= m/tree1/\n[test_x]\n\tm/x.txt\t= m/b.txt\n[test_y]\n\tm/y.txt\t= m/b.txt\n"
        "[test_z]\n\tm/z.txt\t= m/b.txt\n"
    )
    assert ledger.refs("test_n") == HEADER + "[test_d]\n\tn/d.txt\t= m/b.txt\n[test_e]\n\tn/e.txt\n"
    assert sorted(ledger.files()) == ["m/b.txt", "m/crlf.txt", "m/file.py", "m/tree1/x.py", "n/e.txt"]
    assert _fix_expected(ledger, monkeypatch, "--deduplicate", "suite") == 0
    assert capsys.readouterr().out.endswith(
        "deleted 1 stored files. Every line compares the same bytes as before.\n"
        "Remaining duplicates in all sidecars: 0 files, 0 trees.\n"
    )
    assert ledger.refs("test_n") == HEADER + "[test_d]\n\tn/d.txt\t= m/b.txt\n[test_e]\n\tn/e.txt\t= m/b.txt\n"
    assert sorted(ledger.files()) == ["m/b.txt", "m/crlf.txt", "m/file.py", "m/tree1/x.py"]
    ledger.run("suite", env=GITHUB).assert_outcomes(passed=16)


STORED_READS = """
from pathlib import Path

import pytest

from tests.conftest import assert_generated_modules_output, assert_output, stored_expected

EXPECTED = Path(__file__).parent / "data" / "expected"


def test_a():
    assert_output("x\\n")
    assert stored_expected(EXPECTED / "r" / "a.txt").read_text() == "x\\n"
    assert stored_expected(EXPECTED / "r" / "a.txt" / "inner") == EXPECTED / "r" / "a.txt" / "inner"


def test_tree():
    assert_generated_modules_output({("t.py",): "T = 1\\n"})


def test_reader(tmp_path):
    assert stored_expected(EXPECTED / "r" / "a.txt").read_text() == "x\\n"
    assert stored_expected(EXPECTED / "r" / "tree" / "t.py") == EXPECTED / "copy" / "t.py"
    assert stored_expected(EXPECTED / "unknown.txt") == EXPECTED / "unknown.txt"
    assert stored_expected(tmp_path) == tmp_path
    assert stored_expected(EXPECTED / "r" / "override.txt").read_text() == "base\\n"
    assert stored_expected(EXPECTED / "r" / "pair[one]" / "p.py") == EXPECTED / "pair-one" / "p.py"


def test_override():
    assert_output("here\\n", varies_with=("sys-monitoring", "no-sys-monitoring"))
    assert stored_expected(EXPECTED / "r" / "override.txt").read_text() == "here\\n"


@pytest.mark.parametrize("name", ["one", "two"])
def test_pair(name):
    assert_generated_modules_output({("p.py",): f"P = '{name}'\\n"})
    assert stored_expected(EXPECTED / "r" / f"pair[{name}]" / "p.py").read_text() == f"P = '{name}'\\n"
"""


def test_stored_expected_follows_the_index(ledger: LedgerProject) -> None:
    """A test reads an expected file where the index stores it: its own applicable line first, then any test's line.

    Its own line is the one that applies here (the Python class of ``test_override``) and covers the files of its tree
    label (``pair``); other tests read a label's base line, stored at the label first (``override.txt``). An
    unrecorded path, a path outside the expected root, and a read at import time (no running test; this project is
    not the repository's) stay as named.
    """
    ledger.write("test_r.py", STORED_READS)
    ledger.store("copy/t.py", "T = 1\n")
    for label, text in {
        "r/a.txt": "x\n",
        "r/override.txt": "base\n",
        "r/override@here.txt": "here\n",
        "r/override@old.txt": "old\n",
        "pair-one/p.py": "P = 'one'\n",
        "pair-two/p.py": "P = 'two'\n",
    }.items():
        ledger.store(label, text)
    line = units.RefLine
    declared = capabilities.clauses_of(("sys-monitoring", "no-sys-monitoring"))
    here = units.holding_clauses(declared, shared_conftest.expected_environment_facts())
    other = tuple(clause for clause in declared if clause not in here)
    (ledger.suite / "test_r.refs").write_text(
        units.format_refs([
            line("test_a", "", "r/a.txt"),
            line("test_tree", "", "r/tree/", storage="copy/"),
            line("test_override", "", "r/override.txt"),
            line("test_override", "", "r/override.txt", predicate=here, storage="r/override@here.txt"),
            line("test_override", "", "r/override.txt", predicate=other, storage="r/override@old.txt"),
            line("test_pair", "one", "r/pair[one]/", storage="pair-one/"),
            line("test_pair", "two", "r/pair[two]/", storage="pair-two/"),
        ]),
        encoding="utf-8",
    )
    ledger.run("suite", env=GITHUB).assert_outcomes(passed=6)


def test_fix_expected_deduplicate_keeps_what_labels_read_by_name_return(
    ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Units of a label whose references differ stay, so reading the label by name returns what it did.

    Sidecars written before labels followed the test names hold such labels; the sidecars here are written by hand
    and no run compares them.

    ``q/l.txt`` reads as its own copy (``x``); the shorter ``c.txt`` would survive otherwise, and ``q/l.txt`` would
    then read as ``b/q2.txt`` (``y``). A plan that does that anyway is refused although every line compares the same.
    ``r/l.txt`` and ``b/r2.txt`` repeat ``q/l.txt`` and ``b/q2.txt`` but stay for the same reason, and are reported.
    """
    from scripts import fix_expected

    ledger.write("test_q.py", "def test_q1():\n    pass\n")
    ledger.write("test_r.py", "def test_r1():\n    pass\n")
    stored = {"q/l.txt": "x\n", "b/q2.txt": "y\n", "c.txt": "x\n", "r/l.txt": "x\n", "b/r2.txt": "y\n"}
    for label, text in stored.items():
        ledger.store(label, text)
    line = units.RefLine
    lines = [line("test_q1", "", "q/l.txt"), line("test_q2", "", "q/l.txt", storage="b/q2.txt")]
    (ledger.suite / "test_q.refs").write_text(
        units.format_refs([*lines, line("test_q3", "", "c.txt")]), encoding="utf-8"
    )
    (ledger.suite / "test_r.refs").write_text(
        units.format_refs([line("test_r1", "", "r/l.txt"), line("test_r2", "", "r/l.txt", storage="b/r2.txt")]),
        encoding="utf-8",
    )
    capsys.readouterr()
    refs = (ledger.suite / "test_q.refs").read_text(encoding="utf-8")
    bad = units.Plan(
        sidecars={
            ledger.suite / "test_q.refs": units.format_refs([
                line("test_q1", "", "q/l.txt", storage="c.txt"),
                lines[1],
                line("test_q3", "", "c.txt"),
            ])
        },
        deletes={ledger.expected / "q" / "l.txt"},
    )
    with monkeypatch.context() as patched:
        patched.setattr(fix_expected, "deduplicate", lambda *_: bad)
        assert _fix_expected(ledger, monkeypatch, "--deduplicate", "suite") == 1
    assert capsys.readouterr().out == (
        "Refused: these would compare or read other bytes; nothing was written:\n  q/l.txt, read by name\n"
    )
    assert ledger.refs("test_q") == refs
    assert _fix_expected(ledger, monkeypatch, "--deduplicate", "suite") == 0
    assert capsys.readouterr().out == (
        "Deduplicated: 1 references in 1 sidecars now use 1 stored units; deleted 1 stored files. "
        "Every line compares the same bytes as before.\nRemaining duplicates in all sidecars: 2 files, 0 trees.\n"
        "Kept in all sidecars, because their label's references differ:\n"
        "  b/q2.txt\n  b/r2.txt\n  q/l.txt\n  r/l.txt\n"
    )
    assert ledger.refs("test_q") == HEADER + (
        "[test_q1]\n\tq/l.txt\n[test_q2]\n\tq/l.txt\t= b/q2.txt\n[test_q3]\n\tc.txt\t= q/l.txt\n"
    )
    assert sorted(ledger.files()) == ["b/q2.txt", "b/r2.txt", "q/l.txt", "r/l.txt"]


def test_fix_expected_deduplicate_refuses(
    ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Deduplication writes nothing for unknown paths, sidecars pytest cannot read, or a plan that changes content."""
    from scripts import fix_expected

    _duplicated(ledger, capsys)
    files, refs = ledger.files(), ledger.refs()
    assert _fix_expected(ledger, monkeypatch, "--deduplicate", "suite/missing") == 2
    assert capsys.readouterr().out == "suite/missing is not a test directory, module or sidecar below suite/.\n"
    monkeypatch.setattr(fix_expected, "deduplicate", lambda *_: units.Plan(deletes={ledger.expected / "m" / "b.txt"}))
    assert _fix_expected(ledger, monkeypatch, "--deduplicate", "suite") == 1
    assert capsys.readouterr().out == (
        "Refused: these would compare or read other bytes; nothing was written:\n"
        "  suite/test_m.refs: test_b m/b.txt\n  suite/test_n.refs: test_d n/d.txt\n"
        "  m/b.txt, read by name\n  n/d.txt, read by name\n"
    )
    assert (ledger.files(), ledger.refs()) == (files, refs)
    assert _fix_expected(ledger, monkeypatch, "--deduplicate", "suite/test_m.py::test_p[three]") == 2
    assert capsys.readouterr().out == (
        "suite/test_m.py::test_p[three] names no test that compares recorded expected output.\n"
    )
    for arguments, error in {
        ("--where", "suite/test_m.py::test_a", "extra"): (
            "error: a pytest selection only goes with --all-environments, and paths with --deduplicate"
        ),
        ("--deduplicate", "suite", "--workers", "2"): (
            "error: --environment, --observe-only, --output and --workers only go with --all-environments"
        ),
    }.items():
        with pytest.raises(SystemExit) as stopped:
            fix_expected.main(["--root", str(ledger.pytester.path), *arguments])
        assert (stopped.value.code, capsys.readouterr().err.splitlines()[-1].partition(": ")[2]) == (2, error)
    (ledger.suite / "test_m.refs").write_text(HEADER + "[test_a]\n\tm/a.txt\t!\n", encoding="utf-8")
    assert _fix_expected(ledger, monkeypatch, "--deduplicate", "suite/test_n.py") == 2
    assert capsys.readouterr().out == (
        "suite/test_m.refs is not in the form pytest writes. "
        "Fix: python scripts/fix_expected.py --repair suite/test_m.refs\n"
    )


def test_stored_expected_outputs_are_unique() -> None:
    """Every content below tests/data/expected is stored once: tests with equal output share one stored unit.

    A file no test records, outside the stored trees, counts as a unit of its own.
    """
    index = units.RefsIndex(Path(__file__).parent)
    lines = index.all_lines()
    unrecorded = units.unrecorded_files(lines, index.expected_root)
    if groups := units.duplicates(lines, index.expected_root, unrecorded):
        pytest.fail(units.duplicate_storages_message(groups, unrecorded), pytrace=False)  # pragma: no cover


def test_expected_files_are_recorded() -> None:
    """Every file below tests/data/expected is stored by a ``.refs`` line or belongs to a stored tree."""
    index = units.RefsIndex(Path(__file__).parent)
    if unrecorded := units.unrecorded_files(index.all_lines(), index.expected_root):
        pytest.fail(units.unrecorded_files_message(unrecorded), pytrace=False)  # pragma: no cover


def test_test_inputs_are_unique() -> None:
    """Every input below tests/data is stored once: a file, or a tree that tests read as a whole."""
    if groups := units.input_duplicates(Path(__file__).parent / "data"):
        pytest.fail(units.duplicate_inputs_message(groups), pytrace=False)  # pragma: no cover


def test_input_duplicates_compare_files_and_trees(tmp_path: Path) -> None:
    """Files compare by suffix and content with CRLF read as LF, and trees compare as a whole.

    A registered directory or a Python package below ``python/`` is one unit from its outermost root, so its files may
    repeat files elsewhere; expected output, caches, hidden directories, bytecode and the root ``__init__.py`` are not
    inputs.
    """
    for name, data in {
        "a/x.json": b"{}\r\n",
        "b/y.json": b"{}\n",
        "c/x.yaml": b"{}\n",
        "t1/s.json": b"{}\n",
        "t1/inner/u.json": b"1",
        "t2/s.json": b"{}\n",
        "t2/inner/u.json": b"1",
        "python/pkg/__init__.py": b"",
        "python/pkg/sub/__init__.py": b"",
        "python/pkg2/__init__.py": b"",
        "python/pkg2/sub/__init__.py": b"",
        "python/loose.py": b"",
        "expected/z.json": b"{}\n",
        "d/__pycache__/m.json": b"{}\n",
        "d/.hidden/h.json": b"{}\n",
        "e/m.pyc": b"",
        "__init__.py": b"",
    }.items():
        (path := tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    groups = units.input_duplicates(tmp_path, ("t1", "t2", "t1/inner"))
    assert sorted(groups) == [["a/x.json", "b/y.json"], ["python/pkg/", "python/pkg2/"], ["t1/", "t2/"]]
    assert units.input_duplicates(tmp_path / "t1", ()) == []


def test_duplicate_messages_name_the_fix() -> None:
    """Failures name every copy with the command that removes it, and the command that stores expected output once."""
    assert units.duplicate_inputs_message([["jsonschema/b.json", "jsonschema/a.json", "c.json"], ["t2/", "t1/"]]) == (
        "tests/data/jsonschema/a.json has the same content as tests/data/c.json.\n"
        "Fix: use tests/data/c.json in your test, then git rm tests/data/jsonschema/a.json\n"
        "tests/data/jsonschema/b.json has the same content as tests/data/c.json.\n"
        "Fix: use tests/data/c.json in your test, then git rm tests/data/jsonschema/b.json\n"
        "tests/data/t2/ has the same content as tests/data/t1/.\n"
        "Fix: use tests/data/t1 in your test, then git rm -r tests/data/t2\n"
        "If a directory is read as a whole (a multi-file schema, an input directory, a copied project or templates), "
        "add it to INPUT_TREES in tests/units.py: its files then form one unit."
    )
    assert units.duplicate_storages_message([["main/a.py", "main/b.py"]]) == (
        "tests/data/expected/main/a.py and tests/data/expected/main/b.py store the same content.\n"
        "Fix: python scripts/fix_expected.py --deduplicate && git add -A tests"
    )
    assert units.duplicate_storages_message([["c.txt", "d.txt"], ["e.txt", "f.txt", "g.txt"]], {"c.txt", "f.txt"}) == (
        "tests/data/expected/c.txt and tests/data/expected/d.txt store the same content.\n"
        "tests/data/expected/e.txt and tests/data/expected/f.txt and tests/data/expected/g.txt "
        "store the same content.\n"
        "Fix: no test records tests/data/expected/c.txt; read tests/data/expected/d.txt where it is read, "
        "then git rm tests/data/expected/c.txt\n"
        "Fix: no test records tests/data/expected/f.txt; read tests/data/expected/e.txt where it is read, "
        "then git rm tests/data/expected/f.txt\n"
        "Fix: python scripts/fix_expected.py --deduplicate && git add -A tests"
    )
    assert units.duplicate_storages_message([["h.txt", "i.txt"]], {"h.txt", "i.txt"}) == (
        "tests/data/expected/h.txt and tests/data/expected/i.txt store the same content.\n"
        "Fix: no test records tests/data/expected/i.txt; read tests/data/expected/h.txt where it is read, "
        "then git rm tests/data/expected/i.txt"
    )


def test_unrecorded_expected_files_are_units(tmp_path: Path) -> None:
    """A file no line stores and no stored tree holds is a unit of its own, compared with the stored units.

    Files a stored tree's pattern selects belong to that tree, and caches and bytecode are not output.
    """
    expected = tmp_path / "expected"
    for name, text in {
        "m/a.txt": "same\n",
        "m/copy.txt": "same\n",
        "tree/x.py": "X = 1\n",
        "tree/sub/y.py": "same\n",
        "tree/notes.txt": "same\n",
        "lone.py": "X = 1\n",
        "m/__pycache__/c.txt": "same\n",
        "m/.cache/d.txt": "same\n",
        "m/e.pyc": "",
    }.items():
        (path := expected / name).parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    lines = {
        tmp_path / "test_m.refs": [
            units.RefLine("test_a", "", "m/a.txt"),
            units.RefLine("test_tree", "", "tree//*.py"),
        ]
    }
    unrecorded = units.unrecorded_files(lines, expected)
    assert unrecorded == ["lone.py", "m/copy.txt", "tree/notes.txt"]
    assert units.duplicates(lines, expected, unrecorded) == [["m/a.txt", "m/copy.txt", "tree/notes.txt"]]
    assert units.unrecorded_files_message(unrecorded) == (
        "tests/data/expected/lone.py is not used by any test: no .refs line records it.\n"
        "tests/data/expected/m/copy.txt is not used by any test: no .refs line records it.\n"
        "tests/data/expected/tree/notes.txt is not used by any test: no .refs line records it.\n"
        "Fix: if a test compares it, run that test (pytest '<test file>::<test>') and git add -A tests; otherwise "
        "git rm tests/data/expected/lone.py tests/data/expected/m/copy.txt tests/data/expected/tree/notes.txt"
    )


@pytest.mark.parametrize(
    "option",
    ["--apply", "--from-ci", "--repair", "--deduplicate", "--observations", "--drop-uncollected", "--all-environments"],
)
def test_fix_expected_refuses_to_write_in_ci(
    ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], option: str
) -> None:
    """Every command that writes expected files refuses to run while a CI variable is set."""
    monkeypatch.setenv("CI", "true")
    assert _fix_expected(ledger, monkeypatch, option, "x") == 2
    assert f"CI is set: {option} writes expected files, which CI never does. Run it on your machine." in (
        capsys.readouterr().out
    )


def test_ledger_fails_tests_that_compare_nothing(ledger: LedgerProject) -> None:
    """A test that passes without comparing anything fails even when its lines are marked '?'; fix drops them."""
    ledger.write("test_m.py", ONE_TEST)
    ledger.run("suite").assert_outcomes(passed=1)
    (ledger.suite / "test_m.refs").write_text(HEADER + "[test_a]\n\tm/a.txt\t?\n", encoding="utf-8")
    ledger.write("test_m.py", ONE_TEST.replace("    assert_output(OUT)\n", "    pass\n"))
    result = ledger.run("suite")
    result.assert_outcomes(failed=1)
    assert (
        "suite/test_m.py::test_a passed without comparing any expected output, but suite/test_m.refs records "
        "m/a.txt for it in some environments.\n"
        "Fix: make the test compare its output here too; if it should no longer compare anything: "
        "pytest suite/test_m.py::test_a --inline-snapshot=fix"
    ) in result.stdout.str()
    ledger.run("suite/test_m.py::test_a", "--inline-snapshot=fix").assert_outcomes(passed=1)
    assert (ledger.refs(), ledger.files()) == ("", {})


def test_ledger_stale_lines_of_other_environments(
    ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A lane lacking a test fails with a payload that keeps its lines for the environments that have the test.

    Lines of a deleted test, '?' or not, are dropped by a local run and by the same payload.
    """
    ledger.write(
        "test_m.py",
        """
        import os

        import pytest

        from tests.conftest import assert_output


        @pytest.mark.parametrize("case", ["a", *(["b"] if os.environ.get("WITH_B") else [])])
        def test_p(case):
            assert_output(f"{case}\\n")


        def test_gone():
            assert_output("g\\n")
        """,
    )
    monkeypatch.setenv("WITH_B", "1")
    ledger.run("suite").assert_outcomes(passed=3)
    monkeypatch.delenv("WITH_B")
    ci = ledger.run("suite", env=GITHUB)
    ci.assert_outcomes(failed=1, passed=2)
    facts = shared_conftest._describe_facts(shared_conftest.expected_environment_facts())
    lines = _message(ci.stdout.str(), "suite/test_m.refs has lines")
    assert (
        lines[0]
        == f"suite/test_m.refs has lines for suite/test_m.py::test_p[b], which this environment ({facts}) does not "
        "collect."
    )
    assert lines[1].startswith("Fix: python scripts/fix_expected.py --apply '")
    payload = _foreign(next(line for line in ci.stdout.str().splitlines() if line.startswith("dcg-expected-fix: ")))
    monkeypatch.setenv("WITH_B", "1")
    assert _fix_expected(ledger, monkeypatch, "--apply", payload) == 0
    assert "no tests ran" not in capsys.readouterr().out
    assert "[test_p]\na\tm/p[a].txt\nb\tm/p[b].txt\t?\n" in ledger.refs()
    monkeypatch.delenv("WITH_B")
    ledger.run("suite", env=GITHUB).assert_outcomes(passed=2)
    source = (ledger.suite / "test_m.py").read_text(encoding="utf-8")
    ledger.write("test_m.py", source.replace('def test_gone():\n    assert_output("g\\n")\n', ""))
    (ledger.suite / "test_m.refs").write_text(ledger.refs().replace("\tm/gone.txt\n", "\tm/gone.txt\t?\n"))
    flagged = ledger.run("suite", "--inline-snapshot=disable")
    assert (
        "suite/test_m.refs has lines for suite/test_m.py::test_gone, which no longer exists.\n" in flagged.stdout.str()
    )
    assert "Fix: pytest suite/test_m.py --collect-only -q && git add -A" in flagged.stdout.str()
    assert ledger.run("suite/test_m.py", "--collect-only", "-q").ret == 0
    assert "test_gone" not in ledger.refs()
    assert "m/gone.txt" not in ledger.files()


def test_ledger_orphan_sidecar_of_renamed_module(ledger: LedgerProject) -> None:
    """A sidecar whose module is gone fails runs that cannot write; its pasted command or a local run removes it."""
    ledger.write("test_old.py", ONE_TEST)
    ledger.run("suite").assert_outcomes(passed=1)
    (ledger.suite / "test_old.py").rename(ledger.suite / "test_new.py")
    failing = ledger.run("suite", "--inline-snapshot=disable")
    failing.assert_outcomes(failed=2)
    assert (
        "suite/test_old.refs has lines for suite/test_old.py, which no longer exists.\n"
        "Fix: pytest suite/test_old.refs --collect-only -q && git add -A suite"
    ) in failing.stdout.str()
    assert ledger.run("suite/test_old.refs", "--collect-only", "-q").ret == 0
    assert not (ledger.suite / "test_old.refs").exists()
    assert ledger.files() == {}
    (ledger.suite / "test_new.py").rename(ledger.suite / "test_old.py")
    ledger.run("suite").assert_outcomes(passed=1)
    (ledger.suite / "test_old.py").rename(ledger.suite / "test_new.py")
    renamed = ledger.run("suite")
    renamed.assert_outcomes(passed=2)
    assert "expected: removed suite/test_old.refs; suite/test_old.py no longer exists" in renamed.stdout.str()
    assert (ledger.refs("test_old"), ledger.refs("test_new")) == ("", HEADER + "[test_a]\n\tnew/a.txt\n")
    assert ledger.files() == {"new/a.txt": "x\n"}


def test_ledger_moves_units_to_free_labels_only(ledger: LedgerProject) -> None:
    """A unit left to one label moves to it in the next writing run, unless a name differing only by case holds files.

    The run reports every file it changed, other modules' sidecars included, with one command that stages them all.
    """
    _shared(ledger)
    ledger.write(
        "test_n.py", "from tests.conftest import assert_output\n\n\ndef test_same():\n    assert_output('old\\n')\n"
    )
    ledger.run("suite").assert_outcomes(passed=4)
    assert ledger.refs("test_n") == HEADER + "[test_same]\n\tn/same.txt\t= m/y[a].txt\n"
    ledger.store("n/SAME.txt", "unrelated\n")
    ledger.write("test_m.py", "def test_none():\n    pass\n")
    ledger.run("suite").assert_outcomes(passed=2)
    assert ledger.refs("test_n") == HEADER + "[test_same]\n\tn/same.txt\t= m/y[a].txt\n"
    (ledger.expected / "n" / "SAME.txt").unlink()
    ledger.run("suite").assert_outcomes(passed=2)
    assert ledger.refs("test_n") == HEADER + "[test_same]\n\tn/same.txt\t= m/y[a].txt\n"
    ledger.write("test_o.py", ONE_TEST)
    moved = ledger.run("suite/test_o.py")
    assert "expected: moved m/y[a].txt to n/same.txt, the label of every test that uses it" in moved.stdout.str()
    assert (
        "expected: changed suite/data/expected/m/y[a].txt, suite/data/expected/n/same.txt, "
        "suite/data/expected/o/a.txt, suite/test_n.refs, suite/test_o.refs; stage them all: git add -A suite"
    ) in moved.stdout.str()
    assert (ledger.refs("test_n"), ledger.files()) == (
        HEADER + "[test_same]\n\tn/same.txt\n",
        {"n/same.txt": "old\n", "o/a.txt": "x\n"},
    )


def test_ledger_outside_labels_fail(ledger: LedgerProject) -> None:
    """A sidecar line naming a label outside the expected root is a hand edit."""
    outside = ledger.suite / "data" / "outside.txt"
    outside.write_text("in\n", encoding="utf-8")
    ledger.write(
        "test_m.py", "from tests.conftest import assert_output\n\n\ndef test_new():\n    assert_output('in\\n')\n"
    )
    (ledger.suite / "test_m.refs").write_text(HEADER + "[test_new]\n\t../outside.txt\n", encoding="utf-8")
    edited = ledger.run("suite")
    edited.assert_outcomes(failed=2)
    assert (
        "suite/test_m.refs was edited by hand (line 4: '../outside.txt' is not a relative path below "
        "tests/data/expected); pytest writes this file."
    ) in edited.stdout.str()
    assert (ledger.files(), outside.read_text(encoding="utf-8")) == ({}, "in\n")


def test_ledger_missing_file_names_git_add(ledger: LedgerProject) -> None:
    """A stored file missing from the commit is restored with git checkout when git tracks it, else added."""
    ledger.write("test_m.py", ONE_TEST)
    ledger.run("suite").assert_outcomes(passed=1)
    path = ledger.expected / "m" / "a.txt"
    path.unlink()
    untracked = ledger.run("suite", env=GITHUB).stdout.str()
    assert (
        "Fix, if pytest created it on your machine: git add -A suite\n"
        "Or, to record the current output again: pytest suite/test_m.py::test_a && git add -A suite"
    ) in untracked
    ledger.store("m/a.txt", "x\n")
    subprocess.run(["git", "init", "-q"], cwd=ledger.pytester.path, check=True)
    subprocess.run(["git", "add", str(path)], cwd=ledger.pytester.path, check=True)
    path.unlink()
    tracked = ledger.run("suite", env=GITHUB).stdout.str()
    assert (
        "Fix: git checkout HEAD -- suite/data/expected/m/a.txt\n"
        "Or, to record the current output again: pytest suite/test_m.py::test_a && git add -A suite"
    ) in tracked


def test_ledger_fix_restores_overwritten_shared_file(ledger: LedgerProject) -> None:
    """When every sharer of a hand-overwritten file runs, the largest group gets it back; the rest split off."""
    _shared(ledger)
    ledger.run("suite").assert_outcomes(passed=3)
    ledger.store("m/y[a].txt", "garbage\n")
    _shared(ledger, a="new\n")
    fixed = ledger.run("suite", "--inline-snapshot=fix")
    fixed.assert_outcomes(passed=3)
    output = fixed.stdout.str()
    assert "expected: fixed m/y[a].txt in place (2 tests)" in output
    assert "expected: test_y[a] split from 2 tests that share m/y[a].txt; stored at m/y[a]~y[a].txt" in output
    assert "If they should change too" not in output
    assert ledger.files() == {"m/y[a].txt": "old\n", "m/y[a]~y[a].txt": "new\n"}


def test_ledger_empty_directory_is_free(ledger: LedgerProject) -> None:
    """An empty leftover directory does not push a tree to a derived name; quoted commands escape quotes."""
    (ledger.expected / "m" / "tree" / "empty").mkdir(parents=True)
    ledger.write(
        "test_m.py",
        """
        import pytest

        from tests.conftest import assert_generated_modules_output, assert_output


        def test_tree():
            assert_generated_modules_output({("a.py",): "A = 1\\n"})


        @pytest.mark.parametrize("case", ["it's"])
        def test_quote(case):
            assert_output("q\\n")
        """,
    )
    ledger.run("suite/test_m.py::test_tree").assert_outcomes(passed=1)
    assert ledger.refs() == HEADER + "[test_tree]\n\tm/tree/\n"
    quoted = ledger.run("suite", "--inline-snapshot=disable").stdout.str()
    assert "Fix: pytest 'suite/test_m.py::test_quote[it'\"'\"'s]' && git add -A" in quoted


@pytest.mark.parametrize(
    ("refs", "message"),
    [
        pytest.param(HEADER + "[test_a]\n\tm/a.txt\n[test_b]\n\tm/b.txt\t!\n", "1 passed", id="section"),
        pytest.param(HEADER + "\tm/x.txt\n[test_a]\n\tm/a.txt\n", "2 passed", id="module"),
        pytest.param(
            HEADER + "[test_b]\n\tm/b.txt\n[test_a]\n\tm/a.txt\n",
            "suite/test_m.refs is in the form pytest writes.",
            id="order",
        ),
        pytest.param(
            HEADER + "[test_a]\n\tm/a.txt\n\tm/a.txt\t= m/b.txt\n[test_b]\n\tm/b.txt\n", "1 passed", id="conflict"
        ),
        pytest.param("[test_a]\n\tm/a.txt\n[test_b]\n\tm/b.txt\t!\n", "1 passed", id="section-without-header"),
        pytest.param(
            "[test_a]\n\tm/a.txt\n[test_b]\n\tm/b.txt\n",
            "suite/test_m.refs is in the form pytest writes.",
            id="no-header",
        ),
    ],
)
def test_fix_expected_repairs_sidecars(
    ledger: LedgerProject,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    refs: str,
    message: str,
) -> None:
    """--repair drops unreadable lines and re-records only the tests they were in, or the module when unknown.

    The repaired sidecar starts with the header pytest writes, whether or not the edited one kept it.
    """
    ledger.write("test_m.py", ONE_TEST + "\n\ndef test_b():\n    assert_output('y\\n')\n")
    ledger.run("suite").assert_outcomes(passed=2)
    (ledger.suite / "test_m.refs").write_text(refs, encoding="utf-8")
    capfd.readouterr()
    assert _fix_expected(ledger, monkeypatch, "--repair", "suite/test_m.refs") == 0
    assert message in capfd.readouterr().out
    assert ledger.refs() == HEADER + "[test_a]\n\tm/a.txt\n[test_b]\n\tm/b.txt\n"
    assert _fix_expected(ledger, monkeypatch, "--repair", "suite/test_m.py") == 2
    assert "suite/test_m.py is not the .refs sidecar of a test module." in capfd.readouterr().out
    (ledger.pytester.path / "test_out.py").write_text("def test_a():\n    pass\n", encoding="utf-8")
    (ledger.pytester.path / "test_out.refs").write_text(refs, encoding="utf-8")
    assert _fix_expected(ledger, monkeypatch, "--repair", "test_out.refs") == 2
    assert "refused to write expected output; nothing was written:" in capfd.readouterr().out
    assert (ledger.pytester.path / "test_out.refs").read_text(encoding="utf-8") == refs


def _refused_value_item(ledger: LedgerProject, refusal: str) -> tuple[dict[str, object], dict[str, object]]:
    """Record ``ONE_VARYING_TEST`` and return a value payload refused for ``refusal`` and a stale one of its item."""
    from scripts import fix_expected

    ledger.write("test_m.py", ONE_VARYING_TEST)
    ledger.run("suite").assert_outcomes(passed=1)
    ledger.write("test_m.py", ONE_VARYING_TEST.replace("OUT = 'x\\n'", "OUT = 'y\\n'"))
    value = units.decode_payload(fix_expected.payloads_in(ledger.run("suite", env=GITHUB).stdout.str())[0])
    ledger.write("test_m.py", ONE_VARYING_TEST)
    stale = {"facts": _foreign_facts(value["facts"]), "item": value["item"], "stale": True}
    if refusal == "malformed":
        value = {**value, "facts": _foreign_facts(value["facts"]), "digest": "0" * 40}
    return value, stale


@pytest.mark.parametrize("refusal", ["own-class", "malformed"])
def test_ledger_refused_value_payload_takes_the_stale_payloads_of_its_item(
    ledger: LedgerProject, tmp_path: Path, refusal: str
) -> None:
    """A value payload refused for any reason takes every payload of its item with it, under ``skip_rejected`` too.

    The stale payload alone would mark the item's recorded line conditional although the refused value is what shows
    the item runs; the recorded lines and files stay as they are.
    """
    value, stale = _refused_value_item(ledger, refusal)
    recorded = (ledger.refs(), ledger.files())
    apply_file = tmp_path / "apply.json"
    apply_file.write_text(json.dumps({"payloads": [value, stale]}), encoding="utf-8")
    refused = ledger.run(f"--expected-apply={apply_file}", "suite")
    assert refused.ret == pytest.ExitCode.USAGE_ERROR
    assert "payload 2: a value payload of its item is refused (" in refused.stderr.str()
    apply_file.write_text(json.dumps({"payloads": [value, stale], "skip_rejected": True}), encoding="utf-8")
    skipped = ledger.run(f"--expected-apply={apply_file}", "suite").stdout.str()
    assert skipped.count("expected: skipped a payload") == 2
    assert (ledger.refs(), ledger.files()) == recorded
    apply_file.write_text(json.dumps({"payloads": [stale]}), encoding="utf-8")
    ledger.run(f"--expected-apply={apply_file}", "suite")
    assert ledger.refs() != recorded[0]


def test_from_ci_refused_value_payload_takes_the_stale_payloads_of_its_item(
    ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """The script drops a payload that is not a payload of this suite by the same rule: its item's payloads go too."""
    from scripts import fix_expected

    value, stale = _refused_value_item(ledger, "malformed")
    recorded = (ledger.refs(), ledger.files())
    texts = [units.encode_payload(payload, 1 << 20) or "" for payload in (value, stale)]
    monkeypatch.setattr(fix_expected, "ci_logs", lambda _run: "".join(f"dcg-expected-fix: {text}\n" for text in texts))
    capfd.readouterr()
    assert _fix_expected(ledger, monkeypatch, "--from-ci", "7") == 1
    output = capfd.readouterr().out
    assert output.startswith("Skipped:\npayload 1: its digest does not match its value\npayload 2: a value payload of")
    assert (ledger.refs(), ledger.files()) == recorded


@pytest.mark.parametrize("value", ["y\n", "z\n"], ids=["same-content", "other-content"])
def test_ledger_refuses_payloads_of_this_class(
    ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], value: str
) -> None:
    """A payload whose lane is in this environment's class is refused, whatever its tool versions.

    --apply then writes nothing; --from-ci reports it and skips every payload of its item, whose tool versions may
    carry PEP 440 suffixes; the other class's payload applies alone.
    """
    from scripts import fix_expected

    ledger.write("test_m.py", ONE_VARYING_TEST)
    ledger.run("suite").assert_outcomes(passed=1)
    ledger.write("test_m.py", ONE_VARYING_TEST.replace("OUT = 'x\\n'", "OUT = 'y\\n'"))
    payload = units.decode_payload(fix_expected.payloads_in(ledger.run("suite", env=GITHUB).stdout.str())[0])
    ledger.write("test_m.py", ONE_VARYING_TEST)
    local = payload["facts"]
    minor = {tool: f"{local[tool]}.post1+ci" if local[tool] else "" for tool in ("black", "isort")}
    near = units.encode_payload({**payload, "facts": {**local, **minor}}, 1 << 20) or ""
    other = {"value": value, "digest": units.unit_digest(payload["label"], value)}
    far = units.encode_payload({**payload, **other, "facts": {**_foreign_facts(local), **minor}}, 1 << 20) or ""
    refusal = (
        "it comes from the base class, where no declared fact holds, which is this environment's too, so only a local "
        "run changes its output: run: pytest suite/test_m.py::test_a --inline-snapshot=fix && git add -A suite"
    )
    capfd.readouterr()
    assert _fix_expected(ledger, monkeypatch, "--apply", near, far) == pytest.ExitCode.USAGE_ERROR
    assert f"payload 1: {refusal}" in capfd.readouterr().err
    assert (ledger.refs(), ledger.files()) == (HEADER + "[test_a]\n\tm/a.txt\n", {"m/a.txt": "x\n"})
    monkeypatch.setattr(fix_expected, "ci_logs", lambda _run: f"dcg-expected-fix: {near}\ndcg-expected-fix: {far}\n")
    assert _fix_expected(ledger, monkeypatch, "--from-ci", "7") == 0
    skipped = capfd.readouterr().out
    assert f"expected: skipped a payload: {refusal}" in skipped
    assert "a value payload of its item is refused" in skipped
    assert (ledger.refs(), ledger.files()) == (HEADER + "[test_a]\n\tm/a.txt\n", {"m/a.txt": "x\n"})
    assert _fix_expected(ledger, monkeypatch, "--apply", far) == 0
    storage = "m/a@formatter-eq-builtin.txt"
    assert ledger.refs() == HEADER + f"[test_a]\n\tm/a.txt\n\tm/a.txt\t@formatter==builtin\t= {storage}\n"
    assert ledger.files() == {"m/a.txt": "x\n", storage: value}


def test_fix_expected_from_ci_skips_rejected_payloads(
    ledger: LedgerProject, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """--from-ci reports payloads it cannot use instead of stopping; with none left it applies nothing."""
    from scripts import fix_expected

    ledger.write("test_m.py", ONE_TEST)
    ledger.run("suite").assert_outcomes(passed=1)
    monkeypatch.setattr(
        fix_expected, "ci_logs", lambda _run: f"dcg-expected-fix: !!\ndcg-expected-fix: {_encoded([1])}\n"
    )
    capsys.readouterr()
    assert _fix_expected(ledger, monkeypatch, "--from-ci", "7") == 1
    output = capsys.readouterr().out
    assert output.startswith("Skipped:\npayload 1: it is not a dcg-expected-fix payload (")
    assert "payload 2: it is not a dcg-expected-fix payload\nNo dcg-expected-fix payloads to apply.\n" in output


def test_ledger_leaves_a_missing_storage_in_place(ledger: LedgerProject) -> None:
    """A writing run never moves a unit whose stored file is missing to its label; its test still names the gap."""
    ledger.write(
        "test_n.py", "from tests.conftest import assert_output\n\n\ndef test_same():\n    assert_output('old\\n')\n"
    )
    refs = HEADER + "[test_same]\n\tn/same.txt\t= m/gone.txt\n"
    (ledger.suite / "test_n.refs").write_text(refs, encoding="utf-8")
    ledger.write("test_o.py", ONE_TEST)
    ledger.run("suite/test_o.py").assert_outcomes(passed=1)
    assert (ledger.refs("test_n"), ledger.files()) == (refs, {"o/a.txt": "x\n"})
    missing = ledger.run("suite/test_n.py", "--inline-snapshot=disable").stdout.str()
    assert "suite/test_n.refs stores test_same at m/gone.txt, but suite/data/expected/m/gone.txt does not exist." in (
        missing
    )


@needs("symlinks")
def test_ledger_reports_a_refused_sidecar_rewrite(ledger: LedgerProject) -> None:
    """A sidecar resolving outside the tests root is not rewritten into the form pytest writes; the run fails."""
    ledger.write("test_m.py", ONE_TEST)
    ledger.store("m/a.txt", "x\n")
    outside = ledger.pytester.path / "outside.refs"
    outside.write_text("[test_a]\n\tm/a.txt\n", encoding="utf-8")
    (ledger.suite / "test_m.refs").symlink_to(outside)
    result = ledger.run("suite")
    result.assert_outcomes(passed=1)
    assert result.ret == pytest.ExitCode.TESTS_FAILED
    output = result.stdout.str()
    assert "expected: refused to write expected output; nothing was written:\n" in output
    assert "suite/test_m.refs: it resolves to" in output
    assert outside.read_text(encoding="utf-8") == "[test_a]\n\tm/a.txt\n"


@pytest.mark.parametrize(
    ("text", "home", "found"),
    [
        ("/home/alice/work/x", "/home/alice", "/home/alice"),
        ("PATH=/usr/bin:/home/alice/bin", "/home/alice", "/home/alice"),
        ("PATH=/usr/bin", "/home/alice", None),
        ("/h/x", "/h", None),
        ("anything", "/", None),
        ("C:/Users/alice/x", "C:\\Users\\alice", "C:/Users/alice"),
        ("C:\\Users\\alice\\x", "C:\\Users\\alice", "C:\\Users\\alice"),
        ('"C:\\\\Users\\\\alice"', "C:\\Users\\alice", "C:\\\\Users\\\\alice"),
    ],
)
def test_home_directory_in(text: str, home: str, found: str | None) -> None:
    """The detector finds the home directory in every spelling and ignores a short one."""
    result = home_directory_in(text, home)
    if found is None:
        assert result is None
    else:
        assert result == found


def test_refuse_home_directory(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Stored output holding the session's home directory fails the comparison, nested JSON values included."""
    home = str(tmp_path / "developer")
    monkeypatch.setattr(shared_conftest, "_SESSION_HOME", home)
    _refuse_home_directory({"a.py": "clean", "b.bin": b"x", "c.json": {"k": [1, {"n": "clean"}]}})
    with pytest.raises(pytest.fail.Exception, match="holds the home directory"):
        _refuse_home_directory({"a.py": f"path = {home}/x"})
    with pytest.raises(pytest.fail.Exception, match="holds the home directory"):
        _refuse_home_directory({"k": [1, {"n": f"{home}/x"}]})


def test_a_placeholder_home_is_not_the_session_home(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test that sets HOME to a placeholder may store it: the guard compares with the session's own home."""
    monkeypatch.setenv("HOME", "<HOME>")
    monkeypatch.setenv("USERPROFILE", "<HOME>")
    _refuse_home_directory({"a.txt": "<HOME>/x"})
