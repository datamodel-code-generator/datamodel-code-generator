"""Generate from a schema of an untrusted source under --untrusted-input."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from datamodel_code_generator import Error, GenerateConfig, generate, generate_dynamic_models, generate_dynamic_module
from datamodel_code_generator.__main__ import Exit
from tests.conftest import assert_httpx_get_kwargs, assert_output
from tests.main.conftest import (
    ASYNC_API_DATA_PATH,
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    PROTOBUF_DATA_PATH,
    XML_SCHEMA_DATA_PATH,
    InputFileTypeLiteral,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import HttpxGetMockFactory

COMMON_ARGS = ("--formatters", "builtin", "--disable-timestamp")
OPTION_SETS = {"released": (), "untrusted": ("--untrusted-input",)}
KEPT: dict[str, tuple[Path, InputFileTypeLiteral]] = {
    "embedded_id_resource": (JSON_SCHEMA_DATA_PATH / "local_id_ref.json", "jsonschema"),
    "refs_through_the_input_file": (JSON_SCHEMA_DATA_PATH / "anchor_at_any_position.json", "jsonschema"),
    "xml_schema_decimal": (XML_SCHEMA_DATA_PATH / "fixed_decimal.xsd", "xmlschema"),
    "default_engine_patterns": (JSON_SCHEMA_DATA_PATH / "default_engine_pattern_sites.json", "jsonschema"),
}
"""Inputs whose references stay in the input and whose keywords write no code: the same models with the switch.

The patterns of a property, an array's items, an ``allOf`` part and a ``$ref`` target run on Pydantic's default
engine, which matches in linear time, ``^(ab+)+$`` too.
"""
REFUSED: dict[str, tuple[Path, InputFileTypeLiteral]] = {
    "file_ref": (JSON_SCHEMA_DATA_PATH / "external_definitions_root.json", "jsonschema"),
    "url_ref": (JSON_SCHEMA_DATA_PATH / "root_id.json", "jsonschema"),
    "x_python_import": (JSON_SCHEMA_DATA_PATH / "x_python_import_pointer_targets.json", "jsonschema"),
    "x_python_type": (JSON_SCHEMA_DATA_PATH / "external_python_type.json", "jsonschema"),
    "custom_type_path": (JSON_SCHEMA_DATA_PATH / "custom_type_path.json", "jsonschema"),
    "custom_base_path": (JSON_SCHEMA_DATA_PATH / "custom_base_path.json", "jsonschema"),
    "xml_schema_include": (XML_SCHEMA_DATA_PATH / "versioning_include.xsd", "xmlschema"),
    "xml_schema_missing_include": (XML_SCHEMA_DATA_PATH / "missing_include.xsd", "xmlschema"),
    "asyncapi_xml_schema_include": (ASYNC_API_DATA_PATH / "xml-schema-format.yaml", "asyncapi"),
    "protobuf": (PROTOBUF_DATA_PATH / "proto3_optional.proto", "protobuf"),
    "asyncapi_protobuf_import": (ASYNC_API_DATA_PATH / "protobuf-local-import.yaml", "asyncapi"),
    "python_regex": (JSON_SCHEMA_DATA_PATH / "lookaround_union_types.json", "jsonschema"),
}
"""Inputs that read another file or URL, whose keywords write code, or whose patterns need Python's regex engine:
generated as before without the switch."""


@pytest.mark.cli_doc(
    options=["--untrusted-input"],
    option_description="""Treat the input as a schema from an untrusted source.

