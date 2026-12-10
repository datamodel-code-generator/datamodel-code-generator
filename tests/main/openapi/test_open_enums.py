"""Open enums: the enums that accept values they do not list (``--open-enums``), on the bases the project gives."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING, Literal

import pytest

from datamodel_code_generator import DanglingRefWarning, Error, InputFileType, OpenEnums, chdir, generate
from datamodel_code_generator.__main__ import Exit
from tests.conftest import assert_output
from tests.main.conftest import (
    GRAPHQL_DATA_PATH,
    OPEN_API_DATA_PATH,
    _generated_model,
    _model_json_validator,
    assert_generated_model_json_validation,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from pathlib import Path

OPEN_ENUMS = OPEN_API_DATA_PATH / "open_enums.yaml"
OPENAPI_TEXT = OPEN_ENUMS.read_text(encoding="utf-8")
BASE = "tests.data.python.open_enum"
BASE_MAP = json.dumps({"StrEnum": f"{BASE}.OpenStrEnum", "IntEnum": f"{BASE}.OpenIntEnum", "Enum": f"{BASE}.OpenEnum"})
COMMON = ("--formatters", "builtin", "--target-python-version", "3.11")
OUTPUT_MODEL_TYPES = (
    "pydantic_v2.BaseModel",
    "pydantic_v2.dataclass",
    "dataclasses.dataclass",
    "typing.TypedDict",
    "msgspec.Struct",
)
MSGSPEC_ARGS = ("--use-msgspec-nullable-enum-alias", "--use-msgspec-tagged-unions")
BASE_OPTION_SETS = {
    "extensible": ("--open-enums", "extensible", "--open-enum-base-class-map", BASE_MAP),
    "all": ("--open-enums", "all", "--open-enum-base-class-map", BASE_MAP),
    "str-only": ("--open-enums", "all", "--open-enum-base-class-map", json.dumps({"StrEnum": f"{BASE}.OpenStrEnum"})),
}
LITERAL_OPTION_SETS = {
    "off": (),
    "extensible": ("--open-enums", "extensible"),
    "all": ("--open-enums", "all"),
}
VALID_LITERAL_JOB = json.dumps({
    "status": "paused",
    "priority": 7,
    "phase": "archived",
    "tags": ["red", "green"],
    "mode": "turbo",
    "quota": {"gpu": 1, "cpu": 2},
    "type": "crawl",
})
JOB_TYPE_REPRS = {"extensible": "<JobType.crawl: 'crawl'>", "all": "JobType(root='crawl')"}
"""The parsed ``type`` of ``VALID_LITERAL_JOB``: its enum is unmarked, so only ``all`` opens it."""
VALID_JOB = json.dumps({
    "status": "paused",
    "priority": 7,
    "phase": "archived",
    "tags": ["red", "green"],
    "mode": "turbo",
    "lifecycle": "Deleting",
    "type": "crawl",
})


@pytest.mark.cli_doc(
    options=["--open-enum-base-class-map"],
    option_description="""Open the Enum classes of open enums on your own base classes.

The keys name the class an enum is written on: `Enum`, `StrEnum` or `IntEnum`. An open enum (`--open-enums`) written as
an Enum class takes the entry of its class as its base in place of that class, so `class JobStatus(StrEnum)` becomes
`class JobStatus(OpenStrEnum)`; the value type `--use-subclass-enum` writes before `Enum` stays, as in
`class JobStatus(str, OpenEnum)`. Each entry is your member-less subclass of its key class whose `_missing_` decides
which values it keeps, so the generator writes no runtime code of its own; a listed value still parses to its member.
An open enum whose class has no entry, or that the options write as a `Literal`, is written as `Literal[...]` joined
with its type instead. Pass the mapping inline as JSON or as a path to a JSON file. Each path is imported as written,
like `--base-class-map`.

