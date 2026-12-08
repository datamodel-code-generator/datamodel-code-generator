"""Regression tests for malformed CLI input diagnostics."""

from __future__ import annotations

import inspect
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import warnings
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import yaml
from graphql import GraphQLSyntaxError
from graphql import Source as GraphQLSource

from datamodel_code_generator import (
    ClassNameAffixScope,
    DanglingRefWarning,
    DataModelType,
    Error,
    InputFileType,
    InvalidFileFormatError,
    SchemaResourceRefWarning,
    YamlValue,
    enable_debug_message,
    generate,
    snooper_to_methods,
)
from datamodel_code_generator.__main__ import Config, Exit
from datamodel_code_generator.config import GenerateConfig
from datamodel_code_generator.format import Formatter
from datamodel_code_generator.parser.base import Source, dump_templates
from datamodel_code_generator.parser.graphql import GraphQLParser
from datamodel_code_generator.parser.jsonschema import JsonSchemaParser
from datamodel_code_generator.parser.openapi import OpenAPIParser
from tests.capabilities import needs
from tests.conftest import (
    assert_output,
    assert_warnings_contain,
    assert_warnings_do_not_contain,
    stored_expected,
)
from tests.main.conftest import (
    DATA_PATH,
    OPEN_API_DATA_PATH,
    InputFileTypeLiteral,
    assert_generated_model_json_validation,
    run_generate_file_and_assert,
    run_main_and_assert,
    run_main_with_args,
)
from tests.test_http import _SchemaHandler, local_http_server  # ruff: ignore[unused-import] - Register the existing fixture.

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from types import ModuleType
    from typing import Literal


MALFORMED_DATA_PATH = DATA_PATH / "malformed"
TRACEBACK_HEADER = "Traceback (most recent call last)"
ISSUE_SCHEMA = '{"type": "object", "title": "Pet", "properties": {"name": {"type": "string"}}}\n'
UNENCODABLE_HEADER = "# Café 漢"
UNKNOWN_ENCODING_ERROR = "Unable to encode output using encoding 'nosuch': unknown encoding: nosuch"
NON_TEXT_ENCODING_ERROR = (
    "Unable to encode output using encoding 'hex': 'hex' is not a text encoding; "
    "use codecs.encode() to handle arbitrary codecs"
)
ENCODING_ERRORS = pytest.mark.parametrize(
    ("encoding", "message"),
    [("nosuch", UNKNOWN_ENCODING_ERROR), ("hex", NON_TEXT_ENCODING_ERROR)],
    ids=["unknown", "not-text"],
)
UNENCODABLE_METADATA_ERROR = (
    "Unable to encode output using encoding 'latin-1': "
    "'latin-1' codec can't encode character '\\u6f22' in position 236: ordinal not in range(256)"
)

ERROR_CASES: tuple[tuple[str, InputFileTypeLiteral, str], ...] = (
    (
        "truncated_jsonschema.json",
        "jsonschema",
        "Invalid file format for jsonschema at truncated_jsonschema.json",
    ),
    ("bad_openapi.yaml", "openapi", "Invalid file format for openapi at bad_openapi.yaml"),
    ("bad.graphql", "graphql", "Invalid file format for graphql at bad.graphql"),
    ("non_dict_root.yaml", "openapi", "Invalid file format for openapi at non_dict_root.yaml"),
    (
        "pointer_through_scalar_openapi.yaml",
        "openapi",
        "Error at schema path 'pointer_through_scalar_openapi.yaml#/components/schemas/Name'",
    ),
    (
        "pointer_through_scalar.json",
        "jsonschema",
        "Error at schema path 'pointer_through_scalar.json#/definitions/Name': ValidationError",
    ),
    ("wrong_type_properties.json", "jsonschema", "Error at schema path 'wrong_type_properties.json#'"),
    ("required_as_string.json", "jsonschema", "Error at schema path 'required_as_string.json#'"),
    ("enum_as_dict.json", "jsonschema", "Error at schema path 'enum_as_dict.json#'"),
    ("missing_external_ref.json", "jsonschema", "$ref file not found:"),
    ("malformed_external_ref.json", "jsonschema", "truncated_jsonschema.json"),
    ("empty_jsonschema.json", "jsonschema", "Models not found in the input data"),
)

MISSING_INPUT_CASES: tuple[tuple[InputFileTypeLiteral | None, str], ...] = (
    (None, "missing.json"),
    ("jsonschema", "File not found"),
)


def test_output_path_does_not_overwrite_input(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Reject destructive output before the input schema is changed."""
    source = DATA_PATH / "jsonschema" / "person.json"
    input_path = tmp_path / source.name
    shutil.copyfile(source, input_path)

    run_main_and_assert(
        input_path=input_path,
        output_path=input_path,
        input_file_type="jsonschema",
        extra_args=["--output-format", "json"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Output path must not overwrite an input path",
        skip_code_validation=True,
    )
    assert_output(
        f"{input_path.read_text(encoding='utf-8')}\n",
    )


def test_model_metadata_path_does_not_overwrite_input(
    tmp_path: Path,
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Apply the input protection to optional generated artifacts."""
    source = DATA_PATH / "jsonschema" / "person.json"
    input_path = tmp_path / source.name
    shutil.copyfile(source, input_path)

    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--emit-model-metadata", str(input_path)],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Model metadata path must not overwrite an input path",
        output_should_not_exist=True,
    )
    assert_output(
        f"{input_path.read_text(encoding='utf-8')}\n",
    )