Use it when the schema comes from a source the project does not control, such as an HTTP request or a tool schema of
an LLM, and the generated module is imported or executed. dcg then reads no file or URL but the input: a `$ref` must
name a location in the input (a JSON pointer, an anchor, an embedded `$id` resource or another file of a directory
input), not another file or a URL, and an XML Schema includes or imports only files of the input. The schema
keywords whose values the generated module imports or evaluates as Python code (`x-python-type`, `x-python-import`,
`customTypePath`, `customBasePath`) are refused, as are Protocol Buffers input, whose imports protoc reads by itself,
`--validation`, a `pattern` that needs Python's backtracking regex engine (`python-re`: a lookaround, a backreference,
a repetition larger than pydantic-core's engine compiles, a lone surrogate, or patterns dcg combines from an `allOf` or
XML Schema facets), and a schema that nests objects and arrays more than 100 levels deep or holds more than 2,000,000
of them (a YAML alias counts at each use). The option implies `--no-allow-remote-refs`. A schema that does none of this
generates the same models.""",
    input_schema="jsonschema/local_id_ref.json",
    cli_args=["--untrusted-input"],
    golden_output="main/jsonschema/local_id_ref.py",
)
@pytest.mark.parametrize("case", KEPT)
@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_untrusted_input(output_file: Path, option_set: str, case: str) -> None:
    """Generate the same models from a schema whose references stay in the input, with or without the switch.

    A reference to an embedded `$id` resource and a reference that resolves through the input file itself stay in the
    input; the `x-python-type` that the XML Schema converter writes for `xs:decimal` is not schema text.
    """
    input_path, input_file_type = KEPT[case]
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type=input_file_type,
        extra_args=[*COMMON_ARGS, *OPTION_SETS[option_set]],
    )


@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_untrusted_input_directory(output_dir: Path, option_set: str) -> None:
    """Read the references between the files of a directory input under --untrusted-input: they are the input."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "external_files_in_directory",
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=[*COMMON_ARGS, *OPTION_SETS[option_set]],
    )


@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_untrusted_input_xml_schema_directory(tmp_path: Path, option_set: str) -> None:
    """Read the XML Schema import of another file of a directory input under --untrusted-input: it is the input."""
    schemas = XML_SCHEMA_DATA_PATH / "simple_content_inheritance"
    input_dir = tmp_path / "schemas"
    input_dir.mkdir()
    run_main_and_assert(
        input_path=input_dir,
        output_path=tmp_path / "models",
        input_file_type="xmlschema",
        extra_args=[*COMMON_ARGS, *OPTION_SETS[option_set]],
        copy_files=[(schemas / name, input_dir / name) for name in ("imported.xsd", "imported_base.xsd")],
    )


@pytest.mark.parametrize("untrusted_input", [False, True])
def test_untrusted_input_file_list(monkeypatch: pytest.MonkeyPatch, untrusted_input: bool) -> None:
    """Read the reference from one file of a list input to another under untrusted_input: both are the input."""
    monkeypatch.chdir(JSON_SCHEMA_DATA_PATH)
    modules = generate(
        [JSON_SCHEMA_DATA_PATH / "external_definitions_root.json", JSON_SCHEMA_DATA_PATH / "external_definitions.json"],
        input_file_type="jsonschema",
        formatters=["builtin"],
        disable_timestamp=True,
        untrusted_input=untrusted_input,
    )
    assert_output("".join(f"# {'/'.join(path)}\n{body}\n" for path, body in sorted(modules.items())))


@pytest.mark.parametrize("case", REFUSED)
def test_untrusted_input_refuses(
    output_file: Path, capsys: pytest.CaptureFixture[str], mock_httpx_get: HttpxGetMockFactory, case: str
) -> None:
    """Refuse a reference to another file or a URL, and a keyword whose value the module imports or evaluates.

    Without the switch the input generates its models as before; with it, generation stops with an error that names
    the reference or the keyword, and nothing is fetched.
    """
    httpx_get_mock = mock_httpx_get()
    input_path, input_file_type = REFUSED[case]
    run_main_and_assert(
        input_path=input_path, output_path=output_file, input_file_type=input_file_type, extra_args=COMMON_ARGS
    )
    capsys.readouterr()
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type=input_file_type,
        extra_args=[*COMMON_ARGS, "--untrusted-input"],
        expected_exit=Exit.ERROR,
    )
    assert_output(capsys.readouterr().err, name="refused")
    assert_httpx_get_kwargs(httpx_get_mock, called=False)


def test_untrusted_input_refuses_validation(output_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Refuse --validation under --untrusted-input: its validator resolves the references of the document itself."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*COMMON_ARGS, "--untrusted-input", "--validation"],
        expected_exit=Exit.ERROR,
    )
    assert_output(capsys.readouterr().err)