msgspec honours `_missing_` from msgspec 0.18.2 on; dataclasses and TypedDict validate nothing, so there the class only
lets you build `JobStatus("paused")` yourself. Pydantic's JSON schema of such a class still lists only the known
values.""",
    input_schema="openapi/open_enums.yaml",
    cli_args=[*COMMON, "--open-enums", "extensible", "--open-enum-base-class-map", BASE_MAP],
    golden_output="main/openapi/open_enums/open_enum_base_classes[pydantic_v2.BaseModel-extensible].py",
)
@pytest.mark.parametrize("option_set", BASE_OPTION_SETS)
@pytest.mark.parametrize("output_model_type", OUTPUT_MODEL_TYPES)
def test_open_enum_base_classes(output_file: Path, output_model_type: str, option_set: str) -> None:
    """Write each open enum on the base the map gives for its class, the others as before (#6818).

    ``extensible`` opens the enums an ``x-extensible-enum: true`` or an ``x-ms-enum`` ``modelAsString: true`` marks,
    ``all`` also the unmarked ones of two or more values; a marker set to false, a const beside the enum and a single
    value keep it closed. An enum merged from enums that are all open takes the base of the first, one merged with a
    closed enum stays closed; a module whose enums are all open imports no stdlib enum class it does not write. An
    open enum whose class has no entry is written as ``Literal[...]`` joined with its type.
    """
    run_main_and_assert(
        input_path=OPEN_ENUMS,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *COMMON,
            "--output-model-type",
            output_model_type,
            *BASE_OPTION_SETS[option_set],
            *(MSGSPEC_ARGS if output_model_type == "msgspec.Struct" else ()),
        ],
    )
    if output_model_type == "pydantic_v2.BaseModel" and option_set != "str-only":
        assert_generated_model_json_validation(
            output_file,
            module_name=f"open_enum_base_classes_{option_set}",
            model_name="Job",
            valid_json=VALID_JOB,
            invalid_json='{"status": "queued", "region": "asia"}',
            expected_error_type="enum",
        )
        with _generated_model(output_file, f"open_enum_base_classes_{option_set}", "Job") as model:
            parsed = _model_json_validator(model)(VALID_JOB)
        assert_output(f"{parsed!r}\n", name="repr", varies_with=("json-enum-skips-enum-call",))


@pytest.mark.cli_doc(
    options=["--open-enums"],
    option_description="""Accept the values an enum does not list.

APIs add enum values over time, and a closed Enum class rejects a response that carries one the client does not know
yet. `extensible` opens the enums whose schema marks them open: `x-extensible-enum: true`, or `x-ms-enum` with
`modelAsString: true`. `all` opens every enum of two or more values, except one whose schema closes it
(`x-extensible-enum: false`, `modelAsString: false`); a one-value enum is a tag, so it stays closed unless it is marked.
`none` opens no enum, as without the option, which turns the option of a preset off. A const beside an enum narrows it
to that const, so it stays closed. The list form of `x-extensible-enum`, which lists the values in place of `enum`, is
not read: such a schema has no `enum`, so its field is already a plain `str`.

`responses` opens an enum as `all` does where only the responses of the operations of an OpenAPI document reach it,
and as `extensible` everywhere else: a client accepts a value the API adds to a response, while the values it sends
keep their closed type. Parameters and request bodies are requests; those of webhooks and callbacks are responses,
and their responses requests, since the API calls them. A header parameter OpenAPI ignores (`Accept`, `Content-Type`,
`Authorization`) is neither. The operations are those of `paths` and `webhooks`, with the `query` and
`additionalOperations` of OpenAPI 3.2, read through the references their objects hold, also into other documents; where
such a document cannot be read, the run warns and the enums its object may reach stay closed, every enum where a
request may send it. An enum that requests and responses share, or that no operation reaches, opens only where its
schema marks it open. Only an OpenAPI input has operations, so other inputs are refused; a directory or list input
also needs `--read-refs-in-their-resources`, which reads every document before the first is parsed.

An open enum is written as `Literal[...]` joined with the type of its schema, `Literal['queued', 'done'] | str`, where
`--enum-field-as-literal all` writes a `Literal`: a listed value parses as itself, as from that `Literal`, and any other
value of the type is accepted. This form wins over an option that asks for an Enum class (`--enum-field-as-literal
none`, an `enum` entry of `--enum-field-as-literal-map`, `x-enum-field-as-literal: false`). Code that read a member's
`.value` or compared with `is JobStatus.queued` compares with the string instead. With `--open-enum-base-class-map`,
an open enum written as an Enum class keeps its class on the base the map names for it.""",
    input_schema="openapi/open_enums.yaml",
    cli_args=[*COMMON, "--open-enums", "extensible"],
    golden_output="main/openapi/open_enums/open_enum_literals[pydantic_v2.BaseModel-extensible].py",
    comparison_output="main/openapi/open_enums/open_enum_literals[pydantic_v2.BaseModel-off].py",
)
@pytest.mark.parametrize("option_set", LITERAL_OPTION_SETS)
@pytest.mark.parametrize("output_model_type", OUTPUT_MODEL_TYPES)
def test_open_enum_literals(output_file: Path, output_model_type: str, option_set: str) -> None:
    """Write each open enum as ``Literal[...]`` joined with its type, the others as before (#6818).

    An open enum of strings takes ``str``, of integers ``int``, a nullable one keeps ``None``, a ``propertyNames`` enum
    opens the keys of its dict, and a default stays the raw value; the discriminator tags of the variants stay closed.
    Without the option the markers are not read.
    """
    run_main_and_assert(
        input_path=OPEN_ENUMS,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *COMMON,
            "--output-model-type",
            output_model_type,
            *LITERAL_OPTION_SETS[option_set],
            *(MSGSPEC_ARGS if output_model_type == "msgspec.Struct" else ()),
        ],
    )
    if output_model_type == "pydantic_v2.BaseModel" and option_set != "off":
        assert_generated_model_json_validation(
            output_file,
            module_name=f"open_enum_literals_{option_set}",
            model_name="Job",
            valid_json=VALID_LITERAL_JOB,
            invalid_json='{"status": 5}',
            expected_error_type="literal_error",
            expected_repr=(
                "Job(status=JobStatus(root='paused'), provisioningState=None, "
                f"type={JOB_TYPE_REPRS[option_set]}, "
                "priority=Priority(root=7), phase=Phase(root='archived'), region=None, tier=None, "
                "tags=[Tag(root='red'), Tag(root='green')], mode='turbo', kind=None, pinned=None, "
                "quota={'gpu': 1, 'cpu': 2}, lifecycle=None, stage=None, color=None, pet=None)"
            ),
        )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param(("--collapse-root-models",), id="collapse-root-models"),
        pytest.param(("--use-type-alias",), id="use-type-alias"),
        pytest.param(("--set-default-enum-member",), id="set-default-enum-member"),
        pytest.param(("--enum-field-as-literal", "none"), id="literal-none"),
        pytest.param(("--enum-field-as-literal-map", json.dumps({"status": "enum"})), id="literal-map-enum"),
        pytest.param(("--use-one-literal-as-default",), id="one-literal-as-default"),
        pytest.param(("--strict-types", "str", "int"), id="strict-types"),
        pytest.param(("--target-python-version", "3.10", "--use-subclass-enum"), id="subclass-310"),
        pytest.param(
            ("--open-enum-base-class-map", json.dumps({"IntEnum": f"{BASE}.OpenIntEnum"})), id="int-enum-base-only"
        ),
    ],
)
def test_open_enum_literals_beside_enum_options(output_file: Path, extra_args: tuple[str, ...]) -> None:
    """Keep where the other options place a Literal; an option asking for an Enum class leaves an open enum a Literal.

    The Literal form is inlined or kept as an alias where ``--enum-field-as-literal all`` puts it, a default stays the
    raw value also under ``--set-default-enum-member``, a strict type joins as the type the schema maps to, and with a
    map an enum whose class has an entry is a class on it while the others are Literals.
    """
    run_main_and_assert(
        input_path=OPEN_ENUMS,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*COMMON, "--output-model-type", "pydantic_v2.BaseModel", "--open-enums", "extensible", *extra_args],
    )


@pytest.mark.parametrize("source", ["command-line", "pyproject"])
def test_open_enums_turned_off_in_preset(output_file: Path, tmp_path: Path, source: str) -> None:
    """Turn the preset's ``extensible`` off with ``none``: the output is the preset's without the option."""
    project = tmp_path / "project"
    project.mkdir()
    preset = "standard-py312-20261113"
    preset_args = ["--preset", preset, "--open-enums", "none"]
    if source == "pyproject":
        (project / "pyproject.toml").write_text(
            f'[tool.datamodel-codegen]\npreset = "{preset}"\nopen-enums = "none"\n', encoding="utf-8"
        )
        preset_args = []
    with chdir(project):
        run_main_and_assert(
            input_path=OPEN_ENUMS,
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[*preset_args, "--disable-timestamp"],
            skip_code_validation=sys.version_info < (3, 12),
            name="model",
        )
    run_main_and_assert(
        input_path=OPEN_ENUMS,
        output_path=tmp_path / "previous.py",
        input_file_type="openapi",
        extra_args=[
            "--preset",
            "standard-py312-20261112",
            "--use-x-python-import-for-every-ref",
            "--disable-timestamp",
        ],
        skip_code_validation=sys.version_info < (3, 12),
        name="model",
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param(("--target-python-version", "3.10", "--use-subclass-enum"), id="subclass-310"),
        pytest.param(("--target-python-version", "3.10"), id="plain-310"),
        pytest.param(("--use-subclass-enum", "--no-use-specialized-enum"), id="subclass-311"),
        pytest.param(("--set-default-enum-member", "--capitalise-enum-members"), id="default-member"),
        pytest.param(("--reuse-model",), id="reuse-model"),
        pytest.param(("--collapse-root-models",), id="collapse-root-models"),
        pytest.param(("--enum-field-as-literal", "one"), id="literal-one"),
        pytest.param(("--enum-field-as-literal", "all"), id="literal-all"),
    ],
)
def test_open_enum_base_classes_beside_enum_options(output_file: Path, extra_args: tuple[str, ...]) -> None:
    """Keep what the other enum options decide: the base replaces only the stdlib class of an open Enum class.

    A value type ``--use-subclass-enum`` writes stays before the ``Enum`` entry, a target without ``StrEnum`` takes the
    ``Enum`` entry, member names and defaults stay, an open and a closed enum of the same values are two classes under
    ``--reuse-model``, and an open enum ``--enum-field-as-literal`` writes as a ``Literal`` is that ``Literal`` joined
    with its type.
    """
    base_map = (
        json.dumps({"IntEnum": f"{BASE}.OpenIntEnum", "Enum": f"{BASE}.OpenEnum"}) if "3.10" in extra_args else BASE_MAP
    )
    run_main_and_assert(
        input_path=OPEN_ENUMS,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *COMMON,
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--open-enums",
            "extensible",
            "--open-enum-base-class-map",
            base_map,
            *extra_args,
        ],
    )


def test_open_enum_base_classes_from_file(output_file: Path, tmp_path: Path) -> None:
    """Read the map from a JSON file, as the inline JSON gives it."""
    base_map = tmp_path / "open_enum_bases.json"
    base_map.write_text(BASE_OPTION_SETS["extensible"][-1], encoding="utf-8")
    run_main_and_assert(
        input_path=OPEN_ENUMS,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*COMMON, "--open-enums", "extensible", "--open-enum-base-class-map", str(base_map)],
    )


def test_open_enum_base_classes_in_modules(tmp_path: Path) -> None:
    """Import the base only in the module whose enum is open, not in a module beside it."""
    schemas = tmp_path / "schemas"
    schemas.mkdir()
    (schemas / "status.json").write_text(
        json.dumps({
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Status",
            "type": "string",
            "enum": ["queued", "done"],
            "x-extensible-enum": True,
        }),
        encoding="utf-8",
    )
    (schemas / "color.json").write_text(
        json.dumps({
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Color",
            "type": "string",
            "enum": ["red", "blue"],
        }),
        encoding="utf-8",
    )
    run_main_and_assert(
        input_path=schemas,
        output_path=tmp_path / "models",
        input_file_type="jsonschema",
        extra_args=[*COMMON, "--open-enums", "extensible", "--open-enum-base-class-map", BASE_MAP],
    )


def test_open_enum_literals_without_type(output_file: Path, tmp_path: Path) -> None:
    """Join an open enum without ``type`` with the JSON types of its scalar values, each with the keywords beside it.

    A ``maxLength``, a ``pattern``, a bound or a ``format`` constrains the values the enum does not list, as with the
    type written out.
    """
    schema = tmp_path / "open_untyped.json"
    schema.write_text(
        json.dumps({
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Code",
            "type": "object",
            "properties": {
                "code": {"enum": ["ab", "cd"], "maxLength": 2},
                "written": {"type": "string", "enum": ["ab", "cd"], "maxLength": 2},
                "mixed": {"enum": ["a", 1, None, True], "minimum": 0, "pattern": "^[a-z]+$"},
                "day": {"enum": ["2020-01-01", "2020-01-02"], "format": "date"},
                "shape": {"enum": [{"a": 1}, "x"]},
            },
        }),
        encoding="utf-8",
    )
    run_main_and_assert(
        input_path=schema,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[*COMMON, "--open-enums", "all"],
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param(("--open-enum-base-class-map", BASE_MAP), id="base-classes"),
        pytest.param((), id="literals"),
        pytest.param(("--enum-field-as-literal", "all", "--open-enum-base-class-map", BASE_MAP), id="literal-all"),
    ],
)
def test_open_graphql_enums(output_file: Path, extra_args: tuple[str, ...]) -> None:
    """Open every GraphQL enum of two or more values under ``all``: SDL marks none, so ``extensible`` opens none.

    Without a base for its class, or where ``--enum-field-as-literal all`` writes a Literal, an open enum is
    ``Literal[...] | str``.
    """
    run_main_and_assert(
        input_path=GRAPHQL_DATA_PATH / "open_enums.graphql",
        output_path=output_file,
        input_file_type="graphql",
        extra_args=[*COMMON, "--open-enums", "all", *extra_args],
    )


@pytest.mark.parametrize(
    ("extra_args", "stderr"),
    [
        pytest.param(
            ("--open-enum-base-class-map", BASE_MAP),
            "Error: --open-enum-base-class-map requires --open-enums extensible, responses or all\n",
            id="without-open-enums",
        ),
        pytest.param(
            ("--open-enums", "none", "--open-enum-base-class-map", BASE_MAP),
            "Error: --open-enum-base-class-map requires --open-enums extensible, responses or all\n",
            id="open-enums-none",
        ),
        pytest.param(
            ("--open-enums", "all", "--open-enum-base-class-map", BASE_MAP, "--target-python-version", "3.10"),
            "Error: the StrEnum entry of --open-enum-base-class-map requires --target-python-version 3.11 or later.\n"
            "Current target version: 3.10\n"
            "StrEnum is only available in Python 3.11+; string enums use the Enum entry there.\n",
            id="str-enum-before-311",
        ),
    ],
)
def test_open_enum_base_class_map_refused(
    output_file: Path, capsys: pytest.CaptureFixture[str], extra_args: tuple[str, ...], stderr: str
) -> None:
    """Refuse a map that opens nothing, and a StrEnum entry for a target that has no StrEnum."""
    run_main_and_assert(
        input_path=OPEN_ENUMS,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--formatters", "builtin", *extra_args],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=stderr,
        output_should_not_exist=True,
    )


@pytest.mark.parametrize(
    ("base_map", "message"),
    [
        pytest.param(
            {"Color": f"{BASE}.OpenStrEnum"},
            "Invalid --open-enum-base-class-map",
            id="unknown-key",
        ),
        pytest.param(
            {"StrEnum": "not a path"},
            "open_enum_base_class_map",
            id="not-a-path",
        ),
    ],
)
def test_open_enum_base_class_map_rejects_entries(
    output_file: Path, capsys: pytest.CaptureFixture[str], base_map: dict[str, str], message: str
) -> None:
    """Refuse a key no enum class is written on and an entry that is no dotted path."""
    run_main_and_assert(
        input_path=OPEN_ENUMS,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--formatters",
            "builtin",
            "--open-enums",
            "all",
            "--open-enum-base-class-map",
            json.dumps(base_map),
        ],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=message,
        output_should_not_exist=True,
    )


def test_open_enum_base_class_map_rejects_unknown_keys_in_generate() -> None:
    """Refuse, through ``generate()``, a key no enum class is written on, as the command line does."""
    with pytest.raises(Error, match=r"open_enum_base_class_map keys must be Enum, StrEnum, IntEnum, not 'Color'"):
        generate(
            OPENAPI_TEXT,
            input_file_type=InputFileType.OpenAPI,
            open_enums=OpenEnums.All,
            open_enum_base_class_map={"Color": f"{BASE}.OpenStrEnum"},
        )


RESPONSE_SIDES = OPEN_API_DATA_PATH / "open_enums_responses.yaml"
RESPONSES_OPTION_SETS = {
    "pydantic-v2": ("--output-model-type", "pydantic_v2.BaseModel"),
    "msgspec": ("--output-model-type", "msgspec.Struct"),
    "dataclass": ("--output-model-type", "dataclasses.dataclass"),
    "typeddict": ("--output-model-type", "typing.TypedDict"),
    "collapse-literal": (
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--collapse-root-models",
        "--enum-field-as-literal",
        "all",
    ),
    "include-paths": (
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--openapi-scopes",
        "schemas",
        "paths",
        "--openapi-include-paths",
        "/pets",
    ),
}


@pytest.mark.parametrize("option_set", RESPONSES_OPTION_SETS)
def test_open_enums_responses(output_file: Path, option_set: str) -> None:
    """Open the enums only responses reach: components, in items, map values, oneOf members, allOf parents, subtypes.

    The enums of parameters, request bodies and of schemas both sides reach stay closed; a webhook or callback body
    counts as a response, a callback response as a request, and a schema no operation reaches has no side. A path item
    or callback that is a ``$ref`` is read where it points: ``Tag`` and ``Ack`` stay closed. A TypedDict
    writes the type of the additional properties of ``Settings`` as its ``extra_items``, so ``Level`` opens; under
    ``--openapi-include-paths`` only the operations of the paths it selects are read, so ``/tags`` sends no ``Tag``.
    """
    run_main_and_assert(
        input_path=RESPONSE_SIDES,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*COMMON, "--open-enums", "responses", *RESPONSES_OPTION_SETS[option_set]],
    )


def test_open_enums_responses_operations_in_another_document(output_file: Path) -> None:
    """Read the path item, request body and callback that the operations name in another document.

    The path item of ``shared.yaml`` sends ``Status``, which a response of ``api.yaml`` receives, so it stays closed;
    the callback of ``shared.yaml`` is called by the API, so ``Note``, its request body, is a response and opens.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "open_enums_responses_unknown" / "api.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*COMMON, "--open-enums", "responses", "--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_open_enums_responses_split_specification(output_file: Path) -> None:
    """Read the operations of a specification split into files, each reference in the document that holds it.

    ``/pets`` is a path item file: its response opens ``status`` of ``Pet``, its inline request body sends ``Size``.
    ``Sort`` is sent by a parameter of ``parameters.yaml`` and ``Region`` by the parameters of every path, so both stay
    closed although ``OrderPage``, a response, holds them.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "open_enums_responses_split" / "api.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*COMMON, "--open-enums", "responses", "--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_open_enums_responses_query_operations(output_file: Path) -> None:
    """Read the ``query`` operation and the ``additionalOperations`` of an OpenAPI 3.2 path item as requests.

    The QUERY request body sends ``OrderState`` and the PURGE parameter ``Reason``: both stay closed although the
    responses hold them, and ``channel``, which only responses hold, opens. The callback ``OnReady`` declares itself:
    the API sends ``Notice`` to the client, which sends it back in the callback the callback declares, so it stays
    closed.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "open_enums_responses_query.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*COMMON, "--open-enums", "responses", "--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_open_enums_responses_refuses_fixed_method_in_additional_operations() -> None:
    """Refuse an ``additionalOperations`` entry named like a fixed method, as the api scope does."""
    with pytest.raises(Error, match="fixed methods cannot appear in additionalOperations"):
        generate(
            "openapi: 3.2.0\n"
            "info: {title: Orders, version: 1.0.0}\n"
            "paths:\n"
            "  /orders:\n"
            "    additionalOperations:\n"
            "      GET: {responses: {'200': {description: The orders.}}}\n"
            "components:\n"
            "  schemas:\n"
            "    State: {type: string, enum: [open, shipped]}\n",
            input_file_type=InputFileType.OpenAPI,
            open_enums=OpenEnums.Responses,
        )


def test_open_enums_responses_unreadable_path_item(output_file: Path) -> None:
    """Open no enum where a path item is in a document that cannot be read, and warn once for its reference."""
    with pytest.warns(
        DanglingRefWarning, match=r"cannot read the pathItem 'archive\.yaml#/components/pathItems/Archive'"
    ):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "open_enums_responses_unreadable" / "path_items.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[*COMMON, "--open-enums", "responses", "--output-model-type", "pydantic_v2.BaseModel"],
        )


def test_open_enums_responses_unreadable_references(output_file: Path) -> None:
    """Read the sides of the schemas that can be read, leaving a reference that leads nowhere to the parse.

    A response in a document that is not there (``archive.yaml``), a ``$ref`` to a schema the document lacks
    (``Owner``) and an allOf parent that ``--external-ref-mapping`` maps to an import (``Entity``) name no schema the
    walk can read; the walk warns for the response, which no request reaches, and the enum ``Pet`` types stays
    response-only and opens.

    The output imports ``mypackage``, which does not exist, so it names no ``--target-python-version``: the test
    helper imports an output only when its target is the running Python.
    """
    with (
        pytest.warns(DanglingRefWarning, match=r"Unresolved local \$ref '#/components/schemas/Owner'"),
        pytest.warns(DanglingRefWarning, match=r"cannot read the schema .*~1pets~1archived.*archive\.yaml"),
    ):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "open_enums_responses_unreadable" / "api.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                *("--formatters", "builtin"),
                "--open-enums",
                "responses",
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--external-ref-mapping",
                "common.yaml=mypackage.shared.models",
            ],
        )