@needs("symlinks")
def test_symlinked_output_path_does_not_overwrite_input(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Resolve a file symlink before checking for input overwrite."""
    source = DATA_PATH / "jsonschema" / "person.json"
    input_path = tmp_path / source.name
    shutil.copyfile(source, input_path)
    output_path = tmp_path / "schema-link.json"
    output_path.symlink_to(input_path)

    run_main_and_assert(
        input_path=input_path,
        output_path=output_path,
        input_file_type="jsonschema",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Output path must not overwrite an input path",
        skip_code_validation=True,
    )
    assert_output(
        f"{input_path.read_text(encoding='utf-8')}\n",
    )


@needs("symlinks")
def test_generate_symlinked_output_path_does_not_overwrite_input(tmp_path: Path) -> None:
    """Protect public API inputs when an output keeps its symlink spelling."""
    source = DATA_PATH / "jsonschema" / "person.json"
    input_path = tmp_path / source.name
    shutil.copyfile(source, input_path)
    output_path = tmp_path / "schema-link.json"
    output_path.symlink_to(input_path)

    with pytest.raises(Error, match="Output path must not overwrite an input path"):
        generate(input_path, input_file_type=InputFileType.JsonSchema, output=output_path)

    assert_output(
        f"{input_path.read_text(encoding='utf-8')}\n",
    )


@needs("symlinks")
def test_generate_hardlinked_output_path_does_not_overwrite_input(tmp_path: Path) -> None:
    """Protect public API inputs when an output is a hardlink."""
    source = DATA_PATH / "jsonschema" / "person.json"
    input_path = tmp_path / source.name
    shutil.copyfile(source, input_path)
    output_path = tmp_path / "schema-hardlink.json"
    output_path.hardlink_to(input_path)

    with pytest.raises(Error, match="Output path must not overwrite an input path"):
        generate(input_path, input_file_type=InputFileType.JsonSchema, output=output_path)

    assert_output(
        f"{input_path.read_text(encoding='utf-8')}\n",
    )


def test_generate_list_input_does_not_overwrite_input(tmp_path: Path) -> None:
    """Protect every file supplied through the public list-input API."""
    source = DATA_PATH / "jsonschema" / "person.json"
    input_path = tmp_path / source.name
    shutil.copyfile(source, input_path)

    with pytest.raises(Error, match="Output path must not overwrite an input path"):
        generate([input_path], input_file_type=InputFileType.JsonSchema, output=input_path)

    assert_output(
        f"{input_path.read_text(encoding='utf-8')}\n",
    )


@pytest.mark.parametrize(
    "input_",
    [pytest.param([], id="empty"), pytest.param(["person.json"], id="strings")],
)
def test_generate_list_input_that_is_no_path_list_is_refused(input_: list[str]) -> None:
    """Refuse a list input that is empty or holds anything but paths."""
    with pytest.raises(Error, match="List input is only supported for file path lists"):
        generate(input_, input_file_type=InputFileType.JsonSchema)


def test_json_input_directory_is_a_clean_cli_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A directory given with ``--input-file-type json`` is refused: the sample has to be a file."""
    source_path = tmp_path / "samples"
    source_path.mkdir()
    (source_path / "sample.json").write_text('{"name": "dcg"}\n', encoding="utf-8")

    run_main_and_assert(
        input_path=source_path,
        output_path=tmp_path / "output.py",
        input_file_type="json",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Input must be a file for InputFileType.Json",
        output_should_not_exist=True,
    )


@pytest.mark.parametrize(("entrypoint", "update_lock"), [("api", False), ("cli", False), ("api", True), ("cli", True)])
@pytest.mark.parametrize("layout", ["sibling", "child", "same"])
@pytest.mark.parametrize("metadata_location", [None, "inside", "outside"])
@pytest.mark.parametrize("input_file_type", [InputFileType.JsonSchema, InputFileType.Auto])
def test_output_path_can_write_inside_input_directory(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    entrypoint: Literal["api", "cli"],
    layout: str,
    metadata_location: str | None,
    input_file_type: InputFileType,
    update_lock: bool,
) -> None:
    """Repeated API and CLI generation retain inputs and ignore their own artifacts."""
    source = DATA_PATH / "jsonschema" / "person.json"
    input_path = tmp_path / "schemas"
    input_path.mkdir()
    shutil.copyfile(source, input_path / source.name)
    output_path = {"sibling": tmp_path / "generated", "child": input_path / "generated", "same": input_path}[layout]
    metadata = None
    if metadata_location is not None:
        metadata = (input_path if metadata_location == "inside" else tmp_path) / "model_map.json"
    for run in range(2):
        match entrypoint:
            case "api":
                run_generate_file_and_assert(
                    input_path=input_path,
                    output_path=output_path,
                    input_file_type=input_file_type,
                    disable_timestamp=True,
                    formatters=[Formatter.BUILTIN],
                    emit_model_metadata=metadata,
                    update_lock=update_lock,
                    lockfile=tmp_path / "refs.lock",
                    name="tree",
                )
            case _:
                extra_args = ["--disable-timestamp", "--formatters", "builtin"]
                if metadata is not None:
                    extra_args.extend(["--emit-model-metadata", str(metadata)])
                if update_lock:
                    extra_args.extend(["--update-lock", "--lockfile", str(tmp_path / "refs.lock")])
                run_main_and_assert(
                    input_path=input_path,
                    output_path=output_path,
                    input_file_type="jsonschema" if input_file_type == InputFileType.JsonSchema else None,
                    extra_args=extra_args,
                    name="tree",
                    capsys=capsys,
                    assert_no_stderr=input_file_type == InputFileType.JsonSchema,
                )
        py_compile.compile(str(output_path / "person.py"), doraise=True)
        if run == 0:
            init_path = output_path / "__init__.py"
            init_path.write_text(init_path.read_text(encoding="utf-8").rstrip(), encoding="utf-8")
            module_path = output_path / "person.py"
            module_path.write_text(
                module_path.read_text(encoding="utf-8").replace(
                    "from __future__ import annotations", "from __future__ import annotations  # generated: model", 1
                ),
                encoding="utf-8",
            )
    assert_output(
        f"{(input_path / source.name).read_text(encoding='utf-8')}\n",
    )


def test_invalid_pyproject_configuration_is_a_clean_cli_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Invalid pyproject values report a usage error instead of a traceback."""
    shutil.copyfile(DATA_PATH / "config" / "pyproject_invalid_target.toml", tmp_path / "pyproject.toml")
    monkeypatch.chdir(tmp_path)

    run_main_with_args(
        [],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Invalid configuration: 1 validation error for Config",
    )


@pytest.mark.parametrize(
    ("setting", "message"),
    [
        pytest.param(
            'http-headers = "Authorization: x"', "Invalid http_headers value: 'Authorization: x'", id="http-headers"
        ),
        pytest.param("http-query-parameters = 5", "Invalid http_query_parameters value: 5", id="http-query-parameters"),
    ],
)
def test_pyproject_http_pairs_that_are_no_list_are_a_clean_cli_error(
    setting: str,
    message: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An HTTP header or query parameter setting of pyproject.toml that is no list is refused, naming its value."""
    (tmp_path / "pyproject.toml").write_text(f"[tool.datamodel-codegen]\n{setting}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    run_main_with_args([], expected_exit=Exit.ERROR, capsys=capsys, expected_stderr_contains=message)


def test_http_header_without_a_colon_is_a_clean_cli_error(capsys: pytest.CaptureFixture[str]) -> None:
    """A ``--http-headers`` value without the separator is refused, naming the value."""
    run_main_with_args(
        ["--http-headers", "NoColon"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Invalid http header: 'NoColon'",
    )


def test_pyproject_http_pairs_may_be_written_as_arrays(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A header of pyproject.toml written as a ``[name, value]`` array is taken as the pair it is."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.datamodel-codegen]\nhttp-headers = [["X-Token", "secret"]]\nhttp-query-parameters = [["page", "1"]]\n',
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    input_path = tmp_path / "pet.json"
    input_path.write_text(
        '{"title": "Pet", "type": "object", "properties": {"name": {"type": "string"}}}\n', encoding="utf-8"
    )

    run_main_and_assert(
        input_path=input_path,
        output_path=tmp_path / "o.py",
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp", "--formatters", "builtin"],
    )


@pytest.mark.allow_direct_assert("states the facts of the public Config class, which writes no output")
def test_config_takes_unset_values_and_item_access() -> None:
    """The public ``Config`` keeps ``None`` for its optional settings and reads settings by item or ``get``."""
    config = Config(http_headers=None, url=None, class_name_affix_scope=None)

    assert config.http_headers is None
    assert config["url"] is None
    assert config.get("class_name_affix_scope") is ClassNameAffixScope.All
    assert Config(class_name_affix_scope=ClassNameAffixScope.Enums).class_name_affix_scope is ClassNameAffixScope.Enums


@pytest.mark.parametrize(
    ("suffix", "inside_output", "input_file_type", "header", "yaml_key"),
    [
        (".schema", False, "jsonschema", None, None),
        (".py", False, "jsonschema", None, None),
        (".py", True, "jsonschema", None, None),
        (".py", True, None, None, None),
        (".json", False, "jsonschema", "\n", None),
        (".py", True, "jsonschema", "# Shared copyright header", None),
        (".py", True, "jsonschema", "# Shared copyright header", "Alias = model"),
        (".py", True, "jsonschema", "# Shared copyright header", "Alias = lambda x"),
        (".py", True, "jsonschema", "# Shared copyright header", "from module import name"),
        (".py", True, "jsonschema", "# Shared copyright header", "class Model"),
    ],
)
def test_directory_input_preserves_nonstandard_schema_files(
    tmp_path: Path,
    suffix: str,
    inside_output: bool,
    input_file_type: InputFileTypeLiteral | None,
    header: str | None,
    yaml_key: str | None,
) -> None:
    """Output location and suffix alone cannot identify a generated artifact."""
    input_path = tmp_path / "schemas"
    output_path = input_path / "generated"
    output_path.mkdir(parents=True)
    source_path = (output_path if inside_output else input_path) / f"person{suffix}"
    shutil.copyfile(DATA_PATH / "jsonschema" / "person.json", source_path)
    source_text = source_path.read_text(encoding="utf-8")
    if yaml_key is not None:
        source_text = yaml.safe_dump({yaml_key: {}, **json.loads(source_text)}, sort_keys=False)
    if header is not None and header.strip():
        source_path.write_text(f"{header}\n{source_text}", encoding="utf-8")
    original_source = tmp_path / "original-schema.txt"
    shutil.copyfile(source_path, original_source)
    module_path = output_path / ("generated/person.py" if inside_output else "person.py")
    extra_args = ["--disable-timestamp", "--formatters", "builtin"]
    if header is not None:
        extra_args.extend(["--custom-file-header", header])
    for _ in range(2):
        run_main_and_assert(
            input_path=input_path,
            output_path=output_path,
            input_file_type=input_file_type,
            extra_args=extra_args,
            # The output tree also contains the intentionally non-Python .py input.
            skip_code_validation=yaml_key is not None,
            name="tree",
        )
        generated = module_path.read_text(encoding="utf-8")
        if header is not None:
            if header.strip():
                generated = generated.removeprefix(header + "\n\n")
            generated = f"# generated by datamodel-codegen:\n#   filename:  person.json\n\n{generated}"
        else:
            generated = generated.replace(
                f"#   filename:  {source_path.relative_to(input_path).as_posix()}", "#   filename:  person.json"
            )
        assert_output(generated, name="model", suffix=".py")
    assert_output(original_source.read_text(encoding="utf-8"), name="source")
    assert_output(source_path.read_text(encoding="utf-8"), name="source")


@pytest.mark.parametrize(("mode", "trailing"), [("prepend", "\n\n"), ("prepend", "\r\n\r\n"), ("replace", "\n\n")])
@pytest.mark.parametrize("comment_header", [False, True])
def test_directory_input_custom_header_trailing_newlines(
    tmp_path: Path, mode: str, trailing: str, comment_header: bool
) -> None:
    """Recognize the emitted prepend/replace header without changing its output."""
    input_path = tmp_path / "schemas"
    input_path.mkdir()
    shutil.copyfile(DATA_PATH / "jsonschema" / "person.json", input_path / "person.json")
    output_path = input_path / "generated"
    header = (DATA_PATH / "custom_file_header.txt").read_text(encoding="utf-8").rstrip("\r\n") if comment_header else ""
    for _ in range(2):
        run_main_and_assert(
            input_path=input_path,
            output_path=output_path,
            input_file_type="jsonschema",
            extra_args=[
                "--disable-timestamp",
                "--formatters",
                "builtin",
                "--custom-file-header",
                header + trailing,
                "--custom-file-header-mode",
                mode,
            ],
            name="tree",
        )
        generated = (output_path / "person.py").read_text(encoding="utf-8")
        if mode == "prepend":
            generated = generated.removeprefix(header + "\n#\n")
        else:
            generated = generated.removeprefix(header + "\n\n")
            generated = f"# generated by datamodel-codegen:\n#   filename:  person.json\n\n{generated}"
        assert_output(generated, name="model", suffix=".py")


@needs("symlinks")
@pytest.mark.parametrize("target_inside", [False, True])
def test_directory_input_excludes_metadata_symlink_spellings(tmp_path: Path, target_inside: bool) -> None:
    """Exclude both a configured metadata symlink and its in-directory target."""
    input_path = tmp_path / "schemas"
    input_path.mkdir()
    shutil.copyfile(DATA_PATH / "jsonschema" / "person.json", input_path / "person.json")
    output_path = tmp_path / "generated"
    metadata = input_path / "model_map.json"
    metadata.symlink_to((input_path if target_inside else tmp_path) / "metadata.json")
    for _ in range(2):
        run_main_and_assert(
            input_path=input_path,
            output_path=output_path,
            input_file_type="jsonschema",
            extra_args=["--disable-timestamp", "--formatters", "builtin", "--emit-model-metadata", str(metadata)],
            name="tree",
        )


def test_directory_input_does_not_ignore_unrelated_bytecode(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A Python cache is excluded only when its source is recognized as generated output."""
    input_path = tmp_path / "schemas"
    output_path = input_path / "generated"
    output_path.mkdir(parents=True)
    schema_path = output_path / "schema.py"
    shutil.copyfile(DATA_PATH / "jsonschema" / "simple_string.json", schema_path)
    py_compile.compile(str(schema_path), doraise=True)
    run_main_and_assert(
        input_path=input_path,
        output_path=output_path,
        input_file_type="jsonschema",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="codec can't decode",
        extra_args=["--formatters", "builtin"],
    )


def test_directory_input_retains_type_aliases_without_future_imports(tmp_path: Path) -> None:
    """Recognize generated assignment-only modules without parsing target-version syntax."""
    source_path = tmp_path / "schemas"
    source_path.mkdir()
    shutil.copyfile(DATA_PATH / "jsonschema" / "external_collapse" / "child.json", source_path / "child.json")
    for run in range(2):
        run_main_and_assert(
            input_path=source_path,
            output_path=source_path,
            input_file_type="jsonschema",
            extra_args=[
                "--disable-timestamp",
                "--formatters",
                "builtin",
                "--use-type-alias",
                "--target-python-version",
                "3.12",
                "--disable-future-imports",
            ],
            name="tree",
            skip_code_validation=sys.version_info < (3, 12),
        )
        if run == 0:
            module_path = source_path / "child.py"
            module_path.write_text(
                module_path.read_text(encoding="utf-8").rstrip() + "  # alias: generated\n", encoding="utf-8"
            )


def test_directory_auto_input_does_not_infer_from_generated_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A directory containing only previous output has no schema to infer."""
    source_path = tmp_path / "schemas"
    source_path.mkdir()
    shutil.copyfile(stored_expected(DATA_PATH / "expected" / "main" / "person.py"), source_path / "person.py")
    run_main_and_assert(
        input_path=source_path,
        output_path=source_path,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=f"No file found in: {source_path}",
        extra_args=["--formatters", "builtin"],
    )


def test_directory_auto_input_without_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A directory that holds only directories has no file to infer the input type from."""
    source_path = tmp_path / "schemas"
    (source_path / "empty").mkdir(parents=True)
    run_main_and_assert(
        input_path=source_path,
        output_path=tmp_path / "models",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=f"No file found in: {source_path}",
        extra_args=["--formatters", "builtin"],
    )


def test_empty_directory_auto_input_is_not_reported_as_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A directory that exists without a file is reported as one without a file, not as not found (#7798)."""
    source_path = tmp_path / "emptydir"
    source_path.mkdir()
    run_main_and_assert(
        input_path=source_path,
        output_path=tmp_path / "models.py",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=f"No file found in: {source_path}",
        extra_args=["--formatters", "builtin"],
        output_should_not_exist=True,
    )


def test_missing_auto_input_is_reported_as_not_found(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A path that does not exist keeps the not found message when the input type is detected (#7798)."""
    missing_path = tmp_path / "missing.json"
    run_main_and_assert(
        input_path=missing_path,
        output_path=tmp_path / "models.py",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=f"File not found: {missing_path}",
        extra_args=["--formatters", "builtin"],
        output_should_not_exist=True,
    )


@pytest.mark.parametrize(
    ("create_directory", "message"),
    [(False, "File not found: {first}"), (True, "No file found in: {first}")],
    ids=["missing-path", "empty-directory"],
)
def test_generate_names_the_first_input_of_a_list_that_has_no_file(
    tmp_path: Path, create_directory: bool, message: str
) -> None:
    """A list of inputs reports its first path with the message of what is wrong with it, not the list (#7798)."""
    first = tmp_path / "first"
    if create_directory:
        first.mkdir()
    with pytest.raises(Error, match=rf"^{re.escape(message.format(first=first))}$"):
        generate([first, tmp_path / "second.json"], output=tmp_path / "models.py")


@pytest.mark.parametrize(
    ("directory_name", "extra_args"),
    [
        pytest.param("output", (), id="plain"),
        pytest.param("output", ("--check",), id="plain-check"),
        pytest.param("output.py.d", (), id="dotted"),
        pytest.param("output.py.d", ("--check",), id="dotted-check"),
    ],
)
def test_single_module_output_directory_is_a_clean_cli_error(
    directory_name: str,
    extra_args: tuple[str, ...],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Single-module output rejects existing plain and dotted directories."""
    output_path = tmp_path / directory_name
    output_path.mkdir()

    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "person.json",
        output_path=output_path,
        input_file_type="jsonschema",
        extra_args=extra_args,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Single-module output requires a file path, not a directory",
    )


def test_modular_output_file_is_a_clean_cli_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Modular output rejects an existing file at the output path and leaves it untouched."""
    existing_file = DATA_PATH / "expected" / "main" / "person.py"
    output_path = tmp_path / "output"

    run_main_and_assert(
        input_path=DATA_PATH / "openapi" / "modular.yaml",
        output_path=output_path,
        input_file_type="openapi",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr="Modular references require an output directory, not a file\n",
        copy_files=[(stored_expected(existing_file), output_path)],
    )
    assert_output(output_path.read_text(encoding="utf-8"), suffix=".py")


def test_modular_output_below_a_file_names_the_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A file above the output path is named as the path that is not a directory, not the modular output refusal."""
    occupied_path = tmp_path / "occupied"

    run_main_and_assert(
        input_path=DATA_PATH / "openapi" / "modular.yaml",
        output_path=occupied_path / "output",
        input_file_type="openapi",
        extra_args=["--formatters", "builtin"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=f"Output path cannot be created: Not a directory: {occupied_path}\n",
        copy_files=[(stored_expected(DATA_PATH / "expected" / "main" / "person.py"), occupied_path)],
    )


_LAYOUT_MISMATCHES = {
    "module-onto-directory": (
        DATA_PATH / "jsonschema" / "person.json",
        "jsonschema",
        "Single-module output requires a file path, not a directory",
    ),
    "package-onto-file": (
        DATA_PATH / "openapi" / "modular.yaml",
        "openapi",
        "Modular references require an output directory, not a file",
    ),
}
_LAYOUT_RUNS = {
    "direct": [],
    "check": ["--check"],
    "json": ["--output-format", "json"],
    "update-lock": ["--update-lock", "--lockfile", "refs.lock"],
    "jobs": ["--all-jobs"],
    "jobs-json": ["--all-jobs", "--output-format", "json"],
    "jobs-check": ["--all-jobs", "--check"],
}


def _occupy_output(output: Path, layout: str) -> None:
    """Hold an existing directory at the output of a single module, an existing file at the output of a package."""
    if layout == "module-onto-directory":
        output.mkdir()
        (output / "kept.py").write_text("kept = 1\n", encoding="utf-8")
    else:
        output.write_text("kept = 1\n", encoding="utf-8")


def _written_files(root: Path) -> str:
    """Name every file below a run's directory, other than its project config, with its text."""
    return "".join(
        f"{path.relative_to(root).as_posix()}: {path.read_text(encoding='utf-8')}"
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.name != "pyproject.toml"
    )


@pytest.mark.parametrize("run", _LAYOUT_RUNS)
@pytest.mark.parametrize("layout", _LAYOUT_MISMATCHES)
def test_output_layout_mismatch_is_refused_by_every_run(
    layout: str,
    run: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A run that writes, stages or checks its output refuses a generation whose layout cannot replace it.

    It gives the refusal of a direct write, and leaves the output as it was and writes nothing (#4497, #5617).
    """
    source, input_file_type, message = _LAYOUT_MISMATCHES[layout]
    _occupy_output(tmp_path / "out", layout)
    options = _LAYOUT_RUNS[run]
    if options[:1] == ["--all-jobs"]:
        (tmp_path / "pyproject.toml").write_text(
            "[tool.datamodel-codegen.jobs.models]\n"
            f"input = '{source.as_posix()}'\ninput-file-type = '{input_file_type}'\noutput = 'out'\n",
            encoding="utf-8",
        )
    else:
        options = ["--input", str(source), "--input-file-type", input_file_type, "--output", "out", *options]
    monkeypatch.chdir(tmp_path)
    run_main_with_args(
        [*options, "--formatters", "builtin", "--disable-timestamp"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=f"{message}\n",
    )
    assert_output(_written_files(tmp_path))


@pytest.mark.parametrize("layout", _LAYOUT_MISMATCHES)
def test_generate_with_a_lock_update_refuses_an_output_layout_mismatch(
    layout: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`generate()` publishing with a lock update refuses the layout mismatch a direct write refuses (#4497)."""
    source, input_file_type, message = _LAYOUT_MISMATCHES[layout]
    _occupy_output(output := tmp_path / "out", layout)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(Error, match=f"^{re.escape(message)}$"):
        generate(
            source,
            input_file_type=InputFileType(input_file_type),
            output=output,
            update_lock=True,
            lockfile=tmp_path / "refs.lock",
            formatters=[Formatter.BUILTIN],
            disable_timestamp=True,
        )
    assert_output(_written_files(tmp_path))


def test_model_metadata_directory_is_a_clean_cli_error(
    output_file: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Model metadata rejects a directory destination before generation writes output."""
    metadata_path = tmp_path / "metadata.json"
    metadata_path.mkdir()

    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--emit-model-metadata", str(metadata_path)],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Model metadata output requires a file path, not a directory",
        output_should_not_exist=True,
    )


@pytest.mark.parametrize("scopes", [(), ("--openapi-scopes", "schemas", "api")], ids=["models", "api-scope"])
@pytest.mark.parametrize(
    ("documents", "location"),
    [
        pytest.param({"input.json": {"components": []}}, "input.json#/components", id="components-list"),
        pytest.param({"input.json": {"components": None}}, "input.json#/components", id="components-null"),
        pytest.param(
            {"input.json": {"components": {"schemas": []}}}, "input.json#/components/schemas", id="schemas-list"
        ),
        pytest.param(
            {
                "input.json": {"components": {"schemas": {"S": {"$ref": "other.json#/definitions/X"}}}},
                "other.json": {"components": [], "definitions": {"X": {"type": "string"}}},
            },
            "other.json#/components",
            id="components-list-of-a-referenced-document",
        ),
    ],
)
def test_openapi_components_that_is_no_object_is_a_clean_cli_error(
    documents: dict[str, dict[str, YamlValue]],
    location: str,
    scopes: tuple[str, ...],
    tmp_path: Path,
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Report components or its schemas section that is no object as the api scope does, in every scope (#6104)."""
    head = {"openapi": "3.0.3", "info": {"title": "t", "version": "1"}, "paths": {}}
    for name, document in documents.items():
        (tmp_path / name).write_text(json.dumps({**head, **document}), encoding="utf-8")

    run_main_and_assert(
        input_path=tmp_path / "input.json",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=scopes,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=f"Error at schema path '{location}': API_INVALID_OBJECT: expected an object",
        output_should_not_exist=True,
    )


@pytest.mark.parametrize(
    ("input_path", "extra_args", "expected_stderr_contains"),
    [
        pytest.param(
            DATA_PATH / "jsonschema" / "person.json",
            ("--custom-formatters", "missing_custom_formatter"),
            "Unable to import custom formatter 'missing_custom_formatter'",
            id="custom-formatter-import",
        ),
        pytest.param(
            DATA_PATH / "jsonschema" / "encoding_test.json",
            ("--encoding", "shift_jis"),
            "Unable to decode input using encoding 'shift_jis'",
            id="input-encoding",
        ),
    ],
)
def test_cli_input_errors_are_clean(
    input_path: Path,
    extra_args: tuple[str, ...],
    expected_stderr_contains: str,
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Custom formatter imports and input decoding report CLI errors without tracebacks."""
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=extra_args,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=expected_stderr_contains,
        output_should_not_exist=True,
    )


_OPENAPI_HEAD = 'openapi: "3.0.3"\ninfo: {title: T, version: "1"}\n'
_PETS = "  /pets:\n    get:\n      responses: {'200': {description: ok}}\n"


@pytest.mark.parametrize(
    ("document", "scopes", "expected_stderr_contains"),
    [
        pytest.param(
            f"{_OPENAPI_HEAD}paths: {{}}\ncomponents: []\n",
            ("schemas",),
            "Error at schema path 'api.yaml#/components': API_INVALID_OBJECT: expected an object\n",
            id="components-list",
        ),
        pytest.param(
            f"{_OPENAPI_HEAD}paths: {{}}\ncomponents:\n",
            ("schemas",),
            "Error at schema path 'api.yaml#/components': API_INVALID_OBJECT: expected an object\n",
            id="components-null",
        ),
        pytest.param(
            f"{_OPENAPI_HEAD}paths: {{}}\ncomponents:\n  schemas: []\n",
            ("schemas",),
            "Error at schema path 'api.yaml#/components/schemas': API_INVALID_OBJECT: expected an object\n",
            id="schemas-list",
        ),
        pytest.param(
            f"{_OPENAPI_HEAD}paths: {{}}\ncomponents:\n  schemas:\n    Pet:\n      allOf: 5\n",
            ("schemas",),
            "Error at schema path 'api.yaml#/components/schemas/Pet': ValidationError: 1 validation error for "
            "JsonSchemaObject\nallOf\n  Input should be a valid list",
            id="all-of-number",
        ),
        pytest.param(
            f"{_OPENAPI_HEAD}paths: []\n",
            ("paths",),
            "Error at schema path 'api.yaml/#/paths': API_INVALID_OBJECT: expected an object\n",
            id="paths-list",
        ),
        pytest.param(
            f"{_OPENAPI_HEAD}paths:\n  parameters: 5\n{_PETS}",
            ("paths",),
            "Error at schema path 'api.yaml/#/paths/parameters': API_INVALID_OBJECT: expected parameter array\n",
            id="paths-parameters-number",
        ),
        pytest.param(
            f"{_OPENAPI_HEAD}paths:\n  /pets: 5\n",
            ("paths",),
            "Error at schema path 'api.yaml/#/paths//pets': API_INVALID_OBJECT: expected an object\n",
            id="path-item-number",
        ),
        pytest.param(
            f"{_OPENAPI_HEAD}paths:\n{_PETS}    parameters:\n",
            ("paths",),
            "Error at schema path 'api.yaml/#/paths//pets/parameters': API_INVALID_OBJECT: expected parameter array\n",
            id="path-item-parameters-null",
        ),
        pytest.param(
            f"{_OPENAPI_HEAD}paths:\n  /pets:\n    get: 5\n",
            ("paths",),
            "Error at schema path 'api.yaml/#/paths//pets/get': API_INVALID_OBJECT: expected an object\n",
            id="operation-number",
        ),
        pytest.param(
            f"{_OPENAPI_HEAD}paths: {{}}\nwebhooks: []\n",
            ("webhooks",),
            "Error at schema path 'api.yaml/#/webhooks': API_INVALID_OBJECT: expected an object\n",
            id="webhooks-list",
        ),
        pytest.param(
            f"{_OPENAPI_HEAD}paths: {{}}\ncomponents:\n  requestBodies:\n    Pet: 5\n",
            ("requestbodies",),
            "Error at schema path 'api.yaml/#/components/requestBodies/Pet': API_INVALID_OBJECT: expected an object\n",
            id="request-body-number",
        ),
    ],
)
def test_openapi_section_of_the_wrong_type_names_its_location(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    document: str,
    scopes: tuple[str, ...],
    expected_stderr_contains: str,
) -> None:
    """A section that the schemas or paths walk reads, of the wrong type, is the API scope's located error."""
    input_path = tmp_path / "api.yaml"
    input_path.write_text(document, encoding="utf-8")
    run_main_and_assert(
        input_path=input_path,
        output_path=tmp_path / "model.py",
        input_file_type="openapi",
        extra_args=["--openapi-scopes", *scopes],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=expected_stderr_contains,
        output_should_not_exist=True,
    )


@pytest.mark.parametrize("directory_input", [False, True])
def test_missing_custom_file_header_is_a_clean_cli_error(
    output_file: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    directory_input: bool,
) -> None:
    """Custom header I/O failures report a CLI error without a traceback."""
    header_path = tmp_path / "missing-header.txt"
    input_path = DATA_PATH / "jsonschema" / "person.json"
    if directory_input:
        input_path = tmp_path / "schemas"
        input_path.mkdir()
        shutil.copyfile(DATA_PATH / "jsonschema" / "person.json", input_path / "person.json")
        output_file = input_path / "generated"

    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--custom-file-header-path", str(header_path)],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Unable to read custom file header",
        output_should_not_exist=True,
    )


def test_remote_lock_modes_are_mutually_exclusive_in_public_config() -> None:
    """The public config model preserves the parser's remote lock policy guard."""
    with pytest.raises(ValueError, match="--update-lock and --locked cannot be used together"):
        GenerateConfig(update_lock=True, locked=True)


def test_missing_input_conflict_preserves_missing_file_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Do not replace the established missing-input diagnostic with a conflict."""
    missing_path = tmp_path / "missing.json"
    run_main_and_assert(
        input_path=missing_path,
        output_path=missing_path,
        input_file_type="jsonschema",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="File not found",
        output_should_not_exist=True,
    )


def test_output_and_model_metadata_paths_must_differ(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Reject two generated artifacts targeting the same path."""
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--emit-model-metadata", str(output_file)],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Output and model metadata paths must be different",
        output_should_not_exist=True,
    )


@pytest.mark.parametrize("target", ["input", "output", "metadata"])
@pytest.mark.allow_direct_assert
def test_lockfile_path_conflicts_are_rejected_before_writing(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    target: str,
) -> None:
    """The CLI refuses a lock path that aliases any generated or source artifact."""
    source = tmp_path / "schema.json"
    source.write_text('{"title":"Schema","type":"object"}', encoding="utf-8")
    lockfile = source if target == "input" else tmp_path / "remote.lock"
    output = lockfile if target == "output" else tmp_path / "output.py"
    extra_args = ["--update-lock", "--lockfile", str(lockfile)]
    if target == "metadata":
        extra_args.extend(["--emit-model-metadata", str(lockfile)])

    run_main_and_assert(
        input_path=source,
        output_path=output,
        input_file_type="jsonschema",
        extra_args=extra_args,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Remote lock",
        output_should_not_exist=target != "input",
    )
    assert source.read_text(encoding="utf-8") == '{"title":"Schema","type":"object"}'
    assert not (tmp_path / "remote.lock").exists()


@pytest.mark.allow_direct_assert
def test_public_api_rejects_lockfile_output_conflicts_before_writing(tmp_path: Path) -> None:
    """Public generation shares the CLI's lockfile preflight protection."""
    source = tmp_path / "schema.json"
    source.write_text('{"title":"Schema","type":"object"}', encoding="utf-8")
    lockfile = tmp_path / "remote.lock"

    with pytest.raises(Error, match="Output and Remote lock paths must be different"):
        generate(
            source,
            input_file_type=InputFileType.JsonSchema,
            output=lockfile,
            lockfile=lockfile,
            update_lock=True,
        )

    assert not lockfile.exists()


@pytest.mark.allow_direct_assert
def test_cli_rejects_lockfile_inside_directory_input(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A directory input cannot contain the lock that generation may replace."""
    input_directory = tmp_path / "schemas"
    input_directory.mkdir()
    (input_directory / "schema.json").write_text('{"title":"Schema","type":"object"}', encoding="utf-8")
    lockfile = input_directory / "remote.lock"

    run_main_and_assert(
        input_path=input_directory,
        output_path=tmp_path / "output",
        input_file_type="jsonschema",
        extra_args=["--update-lock", "--lockfile", str(lockfile)],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Remote lock path must not be inside an input directory",
        output_should_not_exist=True,
    )
    assert not lockfile.exists()


@pytest.mark.allow_direct_assert
def test_cli_rejects_default_project_lock_inside_root_directory_input(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The project-root default lock is unsafe when the project root is the input."""
    project = tmp_path / "project"
    project.mkdir()
    (project / "pyproject.toml").write_text("[tool.datamodel-codegen]\n", encoding="utf-8")
    (project / "schema.json").write_text('{"title":"Schema","type":"object"}', encoding="utf-8")
    monkeypatch.chdir(project)

    run_main_and_assert(
        input_path=project,
        output_path=tmp_path / "output",
        input_file_type="jsonschema",
        extra_args=["--update-lock"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Remote lock path must not be inside an input directory",
        output_should_not_exist=True,
    )
    assert not (project / "datamodel-codegen.lock").exists()


@needs("symlinks")
@pytest.mark.allow_direct_assert
def test_cli_rejects_resolved_lockfile_alias_inside_directory_input(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Containment checks resolve an existing symlinked parent of the lock path."""
    input_directory = tmp_path / "schemas"
    input_directory.mkdir()
    (input_directory / "schema.json").write_text('{"title":"Schema","type":"object"}', encoding="utf-8")
    alias_directory = tmp_path / "schema-alias"
    alias_directory.symlink_to(input_directory, target_is_directory=True)
    lockfile = alias_directory / "remote.lock"

    run_main_and_assert(
        input_path=input_directory,
        output_path=tmp_path / "output",
        input_file_type="jsonschema",
        extra_args=["--update-lock", "--lockfile", str(lockfile)],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Remote lock path must not be inside an input directory",
        output_should_not_exist=True,
    )
    assert not lockfile.exists()


@pytest.mark.allow_direct_assert
def test_public_api_rejects_lockfile_inside_any_listed_directory_input(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """List input preflight covers every directory, not only the first one."""
    input_directories = [tmp_path / "first", tmp_path / "second"]
    for index, directory in enumerate(input_directories):
        directory.mkdir()
        (directory / f"schema{index}.json").write_text(
            json.dumps({"title": f"Schema{index}", "type": "object"}),
            encoding="utf-8",
        )
    lockfile = input_directories[1] / "remote.lock"
    monkeypatch.chdir(tmp_path)

    with pytest.raises(Error, match="Remote lock path must not be inside an input directory"):
        generate(
            [directory.relative_to(tmp_path) for directory in input_directories],
            input_file_type=InputFileType.JsonSchema,
            lockfile=lockfile,
            update_lock=True,
        )

    assert not lockfile.exists()


@needs("symlinks")
@pytest.mark.allow_direct_assert
def test_public_api_rejects_lockfile_inside_resolved_directory_input_alias(tmp_path: Path) -> None:
    """A symlink-spelled directory input protects its resolved contents too."""
    input_directory = tmp_path / "schemas"
    input_directory.mkdir()
    (input_directory / "schema.json").write_text('{"title":"Schema","type":"object"}', encoding="utf-8")
    input_alias = tmp_path / "schema-alias"
    input_alias.symlink_to(input_directory, target_is_directory=True)
    lockfile = input_directory / "remote.lock"

    with pytest.raises(Error, match="Remote lock path must not be inside an input directory"):
        generate(
            input_alias,
            input_file_type=InputFileType.JsonSchema,
            lockfile=lockfile,
            update_lock=True,
        )

    assert not lockfile.exists()


@pytest.mark.allow_direct_assert
def test_public_api_rejects_default_lock_inside_root_directory_input(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public API default lock is relative to the caller's working directory."""
    (tmp_path / "schema.json").write_text('{"title":"Schema","type":"object"}', encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    with pytest.raises(Error, match="Remote lock path must not be inside an input directory"):
        generate(
            tmp_path,
            input_file_type=InputFileType.JsonSchema,
            update_lock=True,
        )

    assert not (tmp_path / "datamodel-codegen.lock").exists()


@needs("symlinks")
def test_generate_output_and_model_metadata_symlinks_must_differ(tmp_path: Path) -> None:
    """Reject public API artifact paths that alias the same existing file."""
    source = DATA_PATH / "jsonschema" / "person.json"
    output_path = tmp_path / source.name
    shutil.copyfile(source, output_path)
    metadata_path = tmp_path / "metadata-link.json"
    metadata_path.symlink_to(output_path)

    with pytest.raises(Error, match="Output and model metadata paths must be different"):
        generate(
            source,
            input_file_type=InputFileType.JsonSchema,
            output=output_path,
            emit_model_metadata=metadata_path,
        )

    assert_output(
        f"{output_path.read_text(encoding='utf-8')}\n",
    )


@needs("symlinks")
def test_generate_output_and_model_metadata_hardlinks_must_differ(tmp_path: Path) -> None:
    """Reject public API artifact paths that are hardlinks to the same file."""
    source = DATA_PATH / "jsonschema" / "person.json"
    output_path = tmp_path / source.name
    shutil.copyfile(source, output_path)
    metadata_path = tmp_path / "metadata-hardlink.json"
    metadata_path.hardlink_to(output_path)

    with pytest.raises(Error, match="Output and model metadata paths must be different"):
        generate(
            source,
            input_file_type=InputFileType.JsonSchema,
            output=output_path,
            emit_model_metadata=metadata_path,
        )

    assert_output(
        f"{output_path.read_text(encoding='utf-8')}\n",
    )


@pytest.mark.parametrize(
    ("fixture_name", "input_file_type", "expected_stderr_contains"),
    ERROR_CASES,
    ids=[fixture_name for fixture_name, _, _ in ERROR_CASES],
)
def test_malformed_input_error_messages(
    fixture_name: str,
    input_file_type: InputFileTypeLiteral,
    expected_stderr_contains: str,
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Known malformed inputs emit concise diagnostics and a non-zero exit code; an empty input needs no fixture."""
    input_path = MALFORMED_DATA_PATH / fixture_name
    if fixture_name == "empty_jsonschema.json":
        (input_path := output_file.parent / fixture_name).write_text("", encoding="utf-8")
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type=input_file_type,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=expected_stderr_contains,
        output_should_not_exist=True,
    )


@pytest.mark.parametrize(
    ("fixture_name", "input_file_type", "extra_args", "expected_stderr_contains"),
    [
        pytest.param(
            "schema_location_definition.json",
            "jsonschema",
            [],
            "Error at schema path 'schema_location_definition.json#/definitions/a~1b~0c': ValidationError",
            id="definition",
        ),
        pytest.param(
            "schema_location_documents",
            "jsonschema",
            [],
            "Error at schema path 'ext/invalid.json#/definitions/Invalid': ValidationError",
            id="referenced-document",
        ),
        pytest.param(
            "schema_location_ref_scalar.json",
            "jsonschema",
            [],
            "Error at schema path 'schema_location_ref_scalar.json#/misc/a~1b': ValidationError",
            id="ref-target-scalar-keeps-reference",
        ),
        pytest.param(
            "schema_location_scalar_component.yaml",
            "openapi",
            [],
            "Error at schema path 'schema_location_scalar_component.yaml#/components/schemas/a~1b': ValidationError",
            id="scalar-component",
        ),
        pytest.param(
            "schema_location_scalar_component.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'schema_location_scalar_component.yaml#/components/schemas/a~1b': ValidationError",
            id="scalar-component-api",
        ),
        pytest.param(
            "integer_component_parameter.yaml",
            "openapi",
            ["--openapi-scopes", "schemas", "api"],
            "Error at schema path 'integer_component_parameter.yaml#/components/parameters/1': "
            "component name 1 is not a string",
            id="integer-parameter-name-api",
        ),
        pytest.param(
            "integer_component_schema.yaml",
            "openapi",
            [],
            "Error at schema path 'integer_component_schema.yaml#/components/schemas/1': "
            "component name 1 is not a string",
            id="integer-schema-name",
        ),
        pytest.param(
            "integer_component_schema.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_component_schema.yaml#/components/schemas/1': "
            "component name 1 is not a string",
            id="integer-schema-name-api",
        ),
        pytest.param(
            "integer_component_request_body.yaml",
            "openapi",
            ["--openapi-scopes", "schemas", "requestbodies"],
            "Error at schema path 'integer_component_request_body.yaml#/components/requestBodies/1': "
            "component name 1 is not a string",
            id="integer-request-body-name",
        ),
        pytest.param(
            "integer_component_request_body.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_component_request_body.yaml#/components/requestBodies/1': "
            "component name 1 is not a string",
            id="integer-request-body-name-api",
        ),
        pytest.param(
            "integer_component_path_item.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_component_path_item.yaml#/components/pathItems/1': "
            "component name 1 is not a string",
            id="integer-path-item-name-api",
        ),
        pytest.param(
            "integer_component_callback.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_component_callback.yaml#/components/callbacks/1': "
            "component name 1 is not a string",
            id="integer-callback-name-api",
        ),
        pytest.param(
            "integer_path.yaml",
            "openapi",
            ["--openapi-scopes", "paths"],
            "Error at schema path 'integer_path.yaml#/paths/1': path 1 is not a string",
            id="integer-path",
        ),
        pytest.param(
            "integer_path.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_path.yaml#/paths/1': path 1 is not a string",
            id="integer-path-api",
        ),
        pytest.param(
            "integer_webhook.yaml",
            "openapi",
            ["--openapi-scopes", "webhooks"],
            "Error at schema path 'integer_webhook.yaml#/webhooks/1': webhook name 1 is not a string",
            id="integer-webhook-name",
        ),
        pytest.param(
            "integer_webhook.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_webhook.yaml#/webhooks/1': webhook name 1 is not a string",
            id="integer-webhook-name-api",
        ),
        pytest.param(
            "integer_callback_name.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_callback_name.yaml#/paths/~1pets/post/callbacks/1': "
            "callback name 1 is not a string",
            id="integer-operation-callback-name-api",
        ),
        pytest.param(
            "integer_callback_expression.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_callback_expression.yaml#/paths/~1pets/post/callbacks/onEvent/1': "
            "callback expression 1 is not a string",
            id="integer-callback-expression-api",
        ),
        pytest.param(
            "integer_additional_operation.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_additional_operation.yaml#/paths/~1pets/additionalOperations/1': "
            "method 1 is not a string",
            id="integer-additional-operation-api",
        ),
        pytest.param(
            "integer_additional_operation_ref.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path "
            "'integer_additional_operation_ref.yaml#/components/pathItems/Pets/additionalOperations/1': "
            "method 1 is not a string",
            id="integer-additional-operation-referenced-api",
        ),
        pytest.param(
            "additional_operations_list.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'additional_operations_list.yaml/#/paths//pets/additionalOperations': "
            "API_INVALID_OBJECT: expected an object",
            id="additional-operations-list-api",
        ),
        pytest.param(
            "integer_header_name.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_header_name.yaml#/paths/~1pets/get/responses/200/headers/1': "
            "header name 1 is not a string",
            id="integer-header-name-api",
        ),
        pytest.param(
            "integer_media_type.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_media_type.yaml#/paths/~1pets/get/responses/200/content/1': "
            "media type 1 is not a string",
            id="integer-media-type-api",
        ),
        pytest.param(
            "integer_media_type_item_schema.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_media_type_item_schema.yaml#/paths/~1pets/get/responses/200/content/1': "
            "media type 1 is not a string",
            id="integer-media-type-of-item-schema-api",
        ),
        pytest.param(
            "integer_media_type_encoding.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_media_type_encoding.yaml#/paths/~1pets/post/requestBody/content/1': "
            "media type 1 is not a string",
            id="integer-media-type-beside-encoding-api",
        ),
        pytest.param(
            "integer_encoding_header_name.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_encoding_header_name.yaml"
            "#/paths/~1pets/post/requestBody/content/multipart~1form-data/encoding/name/headers/1': "
            "header name 1 is not a string",
            id="integer-encoding-header-name-api",
        ),
        pytest.param(
            "integer_encoding_property_name.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'integer_encoding_property_name.yaml"
            "#/paths/~1pets/post/requestBody/content/multipart~1form-data/encoding/1': "
            "encoding property name 1 is not a string",
            id="integer-encoding-property-name-api",
        ),
        pytest.param(
            "integer_asyncapi_component.yaml",
            "asyncapi",
            [],
            "Error at schema path 'integer_asyncapi_component.yaml#/components/schemas/1': name 1 is not a string",
            id="integer-asyncapi-component-name",
        ),
        pytest.param(
            "integer_asyncapi_channel.yaml",
            "asyncapi",
            [],
            "Error at schema path 'integer_asyncapi_channel.yaml#/channels/1/messages/petAdded/payload': "
            "name 1 is not a string",
            id="integer-asyncapi-channel-name",
        ),
        pytest.param(
            "integer_asyncapi_schema_format.yaml",
            "asyncapi",
            [],
            "AsyncAPI message schemaFormat must be a string at "
            "integer_asyncapi_schema_format.yaml/#/channels/1/messages/petAdded",
            id="integer-asyncapi-channel-name-beside-invalid-schema-format",
        ),
        pytest.param(
            "schema_alias_cycle_property.yaml",
            "openapi",
            [],
            "Schema nesting is too deep to generate: parsing the nested schemas exceeded the Python recursion limit",
            id="schema-alias-cycle",
        ),
        pytest.param(
            "ref_sibling_cycle.yaml",
            "openapi",
            [],
            "Error at schema path 'ref_sibling_cycle.yaml#/components/schemas/A': its $ref chain loops back without "
            "reaching a schema to type it by: ref_sibling_cycle.yaml#/components/schemas/A -> "
            "ref_sibling_cycle.yaml#/components/schemas/B -> ref_sibling_cycle.yaml#/components/schemas/A",
            id="ref-sibling-cycle",
        ),
        pytest.param(
            "ref_sibling_cycle_additional_properties.yaml",
            "openapi",
            ["--output-model-type", "typing.TypedDict"],
            "Error at schema path 'ref_sibling_cycle_additional_properties.yaml#/components/schemas/A': its $ref "
            "chain loops back without reaching a schema to type it by: "
            "ref_sibling_cycle_additional_properties.yaml#/components/schemas/A -> "
            "ref_sibling_cycle_additional_properties.yaml#/components/schemas/B -> "
            "ref_sibling_cycle_additional_properties.yaml#/components/schemas/A",
            id="ref-sibling-cycle-additional-properties-typeddict",
        ),
        pytest.param(
            "ref_alias_cycle.yaml",
            "openapi",
            ["--output-model-type", "pydantic_v2.dataclass"],
            "Holder uses a $ref chain that loops back without reaching a schema, which Pydantic cannot "
            "build: A (ref_alias_cycle.yaml#/components/schemas/A) -> B (ref_alias_cycle.yaml#/components/schemas/B) "
            "-> A (ref_alias_cycle.yaml#/components/schemas/A)",
            id="ref-alias-cycle-pydantic-dataclass",
        ),
        pytest.param(
            "ref_alias_cycle_through_alias.json",
            "jsonschema",
            ["--output-model-type", "pydantic_v2.dataclass"],
            "Model uses a $ref chain that loops back without reaching a schema, which Pydantic cannot "
            "build: A (ref_alias_cycle_through_alias.json#/$defs/A) -> B (ref_alias_cycle_through_alias.json#/$defs/B) "
            "-> A (ref_alias_cycle_through_alias.json#/$defs/A)",
            id="ref-alias-cycle-through-alias-pydantic-dataclass",
        ),
        pytest.param(
            "ref_alias_cycle.yaml",
            "openapi",
            ["--output-model-type", "msgspec.Struct"],
            "Holder uses a $ref chain that loops back without reaching a schema, which msgspec cannot "
            "decode: A (ref_alias_cycle.yaml#/components/schemas/A) -> B (ref_alias_cycle.yaml#/components/schemas/B) "
            "-> A (ref_alias_cycle.yaml#/components/schemas/A)",
            id="ref-alias-cycle-msgspec",
        ),
        pytest.param(
            "ref_alias_cycle_through_alias.json",
            "jsonschema",
            ["--output-model-type", "msgspec.Struct"],
            "Model uses a $ref chain that loops back without reaching a schema, which msgspec cannot "
            "decode: A (ref_alias_cycle_through_alias.json#/$defs/A) -> "
            "B (ref_alias_cycle_through_alias.json#/$defs/B) -> A (ref_alias_cycle_through_alias.json#/$defs/A)",
            id="ref-alias-cycle-through-alias-msgspec",
        ),
        *(
            pytest.param(
                "ref_self_reference.yaml",
                "openapi",
                ["--output-model-type", output_model_type],
                f"Holder uses a $ref chain that loops back without reaching a schema, which {failure}: "
                "A (ref_self_reference.yaml#/components/schemas/A) -> "
                "A (ref_self_reference.yaml#/components/schemas/A)",
                id=f"ref-self-reference-{output_model_type}",
            )
            for output_model_type, failure in (
                ("pydantic_v2.BaseModel", "Pydantic cannot build"),
                ("pydantic_v2.dataclass", "Pydantic cannot build"),
                ("msgspec.Struct", "msgspec cannot decode"),
            )
        ),
        *(
            pytest.param(
                "ref_self_reference_through_alias.json",
                "jsonschema",
                ["--output-model-type", output_model_type],
                f"{user} uses a $ref chain that loops back without reaching a schema, which {failure}: "
                "A (ref_self_reference_through_alias.json#/$defs/A) -> "
                "A (ref_self_reference_through_alias.json#/$defs/A)",
                id=f"ref-self-reference-through-alias-{output_model_type}",
            )
            for output_model_type, user, failure in (
                ("pydantic_v2.BaseModel", "C", "Pydantic cannot build"),
                ("pydantic_v2.dataclass", "Model", "Pydantic cannot build"),
                ("msgspec.Struct", "Model", "msgspec cannot decode"),
            )
        ),
        *(
            pytest.param(
                fixture_name,
                "openapi",
                ["--output-model-type", output_model_type, *extra_args],
                f"{user} uses a $ref chain that loops back without reaching a schema, which "
                f"Python cannot evaluate as the module runs: A ({fixture_name}#/components/schemas/A) -> "
                f"A ({fixture_name}#/components/schemas/A)",
                id=f"ref-self-reference-{case}-{output_model_type}",
            )
            for case, fixture_name, output_model_type, extra_args, user in (
                ("unused-alias", "ref_self_reference_unused.yaml", "pydantic_v2.dataclass", [], "C"),
                ("unused-alias", "ref_self_reference_unused.yaml", "msgspec.Struct", [], "C"),
            )
        ),
        pytest.param(
            "schema_location_request_body.yaml",
            "openapi",
            ["--openapi-scopes", "api"],
            "Error at schema path 'schema_location_request_body.yaml"
            "#/paths/~1pets~1{id}/post/requestBody/content/application~1json/schema': ValidationError",
            id="request-body-api",
        ),
        pytest.param(
            "schema_location_request_body.yaml",
            "openapi",
            ["--openapi-scopes", "schemas", "paths", "parameters"],
            "Error at schema path 'schema_location_request_body.yaml"
            "#/paths/~1pets~1{id}/post/requestBody/content/application~1json/schema': ValidationError: "
            "1 validation error for JsonSchemaObject",
            id="request-body-paths",
        ),
        pytest.param(
            "schema_location_request_body_ref.yaml",
            "openapi",
            ["--openapi-scopes", "paths"],
            "Error at schema path 'schema_location_request_body_ref.yaml"
            "#/components/requestBodies/Pet/content/application~1json/schema': ValidationError: "
            "1 validation error for JsonSchemaObject",
            id="referenced-request-body-paths",
        ),
        pytest.param(
            "schema_location_response_after_reference.yaml",
            "openapi",
            ["--openapi-scopes", "paths"],
            "Error at schema path 'schema_location_response_after_reference.yaml"
            "#/paths/~1pets/get/responses/200/content/application~1json/schema': ValidationError: "
            "1 validation error for JsonSchemaObject",
            id="response-after-reference-paths",
        ),
        pytest.param(
            "invalid_operation.yaml",
            "openapi",
            ["--openapi-scopes", "paths"],
            "Error at schema path 'invalid_operation.yaml#/paths/~1pets/post': ValidationError: ",
            id="invalid-operation-paths",
        ),
        pytest.param(
            "invalid_operation_null_schema.yaml",
            "openapi",
            ["--openapi-scopes", "paths"],
            "Error at schema path 'invalid_operation_null_schema.yaml#/paths/~1pets/post': ValidationError: ",
            id="invalid-operation-beside-null-schemas-paths",
        ),
        pytest.param(
            "schema_location_unsatisfiable_request_body.yaml",
            "openapi",
            ["--openapi-scopes", "paths"],
            "Error at schema path 'schema_location_unsatisfiable_request_body.yaml"
            "#/paths/~1pets~1{id}/post/requestBody/content/application~1json/schema/properties/value': "
            "allOf contains a boolean false schema that makes the schema unsatisfiable",
            id="unsatisfiable-request-body",
        ),
        pytest.param(
            "schema_location_unsatisfiable_payload.yaml",
            "asyncapi",
            [],
            "Error at schema path 'schema_location_unsatisfiable_payload.yaml"
            "#/channels/user~1signup/messages/UserSignedUp/payload/properties/address': "
            "allOf contains a boolean false schema that makes the schema unsatisfiable",
            id="unsatisfiable-payload",
        ),
        pytest.param(
            "schema_location_unsatisfiable_payload.yaml",
            "asyncapi",
            ["--openapi-scopes", "api"],
            "The 'api' scope of --openapi-scopes is not available for AsyncAPI input, "
            "which generates models from every location that holds a schema",
            id="asyncapi-api-scope",
        ),
        pytest.param(
            "schema_location_mapped_ref_without_fragment/api.yaml",
            "openapi",
            ["--external-ref-mapping", "common.yaml=mypackage.shared.models"],
            "Error at schema path 'api.yaml#/components/schemas/UserResponse/properties/wrapper': "
            "$ref 'common.yaml#' names no schema of the document that --external-ref-mapping maps to "
            "'mypackage.shared.models'; a mapped $ref needs a fragment that names a schema of that document",
            id="mapped-ref-without-fragment",
        ),
        pytest.param(
            "schema_location_python_import_expression_base.yaml",
            "openapi",
            [],
            "A Parser can not resolve classes: "
            "[class: schema_location_python_import_expression_base.yaml#/components/schemas/Branch "
            "references: frozenset({'schema_location_python_import_expression_base.yaml#/components/schemas/Twig'})].",
            id="python-import-expression-base",
        ),
    ],
)
def test_schema_location_error_messages(
    fixture_name: str,
    input_file_type: InputFileTypeLiteral,
    extra_args: list[str],
    expected_stderr_contains: str,
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Errors name the document and the JSON Pointer of the schema they reject, as model metadata does."""
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / fixture_name,
        output_path=output_file,
        input_file_type=input_file_type,
        extra_args=extra_args,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=expected_stderr_contains,
        output_should_not_exist=True,
    )


_DEDUPE_HINT = (
    " --dedupe-request-response-variants decides the read/write variants from the schema graph and can generate "
    "such schemas."
)


@pytest.mark.parametrize(
    ("input_path", "input_file_type", "expected_stderr_contains"),
    [
        pytest.param(
            MALFORMED_DATA_PATH / "request_response_allof_child_before_base.json",
            "jsonschema",
            f"p.{_DEDUPE_HINT}",
            id="allof-child-before-base",
        ),
        pytest.param(
            OPEN_API_DATA_PATH / "recursive_ref_discriminator.yaml",
            "openapi",
            "[class: recursive_ref_discriminator.yaml#/components/schemas/CompoundFilter/properties/"
            "filters/items references: frozenset({'recursive_ref_discriminator.yaml#', "
            "'recursive_ref_discriminator.yaml#/components/schemas/ComparisonFilter'})]",
            id="recursive-discriminator-references-sorted",
        ),
    ],
)
def test_request_response_legacy_error_names_dedupe_option(
    input_path: Path,
    input_file_type: InputFileTypeLiteral,
    expected_stderr_contains: str,
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Name --dedupe-request-response-variants in the error of an input that 0.86.0 facts stop on.

    Without the option the facts of a key come from a temporary parse and the walk reads every reference of a key, as in
    0.86.0: an allOf child defined before its base put the inline model of the base's property at no owner path (#5266),
    and a recursive discriminated union left classes that cannot be ordered (#5570, #5613), whose references the
    message lists in sorted order.
    """
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type=input_file_type,
        extra_args=["--read-only-write-only-model-type", "request-response", "--disable-timestamp"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=expected_stderr_contains,
        output_should_not_exist=True,
    )


@pytest.mark.parametrize(
    ("input_path", "input_file_type"),
    [
        pytest.param(
            MALFORMED_DATA_PATH / "request_response_allof_child_before_base.json",
            "jsonschema",
            id="allof-child-before-base",
        ),
        pytest.param(
            MALFORMED_DATA_PATH / "request_response_dynamic_ref_in_id_defs.json",
            "jsonschema",
            id="dynamic-ref-in-id-defs",
        ),
        pytest.param(OPEN_API_DATA_PATH / "recursive_ref_discriminator.yaml", "openapi", id="recursive-discriminator"),
    ],
)
def test_request_response_dedupe_generates_legacy_stops(
    input_path: Path, input_file_type: InputFileTypeLiteral, output_file: Path
) -> None:
    """Generate with --dedupe-request-response-variants the inputs that stop without it."""
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type=input_file_type,
        extra_args=[
            "--read-only-write-only-model-type",
            "request-response",
            "--dedupe-request-response-variants",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )


def test_request_response_dynamic_ref_to_its_resource_anchor(output_file: Path) -> None:
    """Generate the request and response models of a `$dynamicRef` to its own resource's `$dynamicAnchor` (#6216).

    The walk of the read/write facts resolves `#node` through the anchors of `https://example.com/node` without
    --dedupe-request-response-variants too, so the run gives the models the option gives; up to 0.89.0 the walk
    stopped with "Unresolved $id reference" (#5556).
    """
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / "request_response_dynamic_ref_in_id_defs.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--read-only-write-only-model-type",
            "request-response",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="request_response_dynamic_ref_to_its_resource_anchor",
        model_name="TreeResponse",
        valid_json='{"id": "a", "child": {"id": "b", "next": {"id": "c"}}}',
        invalid_json='{"child": {"next": {"id": 1}}}',
        expected_error_type="string_type",
    )


def _object_with_ref(name: str) -> dict[str, YamlValue]:
    return {"type": "object", "properties": {"value": {"$ref": f"#/$defs/{name}"}}}


@pytest.mark.parametrize(
    ("schema", "expected_location", "keyword"),
    [
        pytest.param(
            {"type": "object", "properties": {"a/b": {"allOf": [{"type": "string"}, False]}}},
            "#/properties/a~1b",
            "allOf",
            id="property-allof",
        ),
        pytest.param(
            {
                "type": "object",
                "properties": {
                    "values": {"type": "array", "items": {"allOf": [{"type": "string"}, False], "minLength": 1}}
                },
            },
            "#/properties/values/items",
            "allOf",
            id="items-allof",
        ),
        pytest.param(
            {
                "$defs": {"Direct": {"allOf": [False, {"type": "object", "properties": {"name": {"type": "string"}}}]}},
                **_object_with_ref("Direct"),
            },
            "#/$defs/Direct",
            "allOf",
            id="allof-direct",
        ),
        pytest.param(
            {"$defs": {"Nested": {"allOf": [{"allOf": [False]}]}}, **_object_with_ref("Nested")},
            "#/$defs/Nested/allOf/0",
            "allOf",
            id="allof-nested",
        ),
        pytest.param(
            {"$defs": {"Never": False, "Single": {"allOf": [{"$ref": "#/$defs/Never"}]}}, **_object_with_ref("Single")},
            "#/$defs/Single",
            "allOf",
            id="allof-single-ref",
        ),
        pytest.param(
            {
                "$defs": {
                    "Never": False,
                    "Member": {
                        "allOf": [
                            {"$ref": "#/$defs/Never"},
                            {"type": "object", "properties": {"name": {"type": "string"}}},
                        ]
                    },
                },
                **_object_with_ref("Member"),
            },
            "#/$defs/Member",
            "allOf",
            id="allof-member-ref",
        ),
        pytest.param(
            {
                "$defs": {
                    "Base": {"type": "object", "properties": {"id": {"type": "string"}}},
                    "Never": False,
                    "Merged": {"allOf": [{"$ref": "#/$defs/Base"}, {"$ref": "#/$defs/Never"}]},
                },
                **_object_with_ref("Merged"),
            },
            "#/$defs/Merged",
            "allOf",
            id="allof-merged-ref",
        ),
        pytest.param(
            {"type": "object", "properties": {"value": {"anyOf": [False, False]}}},
            "#/properties/value",
            "anyOf",
            id="anyof-all-false",
        ),
    ],
)
def test_unsatisfiable_schema_error_names_location(
    schema: dict[str, YamlValue],
    expected_location: str,
    keyword: str,
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An error about branches that leave no value names the schema that holds them."""
    (input_path := output_file.parent / "schema.json").write_text(json.dumps(schema), encoding="utf-8")
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="jsonschema",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=(
            f"Error at schema path 'schema.json{expected_location}': "
            f"{keyword} contains a boolean false schema that makes the schema unsatisfiable"
        ),
        output_should_not_exist=True,
    )


def test_schema_validation_error_details_name_the_model(output_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Pydantic's error details name the schema model inside a union, as in 0.86.0, beside the schema location."""
    (input_path := output_file.parent / "schema.json").write_text(
        json.dumps({"type": "object", "properties": {"x": {"type": "integer", "minimum": "low"}}}), encoding="utf-8"
    )
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="jsonschema",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="\nproperties.x.JsonSchemaObject.minimum.",
        output_should_not_exist=True,
    )


NESTED_STRICT_FIXTURES = (
    pytest.param("schema_location_strict_nested_draft2020.json", "jsonschema", [], id="nested-draft2020"),
    pytest.param("schema_location_strict_nested_openapi31.yaml", "openapi", [], id="nested-openapi31"),
    pytest.param(
        "schema_location_strict_nested_openapi31.yaml",
        "openapi",
        ["--openapi-scopes", "schemas", "paths"],
        id="nested-openapi31-paths",
    ),
    pytest.param("schema_location_strict_nested_asyncapi3.yaml", "asyncapi", [], id="nested-asyncapi3"),
    pytest.param("schema_location_strict_nested_asyncapi2.yaml", "asyncapi", [], id="nested-asyncapi2"),
    *(
        pytest.param(
            "schema_location_strict_nested_boolean.json",
            "jsonschema",
            ["--schema-version", version],
            id=f"nested-boolean-{version}",
        )
        for version in ("draft-04", "draft-07", "2020-12")
    ),
)


@pytest.mark.parametrize(
    ("fixture_name", "input_file_type", "extra_args"),
    [
        pytest.param("schema_location_strict_draft4.json", "jsonschema", [], id="draft4"),
        pytest.param("schema_location_strict_draft2020.json", "jsonschema", [], id="draft2020"),
        pytest.param("schema_location_strict_openapi.yaml", "openapi", [], id="openapi"),
        pytest.param("schema_location_strict_openapi.yaml", "openapi", ["--openapi-scopes", "api"], id="openapi-api"),
        pytest.param("schema_location_strict_asyncapi.yaml", "asyncapi", [], id="asyncapi"),
        *NESTED_STRICT_FIXTURES,
    ],
)
def test_schema_version_warnings_name_location(
    fixture_name: str,
    input_file_type: InputFileTypeLiteral,
    extra_args: list[str],
    output_file: Path,
) -> None:
    """Strict-mode warnings name the document and the JSON Pointer of the schema that uses the feature.

    A subschema inside a parsed schema is checked too, once where two ``$ref`` reach it, and an AsyncAPI 2 document
    reads the exclusive bounds as OpenAPI 3.0 does (#4980). A boolean subschema warns where its version has no boolean
    schemas, except where Draft 4 accepts a boolean (``additionalProperties``, ``additionalItems``).
    """
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=MALFORMED_DATA_PATH / fixture_name,
            output_path=output_file,
            input_file_type=input_file_type,
            extra_args=[
                "--schema-version-mode",
                "strict",
                "--disable-timestamp",
                "--formatters",
                "builtin",
                *extra_args,
            ],
        )
    messages = [str(record.message) for record in recorded if "Schema path:" in str(record.message)]
    assert_output("".join(f"{message}\n" for message in messages), name="warnings")


@pytest.mark.parametrize(("fixture_name", "input_file_type", "extra_args"), NESTED_STRICT_FIXTURES)
def test_schema_version_lenient_mode_names_no_nested_location(
    fixture_name: str,
    input_file_type: InputFileTypeLiteral,
    extra_args: list[str],
    output_file: Path,
) -> None:
    """Lenient mode warns about no version-specific feature of a subschema (#4980)."""
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=MALFORMED_DATA_PATH / fixture_name,
            output_path=output_file,
            input_file_type=input_file_type,
            extra_args=["--disable-timestamp", "--formatters", "builtin", *extra_args],
        )
    assert_warnings_do_not_contain(recorded, "Schema path:")


@pytest.mark.parametrize(
    ("parser", "source"),
    [
        (JsonSchemaParser(""), Source(path=MALFORMED_DATA_PATH / "truncated_jsonschema.json", text="{")),
        (OpenAPIParser(""), Source(path=MALFORMED_DATA_PATH / "non_dict_root.yaml", text="- item")),
    ],
    ids=("yaml-syntax", "non-dict-openapi"),
)
def test_uncached_source_parse_error_has_source_context(
    parser: JsonSchemaParser,
    source: Source,
) -> None:
    """Contextualize known failures when source text reaches the uncached loader boundary."""
    with pytest.raises(InvalidFileFormatError, match=source.path.name):
        parser._load_source_dict(source)


@pytest.mark.parametrize(
    ("input_file_type", "expected_stderr_contains"),
    MISSING_INPUT_CASES,
    ids=[input_file_type or "auto" for input_file_type, _ in MISSING_INPUT_CASES],
)
def test_missing_input_error_messages(
    input_file_type: InputFileTypeLiteral | None,
    expected_stderr_contains: str,
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Missing local input paths emit concise diagnostics regardless of explicit type."""
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / "missing.json",
        output_path=output_file,
        input_file_type=input_file_type,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=expected_stderr_contains,
        output_should_not_exist=True,
    )


@pytest.mark.parametrize(
    ("input_file_type", "expected_stderr_contains"),
    MISSING_INPUT_CASES,
    ids=[input_file_type or "auto" for input_file_type, _ in MISSING_INPUT_CASES],
)
def test_missing_input_error_messages_over_an_existing_output(
    input_file_type: InputFileTypeLiteral | None,
    expected_stderr_contains: str,
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A missing input is reported as missing when the output exists too (#5803)."""
    output_file.write_text("kept = 1\n", encoding="utf-8")
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / "missing.json",
        output_path=output_file,
        input_file_type=input_file_type,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=expected_stderr_contains,
    )


def test_generate_missing_input_over_an_existing_output(output_file: Path) -> None:
    """`generate()` reports a missing input as missing when the output exists too (#5803)."""
    output_file.write_text("kept = 1\n", encoding="utf-8")
    with pytest.raises(Error, match=r"^File not found: "):
        generate(MALFORMED_DATA_PATH / "missing.json", input_file_type=InputFileType.JsonSchema, output=output_file)


def test_dangling_local_ref_warns_and_preserves_generated_output(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Default mode warns while retaining the legacy fallback model byte-for-byte."""
    with pytest.warns(DanglingRefWarning, match=r"Unresolved local \$ref.+dangling_local_ref\.json") as warning_records:
        run_main_and_assert(
            input_path=MALFORMED_DATA_PATH / "dangling_local_ref.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=["--disable-timestamp"],
            capsys=capsys,
            assert_no_stderr=True,
            importable_module_name="generated_dangling_local_ref",
        )
    dangling_warnings = [warning for warning in warning_records if warning.category is DanglingRefWarning]
    assert_warnings_contain(dangling_warnings, "Unresolved local $ref")
    assert_output(
        "".join(
            f"{filename}\n" for filename in dict.fromkeys(Path(warning.filename).name for warning in dangling_warnings)
        ),
    )


def test_dangling_local_ref_warning_is_filtered_as_the_package(tmp_path: Path) -> None:
    """`PYTHONWARNINGS=error:::datamodel_code_generator` makes the dangling `$ref` warning an error, as before."""
    package = Path(inspect.getfile(generate)).parent
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "datamodel_code_generator",
            "--input",
            str(MALFORMED_DATA_PATH / "dangling_local_ref.json"),
            "--input-file-type",
            "jsonschema",
            "--formatters",
            "builtin",
        ],
        capture_output=True,
        check=False,
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(package.parent), "PYTHONWARNINGS": "error:::datamodel_code_generator"},
        text=True,
        timeout=120,
    )
    assert_output(
        f"exit status: {result.returncode}\n"
        + "".join(
            line[:60] + "\n" for line in result.stderr.splitlines() if line.startswith("datamodel_code_generator.")
        )
    )


def test_dangling_component_ref_warning_names_the_parse_caller(output_file: Path) -> None:
    """The diagnostics warnings of an OpenAPI document name ``OpenAPIParser.parse()``, which calls the base one."""
    with pytest.warns(DanglingRefWarning) as warning_records:
        run_main_with_args([
            "--input",
            str(MALFORMED_DATA_PATH / "dangling_component_ref.yaml"),
            "--input-file-type",
            "openapi",
            "--output",
            str(output_file),
        ])
    assert_output(
        "".join(
            f"{filename}\n"
            for filename in dict.fromkeys(
                Path(warning.filename).name for warning in warning_records if warning.category is DanglingRefWarning
            )
        )
    )


@pytest.fixture
def debug_tracing(monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    """Turn on the tracing of ``--debug`` and leave the process as it was found when the test ends.

    The tracing state, and the namespaces of the package, of its tracing module and of the parser's modules, whose
    functions the decoration of ``snooper_to_methods`` wraps, come back afterwards, so no wrapper changes a frame a
    later test's warnings name.
    """
    pysnooper = pytest.importorskip("pysnooper")
    monkeypatch.setattr(pysnooper.tracer, "DISABLED", pysnooper.tracer.DISABLED)
    namespaces = [
        (vars(module), dict(vars(module)))
        for module_name, module in [*sys.modules.items()]
        if module_name in {"datamodel_code_generator", "datamodel_code_generator._debug"}
        or module_name.startswith("datamodel_code_generator.parser._")
    ]
    enable_debug_message()
    yield pysnooper
    for namespace, found in namespaces:
        namespace.update(found)


@pytest.mark.usefixtures("debug_tracing")
def test_dangling_ref_warning_names_the_caller_of_a_traced_parse() -> None:
    """Under the tracing wrappers that ``--debug`` installs, the diagnostics warnings name the caller of ``parse()``."""

    @snooper_to_methods()
    class TracedParser(JsonSchemaParser):
        """A parser whose methods, ``parse()`` included, run inside the tracing wrappers."""

    parser = TracedParser(MALFORMED_DATA_PATH / "dangling_local_ref.json", formatters=[Formatter.BUILTIN])
    with pytest.warns(DanglingRefWarning) as warning_records:
        parser.parse()
    assert_output(
        "".join(
            f"{filename}\n"
            for filename in dict.fromkeys(
                Path(warning.filename).name for warning in warning_records if warning.category is DanglingRefWarning
            )
        )
    )


@pytest.mark.parametrize(
    ("source", "input_file_type", "options"),
    [
        (DATA_PATH / "jsonschema" / "msgspec_wide_int_enums.json", InputFileType.JsonSchema, {}),
        (
            DATA_PATH / "openapi" / "discriminator_msgspec_tagged_unions_inherited.yaml",
            InputFileType.OpenAPI,
            {"use_msgspec_tagged_unions": True, "snake_case_field": True},
        ),
    ],
    ids=["finish-pass", "module-pass"],
)
def test_pass_warnings_name_the_package_once_traced(
    monkeypatch: pytest.MonkeyPatch,
    debug_tracing: ModuleType,
    source: Path,
    input_file_type: InputFileType,
    options: dict[str, object],
) -> None:
    """Once the tracing that ``--debug`` installs has wrapped the pass functions, their warnings still name the caller.

    The frame they name is the package's frame that called the pass, and a filter on module ``parser.base`` matches
    them, as without the wrappers.
    """

    @snooper_to_methods()
    class TracedParser(JsonSchemaParser):
        """A parser whose decoration wraps the functions of the pass modules, which stay wrapped."""

    monkeypatch.setattr(debug_tracing.tracer, "DISABLED", True)

    def warned(*filters: str) -> list[warnings.WarningMessage]:
        with warnings.catch_warnings(record=True) as records:
            warnings.simplefilter("always")
            for module in filters:
                warnings.filterwarnings("ignore", module=module)
            generate(
                source,
                input_file_type=input_file_type,
                output_model_type=DataModelType.MsgspecStruct,
                formatters=[Formatter.BUILTIN],
                **options,
            )
        return [record for record in records if record.category is UserWarning]

    kept = warned(r"datamodel_code_generator\.parser\.base$")
    assert_output(
        "".join(f"{Path(record.filename).name}: {str(record.message)[:60]}\n" for record in warned())
        + f"kept by a parser.base module filter: {len(kept)}\n"
    )


def test_debug_generates_an_allof_with_a_oneof_member(
    monkeypatch: pytest.MonkeyPatch, debug_tracing: ModuleType
) -> None:
    """Keep the static methods of a traced parser static, so ``--debug`` writes the models a run without it writes.

    Up to 0.104.0 the decoration made ``JsonSchemaParser._union_chain`` an instance method, and this schema failed with
    a ``TypeError``.
    """
    schema = json.dumps({
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Pet",
        "allOf": [
            {"type": "object", "properties": {"name": {"type": "string"}}},
            {
                "oneOf": [
                    {"type": "object", "properties": {"cat": {"type": "boolean"}}},
                    {"type": "object", "properties": {"dog": {"type": "boolean"}}},
                ]
            },
        ],
    })

    @snooper_to_methods()
    class TracedParser(JsonSchemaParser):
        """A parser whose methods run inside the tracing wrappers."""

    monkeypatch.setattr(debug_tracing.tracer, "DISABLED", True)
    for parser_class in (JsonSchemaParser, TracedParser):
        assert_output(parser_class(schema, formatters=[Formatter.BUILTIN]).parse(), name="model", suffix=".py")


def test_auto_detected_dangling_ref_keeps_source_context_and_generated_output(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Keep auto-detected source context without changing generated output."""
    with pytest.warns(DanglingRefWarning, match=r"Unresolved local \$ref.+auto_dangling_local_ref\.json"):
        run_main_and_assert(
            input_path=MALFORMED_DATA_PATH / "auto_dangling_local_ref.json",
            output_path=output_file,
            input_file_type=None,
            extra_args=["--disable-timestamp"],
            capsys=capsys,
        )


def test_dangling_local_ref_strict_cli_error(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The opt-in CLI mode promotes only the unresolved local-ref diagnostic."""
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / "dangling_local_ref.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--strict-refs", "--disable-timestamp"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Unresolved local $ref",
        output_should_not_exist=True,
    )


def test_out_of_range_array_ref_warns_and_generates_importable_fallback(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Route an unresolved array index through the default dangling-ref fallback."""
    with pytest.warns(DanglingRefWarning, match=r"#/items/9.+out_of_range_array_ref\.json"):
        run_main_and_assert(
            input_path=MALFORMED_DATA_PATH / "out_of_range_array_ref.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=["--disable-timestamp"],
            capsys=capsys,
            assert_no_stderr=True,
            importable_module_name="generated_out_of_range_array_ref",
            importable_module_attribute="Field9",
        )


def test_out_of_range_array_ref_strict_cli_error(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Promote an unresolved array index through the existing strict-ref diagnostic."""
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / "out_of_range_array_ref.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--strict-refs", "--disable-timestamp"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="out_of_range_array_ref.json: #/items/9",
        output_should_not_exist=True,
    )


def test_multiple_dangling_refs_strict_error_is_aggregate_and_deduplicated(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """List every unique source/ref pair once in a deterministic strict-mode error."""
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / "multiple_dangling_refs.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--strict-refs", "--disable-timestamp"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=(
            "Unresolved local $ref targets:\n"
            "- multiple_dangling_refs.json: #/$defs/MissingOne\n"
            "- multiple_dangling_refs.json: #/$defs/MissingTwo\n"
        ),
        output_should_not_exist=True,
    )


def test_dangling_ref_warning_is_not_duplicated_by_stdout_repair() -> None:
    """Emit one warning when invalid dotted-module output triggers an internal reparse."""
    schema: dict[str, YamlValue] = {
        "openapi": "3.0.0",
        "info": {"title": "Invalid dotted schema name", "version": "1.0.0"},
        "paths": {},
        "components": {
            "schemas": {
                "Shipment": {"type": "object"},
                "SaveTrifectaV2.1": {"type": "object"},
                "SaveRequest": {
                    "type": "object",
                    "properties": {
                        "shipment": {"$ref": "#/components/schemas/Shipment"},
                        "trifecta": {"$ref": "#/components/schemas/SaveTrifectaV2.1"},
                        "missing": {"$ref": "#/components/schemas/Missing"},
                    },
                },
            }
        },
    }
    config = GenerateConfig(
        input_file_type=InputFileType.OpenAPI,
        disable_timestamp=True,
        formatters=[Formatter.BUILTIN],
    ).model_copy(update={"repair_invalid_dotted_stdout": True})

    with warnings.catch_warnings(record=True) as warning_records:
        warnings.simplefilter("always", DanglingRefWarning)
        generate(schema, config=config)

    dangling_warnings = [warning for warning in warning_records if warning.category is DanglingRefWarning]
    assert_warnings_contain(dangling_warnings, "#/components/schemas/Missing")
    if len(dangling_warnings) != 1:  # pragma: no cover
        pytest.fail(f"Expected one deduplicated dangling-ref warning, got {len(dangling_warnings)}")


def test_openapi_dangling_component_ref_warns(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Apply deferred dangling-ref diagnostics to OpenAPI component schemas."""
    with pytest.warns(DanglingRefWarning, match=r"#/components/schemas/Missing.+dangling_component_ref\.yaml"):
        run_main_and_assert(
            input_path=MALFORMED_DATA_PATH / "dangling_component_ref.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=["--disable-timestamp"],
            capsys=capsys,
            assert_no_stderr=True,
        )


@pytest.mark.cli_doc(
    options=["--strict-refs"],
    option_description="""Treat unresolved local `$ref` JSON pointers as errors.

By default, an unresolved local pointer emits a warning and retains the generated
fallback `Any` model. Enable this option in validation-sensitive workflows to stop
generation instead. Existing empty schemas remain valid references.""",
    input_schema="malformed/empty_local_ref.json",
    cli_args=["--strict-refs"],
    golden_output="main/error_messages/empty_local_ref_is_valid_in_strict_mode.py",
)
def test_empty_local_ref_is_valid_in_strict_mode(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Treat unresolved local `$ref` JSON pointers as errors.

    By default, an unresolved local pointer emits a warning and retains the generated
    fallback `Any` model. Enable this option in validation-sensitive workflows to stop
    generation instead. Existing empty schemas remain valid references.
    """
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / "empty_local_ref.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--strict-refs", "--disable-timestamp"],
        capsys=capsys,
        assert_no_stderr=True,
        importable_module_name="generated_empty_local_ref",
        importable_module_attribute="Empty",
    )


def test_cross_file_empty_ref_is_valid_in_strict_mode(
    output_dir: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Resolve a valid pointer after its target file was already parsed."""
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / "cross_file_empty_ref",
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=["--strict-refs", "--disable-timestamp"],
        capsys=capsys,
        assert_no_stderr=True,
    )


@pytest.mark.parametrize(
    ("raw", "ref", "expected_warning"),
    [
        ({"$defs": {"Empty": {}}}, "#/$defs/Empty", None),
        ({"$defs": {}}, "#/$defs/Missing", r"Unresolved local \$ref"),
        ({"items": [{}]}, "#/items/0", None),
    ],
    ids=("empty", "missing", "array"),
)
def test_parse_deferred_json_pointer(
    raw: dict[str, YamlValue],
    ref: str,
    expected_warning: str | None,
) -> None:
    """Resolve deferred JSON pointers without conflating missing and empty schemas."""
    parser = JsonSchemaParser("")
    parser.parse_json_pointer(raw, ref, [])
    if expected_warning is None:
        parser._report_parse_diagnostics()
    else:
        with pytest.warns(DanglingRefWarning, match=expected_warning):
            parser._report_parse_diagnostics()
    assert_output(f"{dump_templates(list(parser.results))}\n", suffix=".py")


def test_parse_file_object_path_without_resolved_ref() -> None:
    """Preserve private-call behavior when object paths are supplied without a ref string."""
    parser = JsonSchemaParser("")
    parser._parse_file({"$defs": {"Empty": {}}}, "Empty", [], ["$defs", "Empty"])
    assert_output(
        f"{dump_templates(list(parser.results))}\n",
        suffix=".py",
    )


def test_external_dangling_pointer_strict_cli_error(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Apply strict pointer validation while loading an external schema file."""
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / "external_dangling_ref.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--strict-refs", "--disable-timestamp"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="empty_local_ref.json: #/$defs/Missing",
        output_should_not_exist=True,
    )


def test_external_dangling_pointer_warns_and_preserves_output(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Warn after parsing a missing fragment in an existing external schema."""
    with pytest.warns(DanglingRefWarning, match=r"#/\$defs/Missing.+empty_local_ref\.json"):
        run_main_and_assert(
            input_path=MALFORMED_DATA_PATH / "external_dangling_ref.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=["--disable-timestamp"],
            capsys=capsys,
            assert_no_stderr=True,
        )


def test_boolean_openapi_schema_remains_valid(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Skip discriminator inspection for valid boolean OpenAPI schemas."""
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / "boolean_schema_openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--disable-timestamp"],
        capsys=capsys,
        assert_no_stderr=True,
    )


def test_dangling_local_ref_strict_generate_api() -> None:
    """Expose strict local-ref validation through generate() keyword options."""
    with pytest.raises(Error, match=r"Unresolved local \$ref"):
        generate(
            MALFORMED_DATA_PATH / "dangling_local_ref.json",
            input_file_type=InputFileType.JsonSchema,
            strict_refs=True,
            disable_timestamp=True,
            formatters=[Formatter.BUILTIN],
        )


def test_dangling_local_ref_strict_generate_config() -> None:
    """Expose strict local-ref validation through GenerateConfig."""
    config = GenerateConfig(
        input_file_type=InputFileType.JsonSchema,
        strict_refs=True,
        disable_timestamp=True,
        formatters=[Formatter.BUILTIN],
    )
    with pytest.raises(Error, match=r"Unresolved local \$ref"):
        generate(MALFORMED_DATA_PATH / "dangling_local_ref.json", config=config)


def test_dangling_local_ref_strict_pyproject(
    output_file: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Load strict local-ref validation from pyproject configuration."""
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / "dangling_local_ref.json",
        output_path=output_file,
        input_file_type="jsonschema",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Unresolved local $ref",
        output_should_not_exist=True,
        copy_files=[
            (
                DATA_PATH / "config" / "pyproject_strict_refs.toml",
                tmp_path / "pyproject.toml",
            )
        ],
    )


def test_dangling_ref_warning_is_not_emitted_before_parsing_finishes(
    output_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A later parser failure wins because pending dangling-ref warnings are not emitted early."""

    def raise_late_parser_error(*_args: object, **_kwargs: object) -> None:
        message = "late parser failure"
        raise RuntimeError(message)

    monkeypatch.setattr(JsonSchemaParser, "_generate_forced_base_models", raise_late_parser_error)
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / "dangling_local_ref.json",
        output_path=output_file,
        input_file_type="jsonschema",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="late parser failure",
        output_should_not_exist=True,
    )


def _raise_json_decode_error() -> None:
    json.loads("{")


def _raise_yaml_parse_error() -> None:
    yaml.safe_load("[")


def _raise_graphql_syntax_error() -> None:
    raise GraphQLSyntaxError(GraphQLSource(""), 0, "formatter failure")


@pytest.mark.parametrize(
    ("parser_type", "input_path", "input_file_type", "raise_error"),
    [
        (
            JsonSchemaParser,
            MALFORMED_DATA_PATH / "empty_local_ref.json",
            "jsonschema",
            _raise_json_decode_error,
        ),
        (
            JsonSchemaParser,
            MALFORMED_DATA_PATH / "empty_local_ref.json",
            "jsonschema",
            _raise_yaml_parse_error,
        ),
        (
            GraphQLParser,
            DATA_PATH / "graphql" / "casing.graphql",
            "graphql",
            _raise_graphql_syntax_error,
        ),
    ],
    ids=("json-decode", "yaml-parse", "graphql-syntax"),
)
def test_input_parse_exception_during_render_keeps_traceback(
    parser_type: type[JsonSchemaParser | GraphQLParser],
    input_path: Path,
    input_file_type: InputFileTypeLiteral,
    raise_error: Callable[[], None],
    output_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Input exception classes outside decoder boundaries still reach the traceback catch-all."""

    def raise_during_render(*_args: object, **_kwargs: object) -> None:
        raise_error()

    monkeypatch.setattr(parser_type, "_generate_module_output", raise_during_render)
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type=input_file_type,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=TRACEBACK_HEADER,
        output_should_not_exist=True,
    )


def test_external_ref_parse_error_has_format_and_source_context() -> None:
    """External JSON/YAML decoding failures are translated at the reference-load boundary."""
    with pytest.raises(
        InvalidFileFormatError,
        match=r"Invalid file format for jsonschema at .+truncated_jsonschema\.json",
    ):
        generate(
            MALFORMED_DATA_PATH / "malformed_external_ref.json",
            input_file_type=InputFileType.JsonSchema,
            formatters=[Formatter.BUILTIN],
        )


def test_external_ref_non_dict_data_is_misformatted_input(tmp_path: Path) -> None:
    """Translate the decoder's non-mapping result at the exact referenced-file load boundary."""
    ref_path = tmp_path / "list.json"
    ref_path.write_text("[]", encoding="utf-8")
    parser = JsonSchemaParser("", base_path=tmp_path)

    with pytest.raises(
        InvalidFileFormatError,
        match=r"Invalid file format for jsonschema at .+list\.json: TypeError",
    ):
        parser._get_ref_body_from_remote(ref_path.name)


def test_external_ref_cache_type_error_is_not_misclassified(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Let cache implementation failures retain their original exception type."""
    parser = JsonSchemaParser("", base_path=tmp_path)

    def raise_cache_error(*_args: object, **_kwargs: object) -> None:
        message = "reference cache failure"
        raise TypeError(message)

    monkeypatch.setattr(parser.remote_object_cache, "get_or_put", raise_cache_error)

    with pytest.raises(TypeError, match="reference cache failure"):
        parser._get_ref_body_from_remote("schema.json")


def test_external_ref_transport_type_error_is_not_misclassified(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let transport failures outside text decoding retain their original exception type."""
    parser = JsonSchemaParser("")

    def raise_transport_error(*_args: object, **_kwargs: object) -> None:
        message = "reference transport failure"
        raise TypeError(message)

    monkeypatch.setattr(parser, "_get_text_from_url", raise_transport_error)

    with pytest.raises(TypeError, match="reference transport failure"):
        parser._get_ref_body_from_url("https://example.com/schema.json")


def _write_ref_root(tmp_path: Path, ref: str) -> Path:
    root = tmp_path / "root.json"
    root.write_text(json.dumps({"type": "object", "properties": {"a": {"$ref": ref}}}), encoding="utf-8")
    return root


@pytest.mark.parametrize(
    ("filename", "body", "userinfo", "query"),
    [
        ("truncated.json", b"{", "", ""),
        ("truncated.yaml", b"schema: [", "", ""),
        ("truncated.json", b"{", "user:secret@", "?token=SECRET"),
    ],
    ids=("json", "yaml", "credentials"),
)
def test_malformed_remote_ref_body_has_format_and_url_context(
    local_http_server: str,  # ruff: ignore[redefined-while-unused] - Request the imported fixture.
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    filename: str,
    body: bytes,
    userinfo: str,
    query: str,
) -> None:
    """Translate malformed fetched bodies at the decoder boundary with their URL, without its secrets."""
    origin = local_http_server.removeprefix("http://")
    _SchemaHandler.routes[f"/{filename}"] = (200, {"content-type": "application/json"}, body)
    try:
        run_main_and_assert(
            input_path=_write_ref_root(tmp_path, f"http://{userinfo}{origin}/{filename}{query}#/x"),
            output_path=tmp_path / "model.py",
            input_file_type="jsonschema",
            extra_args=["--allow-remote-refs", "--allow-private-network"],
            expected_exit=Exit.ERROR,
            capsys=capsys,
            expected_stderr_contains=f"Invalid file format for jsonschema at {local_http_server}/{filename}: ",
        )
    finally:
        del _SchemaHandler.routes[f"/{filename}"]


def test_invalid_external_ref_omits_credentials_and_query(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Name an external reference with two fragments without its userinfo or query."""
    run_main_and_assert(
        input_path=_write_ref_root(tmp_path, "http://user:secret@example.com/x.json?token=SECRET#/a#b"),
        output_path=tmp_path / "model.py",
        input_file_type="jsonschema",
        extra_args=["--allow-remote-refs"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr="Invalid external $ref: http://example.com/x.json\n",
    )


def test_missing_embedded_anchor_omits_credentials_and_query(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Name a reference to a missing anchor of an embedded resource without its userinfo or query."""
    resource = "https://user:secret@example.com/pet.json?token=SECRET"
    root = tmp_path / "root.json"
    root.write_text(
        json.dumps({
            "type": "object",
            "properties": {"a": {"$ref": f"{resource}#missing"}},
            "$defs": {"Pet": {"$id": resource, "type": "object"}},
        }),
        encoding="utf-8",
    )
    run_main_and_assert(
        input_path=root,
        output_path=tmp_path / "model.py",
        input_file_type="jsonschema",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr="Embedded schema resource has no anchor 'missing': 'https://example.com/pet.json'\n",
    )


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("missing.json", "$ref local file not found for http://example.com/missing.json: tried {tried}\n"),
        ("%2e%2e/x.json", "Unsupported local HTTP $ref URL path: http://example.com/%2e%2e/x.json\n"),
    ],
    ids=("not-found", "unsafe-path"),
)
def test_local_http_ref_errors_omit_credentials_and_query(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    path: str,
    expected: str,
) -> None:
    """Name a mirrored HTTP reference without its userinfo or query, and look it up by host."""
    mirror = tmp_path / "mirror"
    mirror.mkdir()
    run_main_and_assert(
        input_path=_write_ref_root(tmp_path, f"http://user:secret@example.com/{path}?token=SECRET#/a"),
        output_path=tmp_path / "model.py",
        input_file_type="jsonschema",
        extra_args=["--http-local-ref-path", str(mirror)],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=expected.format(tried=mirror.resolve() / "example.com" / "missing.json"),
    )


@pytest.mark.parametrize(
    ("url", "expected_stderr"),
    [
        (
            "http://user:secret@127.0.0.1:8765/v1/bad.yaml?token=SECRET#/x",
            (
                "Blocked unsafe URL host: 127.0.0.1\n"
                "Reason: the host resolves to a non-public address. Resolved IPs: 127.0.0.1.\n"
                "datamodel-code-generator blocks local, private, link-local, reserved, and otherwise non-public "
                "network targets by default to reduce SSRF risk.\n"
                "URL: http://127.0.0.1:8765/v1/bad.yaml\n"
                "If this is a trusted internal schema endpoint, pass --allow-private-network "
                "or set allow_private_network=True when using the Python API.\n"
            ),
        ),
        (
            "ftp://user:secret@example.com/schema.json?token=SECRET",
            "Unsupported URL scheme. Supported: http, https, file. --input=ftp://example.com/schema.json\n",
        ),
        (
            "ftp://cdn.example/@scope/pkg/schema.json?token=SECRET",
            "Unsupported URL scheme. Supported: http, https, file. --input=ftp://cdn.example/@scope/pkg/schema.json\n",
        ),
        (
            "ftp://alice:s3cr3t/@example.com/schema?token=SECRET",
            "Unsupported URL scheme. Supported: http, https, file. --input=ftp://***@example.com/schema\n",
        ),
        (
            "ftp://alice:s3?cr3t@example.com/schema",
            "Unsupported URL scheme. Supported: http, https, file. --input=ftp://***\n",
        ),
        (
            "https://user:secret@[bad/schema.json?token=SECRET",
            "Invalid URL: https://[bad/schema.json: Invalid IPv6 URL\n",
        ),
    ],
    ids=(
        "blocked-host",
        "unsupported-scheme",
        "scoped-path",
        "ambiguous-userinfo",
        "userinfo-with-delimiter",
        "malformed",
    ),
)
def test_remote_url_errors_omit_credentials_and_query(
    url: str,
    expected_stderr: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Name a rejected remote input by its scheme, host, port and path only."""
    run_main_with_args(
        ["--url", url, "--input-file-type", "jsonschema", "--output", str(tmp_path / "model.py")],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=expected_stderr,
    )


@pytest.mark.parametrize(
    ("userinfo", "path"),
    [("user:secret@", "missing.json"), ("", "@scope/pkg/missing.json")],
    ids=("credentials", "scoped-path"),
)
def test_remote_fetch_errors_omit_credentials_and_query(
    local_http_server: str,  # ruff: ignore[redefined-while-unused] - Request the imported fixture.
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    userinfo: str,
    path: str,
) -> None:
    """Name a failed fetch by the URL without its userinfo, query or fragment, keeping an `@` in its path."""
    origin = local_http_server.removeprefix("http://")
    run_main_with_args(
        [
            "--url",
            f"http://{userinfo}{origin}/{path}?token=SECRET#/x",
            "--input-file-type",
            "jsonschema",
            "--allow-private-network",
            "--output",
            str(tmp_path / "model.py"),
        ],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=f"HTTP 404 error fetching {local_http_server}/{path}\n",
    )


def test_remote_resource_ref_warning_omits_credentials_and_query(
    local_http_server: str,  # ruff: ignore[redefined-while-unused] - Request the imported fixture.
    tmp_path: Path,
) -> None:
    """Name a credential-bearing reference to an in-document $id by its URL without userinfo or query."""
    origin = local_http_server.removeprefix("http://")
    url = f"http://user:secret@{origin}/pet.json?token=SECRET"
    api = tmp_path / "api.yaml"
    api.write_text(
        yaml.safe_dump({
            "openapi": "3.1.0",
            "info": {"title": "Remote ids", "version": "1.0"},
            "paths": {},
            "components": {
                "schemas": {
                    "Pet": {"$id": url, "type": "object", "properties": {"name": {"type": "string"}}},
                    "Owner": {"type": "object", "properties": {"pet": {"$ref": url}}},
                }
            },
        }),
        encoding="utf-8",
    )
    with pytest.warns(
        SchemaResourceRefWarning,
        match=(
            rf"^\$ref '{re.escape(local_http_server)}/pet\.json' in api\.yaml loads the referenced document for "
            r"compatibility, but JSON Schema resolves it to the schema with that \$id at '#/components/schemas/Pet'\. "
        ),
    ):
        run_main_and_assert(
            input_path=api,
            output_path=tmp_path / "model.py",
            input_file_type="openapi",
            extra_args=["--allow-remote-refs", "--allow-private-network"],
        )


@pytest.mark.parametrize("strict_refs", [False, True], ids=("warning", "strict"))
def test_remote_dangling_ref_omits_credentials_and_query(
    local_http_server: str,  # ruff: ignore[redefined-while-unused] - Request the imported fixture.
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    strict_refs: bool,
) -> None:
    """Name the remote document of a dangling reference without its userinfo or query."""
    origin = local_http_server.removeprefix("http://")
    _SchemaHandler.routes["/remote.json"] = (200, {"content-type": "application/json"}, b'{"definitions": {}}')
    root = tmp_path / "root.json"
    root.write_text(
        json.dumps({
            "type": "object",
            "properties": {"a": {"$ref": f"http://user:secret@{origin}/remote.json?token=SECRET#/definitions/Missing"}},
        }),
        encoding="utf-8",
    )
    try:
        if strict_refs:
            run_main_and_assert(
                input_path=root,
                output_path=tmp_path / "model.py",
                input_file_type="jsonschema",
                extra_args=["--allow-remote-refs", "--allow-private-network", "--strict-refs"],
                expected_exit=Exit.ERROR,
                capsys=capsys,
                expected_stderr_contains=(
                    f"Unresolved local $ref targets:\n- {local_http_server}/remote.json: #/definitions/Missing\n"
                ),
            )
        else:
            with pytest.warns(
                DanglingRefWarning,
                match=(
                    rf"^Unresolved local \$ref '#/definitions/Missing' in {re.escape(local_http_server)}/remote\.json: "
                ),
            ):
                run_main_and_assert(
                    input_path=root,
                    input_file_type="jsonschema",
                    extra_args=["--allow-remote-refs", "--allow-private-network"],
                    output_path=tmp_path / "model.py",
                )
    finally:
        del _SchemaHandler.routes["/remote.json"]


@pytest.mark.parametrize(
    ("parser_type", "fixture_name", "input_file_type"),
    [
        (JsonSchemaParser, "empty_local_ref.json", "jsonschema"),
        (GraphQLParser, "bad.graphql", "graphql"),
    ],
    ids=("jsonschema", "graphql"),
)
def test_unexpected_parser_error_keeps_traceback(
    parser_type: type[JsonSchemaParser | GraphQLParser],
    fixture_name: str,
    input_file_type: InputFileTypeLiteral,
    output_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Unexpected parser failures still reach the existing traceback catch-all."""

    def raise_unexpected_error(*_args: object, **_kwargs: object) -> None:
        message = "unexpected parser failure"
        raise RuntimeError(message)

    monkeypatch.setattr(parser_type, "parse_raw", raise_unexpected_error)
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / fixture_name,
        output_path=output_file,
        input_file_type=input_file_type,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=TRACEBACK_HEADER,
        output_should_not_exist=True,
    )


def test_parser_base_exception_is_not_translated(monkeypatch: pytest.MonkeyPatch) -> None:
    """Non-Exception control-flow failures are disposed and re-raised unchanged."""

    def raise_keyboard_interrupt(*_args: object, **_kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(JsonSchemaParser, "parse_raw", raise_keyboard_interrupt)
    with pytest.raises(KeyboardInterrupt):
        generate(
            MALFORMED_DATA_PATH / "empty_local_ref.json",
            input_file_type=InputFileType.JsonSchema,
            formatters=[Formatter.BUILTIN],
        )


def test_parser_internal_missing_file_keeps_traceback(
    output_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Do not misclassify unrelated parser, template, or plugin file failures as missing input."""

    def raise_internal_file_error(*_args: object, **_kwargs: object) -> None:
        message = "formatter-plugin.json"
        raise FileNotFoundError(message)

    monkeypatch.setattr(JsonSchemaParser, "parse_raw", raise_internal_file_error)
    run_main_and_assert(
        input_path=MALFORMED_DATA_PATH / "empty_local_ref.json",
        output_path=output_file,
        input_file_type="jsonschema",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=TRACEBACK_HEADER,
        output_should_not_exist=True,
    )


@pytest.mark.allow_direct_assert("checks the latin-1 module starts with the encodable header")
def test_cli_latin1_custom_header_writes_module(output_file: Path) -> None:
    """An encodable custom header still exits 0 and writes the module for --encoding latin-1."""
    header = "# Cafe"
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--encoding", "latin-1", "--custom-file-header", header],
    )
    written = output_file.read_text(encoding="latin-1")
    assert written.startswith(f"{header}\n")
    assert "class Person" in written


@pytest.mark.allow_direct_assert("compares output bytes an encode failure must leave unchanged")
def test_cli_unencodable_custom_header_is_one_error_line(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Latin-1 cannot encode the issue header, so the CLI exits 2 and does not touch the destination."""
    schema = tmp_path / "schema.json"
    schema.write_text(ISSUE_SCHEMA, encoding="utf-8")
    with pytest.raises(UnicodeEncodeError) as encode_failure:
        UNENCODABLE_HEADER.encode("latin-1")
    expected_stderr = f"Unable to encode output using encoding 'latin-1': {encode_failure.value}\n"
    missing = tmp_path / "missing" / "out.py"
    run_main_and_assert(
        input_path=schema,
        output_path=missing,
        input_file_type="jsonschema",
        extra_args=["--encoding", "latin-1", "--custom-file-header", UNENCODABLE_HEADER, "--formatters", "builtin"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=expected_stderr,
        file_should_not_exist=missing.parent,
    )

    existing = tmp_path / "out.py"
    original = b"# precious\n"
    existing.write_bytes(original)
    run_main_and_assert(
        input_path=schema,
        output_path=existing,
        input_file_type="jsonschema",
        extra_args=["--encoding", "latin-1", "--custom-file-header", UNENCODABLE_HEADER],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=expected_stderr,
    )
    run_main_and_assert(
        input_path=schema,
        output_path=existing,
        input_file_type="jsonschema",
        extra_args=["--encoding", "latin-1", "--custom-file-header", UNENCODABLE_HEADER, "--check"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=expected_stderr,
    )
    assert existing.read_bytes() == original


@pytest.mark.allow_direct_assert("compares module bytes an encode failure in a later module must leave unchanged")
def test_cli_unencodable_later_module_leaves_every_module(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An encode failure in one module of modular output writes none of the modules."""
    output = tmp_path / "model"
    output.mkdir()
    original = b"# precious\n"
    modules = [output / "__init__.py", output / "a.py", output / "b.py"]
    for module in modules:
        module.write_bytes(original)
    run_main_and_assert(
        input_path=DATA_PATH / "openapi" / "modular_unencodable_last_module.yaml",
        output_path=output,
        input_file_type="openapi",
        extra_args=["--encoding", "latin-1"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=(
            "Unable to encode output using encoding 'latin-1': 'latin-1' codec can't encode character '\\u6f22'"
        ),
    )
    assert [module.read_bytes() for module in modules] == [original] * len(modules)


@ENCODING_ERRORS
@pytest.mark.allow_direct_assert("compares output bytes an unknown encoding must leave unchanged")
def test_cli_unknown_encoding_is_one_error_line(
    encoding: str,
    message: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An unknown encoding or a codec that is not a text encoding exits 2 on one line and writes nothing."""
    schema = tmp_path / "schema.json"
    schema.write_text(ISSUE_SCHEMA, encoding="utf-8")
    expected_stderr = f"{message}\n"
    missing = tmp_path / "missing" / "out.py"
    run_main_and_assert(
        input_path=schema,
        output_path=missing,
        input_file_type="jsonschema",
        extra_args=["--encoding", encoding, "--formatters", "builtin"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=expected_stderr,
        file_should_not_exist=missing.parent,
    )

    existing = tmp_path / "out.py"
    original = b"# precious\n"
    existing.write_bytes(original)
    run_main_and_assert(
        input_path=schema,
        output_path=existing,
        input_file_type="jsonschema",
        extra_args=["--encoding", encoding],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=expected_stderr,
    )
    assert existing.read_bytes() == original


@pytest.mark.allow_direct_assert("compares output bytes an encode failure must leave unchanged")
def test_generate_unencodable_custom_header_leaves_existing_output(tmp_path: Path) -> None:
    """The public API raises the encode error and leaves an existing output file unchanged."""
    schema = tmp_path / "schema.json"
    schema.write_text(ISSUE_SCHEMA, encoding="utf-8")
    output = tmp_path / "out.py"
    original = b"# precious\n"
    output.write_bytes(original)
    with pytest.raises(UnicodeEncodeError) as encode_failure:
        UNENCODABLE_HEADER.encode("latin-1")
    message = f"Unable to encode output using encoding 'latin-1': {encode_failure.value}"

    with pytest.raises(Error, match=rf"^{re.escape(message)}$"):
        generate(
            schema,
            input_file_type=InputFileType.JsonSchema,
            encoding="latin-1",
            custom_file_header=UNENCODABLE_HEADER,
            output=output,
        )

    assert output.read_bytes() == original


@ENCODING_ERRORS
@pytest.mark.allow_direct_assert("checks an unknown encoding creates neither the output nor its parent")
def test_generate_unknown_encoding_does_not_create_output(encoding: str, message: str, tmp_path: Path) -> None:
    """The public API rejects an unknown encoding or a binary codec before creating the output path."""
    schema = tmp_path / "schema.json"
    schema.write_text(ISSUE_SCHEMA, encoding="utf-8")
    output = tmp_path / "missing" / "out.py"

    with pytest.raises(Error, match=rf"^{re.escape(message)}$"):
        generate(
            schema,
            input_file_type=InputFileType.JsonSchema,
            encoding=encoding,
            output=output,
        )

    assert not output.exists()
    assert not output.parent.exists()


@pytest.mark.allow_direct_assert("compares model and metadata bytes an unencodable metadata file must leave unchanged")
def test_cli_unencodable_model_metadata_leaves_outputs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Latin-1 cannot encode a model title in the metadata, so the CLI exits 2 and changes neither file."""
    output, metadata = tmp_path / "out.py", tmp_path / "meta.json"
    original = b"# precious\n"
    output.write_bytes(original)
    metadata.write_bytes(original)
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "unencodable_title.json",
        output_path=output,
        input_file_type="jsonschema",
        extra_args=["--encoding", "latin-1", "--emit-model-metadata", str(metadata)],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=f"{UNENCODABLE_METADATA_ERROR}\n",
    )
    assert [output.read_bytes(), metadata.read_bytes()] == [original, original]


@pytest.mark.allow_direct_assert("checks an unencodable metadata file creates neither output")
def test_generate_unencodable_model_metadata_writes_nothing(tmp_path: Path) -> None:
    """The public API raises the metadata encode error before writing the models or the metadata."""
    output, metadata = tmp_path / "models" / "out.py", tmp_path / "meta" / "meta.json"

    with pytest.raises(Error, match=rf"^{re.escape(UNENCODABLE_METADATA_ERROR)}$"):
        generate(
            DATA_PATH / "jsonschema" / "unencodable_title.json",
            input_file_type=InputFileType.JsonSchema,
            encoding="latin-1",
            emit_model_metadata=metadata,
            output=output,
        )

    assert [output.parent.exists(), metadata.parent.exists()] == [False, False]