def test_untrusted_input_dynamic_models(monkeypatch: pytest.MonkeyPatch) -> None:
    """Refuse, for a schema given as a dict, a ``$ref`` to a file beside the working directory under untrusted_input.

    Without it the dynamic API reads the file, as a schema from an HTTP request could make it do.
    """
    monkeypatch.chdir(JSON_SCHEMA_DATA_PATH)
    schema = {"type": "object", "properties": {"name": {"$ref": "external_definitions.json#/elegantName"}}}
    models = generate_dynamic_models(schema, config=GenerateConfig(formatters=[]), cache_size=0)
    assert_output("".join(f"{name}\n" for name in sorted(models)), name="models")
    with pytest.raises(Error) as refused:
        generate_dynamic_models(schema, config=GenerateConfig(formatters=[], untrusted_input=True), cache_size=0)
    assert_output(str(refused.value), name="refused")


def test_untrusted_input_refuses_merged_trait_headers() -> None:
    """Refuse an ``x-python-type`` in the headers of a message trait that --merge-message-trait-headers merges.

    The merged headers are a schema dcg builds from the input, not one a converter writes, so their keywords are schema
    text like any other.
    """
    trait_headers = {"type": "object", "properties": {"trace": {"type": "string", "x-python-type": "os.PathLike[str]"}}}
    document = {
        "asyncapi": "3.0.0",
        "info": {"title": "Merged trait headers", "version": "1.0.0"},
        "channels": {
            "events": {
                "address": "events",
                "messages": {"event": {"payload": {"type": "string"}, "traits": [{"headers": trait_headers}]}},
            }
        },
    }
    options = {"merge_message_trait_headers": True, "formatters": ["builtin"], "disable_timestamp": True}
    assert_output(generate(document, input_file_type="asyncapi", **options), name="models")
    with pytest.raises(Error) as refused:
        generate(document, input_file_type="asyncapi", untrusted_input=True, **options)
    assert_output(str(refused.value), name="refused")


PASSWORD_PATTERN = "^(?=.*[A-Z])(?=.*\\d).{8,}$"
"""A pattern with lookaheads, which only Python's ``re`` matches."""


def _object_schema(properties: dict[str, object], **keywords: object) -> dict[str, object]:
    """Return the schema of an object ``Model`` with ``properties`` and other keywords."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Model",
        "type": "object",
        "properties": properties,
        **keywords,
    }


def _string_schema(pattern: str) -> dict[str, object]:
    """Return the schema of a string matching ``pattern``."""
    return {"type": "string", "pattern": pattern}


PYTHON_REGEX_REFUSED: dict[str, tuple[dict[str, object] | Path, dict[str, object]]] = {
    "property_lookahead": (_object_schema({"password": _string_schema(PASSWORD_PATTERN)}), {}),
    "root_lookahead": ({"title": "Password", **_string_schema(PASSWORD_PATTERN)}, {}),
    "items_backreference": (
        _object_schema({"quoted": {"type": "array", "items": _string_schema("^([\"']).*\\1$")}}),
        {},
    ),
    "ref_over_size_limit": (
        _object_schema({"slug": {"$ref": "#/$defs/Slug"}}, **{"$defs": {"Slug": _string_schema("^[\\w-]{1,300}$")}}),
        {},
    ),
    "lone_surrogate": (_object_schema({"high": _string_schema("^[\\ud800-\\udbff]$")}), {}),
    "allof_two_patterns": (
        _object_schema({"code": {"allOf": [_string_schema("^[a-z]+$"), {"pattern": "^a"}]}}),
        {},
    ),
    "xml_schema_two_facets": (XML_SCHEMA_DATA_PATH / "pattern_alternatives.xsd", {"input_file_type": "xmlschema"}),
    "dataclass": (
        _object_schema({"password": _string_schema(PASSWORD_PATTERN)}),
        {"output_model_type": "pydantic_v2.dataclass"},
    ),
    "type_alias": (
        _object_schema(
            {"password": {"$ref": "#/$defs/Password"}}, **{"$defs": {"Password": _string_schema(PASSWORD_PATTERN)}}
        ),
        {"use_type_alias": True},
    ),
    "type_alias_field_constraints": (
        _object_schema(
            {"password": {"$ref": "#/$defs/Password"}}, **{"$defs": {"Password": _string_schema(PASSWORD_PATTERN)}}
        ),
        {"use_type_alias": True, "field_constraints": True},
    ),
    "type_alias_items": (
        _object_schema(
            {"passwords": {"$ref": "#/$defs/Passwords"}},
            **{"$defs": {"Passwords": {"type": "array", "items": _string_schema(PASSWORD_PATTERN)}}},
        ),
        {"use_type_alias": True},
    ),
    "target_pydantic_2_14": (
        _object_schema({"password": _string_schema(PASSWORD_PATTERN)}),
        {"target_pydantic_version": "2.14"},
    ),
    "pattern_properties_value": (
        _object_schema({"id": {"type": "integer"}}, patternProperties={"^k": _string_schema(PASSWORD_PATTERN)}),
        {"generate_schema_validators": True},
    ),
    "extra_template_data_engine": (
        _object_schema({"code": _string_schema("^[a-z]+$")}),
        {"extra_template_data": {"Model": {"config": {"regex_engine": "'python-re'"}}}},
    ),
}
"""Schemas whose models match a pattern with Python's ``re``, which backtracks: ``python-re`` or ``re.compile``.