def test_open_enums_responses_reads_no_ignored_header_example_or_link(output_file: Path) -> None:
    """Read no ``Content-Type`` header of a response or an encoding, which OpenAPI ignores, nor an example or a link.

    The encoding header, the example and the link name documents that are not there and are not read, so nothing
    warns and ``State``, which only a response holds, opens; ``Charset``, held only by the ignored ``content-type``
    response header, is neither side and stays closed.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "open_enums_responses_unread_objects.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*COMMON, "--open-enums", "responses", "--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_open_enums_responses_request_schema_with_unresolved_anchor(output_file: Path) -> None:
    """Open no enum where a request body schema has a reference the walk cannot resolve, and warn once for each.

    One names an anchor no schema declares, the other a document that is not there (``archive.yaml``). The parse of
    the default scope does not read the request bodies, so the run generates; what the references name is unknown, so
    ``State``, which only a response holds, stays closed.
    """
    with (
        pytest.warns(DanglingRefWarning, match=r"cannot read the schema .*Unresolved \$id reference '#count'"),
        pytest.warns(DanglingRefWarning, match=r"cannot read the schema .*~1orders~1imports.*archive\.yaml"),
    ):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "open_enums_responses_unresolved_anchor.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[*COMMON, "--open-enums", "responses", "--output-model-type", "pydantic_v2.BaseModel"],
        )


def test_open_enums_responses_path_item_that_holds_itself(output_file: Path) -> None:
    """Read a path item that a callback of its own operation holds again through a YAML alias once on each way down."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "anchor_object_documents" / "held_by_cyclic_path_item" / "api.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *COMMON,
            "--open-enums",
            "responses",
            *("--openapi-scopes", "schemas", "paths", "parameters"),
            *("--output-model-type", "pydantic_v2.BaseModel"),
        ],
    )


@pytest.mark.parametrize(
    "extension_keys", [pytest.param((), id="read"), pytest.param(("--skip-path-extension-keys",), id="skipped")]
)
def test_open_enums_responses_sites(output_file: Path, extension_keys: tuple[str, ...]) -> None:
    """Read every schema the operations send at the site the parse reads it, as the models built from it type it.

    The request body of ``PATCH /items`` is a ``$ref`` to ``Base`` with ``properties`` beside it, which OpenAPI 3.1
    applies: its ``state`` sends ``State``, so ``State`` stays closed, while ``Mood``, which only the response of
    ``GET /items`` holds, opens. ``Drawing.shape`` is the union of the schemas the discriminator mapping of ``Shape``
    names, which do not extend it, so the request body of ``POST /drawings`` sends ``Circle`` and its ``Fill`` stays
    closed, though ``GET /circles`` also returns it. The ``x-internal`` key of ``paths`` is read as a path, so its
    request body sends ``Job`` and ``Phase`` stays closed, unless ``--skip-path-extension-keys`` skips it: then only
    ``GET /jobs`` reaches ``Phase``, which opens. OpenAPI ignores the ``Accept`` and ``Content-Type`` header
    parameters of ``GET /reports``, the second behind a ``$ref``, so ``Format`` and ``Charset``, which its response
    also holds, open; the ``X-Unit`` header is sent, so ``Unit`` stays closed.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "open_enums_responses_sites.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *COMMON,
            "--open-enums",
            "responses",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            *extension_keys,
        ],
    )


@pytest.mark.parametrize("input_file_type", ["jsonschema", "graphql"])
def test_open_enums_responses_refused_for_jsonschema(
    output_file: Path, capsys: pytest.CaptureFixture[str], input_file_type: Literal["jsonschema", "graphql"]
) -> None:
    """Refuse ``--open-enums responses`` for an input without operations, naming its type."""
    run_main_and_assert(
        input_path=GRAPHQL_DATA_PATH / "simple-star-wars.graphql"
        if input_file_type == "graphql"
        else OPEN_API_DATA_PATH.parent / "jsonschema" / "person.json",
        output_path=output_file,
        input_file_type=input_file_type,
        extra_args=["--formatters", "builtin", "--open-enums", "responses"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=f"--open-enums responses reads the operations of an OpenAPI document; "
        f"the input is {input_file_type}",
        output_should_not_exist=True,
    )


def test_open_enums_responses_directory(output_dir: Path) -> None:
    """Read the sides of every input document of a directory before the first is parsed.

    Under --read-refs-in-their-resources every input is read first. A response of ``a.yaml`` reaches ``Status`` and
    ``Level`` of ``b.yaml`` and a request body of ``b.yaml`` reaches ``Status``: ``Level`` opens and ``Status`` stays
    closed.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "open_enums_responses_directory",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            *COMMON,
            "--open-enums",
            "responses",
            "--read-refs-in-their-resources",
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


def test_open_enums_responses_directory_refused_without_reading_every_input(
    output_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Refuse ``--open-enums responses`` on a directory input that its documents' parses read one by one."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "open_enums_responses_directory",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[*COMMON, "--open-enums", "responses"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="--open-enums responses on a directory or list input requires "
        "--read-refs-in-their-resources",
        output_should_not_exist=True,
    )