Each needs it for its own reason: a lookahead, a backreference, a repetition larger than pydantic-core's engine
compiles, a lone surrogate, two patterns dcg combines into one with lookaheads (an ``allOf``, XML Schema facets), or
the caller's own config.
"""


@pytest.mark.allow_direct_assert("each refused output, without the switch, matches a pattern with Python's re")
@pytest.mark.parametrize("case", PYTHON_REGEX_REFUSED)
def test_untrusted_input_refuses_python_regex(case: str) -> None:
    """Refuse a schema whose models would match a pattern with Python's ``re`` under untrusted_input.

    Without the switch the models select ``python-re`` or compile the pattern with ``re.compile``; with it, generation
    stops with an error that names the pattern, where the schema writes it, and what the caller can do.
    """
    schema, options = PYTHON_REGEX_REFUSED[case]
    options = {"input_file_type": "jsonschema", "formatters": ["builtin"], "disable_timestamp": True, **options}
    generated = generate(schema, **options)
    assert "python-re" in str(generated) or "compile(" in str(generated)
    assert_output(generated, name="models")
    with pytest.raises(Error) as refused:
        generate(schema, untrusted_input=True, **options)
    assert_output(str(refused.value), name="refused")


@pytest.mark.parametrize(
    "schema",
    [
        pytest.param(_object_schema({"password": _string_schema(PASSWORD_PATTERN)}), id="lookahead"),
        pytest.param(
            _object_schema({"code": {"allOf": [_string_schema("^(a+)+$"), {"pattern": "^a"}]}}), id="allof_patterns"
        ),
    ],
)
@pytest.mark.allow_direct_assert("the class of a schema with a default-engine pattern validates under the switch")
def test_untrusted_input_dynamic_refuses_python_regex(schema: dict[str, object]) -> None:
    """Refuse, in the dynamic API, a schema whose models would match a pattern with Python's ``re``.

    The classes of a schema whose patterns run on Pydantic's default engine validate as before, ``^(a+)+$`` in linear
    time.
    """
    config = GenerateConfig(formatters=[], untrusted_input=True)
    with pytest.raises(Error) as refused:
        generate_dynamic_models(schema, config=config, cache_size=0)
    assert_output(str(refused.value), name="models")
    with pytest.raises(Error) as refused:
        generate_dynamic_module(schema, config=config, cache_size=0)
    assert_output(str(refused.value), name="module")
    plain = _object_schema({"code": _string_schema("^(a+)+$")})
    model = generate_dynamic_models(plain, config=config, cache_size=0)["Model"]
    assert model.model_validate({"code": "aaa"}).code == "aaa"
    with pytest.raises(ValueError, match="should match pattern"):
        model.model_validate({"code": "a" * 40 + "!"})


SIZE_LIMIT_DEPTH = 100
"""The most levels of nested objects and arrays a schema may have under --untrusted-input."""
SIZE_LIMIT_NODES = 2_000_000
"""The most objects and arrays a schema may hold under --untrusted-input, a YAML alias counted at each use."""


def _nested_array_schema(depth: int) -> dict[str, object]:
    """Return a schema of arrays of arrays whose objects nest ``depth`` levels deep."""
    schema: dict[str, object] = {"type": "string"}
    for _ in range(depth - 1):
        schema = {"type": "array", "items": schema}
    return schema


def _nested_extension_schema(depth: int) -> dict[str, object]:
    """Return a string schema whose extension holds lists of lists, so the document nests ``depth`` levels deep.

    The limit counts every object and array of the document; an extension reaches it without nesting schemas, which
    Pydantic's own recursion bound refuses at a platform-dependent depth (on Windows below 100 schema levels).
    """
    nested: list[object] = []
    for _ in range(depth - 2):
        nested = [nested]
    return {"type": "string", "x-data": nested}


def _shared_lists_schema(nodes: int) -> dict[str, object]:
    """Return a schema of ``nodes`` objects and arrays, most of them one list held many times in an extension."""
    empty: list[object] = []
    row = [empty] * 999
    rows = [row] * 1999
    return {
        "type": "object",
        "properties": {"a": {"type": "string"}},
        "x-data": [rows, *[empty] * (nodes - 5 - 1999 * 1000)],
    }


def _shared_lists_yaml(nodes: int) -> str:
    """Return ``_shared_lists_schema(nodes)`` as YAML text whose shared lists are aliases."""
    lines = [
        "type: object",
        "properties:",
        "  a:",
        "    type: string",
        "x-data:",
        "  - &rows",
        "    - &row",
        "      - &e []",
    ]
    lines += ["      - *e"] * 998 + ["    - *row"] * 1998 + ["  - *e"] * (nodes - 5 - 1999 * 1000)
    return "\n".join(lines) + "\n"


SIZE_LIMITS = {"depth": SIZE_LIMIT_DEPTH, "nodes": SIZE_LIMIT_NODES}


@pytest.mark.parametrize("limit", SIZE_LIMITS)
def test_untrusted_input_size_limits(tmp_path: Path, capsys: pytest.CaptureFixture[str], limit: str) -> None:
    """Generate a schema at the nesting or node limit of --untrusted-input, and refuse one a level or a node past it.

    Arrays of arrays nest one level per array; the node count counts a YAML alias at each use, so a short file can
    hold millions of nodes.
    """
    for name, size in (("at_limit", SIZE_LIMITS[limit]), ("past_limit", SIZE_LIMITS[limit] + 1)):
        input_path = tmp_path / f"{name}.yaml"
        input_path.write_text(
            json.dumps(_nested_extension_schema(size)) if limit == "depth" else _shared_lists_yaml(size),
            encoding="utf-8",
        )
        run_main_and_assert(
            input_path=input_path,
            output_path=tmp_path / f"{name}.py",
            input_file_type="jsonschema",
            extra_args=[*COMMON_ARGS, "--untrusted-input"],
            expected_exit=Exit.OK if name == "at_limit" else Exit.ERROR,
        )
    assert_output(capsys.readouterr().err, name="refused")


@pytest.mark.parametrize("limit", SIZE_LIMITS)
def test_untrusted_input_dynamic_size_limits(limit: str) -> None:
    """Generate classes from a schema at the nesting or node limit, and refuse one past it before hashing it.

    Hashing the schema for the cache would overflow the stack on a schema nested thousands of levels deep.
    """
    schema = _nested_extension_schema if limit == "depth" else _shared_lists_schema
    config = GenerateConfig(formatters=[], untrusted_input=True)
    models = generate_dynamic_models(schema(SIZE_LIMITS[limit]), config=config, cache_size=0)
    assert_output("".join(f"{name}\n" for name in sorted(models)), name="models")
    with pytest.raises(Error) as refused:
        generate_dynamic_models(schema(SIZE_LIMITS[limit] + 1), config=config, cache_size=0)
    assert_output(str(refused.value), name="refused")


def test_untrusted_input_dynamic_refuses_deep_schema_before_hashing() -> None:
    """Refuse a schema nested 20,000 levels deep with an error, not the RecursionError hashing it would raise."""
    with pytest.raises(Error) as refused:
        generate_dynamic_models(
            _nested_array_schema(20_000), config=GenerateConfig(formatters=[], untrusted_input=True), cache_size=0
        )
    assert_output(str(refused.value))
