"""Tests for OpenAPI/Swagger input file code generation."""

from __future__ import annotations

import contextlib
import importlib
import inspect
import json
import logging
import pickle
import platform
import re
import shutil
import sys
import warnings
from collections import defaultdict
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast, get_type_hints
from urllib.parse import urlparse

import black
import msgspec
import pydantic
import pytest
import yaml
from jsonschema import Draft202012Validator
from jsonschema import ValidationError as SchemaValidationError
from packaging import version

from datamodel_code_generator import (
    MIN_VERSION,
    DanglingRefWarning,
    DataModelType,
    Error,
    InputFileType,
    NamingHintWarning,
    OpenAPIScope,
    PythonVersionMin,
    ReadOnlyWriteOnlyModelType,
    SchemaResourceRefWarning,
    chdir,
    generate,
    get_version,
    inferred_message,
    load_data_from_path,
)
from datamodel_code_generator.__main__ import Exit
from datamodel_code_generator.config import GenerateConfig
from datamodel_code_generator.enums import NamingStrategy
from datamodel_code_generator.format import Formatter
from datamodel_code_generator.model import base as model_base
from datamodel_code_generator.parser.base import Parser
from datamodel_code_generator.parser.openapi import OpenAPIParser
from tests.capabilities import needs
from tests.conftest import (
    HttpxGetMockFactory,
    MockHttpxResponse,
    assert_directory_content,
    assert_error_message,
    assert_generated_file_matches_output,
    assert_generated_modules_output,
    assert_httpx_get_kwargs,
    assert_output,
    assert_warnings_contain,
    assert_warnings_do_not_contain,
    freeze_time,
    validate_generated_code,
)
from tests.main.conftest import (
    ALIASES_DATA_PATH,
    BACKEND_GOLDEN_CASES,
    BACKEND_GOLDEN_TARGET_ARGS,
    BLACK_PY313_SKIP,
    BLACK_PY314_SKIP,
    DATA_PATH,
    DEFAULT_VALUES_DATA_PATH,
    EXPERIMENTAL_MISSING_IMPORT_WARNING,
    JSON_SCHEMA_DATA_PATH,
    LEGACY_BLACK_SKIP,
    MSGSPEC_LEGACY_BLACK_SKIP,
    OPEN_API_DATA_PATH,
    TARGET_PYDANTIC_VERSION_CASES,
    TIMESTAMP,
    _assert_model_json_invalid,
    _generated_model,
    _generated_package_module,
    _model_json_validator,
    assert_generated_model_json_invalid,
    assert_generated_model_json_validation,
    installed_pydantic_runs_target,
    run_generate_and_assert,
    run_generate_file_and_assert,
    run_main_and_assert,
    run_main_url_and_assert,
    run_main_with_args,
    run_main_with_system_exit,
    target_pydantic_args,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractContextManager

    from pytest_mock import MockerFixture

EXTERNAL_REF_MAPPING_DATA_PATH = OPEN_API_DATA_PATH / "external_ref_mapping"
COLLAPSE_NAME_STRATEGY_DATA_PATH = OPEN_API_DATA_PATH / "collapse_root_models_name_strategy"


@pytest.mark.benchmark
def test_main(output_file: Path) -> None:
    """Test OpenAPI file code generation."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
    )


def test_main_openapi_array_type_union_constraints(output_file: Path) -> None:
    """Keep OpenAPI array and string constraints on their matching union branches."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "array_type_union_constraints.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--target-python-version",
            "3.10",
            "--use-standard-collections",
            "--use-union-operator",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )
    for valid_json, invalid_json, expected_error_type in (
        ('{"value":"ok"}', '{"value":"x"}', "string_too_short"),
        ('{"value":["ok"]}', '{"value":[]}', "string_type"),
    ):
        assert_generated_model_json_validation(
            output_file,
            module_name="openapi_array_type_union_constraints",
            model_name="Payload",
            valid_json=valid_json,
            invalid_json=invalid_json,
            expected_error_type=expected_error_type,
        )


def test_main_openapi_fixed_length_array_tuples_disabled(output_file: Path) -> None:
    """Keep fixed-length homogeneous arrays as lists unless explicitly enabled."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "fixed_length_array_tuples.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
        force_exec_validation=True,
    )


@pytest.mark.cli_doc(
    options=["--use-tuple-for-fixed-length-arrays"],
    option_description="""Generate tuple types for homogeneous fixed-length arrays.

When `--use-tuple-for-fixed-length-arrays` is enabled and an array has one
`items` schema with `minItems == maxItems`, generate a tuple type instead of a
list. An empty fixed-length array becomes `tuple[()]`.""",
    input_schema="openapi/fixed_length_array_tuples.yaml",
    cli_args=["--use-tuple-for-fixed-length-arrays", "--output-model-type", "pydantic_v2.BaseModel"],
    golden_output="openapi/main_openapi/fixed_length_array_tuples.py",
)
def test_main_openapi_fixed_length_array_tuples(output_file: Path) -> None:
    """Generate tuple types for homogeneous fixed-length arrays."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "fixed_length_array_tuples.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--use-tuple-for-fixed-length-arrays",
        ],
        force_exec_validation=True,
    )


@pytest.mark.cli_doc(
    options=["--openapi-include-info-version"],
    option_description="""Emit OpenAPI info.version as a generated constant.

The `--openapi-include-info-version` flag adds `OPENAPI_INFO_VERSION` to the
generated module so applications can check the source OpenAPI document version
at build time or runtime.""",
    input_schema="openapi/api.yaml",
    cli_args=["--openapi-include-info-version"],
    golden_output="openapi/main_openapi/include_info_version.py",
)
def test_main_openapi_include_info_version(output_file: Path) -> None:
    """Emit OpenAPI info.version as a generated constant."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-include-info-version"],
    )


def test_main_openapi_include_info_version_modular(output_file: Path) -> None:
    """Emit OpenAPI info.version in the root module for modular output."""
    output_dir = output_file.parent / "output"
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "modular.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--openapi-include-info-version"],
    )


@pytest.mark.cli_doc(
    options=["--enable-generated-header-marker"],
    option_description="""Include the @generated marker in file header for generated-code tooling.

The `--enable-generated-header-marker` flag marks generated output for tools that
recognize the `@generated` marker.""",
    input_schema="openapi/api.yaml",
    cli_args=["--enable-generated-header-marker"],
    golden_output="openapi/main_openapi/enable_generated_header_marker.py",
)
def test_enable_generated_header_marker(output_file: Path) -> None:
    """Include the @generated marker in file header for generated-code tooling.

    The `--enable-generated-header-marker` flag marks generated output for tools that
    recognize the `@generated` marker.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--enable-generated-header-marker"],
    )


def test_main_openapi_discriminator_enum(output_file: Path) -> None:
    """Test OpenAPI generation with discriminator enum."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_enum.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--target-python-version", "3.10", "--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.cli_doc(
    options=["--use-enum-values-in-discriminator"],
    option_description="""Use enum values in discriminator mappings for union types.

The `--use-enum-values-in-discriminator` flag configures the code generation behavior.""",
    input_schema="openapi/discriminator_enum.yaml",
    cli_args=["--use-enum-values-in-discriminator", "--output-model-type", "pydantic_v2.BaseModel"],
    golden_output="openapi/main_openapi/discriminator_enum_use_enum_values.py",
)
def test_main_openapi_discriminator_enum_use_enum_values(output_file: Path) -> None:
    """Use enum values in discriminator mappings for union types.

    The `--use-enum-values-in-discriminator` flag configures the code generation behavior.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_enum.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--use-enum-values-in-discriminator",
        ],
    )


def _plain_enum_verdict(validate: Any, document: object) -> str:
    """Return the value a generated model parses a JSON document to, else that it rejects it."""
    try:
        return repr(validate(json.dumps(document)))
    except pydantic.ValidationError:
        return "rejected"


@pytest.mark.parametrize(
    ("input_name", "output_model_type", "extra_args"),
    [
        ("discriminator_plain_enum_tags", "pydantic_v2.BaseModel", []),
        ("discriminator_plain_enum_tags", "pydantic_v2.dataclass", []),
        ("discriminator_plain_enum_tags_string", "pydantic_v2.BaseModel", []),
        ("discriminator_plain_enum_tags_string", "pydantic_v2.BaseModel", ["--use-subclass-enum"]),
    ],
    ids=["untyped", "untyped-pydantic-dataclass", "string", "string-subclass-enum"],
)
def test_main_openapi_discriminator_plain_enum_use_enum_values(
    input_name: str, output_model_type: str, extra_args: list[str], output_file: Path
) -> None:
    """Write the value beside a plain Enum member that tags a variant under ``--use-enum-values-in-discriminator``.

    A member of a plain ``Enum`` equals no value a payload carries, so up to 0.90.0 the tags ``Literal[PetType.cat]``
    made the union reject every payload with ``union_tag_invalid``, whether or not the enum's schema had
    ``type: string`` (#6390). The tags are now ``Literal[PetType.cat, 'cat']``: the union parses the payload's value
    and keeps the member a Python caller passes. A ``(str, Enum)`` member equals its value and stays
    ``Literal[PetType.cat]``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{input_name}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *("--output-model-type", output_model_type, "--use-enum-values-in-discriminator", *extra_args),
            *("--formatters", "builtin", "--disable-timestamp"),
        ],
    )
    with _generated_model(
        output_file, f"{input_name}_{output_model_type.replace('.', '_')}_{len(extra_args)}", "Holder"
    ) as holder:
        namespace = vars(sys.modules[holder.__module__])
        validate = _model_json_validator(holder)
        documents = ({"pet": {"petType": "cat"}}, {"pet": {"petType": "lion", "b": "x"}}, {"pet": {"petType": "dog"}})
        verdicts = [f"{json.dumps(document)}: {_plain_enum_verdict(validate, document)}\n" for document in documents]
        built = holder(pet=namespace["Cat"](petType=namespace["PetType"].cat))
        verdicts.append(f"Holder(pet=Cat(petType=PetType.cat)) from Python: {built!r}\n")
    assert_output("".join(verdicts), name="payloads")


@pytest.mark.parametrize(
    "extra_args",
    [["--output-model-type", "pydantic_v2.BaseModel"], ["--output-model-type", "msgspec.Struct"]],
    ids=["pydantic-v2", "msgspec"],
)
def test_main_openapi_discriminator_float_enum_use_enum_values(output_file: Path, extra_args: list[str]) -> None:
    """Keep the discriminator of float enum members, which an enum member holds where a Literal holds no float.

    msgspec decodes no enum of float values, so the msgspec output keeps ``VersionEnum``, ``Version`` and the union
    ``Request`` that msgspec refuses; the generator warns about them, and the test turns the warnings off.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_enum_float_values.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*extra_args, "--use-enum-values-in-discriminator", "--disable-timestamp", "--disable-warnings"],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("split_args", "validation_module", "validation_data"),
    [
        ([], "pets", {"kind": "cat", "purr": "soft"}),
        (
            ["--module-split-mode", "single"],
            "pets.pet",
            {"kind": "dog", "bark": "woof"},
        ),
    ],
)
def test_main_openapi_discriminator_enum_use_enum_values_across_modules(
    split_args: list[str],
    validation_module: str,
    validation_data: dict[str, str],
    output_dir: Path,
) -> None:
    """Import the enum rendered by discriminator literals into every variant module."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_enum_modules.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--use-enum-values-in-discriminator",
            "--use-subclass-enum",
            "--type-overrides",
            '{"Hound.kind": "typing.Any"}',
            "--disable-timestamp",
            *split_args,
        ],
        runtime_validation_module=validation_module,
        runtime_validation_model_name="Pet",
        runtime_validation_data=validation_data,
    )


def test_main_openapi_discriminator_enum_use_enum_values_sanitized(output_file: Path) -> None:
    """Enum values requiring sanitization are rendered as enum members in discriminator."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "discriminator_enum_sanitized.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--target-python-version",
                "3.10",
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--use-enum-values-in-discriminator",
            ],
        )


def test_main_openapi_discriminator_enum_duplicate(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_enum_duplicate.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--target-python-version", "3.10", "--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.parametrize(
    ("option"),
    [
        (None),
        ("--collapse-root-models"),
        ("--use-type-alias"),
    ],
)
def test_main_openapi_discriminator_duplicate_value(option: str | None, output_file: Path) -> None:
    """Duplicate discriminator values fall back to a regular union."""
    extra_args = [
        "--target-python-version",
        "3.10",
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--formatters",
        "builtin",
    ]
    if option:
        extra_args.append(option)
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_duplicate_value.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=extra_args,
        force_exec_validation=True,
    )


def test_main_openapi_discriminator_integer_mapping(output_file: Path) -> None:
    """Integer discriminator mapping preserves integer literal values."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_integer_mapping.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--target-python-version", "3.10", "--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_discriminator_integer_mapping_use_enum(output_file: Path) -> None:
    """Integer discriminator mapping preserves enum member literal values."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_integer_mapping.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--use-enum-values-in-discriminator",
        ],
    )


def test_main_openapi_discriminator_float_mapping(output_file: Path) -> None:
    """Write a union whose mapping keys name float values without ``discriminator=``, keeping the Enums of its tags.

    The keys ``'1.5'`` and ``'3.5'`` name the members ``1.5`` and ``3.5``, which no ``Literal`` holds, so the union is a
    plain one, as for float ``const`` tags. Up to 0.88.0 the variants were tagged ``Literal['1.5']``, which rejected
    ``{"kind": 1.5}`` and accepted the string the schema rejects (#5091).
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_float_mapping.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--target-python-version", "3.10", "--output-model-type", "pydantic_v2.BaseModel"],
    )
    for kind, expected_repr in (
        (1.5, "Base(root=Foo(kind=<Kind.number_1_5: 1.5>))"),
        (3.5, "Base(root=Bar(kind=<Kind1.number_3_5: 3.5>))"),
    ):
        assert_generated_model_json_validation(
            output_file,
            module_name="discriminator_float_mapping",
            model_name="Base",
            valid_json=json.dumps({"kind": kind}),
            invalid_json=json.dumps({"kind": "1.5"}),
            expected_error_type="enum",
            expected_repr=expected_repr,
        )


def test_main_openapi_discriminator_mapping_declared_in_other_document(output_file: Path) -> None:
    """Tag the variants by a mapping that another document declares, whose paths its own directory resolves.

    ``a/openapi.yaml`` holds the union through a ``$ref`` to ``Pet`` of ``b/base.yaml``, whose mapping paths
    ``./sub/../cat.yaml``, ``./dog.yaml`` and ``../a/cat.yaml`` are relative to ``b``: ``c`` names ``CatModel`` of
    ``b/cat.yaml`` and ``e`` names ``Cat`` of ``a/cat.yaml``, as the union reads them. Up to 0.88.0 the paths were
    resolved against ``a``, where the union is held, so ``c`` and ``e`` both named ``Cat`` and ``CatModel`` was tagged
    by its file name, ``Literal['cat.yaml#']``: a payload tagged ``c`` decoded as ``Cat`` and none decoded as
    ``CatModel`` (#6159).
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_mapping_other_document" / "a" / "openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--allow-remote-refs", "--disable-timestamp", "--formatters", "builtin"],
        force_exec_validation=True,
    )
    for tag, extra, model in (("c", "x", "CatModel"), ("d", "y", "Dog"), ("e", "a_only", "Cat")):
        assert_generated_model_json_validation(
            output_file,
            module_name="discriminator_mapping_other_document",
            model_name="Owner",
            valid_json=json.dumps({"pet": {"pet_type": tag, extra: "1"}}),
            invalid_json=json.dumps({"pet": {"pet_type": f"{'cat' if tag != 'd' else 'dog'}.yaml#"}}),
            expected_error_type="union_tag_invalid",
            expected_attribute_path=("pet", "pet_type"),
            expected_attribute_value=tag,
            expected_repr=f"Owner(pet={model}(pet_type='{tag}', {extra}='1'))",
        )


def test_main_openapi_discriminator_mapping_declared_in_other_document_directory(output_dir: Path) -> None:
    """Tag the variants that an import cycle merges into ``_internal.py`` by the mapping another document declares.

    The directory ``a`` is the input, so the documents of ``b`` that ``a`` reaches and that reach ``a`` back merge into
    ``_internal.py``, which moves the paths of their models there. The tags are still read from the paths of their
    schemas: up to 0.88.0 they were read from the moved paths, so no mapping path named a variant and each was tagged
    by its moved path, ``Literal['_internal.Cat_1']``, and the union rejected every payload (#6178).
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_mapping_other_document" / "a",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--allow-remote-refs", "--disable-timestamp", "--formatters", "builtin"],
    )
    for tag, extra, model in (("c", "x", "Cat_1"), ("d", "y", "Dog"), ("e", "a_only", "Cat")):
        assert_generated_model_json_validation(
            output_dir / "_internal.py",
            module_name="discriminator_mapping_other_document_directory_internal",
            model_name="Owner",
            valid_json=json.dumps({"pet": {"pet_type": tag, extra: "1"}}),
            invalid_json=json.dumps({"pet": {"pet_type": f"_internal.{model}"}}),
            expected_error_type="union_tag_invalid",
            expected_attribute_path=("pet", "pet_type"),
            expected_attribute_value=tag,
            expected_repr=f"Owner(pet={model}(pet_type='{tag}', {extra}='1'))",
        )


def test_main_openapi_discriminator_integer_no_mapping(output_file: Path) -> None:
    """Integer discriminator without mapping preserves integer literal values."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_integer_no_mapping.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--target-python-version", "3.10", "--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_discriminator_integer_no_mapping_literal(output_file: Path) -> None:
    """Integer discriminator literals remain integers when enums collapse to literals."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_integer_no_mapping.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--enum-field-as-literal",
            "one",
        ],
    )


def test_main_openapi_discriminator_enum_single_value(output_file: Path) -> None:
    """Single-value enum discriminator with allOf inheritance."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_enum_single_value.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--target-python-version", "3.10", "--output-model-type", "pydantic_v2.BaseModel"],
        force_exec_validation=True,
    )


def test_main_openapi_discriminator_enum_single_value_use_enum(output_file: Path) -> None:
    """Single-value enum with allOf + --use-enum-values-in-discriminator."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_enum_single_value.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--use-enum-values-in-discriminator",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_discriminator_enum_single_value_anyof(output_file: Path) -> None:
    """Single-value enum discriminator with anyOf - uses enum value, not model name."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_enum_single_value_anyof.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--target-python-version", "3.10", "--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_discriminator_enum_single_value_anyof_use_enum(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_enum_single_value_anyof.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--use-enum-values-in-discriminator",
        ],
    )


@pytest.mark.parametrize(
    ("output_model_type", "attribute_path", "expected_repr"),
    [
        (
            "pydantic_v2.BaseModel",
            ("root", "type"),
            "ToolCallUnion(root=FunctionToolCall(id='1', type='function'))",
        ),
        ("pydantic_v2.dataclass", ("type",), "FunctionToolCall(id='1', type='function')"),
    ],
    ids=["pydantic_v2.BaseModel", "pydantic_v2.dataclass"],
)
def test_main_openapi_discriminator_enum_single_value_anyof_enum_field_as_literal(
    output_model_type: str, attribute_path: tuple[str, ...], expected_repr: str, output_file: Path
) -> None:
    """Tag a variant by the one value of the enum its tag property references, written as a root model of a Literal.

    Under ``--enum-field-as-literal all`` ``ToolType`` is a ``RootModel[Literal['function']]``, or a type alias of the
    ``Literal`` for a Pydantic dataclass. Up to 0.88.0 the tag of
    ``FunctionToolCall`` was not read through it, so the variant was tagged by its schema name,
    ``Literal['FunctionToolCall']``: the union rejected ``{"type": "function"}`` and accepted ``"FunctionToolCall"``,
    which the schema rejects (#6044).
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_enum_single_value_anyof.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--enum-field-as-literal",
            "all",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="discriminator_enum_single_value_anyof_enum_field_as_literal",
        model_name="ToolCallUnion",
        valid_json=json.dumps({"id": "1", "type": "function"}),
        invalid_json=json.dumps({"id": "1", "type": "FunctionToolCall"}),
        expected_error_type="union_tag_invalid",
        expected_attribute_path=attribute_path,
        expected_attribute_value="function",
        expected_repr=expected_repr,
    )


@pytest.mark.parametrize(
    "input_file",
    [
        "discriminator_enum_single_value_anyof.yaml",
        "discriminator_integer_mapping.yaml",
    ],
)
def test_main_openapi_discriminator_enum_use_values_force_optional(input_file: str, output_file: Path) -> None:
    """Default only single enum-member discriminator literals when forced optional."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_file,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--formatters",
            "builtin",
            "--target-python-version",
            "3.10",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--force-optional",
            "--use-enum-values-in-discriminator",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize("extra_args", [[], ["--use-msgspec-tagged-unions"]], ids=["default", "tagged-unions"])
def test_main_openapi_discriminator_msgspec_inferred_property(output_file: Path, extra_args: list[str]) -> None:
    """Tag msgspec variants by the property every branch holds a literal for, without the declared one's mapping."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_msgspec_inferred_property.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "msgspec.Struct", "--disable-timestamp", *extra_args],
        force_exec_validation=True,
    )


def test_main_openapi_discriminator_msgspec_integer_mapping(output_file: Path) -> None:
    """Tag msgspec variants by integer Enum members that the string mapping keys name."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_msgspec_integer_mapping.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "msgspec.Struct", "--use-msgspec-tagged-unions", "--disable-timestamp"],
        force_exec_validation=True,
    )


def test_main_openapi_discriminator_enum_single_value_msgspec(output_file: Path) -> None:
    """Single-value enum discriminator is used as the msgspec tag."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_enum_single_value_msgspec.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--output-model-type",
            "msgspec.Struct",
            "--enum-field-as-literal",
            "all",
            "--use-one-literal-as-default",
            "--disable-warnings",
        ],
        force_exec_validation=True,
    )


@pytest.mark.cli_doc(
    options=["--use-msgspec-tagged-unions"],
    option_description="""Write a msgspec.Struct discriminated union as tagged structs as a whole.

The `--use-msgspec-tagged-unions` flag only applies to `--output-model-type msgspec.Struct`; other output model
types ignore it. Client generation (`--generate-client`) with `msgspec.Struct` models requires it.

Without the flag the output keeps the 0.83.0 form. A variant gets `tag_field`/`tag` only when its discriminator
property is a single literal (such as a `const`) equal to the discriminator value, or when a second discriminated
union uses the variant, and such a tag names the generated field, which differs from the property name when the
field is renamed. Any other variant, whose value comes from the discriminator `mapping`, an `enum` or the schema
name, keeps the discriminator as a `Literal` field: `Cat(petType='cat')` and `cat.petType` work and `Cat` decodes
alone, but msgspec raises `TypeError` for the union `Cat | Dog`, because it only decodes unions of tagged structs.

With the flag a union is tagged as a whole: every variant gets the property name of the document as `tag_field`
and its value as `tag`, so the union decodes. msgspec does not allow a field named like `tag_field`, so the
discriminator is then neither a field nor a constructor argument: `Cat(petType='cat')` raises `TypeError`,
`cat.petType` raises `AttributeError`, and `Cat` decoded alone accepts a payload without `petType`.

When a variant cannot take exactly one tag for the union, or a base or derived struct of a variant keeps the
property as a field, the union tags none of its variants and a warning names the reason: its variants keep
`Literal` fields, the ones with a `const` included. A variant that another union tags keeps that tag.""",
    input_schema="openapi/discriminator_field_aliases/direct.json",
    cli_args=["--use-msgspec-tagged-unions", "--output-model-type", "msgspec.Struct"],
    golden_output="openapi/main_openapi/use_msgspec_tagged_unions.py",
    comparison_output="openapi/main_openapi/discriminator_msgspec_default[fields].py",
)
def test_main_openapi_use_msgspec_tagged_unions(output_file: Path) -> None:
    """Write a msgspec.Struct discriminated union as tagged structs as a whole.

    The `--use-msgspec-tagged-unions` flag tags every variant of a discriminated union with the property name
    and value of the document instead of keeping `Literal` discriminator fields, so that msgspec can decode it.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_field_aliases" / "direct.json",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
            "--use-msgspec-tagged-unions",
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "input_file",
    [
        pytest.param("discriminator_field_aliases/direct.json", id="fields"),
        pytest.param("discriminator_mapping_msgspec_untagged.yaml", id="shared-variants"),
        pytest.param("discriminator_msgspec_shared_variant_two_tags.yaml", id="two-tags-plain-first"),
        pytest.param("discriminator_msgspec_shared_variant_two_tags_const_first.yaml", id="two-tags-const-first"),
    ],
)
def test_main_openapi_discriminator_msgspec_default(input_file: str, output_file: Path) -> None:
    """Keep the released msgspec discriminator output without --use-msgspec-tagged-unions.

    The warnings say what the option does with each untagged union. Of two unions that tag one struct by different
    properties the option tags the first declared, also where the run without it tags the other by a const.
    """
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / input_file,
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "msgspec.Struct",
                "--target-python-version",
                "3.10",
                "--disable-timestamp",
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="warnings",
    )


@pytest.mark.parametrize(
    ("input_name", "output_model_type", "extra_args"),
    [
        ("discriminator_shared_variant_tags", "pydantic_v2.BaseModel", []),
        ("discriminator_shared_variant_tags", "msgspec.Struct", []),
        ("discriminator_reuse_variant_tags", "pydantic_v2.BaseModel", ["--reuse-model"]),
        ("discriminator_reuse_variant_tags", "msgspec.Struct", ["--reuse-model"]),
        (
            "discriminator_read_write_variant_tags",
            "pydantic_v2.BaseModel",
            ["--read-only-write-only-model-type", "request-response"],
        ),
        (
            "discriminator_read_write_variant_tags",
            "msgspec.Struct",
            ["--read-only-write-only-model-type", "request-response"],
        ),
    ],
)
def test_main_openapi_discriminator_variant_tag_warnings(
    input_name: str, output_model_type: str, extra_args: list[str], output_file: Path
) -> None:
    """Warn about variants whose generated tag differs from a tag that a discriminated union maps them to.

    The reused msgspec variant ``Kitten`` would inherit the tag field of ``Cat``, which msgspec refuses beside a tag,
    so it declares the fields of ``Cat`` itself and is tagged like the other variants.
    """
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / f"{input_name}.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                *extra_args,
                "--output-model-type",
                output_model_type,
                "--disable-timestamp",
                "--formatters",
                "builtin",
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(f"{record.message}\n" for record in recorded if record.category is UserWarning),
        name="_warnings",
    )


@pytest.mark.parametrize(
    ("name", "extra_args"),
    [
        ("discriminator_reuse_variant_mapping", []),
        (
            "discriminator_reuse_variant_mapping",
            ["--output-model-type", "dataclasses.dataclass"],
        ),
        ("discriminator_reuse_variant_mapping", ["--output-model-type", "msgspec.Struct"]),
        (
            "discriminator_reuse_variant_mapping",
            ["--output-model-type", "msgspec.Struct", "--use-msgspec-tagged-unions"],
        ),
        ("discriminator_reuse_variant_mapping", ["--collapse-reuse-models"]),
        (
            "discriminator_reuse_variant_mapping",
            ["--collapse-reuse-models", "--output-model-type", "msgspec.Struct", "--use-msgspec-tagged-unions"],
        ),
        ("discriminator_collapsed_union_tags", ["--collapse-reuse-models"]),
        ("discriminator_reuse_same_tags", ["--collapse-reuse-models"]),
        ("discriminator_shared_variant_tags", []),
        (
            "discriminator_shared_variant_tags",
            ["--output-model-type", "pydantic_v2.dataclass"],
        ),
        ("discriminator_reuse_variant_base_fields", []),
        ("discriminator_reuse_variant_base_fields", ["--output-model-type", "msgspec.Struct"]),
        (
            "discriminator_reuse_variant_base_fields",
            ["--output-model-type", "msgspec.Struct", "--use-msgspec-tagged-unions"],
        ),
        (
            "discriminator_reuse_variant_flattened_bases",
            ["--collapse-reuse-models", "--output-model-type", "msgspec.Struct"],
        ),
        (
            "discriminator_reuse_variant_flattened_bases",
            ["--collapse-reuse-models", "--output-model-type", "msgspec.Struct", "--use-msgspec-tagged-unions"],
        ),
    ],
)
def test_main_openapi_discriminator_reuse_variant_mapping(output_file: Path, name: str, extra_args: list[str]) -> None:
    """Give a variant that reuse replaced the tag that a discriminator mapping gives its schema, at runtime too.

    Reuse keeps apart discriminated unions whose discriminators name another property or map other tags, so each
    keeps its own discriminator; a variant they map to different tags keeps one union's tags, with a warning. So does
    a variant that unions without a mapping tag by schema name when collapsed reuse merges it and the union of a
    collapsed duplicate names it, also where msgspec flattens the bases of the merged models into them. Unions that
    map the same tags to variants that collapse still collapse.
    """
    import msgspec

    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / f"{name}.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--reuse-model",
                *extra_args,
                "--disable-timestamp",
                "--formatters",
                "builtin",
                "--target-python-version",
                "3.10",
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(f"{record.message}\n" for record in recorded if record.category is UserWarning),
        name="_warnings",
    )
    decoded = []
    with _generated_model(output_file, name, "Dog") as dog:
        namespace = vars(sys.modules[dog.__module__])
        for union, payloads in json.loads((DATA_PATH / f"payloads/{name}.json").read_text()).items():
            if (model := namespace.get(union)) is None:
                decoded.append(f"{union}: not generated\n")
                continue
            for payload in payloads:
                try:
                    if "msgspec.Struct" in extra_args:
                        value = msgspec.json.decode(json.dumps(payload), type=model)
                    else:
                        value = _model_json_validator(model)(json.dumps(payload))
                except (msgspec.ValidationError, pydantic.ValidationError):
                    result = "rejected"
                except TypeError:
                    result = "TypeError"
                else:
                    result = type(getattr(value, "root", value)).__name__
                decoded.append(f"{union} {json.dumps(payload)}: {result}\n")
    assert_output("".join(decoded), name="_decoded")


@pytest.mark.parametrize("name", ["discriminator_reuse_tree_mappings", "discriminator_reuse_tree_same_tags"])
def test_main_openapi_discriminator_reuse_tree_mappings(output_dir: Path, name: str) -> None:
    """Share wrappers of other modules only when their unions give their variants the same tags, at runtime too.

    The wrappers render alike and reference unions that render alike, so tree-scope reuse compares the tags the
    discriminators of the unions they reference give each variant as well, whatever schemas their mappings name.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{name}.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--reuse-model",
            "--reuse-scope",
            "tree",
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--target-python-version",
            "3.10",
        ],
        force_exec_validation=True,
    )
    decoded = []
    for path, payloads in json.loads((DATA_PATH / f"payloads/{name}.json").read_text()).items():
        module_path, _, model_name = path.rpartition(".")
        with _generated_package_module(output_dir, module_path) as module:
            validate = _model_json_validator(getattr(module, model_name))
            for payload in payloads:
                try:
                    result = repr(validate(json.dumps(payload)))
                except pydantic.ValidationError:
                    result = "rejected"
                decoded.append(f"{path} {json.dumps(payload)}: {result}\n")
    assert_output("".join(decoded))


@pytest.mark.parametrize("extra_args", [[], ["--use-msgspec-tagged-unions"]])
def test_main_openapi_discriminator_reuse_variant_module_base_fields(output_dir: Path, extra_args: list[str]) -> None:
    """Import the models that the fields a reused msgspec variant copies from a base of another module name.

    A variant that reuse made an empty subclass declares the fields of its bases itself to keep its tag, after the
    modules have bound the models their fields name, so each copied field names its models from the variant's module.
    The verdicts of each payload are the generated union's, and the schema's decides whether the payload is valid.
    """
    import msgspec

    name = "discriminator_reuse_variant_module_base_fields"
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{name}.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
            "--reuse-model",
            *extra_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--target-python-version",
            "3.10",
        ],
        force_exec_validation=True,
    )
    document = yaml.safe_load((OPEN_API_DATA_PATH / f"{name}.yaml").read_text(encoding="utf-8"))
    decoded = []
    for path, cases in json.loads((DATA_PATH / f"payloads/{name}.json").read_text()).items():
        validator = Draft202012Validator({**document, "$ref": f"#/components/schemas/{path}"})
        module_path, _, model_name = path.rpartition(".")
        with _generated_package_module(output_dir, module_path) as module:
            for kind, payload in ((kind, payload) for kind, payloads in cases.items() for payload in payloads):
                if kind == "valid":
                    validator.validate(payload)
                else:
                    with pytest.raises(SchemaValidationError):
                        validator.validate(payload)
                try:
                    value = msgspec.json.decode(json.dumps(payload), type=getattr(module, model_name))
                except msgspec.ValidationError:
                    result = "rejected"
                else:
                    result = type(value).__name__
                decoded.append(f"{path} {kind} {json.dumps(payload)}: {result}\n")
    assert_output("".join(decoded), name="decoded")


def test_main_openapi_discriminator_same_name_documents(output_file: Path) -> None:
    """Merge a model with the model of the same name in another document whatever tags their unions map.

    Only reuse tells discriminated unions apart by their tags, so the holder that another document names merges
    into the holder of the same name, as released, and decodes the tags that holder maps.
    """
    name = "discriminator_same_name_documents"
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / name / "main.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=["--disable-timestamp", "--formatters", "builtin", "--target-python-version", "3.10"],
            force_exec_validation=True,
        )
    assert_output(
        "".join(f"{record.message}\n" for record in recorded if record.category is UserWarning),
        name="_warnings",
    )
    decoded = []
    for model_name, payloads in json.loads((DATA_PATH / f"payloads/{name}.json").read_text()).items():
        with _generated_model(output_file, name, model_name) as model:
            validate = _model_json_validator(model)
            for payload in payloads:
                try:
                    result = repr(validate(json.dumps(payload)))
                except pydantic.ValidationError:
                    result = "rejected"
                decoded.append(f"{model_name} {json.dumps(payload)}: {result}\n")
    assert_output("".join(decoded), name="_decoded")


def test_main_openapi_msgspec_union_tag_clashes(output_file: Path) -> None:
    """Report tagged msgspec Struct unions that msgspec refuses: other tag fields, shared or mixed tags, tag False."""
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "msgspec_union_tag_clashes.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "msgspec.Struct",
                "--use-msgspec-tagged-unions",
                "--extra-template-data",
                str(OPEN_API_DATA_PATH / "msgspec_union_tag_clashes_extra_data.json"),
                "--target-python-version",
                "3.10",
                "--disable-timestamp",
                "--formatters",
                "builtin",
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(f"{record.message}\n" for record in recorded if record.category is UserWarning),
        name="msgspec_union_tag_clashes_warnings",
    )


@pytest.mark.cli_doc(
    options=["--use-msgspec-nullable-enum-alias"],
    option_description="""Write a msgspec.Struct enum that lists null as an Enum and a nullable alias.

The `--use-msgspec-nullable-enum-alias` flag only applies to `--output-model-type msgspec.Struct`; other output
model types ignore it. Client generation (`--generate-client`) with `msgspec.Struct` models requires it.

Without the flag the output keeps the 0.83.0 form of an enum that lists `null` without `type: string` or
`nullable: true`, such as `type: [integer, "null"]` with `enum: [1, 2, null]`: an Enum class with a `None` member
such as `NoneType_None = None`. msgspec cannot decode such an Enum, because its members must be all `str` or all
`int` values. An enum whose class has a value type base, the `IntEnum` of `type: integer` or a `--use-subclass-enum`
class such as `(int, Enum)`, cannot hold a `None` member, so without the flag it is written without it, and without
`None` as its one `type` rejects `null`.

With the flag the enum is written as a `type: string` or `nullable` enum is: an Enum class with an `Enum` suffix and
without the `None` member, and the schema name becomes a type alias of that class or `None`, so that msgspec decodes
the members and `null`. Code that used `Size.int_1` or `Size.NoneType_None` uses `SizeEnum.int_1` and `None`
instead. The default of a field of the enum is then its raw value, also with `--set-default-enum-member`, and an
enum that lists only `null` becomes the alias `None`.""",
    input_schema="openapi/msgspec_nullable_enum_31.yaml",
    cli_args=["--use-msgspec-nullable-enum-alias", "--output-model-type", "msgspec.Struct"],
    golden_output="openapi/main_openapi/use_msgspec_nullable_enum_alias.py",
    comparison_output="openapi/main_openapi/msgspec_nullable_enum[openapi-31].py",
)
def test_main_openapi_use_msgspec_nullable_enum_alias(output_file: Path) -> None:
    """Write a msgspec.Struct enum that lists null as an Enum and a nullable alias.

    The `--use-msgspec-nullable-enum-alias` flag drops the `None` member that msgspec cannot decode and writes the
    schema name as an alias of the Enum or `None`.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "msgspec_nullable_enum_31.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
            "--use-msgspec-nullable-enum-alias",
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("input_file", "extra_args", "imports"),
    [
        pytest.param("msgspec_nullable_enum_31.yaml", [], True, id="openapi-31"),
        pytest.param("msgspec_nullable_enum.yaml", [], True, id="openapi-30"),
        pytest.param(
            "msgspec_nullable_enum.yaml",
            ["--use-msgspec-nullable-enum-alias"],
            True,
            id="openapi-30-alias",
        ),
        pytest.param(
            "msgspec_nullable_enum.yaml",
            ["--set-default-enum-member"],
            True,
            id="openapi-30-set-default-enum-member",
        ),
        pytest.param(
            "msgspec_nullable_enum.yaml",
            ["--set-default-enum-member", "--use-msgspec-nullable-enum-alias"],
            True,
            id="openapi-30-set-default-enum-member-alias",
        ),
        pytest.param("msgspec_nullable_enum_inherited.yaml", [], True, id="inherited"),
        pytest.param(
            "msgspec_nullable_enum_inherited_overlap.yaml",
            [],
            True,
            id="inherited-overlap",
        ),
    ],
)
def test_main_openapi_msgspec_nullable_enum(
    input_file: str, extra_args: list[str], imports: bool, output_file: Path
) -> None:
    """Keep the 0.83.0 msgspec Enum with a None member by default, and write an Enum | None alias with the option.

    The `IntEnum` of `type: integer`, which cannot hold a `None` member, is written without it also without the
    option, and without the alias, as its `type` rejects null. The `IntEnum` that an allOf of enums merges into,
    whether or not the enums share a value, leaves out the `None` member of the other enums and keeps their other
    members.
    """
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / input_file,
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "msgspec.Struct",
                "--target-python-version",
                "3.10",
                "--disable-timestamp",
                *extra_args,
            ],
            skip_code_validation=not imports,
            force_exec_validation=imports,
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
    )


@pytest.mark.parametrize("stem", ["default", "collapse_root_models"])
def test_main_openapi_msgspec_enum_unions(stem: str, output_file: Path) -> None:
    """Report each msgspec union that holds an Enum beside another member of its JSON type, and keep the output.

    msgspec decodes a union only if it holds an Enum of str values as its one str-like member and an Enum of int
    values as its one int-like member, so the `Level1 | Level2` of a `oneOf` of single-value enums cannot be decoded.
    A union that names an alias msgspec refuses on its own is reported by that alias; Literal values beside str, an
    int Enum beside a str Enum and members of other types decode.
    """
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "msgspec_enum_unions.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                *("--output-model-type", "msgspec.Struct", "--formatters", "builtin"),
                *("--target-python-version", "3.10", "--disable-timestamp"),
                *(["--collapse-root-models"] if stem == "collapse_root_models" else []),
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="_warnings",
    )


class _IntValue(int):
    """An int subclass that a schema passed to generate() may hold as a value."""

    __slots__ = ()


class _StrValue(str):  # ruff: ignore[subclass-builtin] - a schema passed to generate() may hold str subclasses
    """A str subclass that a schema passed to generate() may hold as a value."""

    __slots__ = ()


def test_main_openapi_msgspec_enum_unions_subclass_values() -> None:
    """Report msgspec unions of enum and const values that subclass int or str as of the int or str written for them."""
    schemas = {
        "Code": {"type": "integer", "enum": [_IntValue(1), _IntValue(2)]},
        "Color": {"type": "string", "enum": [_StrValue("red"), _StrValue("green")]},
        "Item": {
            "type": "object",
            "properties": {
                "code": {"anyOf": [{"$ref": "#/components/schemas/Code"}, {"type": "integer"}]},
                "color": {"anyOf": [{"$ref": "#/components/schemas/Color"}, {"const": _StrValue("blue")}]},
            },
        },
    }
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_generate_and_assert(
            input_={
                "openapi": "3.1.0",
                "info": {"title": "levels", "version": "1"},
                "components": {"schemas": schemas},
            },
            input_file_type=InputFileType.OpenAPI,
            output_model_type=DataModelType.MsgspecStruct,
            target_python_version=PythonVersionMin,
            disable_timestamp=True,
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="msgspec_enum_unions",
    )


@pytest.mark.parametrize("extra_args", [[], ["--use-msgspec-nullable-enum-alias"]], ids=["default", "alias"])
def test_main_openapi_nullable_enum_alias_ignored_by_pydantic(extra_args: list[str], output_file: Path) -> None:
    """Write the same Pydantic models for an enum that lists null with and without --use-msgspec-nullable-enum-alias."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "msgspec_nullable_enum_31.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            *extra_args,
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("output_model", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", [], id="pydantic_v2.BaseModel"),
        pytest.param("msgspec.Struct", [], id="msgspec.Struct"),
        pytest.param("msgspec.Struct", ["--use-single-value-enum-as-const"], id="single-value-enum-as-const"),
    ],
)
def test_main_openapi_enum_const_positions(output_model: str, extra_args: list[str], output_file: Path) -> None:
    """Keep the enum classes of request and response bodies and of components as written beside a narrowing const.

    A property is typed as the const where the output writes const as a Literal, and an item keeps its plain enum.
    Under --use-single-value-enum-as-const each of them is the const, and a body gets no model of its own, as a body
    written as a const.
    """
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", UserWarning)
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "enum_const_positions.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                output_model,
                "--read-const-beside-enum",
                "--openapi-scopes",
                "schemas",
                "paths",
                *extra_args,
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="warnings",
    )


@pytest.mark.parametrize("output_model", ["pydantic_v2.BaseModel", "msgspec.Struct"])
def test_main_openapi_single_value_enum_as_const_nullable_beside_const(output_model: str, output_file: Path) -> None:
    """Read an enum beside nullable true and a const as written under --use-single-value-enum-as-const.

    A const does not carry nullable, so such an enum keeps its class, as a nullable one-value enum does.
    """
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", UserWarning)
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "enum_const_nullable.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                output_model,
                "--use-single-value-enum-as-const",
                "--read-const-beside-enum",
                "--strict-nullable",
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="warnings",
    )


def test_main_openapi_enum_const_unsatisfiable(output_file: Path) -> None:
    """Warn once about a response schema whose const is none of its enum values, though each operation reads it."""
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", UserWarning)
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "enum_const_unsatisfiable.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--read-const-beside-enum",
                "--openapi-scopes",
                "paths",
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="warnings",
    )


@pytest.mark.parametrize("output_model", ["pydantic_v2.BaseModel", "msgspec.Struct"])
@pytest.mark.parametrize("name", ["enum_const_positions", "enum_const_nullable", "enum_const_unsatisfiable"])
def test_main_openapi_enum_const_without_option(output_model: str, name: str, output_file: Path) -> None:
    """Ignore a const beside an enum without --read-const-beside-enum, as 0.86.0 does."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{name}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", output_model, "--openapi-scopes", "schemas", "paths", "--strict-nullable"],
        force_exec_validation=True,
    )


@pytest.mark.parametrize("output_model", ["pydantic_v2.BaseModel", "msgspec.Struct"])
@pytest.mark.parametrize("name", ["enum_const_positions", "enum_const_nullable"])
def test_main_openapi_enum_const_single_value_without_option(output_model: str, name: str, output_file: Path) -> None:
    """Read an enum beside a const as written under --use-single-value-enum-as-const alone, as 0.86.0 does."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{name}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model,
            "--use-single-value-enum-as-const",
            "--openapi-scopes",
            "schemas",
            "paths",
            "--strict-nullable",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize("order", ["base_later", "base_earlier"])
def test_main_openapi_msgspec_tagged_unions_declaration_order(order: str, output_file: Path) -> None:
    """Tag variants and their base struct alike whichever of their unions the document declares first."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"discriminator_msgspec_tagged_unions_{order}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
            "--use-msgspec-tagged-unions",
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize("name", ["msgspec_tagged_unions_modules", "msgspec_tagged_unions_modules_variants_first"])
def test_main_openapi_msgspec_tagged_unions_modules(name: str, output_dir: Path) -> None:
    """Tag variants and their base struct that a union of another module tags, whichever module is generated first."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"discriminator_{name}.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
            "--use-msgspec-tagged-unions",
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "name",
    [
        "msgspec_tagged_unions_modules",
        "msgspec_tagged_unions_modules_variants_first",
        "msgspec_untagged_unions_modules_related",
    ],
)
def test_main_openapi_msgspec_untagged_unions_modules(name: str, output_dir: Path) -> None:
    """Suggest --use-msgspec-tagged-unions for variants whose base struct a union of another module lets it tag.

    Without the option the unions stay untagged, and the warning names the option because it tags them, whichever
    module is generated first, also where an earlier module tags by a const a union of the same struct that the option
    leaves untagged.
    """
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / f"discriminator_{name}.yaml",
            output_path=output_dir,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "msgspec.Struct",
                "--target-python-version",
                "3.10",
                "--disable-timestamp",
            ],
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="warnings",
    )


def test_main_openapi_msgspec_tagged_base_subclass_modules(output_dir: Path) -> None:
    """Tag a struct that declares the tag field of a base that a later module tags, so that it imports."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_msgspec_tagged_base_subclass_modules.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_msgspec_tagged_base_redefined_field(output_dir: Path) -> None:
    """Let a struct that redefines the tag field of a tagged base, in its module or another, opt out of the tag.

    The struct keeps the field and decodes it, and a union of it with its base is still reported as undecodable.
    """
    import msgspec

    name = "discriminator_msgspec_tagged_base_redefined_field"
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / f"{name}.yaml",
            output_path=output_dir,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "msgspec.Struct",
                "--target-python-version",
                "3.10",
                "--disable-timestamp",
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="_warnings",
    )
    decoded = []
    for path, payloads in json.loads((DATA_PATH / f"payloads/{name}.json").read_text()).items():
        module_path, _, model_name = path.rpartition(".")
        with _generated_package_module(output_dir, module_path) as module:
            for payload in payloads:
                try:
                    result = repr(msgspec.json.decode(json.dumps(payload), type=getattr(module, model_name)))
                except msgspec.ValidationError:
                    result = "rejected"
                except TypeError:
                    result = "TypeError"
                decoded.append(f"{path} {json.dumps(payload)}: {result}\n")
    assert_output("".join(decoded), name="_decoded")


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_main_openapi_msgspec_tagged_unions_inherited(output_file: Path, entrypoint: str) -> None:
    """Leave a union untagged when a base or derived struct, however distant or renamed, keeps its property."""
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "discriminator_msgspec_tagged_unions_inherited.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "msgspec.Struct",
                "--use-msgspec-tagged-unions",
                "--snake-case-field",
                "--target-python-version",
                "3.10",
                "--disable-timestamp",
                "--disable-warnings",
            ],
            force_exec_validation=True,
        )
    else:
        run_generate_file_and_assert(
            input_path=OPEN_API_DATA_PATH / "discriminator_msgspec_tagged_unions_inherited.yaml",
            output_path=output_file,
            input_file_type=InputFileType.OpenAPI,
            expected_warnings=[
                "'petType' of Owner cannot be represented as msgspec tags: a base or derived struct of Cat keeps",
                "'species' of Zoo cannot be represented as msgspec tags: a base or derived struct of Horse, Zebra",
                "'vehicle-type' of Garage cannot be represented as msgspec tags: a base or derived struct of Car, Bike",
                "'kind' of Tank cannot be represented as msgspec tags: a base or derived struct of Fish keeps",
                "'toolType' of Shed cannot be represented as msgspec tags: a base or derived struct of Hammer, Saw",
                "'toolType' of Workshop cannot be represented as msgspec tags: a base or derived struct of Tool keeps",
            ],
            output_model_type=DataModelType.MsgspecStruct,
            use_msgspec_tagged_unions=True,
            snake_case_field=True,
            disable_timestamp=True,
        )


def test_main_openapi_msgspec_tagged_unions_diamond(output_file: Path) -> None:
    """Visit a struct derived through two bases once when looking for a derived struct that keeps the tag property."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_msgspec_tagged_unions_diamond.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
            "--use-msgspec-tagged-unions",
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_discriminator_mapping_msgspec_tags(output_file: Path) -> None:
    """Tag msgspec variants whose discriminator value comes from the mapping or the schema name."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_mapping_msgspec_tags.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--output-model-type",
            "msgspec.Struct",
            "--use-msgspec-tagged-unions",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_discriminator_mapping_msgspec_untagged(output_file: Path) -> None:
    """Leave a msgspec union untagged and warn when a variant cannot take exactly one tag for it."""
    run_generate_file_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_mapping_msgspec_untagged.yaml",
        output_path=output_file,
        input_file_type=InputFileType.OpenAPI,
        expected_warnings=[
            "Discriminator 'petType' of Animal cannot be represented as msgspec tags: Cat cannot take exactly one tag",
            "Discriminator 'shapeType' of Owner cannot be represented as msgspec tags: Circle cannot take exactly one",
            "Discriminator 'kind' of Kinded cannot be represented as msgspec tags: Cat, Dog cannot take exactly one",
        ],
        output_model_type=DataModelType.MsgspecStruct,
        use_msgspec_tagged_unions=True,
        disable_timestamp=True,
    )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_main_openapi_discriminator_inherited_msgspec_untagged(output_file: Path, entrypoint: str) -> None:
    """Leave a msgspec union untagged when its variants inherit the discriminator field from a base struct."""
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "discriminator_allof.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "msgspec.Struct",
                "--use-msgspec-tagged-unions",
                "--target-python-version",
                "3.10",
                "--disable-timestamp",
                "--disable-warnings",
            ],
            force_exec_validation=True,
        )
    else:
        run_generate_file_and_assert(
            input_path=OPEN_API_DATA_PATH / "discriminator_allof.yaml",
            output_path=output_file,
            input_file_type=InputFileType.OpenAPI,
            expected_warnings=[
                "'petType' of PetContainer cannot be represented as msgspec tags: a base or derived struct of Cat, Dog,"
            ],
            output_model_type=DataModelType.MsgspecStruct,
            use_msgspec_tagged_unions=True,
            disable_timestamp=True,
        )


def test_main_openapi_discriminator_with_properties(output_file: Path) -> None:
    """Test OpenAPI generation with discriminator properties."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_with_properties.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.parametrize(
    ("option"),
    [
        ("--use-annotated"),
        ("--field-constraints"),
    ],
)
def test_main_openapi_discriminator_pattern(option: str, output_file: Path) -> None:
    """Discriminator tags drop the pattern Pydantic cannot check on a tag Literal and keep their lengths."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_pattern.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            option,
        ],
        force_exec_validation=True,
    )


def test_main_openapi_discriminator_pattern_mismatch(output_file: Path) -> None:
    """Drop the patterns of a union whose tag is outside its pattern, and warn that the variant never validates.

    The `const` tag `cat` and the mapped tags `parrot` and `shark` do not match their patterns. A pattern beside a tag
    `Literal` hides it from Pydantic's discriminator, so the module would not import; each union writes its tags
    without patterns, and a warning names each tag the schema accepts no variant with (#6238).
    """
    with pytest.warns(UserWarning, match="of its tag field rejects") as records:
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "discriminator_pattern_mismatch.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--target-python-version",
                "3.10",
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--formatters",
                "builtin",
                "--use-annotated",
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in records if record.category is UserWarning)
        ),
        name="warnings",
    )


@pytest.mark.parametrize("output_model_type", ["pydantic_v2.BaseModel", "pydantic_v2.dataclass"])
def test_main_openapi_discriminator_pattern_mismatch_field_constraints(
    output_model_type: str, output_file: Path
) -> None:
    """Write the tags of a union without patterns under ``--field-constraints`` too, so each union decodes by its tag.

    A tag outside its pattern is warned about, and the union still selects the variant by the tag (#6238).
    """
    with pytest.warns(UserWarning, match="of its tag field rejects") as records:
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "discriminator_pattern_mismatch.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                output_model_type,
                "--formatters",
                "builtin",
                "--field-constraints",
                "--disable-timestamp",
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in records if record.category is UserWarning)
        ),
        name="warnings",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"discriminator_pattern_mismatch_{output_model_type.replace('.', '_')}",
        model_name="Pets",
        valid_json=json.dumps({
            "constTag": {"type": "dog"},
            "mappedTag": {"type": "bee"},
            "oneOfMappedTags": {"type": "frog"},
        }),
        invalid_json=json.dumps({"oneOfMappedTags": {"type": "toad"}}),
        expected_error_type="union_tag_invalid",
    )


def test_main_openapi_discriminator_pattern_nested_choices(output_file: Path) -> None:
    """Variants that nested choices give a union drop the pattern of the tag they declare or inherit."""
    name = "discriminator_pattern_nested_choices"
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{name}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--use-annotated",
        ],
        force_exec_validation=True,
    )
    decoded = []
    for model_name, payloads in json.loads((DATA_PATH / f"payloads/{name}.json").read_text()).items():
        with _generated_model(output_file, name, model_name) as model:
            validate = _model_json_validator(model)
            for payload in payloads:
                try:
                    result = repr(validate(json.dumps(payload)))
                except pydantic.ValidationError:
                    result = "rejected"
                decoded.append(f"{model_name} {json.dumps(payload)}: {result}\n")
    assert_output("".join(decoded), name="discriminator")


def test_main_openapi_discriminator_allof(output_file: Path) -> None:
    """Test OpenAPI generation with allOf discriminator polymorphism."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_allof.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--snake-case-field",
            "--use-annotated",
            "--use-union-operator",
            "--collapse-root-models",
        ],
    )


def test_main_openapi_discriminator_allof_no_subtypes(output_file: Path) -> None:
    """Test OpenAPI generation with discriminator but no allOf subtypes.

    This tests the edge case where a schema has a discriminator but nothing
    inherits from it using allOf.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_allof_no_subtypes.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


def test_main_openapi_discriminator_short_mapping_names(output_file: Path) -> None:
    """Test OpenAPI generation with discriminator using short mapping names.

    Per OpenAPI spec, mapping values can be short names like "FooItem" instead
    of full refs like "#/components/schemas/FooItem". This tests that short
    names are normalized correctly.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_short_mapping_names.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


def test_main_openapi_discriminator_oneof_short_mapping(output_file: Path) -> None:
    """Use short mapping keys as discriminator literals for oneOf schemas."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_oneof_short_mapping.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--disable-timestamp"],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="generated_discriminator_oneof_short_mapping",
        model_name="Pet",
        valid_json='{"petType":"cat","meow":"yes"}',
        invalid_json='{"petType":"Cat"}',
        expected_error_type="union_tag_invalid",
    )


@pytest.mark.parametrize("union_mode", ["left_to_right", "smart"])
def test_main_openapi_discriminator_union_mode(union_mode: str, output_file: Path) -> None:
    """Keep union_mode off discriminated unions, which pydantic validates by tag instead."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_union_mode.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--union-mode",
            union_mode,
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"generated_discriminator_union_mode_{union_mode}",
        model_name="Pet",
        valid_json='{"petType":"dog","barks":1.5}',
        invalid_json='{"petType":"bird"}',
        expected_error_type="union_tag_invalid",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"generated_discriminator_union_mode_owner_{union_mode}",
        model_name="Owner",
        valid_json='{"pet":{"petType":"cat","meows":3},"nickname":"Rex"}',
        invalid_json='{"pet":{"petType":"bird"}}',
        expected_error_type="union_tag_invalid",
    )


def test_main_openapi_discriminator_state_isolated_per_document(output_dir: Path) -> None:
    """Do not apply one input document's discriminator metadata to another."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_state_isolation",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp"],
        runtime_validation_module="b",
        runtime_validation_model_name="Holder",
        runtime_validation_data={"pet": {"name": "Milo"}},
    )


def test_main_openapi_path_parameter_operation_override(output_file: Path) -> None:
    """Operation parameters override matching path-item parameters."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "path_parameter_override.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "paths", "parameters", "--disable-timestamp"],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="generated_path_parameter_override",
        model_name="PetsGetParametersQuery",
        valid_json='{"limit":100}',
        invalid_json='{"limit":101}',
        expected_error_type="less_than_equal",
    )


def test_main_openapi_discriminator_external_mapping(output_file: Path) -> None:
    """Mapping-only discriminator subtypes can be external refs."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_external_mapping" / "openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--disable-timestamp",
        ],
    )


def test_main_openapi_discriminator_partial_mapping(output_file: Path) -> None:
    """Missing discriminator mappings fall back to the subtype name."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_partial_mapping.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


def test_main_openapi_discriminator_no_mapping(output_file: Path) -> None:
    """Test OpenAPI generation with discriminator without mapping.

    This tests the case where a discriminator has only propertyName but no mapping.
    The subtypes are discovered via allOf inheritance.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_no_mapping.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


def test_main_openapi_discriminator_no_mapping_no_subtypes(output_file: Path) -> None:
    """Test OpenAPI generation with discriminator without mapping and no allOf subtypes.

    This tests the edge case where a discriminator has no mapping and no schemas
    inherit from it using allOf.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_no_mapping_no_subtypes.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


def test_main_openapi_allof_array_ref_items_intersected(output_file: Path) -> None:
    """Test a component allOf of an array ``$ref`` and a member narrowing ``items`` takes both item schemas (#7450).

    Up to 0.108.0 ``ShortTags`` was a model without fields, which rejects every list.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_array_ref_items_intersected.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", "--disable-timestamp"],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_allof_array_ref_items_intersected",
        model_name="Post",
        valid_json=json.dumps({"tags": ["x"]}),
        invalid_json=json.dumps({"tags": ["y"]}),
        expected_error_type="enum",
    )


def test_main_openapi_allof_with_oneof_ref(output_file: Path) -> None:
    """Test OpenAPI generation with allOf referencing a oneOf schema.

    This tests the case where allOf combines a $ref to a schema with oneOf/discriminator
    and additional properties. Regression test for issue #1763.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_with_oneof_ref.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


def test_main_openapi_allof_with_anyof_ref(output_file: Path) -> None:
    """Test OpenAPI generation with allOf referencing an anyOf schema.

    This tests the case where allOf combines a $ref to a schema with anyOf
    and additional properties.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_with_anyof_ref.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param(["--output-model-type", "msgspec.Struct", "--disable-warnings"], id="msgspec"),
        pytest.param(
            ["--output-model-type", "pydantic_v2.BaseModel", "--infer-union-discriminators"],
            id="inferred-discriminators",
        ),
    ],
)
def test_main_openapi_allof_with_anyof_ref_inferred_tags(extra_args: list[str], output_file: Path) -> None:
    """Infer the discriminator of an anyOf that an allOf member names by ``$ref`` without writing it into that schema.

    The inferred discriminator was written into the schema object the ``$ref`` names, which every reader of the
    target shares, so the schema graph check of the suite failed (#7249); the output stays the same. msgspec warns
    that it cannot decode the untagged union of ``ItemPostRequest``, as it did before.

    It cannot decode the untagged union ``Item`` of ``TextItem`` and ``NumberItem`` either.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_with_anyof_ref.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=extra_args,
    )


@pytest.mark.cli_doc(
    options=["--base-class"],
    option_description="""Specify a custom base class for generated models.

The `--base-class` flag configures the code generation behavior.""",
    input_schema="openapi/api.yaml",
    cli_args=["--base-class", "custom_module.Base"],
    golden_output="openapi/base_class.py",
)
def test_main_base_class(output_file: Path) -> None:
    """Specify a custom base class for generated models.

    The `--base-class` flag configures the code generation behavior.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--base-class", "custom_module.Base"],
        copy_files=[(DATA_PATH / "pyproject.toml", output_file.parent / "pyproject.toml")],
    )


def test_target_python_version(output_file: Path) -> None:
    """Test OpenAPI generation with target Python version."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--target-python-version", f"3.{MIN_VERSION}"],
    )


@BLACK_PY313_SKIP
def test_target_python_version_313_has_future_annotations(output_file: Path) -> None:
    """Test that Python 3.13 target includes future annotations import."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api.yaml",
            output_path=output_file,
            input_file_type=None,
            extra_args=["--target-python-version", "3.13"],
        )


@BLACK_PY314_SKIP
def test_target_python_version_314_no_future_annotations(output_file: Path) -> None:
    """Test that Python 3.14 target omits future annotations import (PEP 649)."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api.yaml",
            output_path=output_file,
            input_file_type=None,
            extra_args=["--target-python-version", "3.14"],
        )


@pytest.mark.benchmark
def test_main_modular(output_dir: Path) -> None:
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "modular.yaml",
            output_path=output_dir,
        )


def test_main_modular_reuse_model(output_dir: Path) -> None:
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "modular.yaml",
            output_path=output_dir,
            extra_args=["--reuse-model"],
        )


_ORDER_OF_CUSTOMER = {"trackingNumber": "t", "customer": {"name": "A", "lastOrder": {"id": "o"}}}


@pytest.mark.allow_direct_assert("whether the merged module's classes are complete after import is the fact under test")
@pytest.mark.parametrize(
    ("input_name", "args", "module", "model", "data"),
    [
        pytest.param(
            "circular_imports_forward_class_first.yaml", (), "shipping", "Order", _ORDER_OF_CUSTOMER, id="issue"
        ),
        pytest.param(
            "circular_imports_forward_class_inherited.yaml", (), "shipping", "Order", _ORDER_OF_CUSTOMER, id="inherit"
        ),
        pytest.param(
            "circular_imports_forward_class_through_root.yaml",
            ("--use-type-alias",),
            "shipping",
            "Order",
            {"trackingNumber": "t", "customer": {"name": "A", "orders": [{"id": "o"}]}},
            id="root",
        ),
        pytest.param(
            "circular_imports_type_statement_cycle.yaml",
            ("--use-type-alias", "--target-python-version", "3.14"),
            "z",
            "Node",
            {"w": "w", "nodes": {"k": {"rank": {"j": {}}}}},
            id="node",
            marks=needs("native-deferred-annotations"),
        ),
    ],
)
def test_internal_cycle_rebuilds_forward_class(
    output_dir: Path, input_name: str, args: tuple[str, ...], module: str, model: str, data: dict[str, object]
) -> None:
    """The merged module of a cycle rebuilds each class that names a class it defines later (#7948).

    The cycle ``orders.Order`` <-> ``customers.Customer`` goes into ``_internal``, which writes ``Customer`` before
    ``Order``. ``Customer`` stayed incomplete, and ``shipping.Order``, which uses it, resolved its ``lastOrder`` to
    itself: the payload failed for a missing ``trackingNumber``. The same held for a subclass of ``Customer`` (an
    ``allOf``) and for ``Order`` named through a root model. The ``node`` case, with ``type`` statements, pins that
    ``b.Node``, whose ``rank`` names the alias ``Rank`` of its own value, is complete too; it does not fail by value.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_name,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--disable-timestamp", *args],
        force_exec_validation=True,
        runtime_validation_module=module,
        runtime_validation_model_name=model,
        runtime_validation_data=data,
    )
    with _generated_package_module(output_dir, "_internal") as internal:
        assert [
            name
            for name, value in vars(internal).items()
            if isinstance(value, type)
            and issubclass(value, pydantic.BaseModel)
            and value.__module__ == internal.__name__
            and not value.__pydantic_complete__
        ] == []


@pytest.mark.allow_direct_assert("the user's class that captures the reference is the fact under test")
def test_single_module_rebuilds_forward_class(output_file: Path) -> None:
    """A class that names a class written after it is rebuilt in a single module too (#7948).

    Pydantic completes ``Customer`` on first use from the namespace of the class that uses it, so a class of the
    user's code named ``Order`` took the place of the generated ``Order``.
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "circular_imports_forward_class_single_module.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--disable-timestamp", "--keep-model-order"],
    )
    spec = importlib.util.spec_from_file_location("single_module_forward_class", output_file)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class Order(pydantic.BaseModel):
        tracking: str
        customer: module.Customer

    order = Order.model_validate({"tracking": "t", "customer": {"name": "A", "lastOrder": {"id": "o"}}})
    assert order.customer.lastOrder is not None
    assert order.customer.lastOrder.id == "o"


def test_main_modular_allof_inheritance_mro_conflict(output_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Reject an inconsistent method resolution order across generated modules."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_inheritance_modular_mro_conflict.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=(
            "Generated model E (allof_inheritance_modular_mro_conflict.yaml#/components/schemas/top.E) has "
            "inconsistent method resolution order for generated bases "
            "C (allof_inheritance_modular_mro_conflict.yaml#/components/schemas/mid.C), "
            "D (allof_inheritance_modular_mro_conflict.yaml#/components/schemas/mid.D).\n"
        ),
        output_should_not_exist=True,
    )


def test_main_modular_allof_inheritance_mro_conflict_under_generic_base_class(
    output_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reject the same order under the generic base class, whose base is the library base it imports (#7437).

    Until 0.103.0 the check could not tell what the generic base class inherits, so it wrote ``top.py``, which fails
    to import with a TypeError on the method resolution order.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_inheritance_modular_mro_conflict.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--use-generic-base-class", "--extra-fields", "forbid"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=(
            "Generated model E (allof_inheritance_modular_mro_conflict.yaml#/components/schemas/top.E) has "
            "inconsistent method resolution order for generated bases "
            "C (allof_inheritance_modular_mro_conflict.yaml#/components/schemas/mid.C), "
            "D (allof_inheritance_modular_mro_conflict.yaml#/components/schemas/mid.D).\n"
        ),
        output_should_not_exist=True,
    )


def test_main_modular_allof_inheritance_import_override(output_dir: Path) -> None:
    """Leave a base imported from an overriding module out of the generated hierarchy."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_inheritance_modular_mro_conflict.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--import-overrides", '{"D": "external.models"}'],
        skip_code_validation=True,
    )


def test_main_modular_no_file(tmp_path: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "modular.yaml",
        output_path=tmp_path / "output.py",
        input_file_type=None,
        expected_exit=Exit.ERROR,
    )


def test_main_modular_treat_dot_as_module_keeps_subpackage_initializer(output_dir: Path) -> None:
    """Do not replace a generated subpackage initializer with the root module result."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "modular.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--treat-dot-as-module", "--disable-timestamp", "--formatters", "builtin"],
    )
    sys.path.insert(0, str(output_dir.parent))
    try:
        module = importlib.import_module(f"{output_dir.name}.foo")
        assert_output(
            f"{json.dumps(module.__all__)}\n",
        )
    finally:
        sys.path.remove(str(output_dir.parent))
        for loaded_module in tuple(sys.modules):
            if loaded_module == output_dir.name or loaded_module.startswith(f"{output_dir.name}."):
                del sys.modules[loaded_module]


def test_main_modular_filename(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "modular.yaml",
        output_path=output_file,
        input_file_type=None,
        expected_exit=Exit.ERROR,
    )


@pytest.mark.isolate_builtin_formatter_config
def test_main_invalid_dotted_schema_name_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Generate one valid Python module for automatic text stdout output."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
            output_path=None,
            input_file_type="openapi",
            stdout_suffix=".py",
            capsys=capsys,
            assert_no_stderr=True,
        )


@pytest.mark.isolate_builtin_formatter_config
def test_main_invalid_dotted_schema_name_stdout_model_name_map_warnings(capsys: pytest.CaptureFixture[str]) -> None:
    """Report a --model-name-map key that matches no model once, though stdout output parses the input again."""
    with freeze_time(TIMESTAMP), warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
            output_path=None,
            input_file_type="openapi",
            extra_args=["--model-name-map", '{"#/components/schemas/SaveTrifectaV2.2": "Trifecta"}'],
            stdout_suffix=".py",
            capsys=capsys,
            assert_no_stderr=True,
        )
    assert_output(
        "".join(f"{record.message}\n" for record in recorded if record.category is UserWarning),
    )


@pytest.mark.isolate_builtin_formatter_config
def test_main_invalid_dotted_schema_name_stdout_late_pass_warnings(capsys: pytest.CaptureFixture[str]) -> None:
    """Report the warnings of the last passes once, though stdout output parses the input again (#6926)."""
    with freeze_time(TIMESTAMP), warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name_late_warnings.yaml",
            output_path=None,
            input_file_type="openapi",
            extra_args=["--field-constraints"],
            stdout_suffix=".py",
            capsys=capsys,
            assert_no_stderr=True,
        )
    assert_output(
        "".join(
            f"{record.category.__name__}: {record.message}\n"
            for record in recorded
            if issubclass(record.category, UserWarning)
        )
    )


@pytest.mark.isolate_builtin_formatter_config
def test_main_collapse_root_models_recursive_invalid_dotted_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Carry the circular-root fallback into the invalid-dotted stdout repair."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "collapse_root_models_recursive_invalid_dotted.yaml"),
        "--input-file-type",
        "openapi",
        "--collapse-root-models",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_invalid_dotted_mixed_keys_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Fingerprint parsed YAML with heterogeneous mapping keys before a safe retry."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "invalid_dotted_mixed_keys.yaml"),
        "--input-file-type",
        "openapi",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_usable_invalid_dotted_schema_name_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Preserve usable legacy stdout even when a dotted name is non-canonical."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "usable_invalid_dotted_schema_name.yaml"),
        "--input-file-type",
        "openapi",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_invalid_dotted_future_import_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Repair a second future import that would make concatenated text invalid."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "invalid_dotted_future_import.yaml"),
        "--input-file-type",
        "openapi",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_invalid_dotted_relative_import_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Repair a relative module import that cannot work in standalone stdout text."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "invalid_dotted_relative_import.yaml"),
        "--input-file-type",
        "openapi",
        "--target-python-version",
        "3.14",
        "--disable-future-imports",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_invalid_dotted_import_binding_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Repair a later import that would hide a generated model binding."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "invalid_dotted_import_binding.yaml"),
        "--input-file-type",
        "openapi",
        "--target-python-version",
        "3.14",
        "--disable-future-imports",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_invalid_dotted_conflicting_models_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Repair different model definitions that would share one stdout binding."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "invalid_dotted_conflicting_models.yaml"),
        "--input-file-type",
        "openapi",
        "--target-python-version",
        "3.14",
        "--disable-future-imports",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_invalid_dotted_name_priority_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Preserve canonical names before unrelated invalid dotted modules."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "invalid_dotted_name_priority.yaml"),
        "--input-file-type",
        "openapi",
        "--target-python-version",
        "3.14",
        "--disable-future-imports",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_invalid_dotted_info_version_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Repair a future import displaced by the OpenAPI info-version postprocessor."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "invalid_dotted_info_version.yaml"),
        "--input-file-type",
        "openapi",
        "--openapi-include-info-version",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_usable_invalid_dotted_no_future_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Preserve independent modular text when concatenation remains usable."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "invalid_dotted_future_import.yaml"),
        "--input-file-type",
        "openapi",
        "--disable-timestamp",
        "--disable-future-imports",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_usable_invalid_dotted_inherited_enum_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Preserve modular text when inherited-enum processing removes the dependency."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "usable_invalid_dotted_inherited_enum.yaml"),
        "--input-file-type",
        "openapi",
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--target-python-version",
        "3.14",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_usable_converging_invalid_dotted_models_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Preserve definitions that differ before inherited-enum extraction but converge afterward."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "usable_converging_invalid_dotted_models.yaml"),
        "--input-file-type",
        "openapi",
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--target-python-version",
        "3.14",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_usable_collapsed_invalid_dotted_models_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Preserve definitions that become identical after root-model collapse."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "usable_collapsed_invalid_dotted_models.yaml"),
        "--input-file-type",
        "openapi",
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--target-python-version",
        "3.14",
        "--collapse-root-models",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_usable_discriminator_invalid_dotted_models_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Preserve a collision resolved by imports added during discriminator processing."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "usable_discriminator_invalid_dotted_models.yaml"),
        "--input-file-type",
        "openapi",
        "--target-python-version",
        "3.14",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
@pytest.mark.parametrize(
    "extra_args",
    [
        [],
        ["--output-model-type", "pydantic_v2.dataclass"],
        ["--output-model-type", "dataclasses.dataclass"],
        pytest.param(
            ["--output-model-type", "msgspec.Struct"],
            marks=pytest.mark.filterwarnings("ignore:msgspec cannot decode the discriminated union PetOwner.pet"),
        ),
        ["--reuse-scope", "tree"],
        [
            "--additional-imports",
            "tests.data.python.x_python_type_symbols.Literal_aliased",
            "--class-decorators",
            "Literal_aliased",
        ],
    ],
)
def test_main_usable_discriminator_invalid_dotted_models_reuse(output_dir: Path, extra_args: list[str]) -> None:
    """Keep a model named Literal when the tags that reused variants get import typing.Literal, under an alias.

    The alias takes no name that an additional import binds or a class decorator names.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "usable_discriminator_invalid_dotted_models.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--reuse-model",
            *extra_args,
            "--target-python-version",
            "3.14",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    with _generated_package_module(output_dir, "Bar.field_1") as module:
        assert_output(f"{module.Literal(bar='bar')!r}\n")


@pytest.mark.isolate_builtin_formatter_config
@pytest.mark.parametrize(
    "extra_args",
    [
        [],
        ["--output-model-type", "dataclasses.dataclass"],
        pytest.param(
            ["--output-model-type", "msgspec.Struct"],
            marks=pytest.mark.filterwarnings("ignore:msgspec cannot decode the discriminated union PetOwner.pet"),
        ),
        ["--use-annotated"],
        ["--use-type-alias"],
        ["--collapse-root-models"],
    ],
)
def test_main_literal_fields_keep_model_named_literal(output_dir: Path, extra_args: list[str]) -> None:
    """Keep a model named Literal where fields named Literal hide typing.Literal from the tags beside them.

    The fields bind typing.Literal under an alias before the models that imports shadow are renamed, so no import
    binds the name Literal any more and the model keeps it, as up to 0.90.0.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "literal_fields_beside_dotted_literal_model.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--reuse-model",
            *extra_args,
            "--target-python-version",
            "3.14",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.isolate_builtin_formatter_config
def test_main_usable_identical_invalid_dotted_models_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Preserve identical redefinitions when concatenated text remains usable."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "usable_identical_invalid_dotted_models.yaml"),
        "--input-file-type",
        "openapi",
        "--target-python-version",
        "3.14",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_unrelated_invalid_dotted_model_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Do not flatten valid modules for a defect unrelated to the invalid name."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "unrelated_invalid_dotted_model.yaml",
        output_path=None,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.14",
            "--disable-future-imports",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        stdout_suffix=".py",
        capsys=capsys,
        assert_no_stderr=True,
    )


@pytest.mark.isolate_builtin_formatter_config
def test_main_invalid_dotted_mixed_module_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Keep the legacy dedup survivor when an invalid and valid name share a module."""
    run_main_with_args([
        "--input",
        str(OPEN_API_DATA_PATH / "invalid_dotted_mixed_module.yaml"),
        "--input-file-type",
        "openapi",
        "--disable-timestamp",
        "--formatters",
        "builtin",
    ])
    captured = capsys.readouterr()
    assert_output(captured.out, suffix=".py")
    assert_output(captured.err, name="stderr")
    validate_generated_code(captured.out, "<stdout>", do_exec=True)


@pytest.mark.isolate_builtin_formatter_config
def test_main_invalid_dotted_schema_name_json_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Preserve structured modules for JSON stdout output."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
        output_path=None,
        input_file_type="openapi",
        extra_args=["--output-format", "json", "--disable-timestamp", "--formatters", "builtin"],
        capsys=capsys,
        assert_no_stderr=True,
    )


def test_held_root_ids_late_openapi(output_dir: Path) -> None:
    """Read the JSON Schema input that declares the `$id` a component of an OpenAPI input refers to, parsed later.

    `MyFacet` of `api.yaml` refers to `BaseFacet` of `zbase.json` by `zbase.json`'s `$id` URL, which no request reads
    under --no-allow-remote-refs. Up to 0.111.0 the run failed on the refused read, as `zbase.json` was parsed after
    `api.yaml`.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "held_root_ids_late",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--no-allow-remote-refs",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )


def test_held_root_id_served_late_openapi(mock_httpx_get: HttpxGetMockFactory, output_dir: Path) -> None:
    """Read the copy the root `$id` URL of a sibling serves where it differs, for an OpenAPI component, as released.

    `MyFacet` of `api.yaml` refers to the `$id` URL of `zbase.json`, parsed later, and the URL serves a copy with one
    more property. The URL is requested and the copy is read, so `api.py` holds a second model with that property, as
    up to 0.111.0 (row `legacy-held-resource-fetched`).
    """
    url = "https://example.com/openapi/2-0-2/Base.json"
    published = (
        '{"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": "' + url + '", "$defs": {"BaseFacet": '
        '{"type": "object", "properties": {"producer": {"type": "string"}, "published": {"type": "integer"}}}}}'
    )
    httpx_get_mock = mock_httpx_get(MockHttpxResponse(url, published))
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "held_root_ids_late",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--allow-remote-refs",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )
    assert_httpx_get_kwargs(httpx_get_mock, called=True)


def test_held_component_id_of_another_document_late(mock_httpx_get: HttpxGetMockFactory, output_dir: Path) -> None:
    """Read the component of another OpenAPI input that declares the `$id` a reference names, parsed later.

    `Owner` of `b.yaml` refers to the `$id` of the component `Pet` of `z.yaml`, and the URL serves a copy with one
    more property. Nothing is requested and `b.yaml` imports `Pet` from `z.yaml`; up to 0.111.0 the run read the
    published copy and wrote a second model from it.
    """
    url = "https://example.com/component-id/schemas/pet.json"
    published = (
        '{"$schema": "https://json-schema.org/draft/2020-12/schema", "$id": "' + url + '", "type": "object", '
        '"properties": {"name": {"type": "string"}, "published": {"type": "integer"}}}'
    )
    httpx_get_mock = mock_httpx_get(MockHttpxResponse(url, published))
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "held_component_id_late",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--allow-remote-refs",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )
    assert_httpx_get_kwargs(httpx_get_mock, called=False)


def test_main_invalid_dotted_schema_name_default_directory(output_dir: Path) -> None:
    """Preserve legacy modular output and imports for default directory generation."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
            output_path=output_dir,
            input_file_type="openapi",
            importable_module_name="generated_invalid_dotted_name",
            importable_module_file="__init__.py",
        )


@pytest.mark.cli_doc(
    options=["--strict-dotted-module-names"],
    option_description="""Require canonical Python identifiers when inferring dotted module paths.

The `--strict-dotted-module-names` flag applies only to automatic module inference.""",
    input_schema="openapi/invalid_dotted_schema_name.yaml",
    cli_args=["--strict-dotted-module-names"],
    golden_output="openapi/main_openapi/generate_strict_dotted_module_names.py",
)
def test_main_strict_dotted_module_names(output_file: Path) -> None:
    """Require canonical Python identifiers when inferring dotted module paths.

    The `--strict-dotted-module-names` flag applies only to automatic module inference.
    """
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=["--strict-dotted-module-names"],
            importable_module_name="generated_strict_dotted_name",
        )


def test_main_strict_dotted_module_names_explicit_module(output_dir: Path) -> None:
    """Let explicit module treatment override strict automatic inference."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
            output_path=output_dir,
            input_file_type="openapi",
            extra_args=["--strict-dotted-module-names", "--treat-dot-as-module"],
        )


def test_main_strict_dotted_module_names_explicit_no_module(output_file: Path) -> None:
    """Let explicit flat treatment override strict automatic inference."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=["--strict-dotted-module-names", "--no-treat-dot-as-module"],
        )


def test_main_strict_dotted_module_names_keeps_valid_modules(output_dir: Path) -> None:
    """Keep inferring valid dotted schema names as modules in strict mode."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "modular.yaml",
            output_path=output_dir,
            input_file_type="openapi",
            extra_args=["--strict-dotted-module-names"],
        )


def test_main_no_strict_dotted_module_names_overrides_pyproject(output_dir: Path, tmp_path: Path) -> None:
    """Let the CLI disable strict dotted-name inference configured in pyproject.toml."""
    with chdir(tmp_path), freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
            output_path=output_dir,
            input_file_type="openapi",
            extra_args=["--no-strict-dotted-module-names"],
            copy_files=[
                (
                    DATA_PATH / "config" / "pyproject_strict_dotted_module_names.toml",
                    tmp_path / "pyproject.toml",
                )
            ],
        )


def test_main_strict_dotted_module_names_from_pyproject(output_file: Path, tmp_path: Path) -> None:
    """Enable strict dotted-name inference from pyproject.toml."""
    with chdir(tmp_path), freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
            output_path=output_file,
            input_file_type="openapi",
            copy_files=[
                (
                    DATA_PATH / "config" / "pyproject_strict_dotted_module_names.toml",
                    tmp_path / "pyproject.toml",
                )
            ],
        )


@pytest.mark.isolate_builtin_formatter_config
def test_main_no_strict_dotted_module_names_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Keep the narrow unusable-output repair independent from strict inference."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
        output_path=None,
        input_file_type="openapi",
        extra_args=["--no-strict-dotted-module-names", "--disable-timestamp", "--formatters", "builtin"],
        stdout_suffix=".py",
        capsys=capsys,
        assert_no_stderr=True,
    )


@pytest.mark.isolate_builtin_formatter_config
def test_main_no_strict_dotted_module_names_from_pyproject_stdout(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Keep the narrow repair when pyproject explicitly disables strict inference."""
    with chdir(tmp_path):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
            output_path=None,
            input_file_type="openapi",
            extra_args=["--disable-timestamp", "--formatters", "builtin"],
            stdout_suffix=".py",
            capsys=capsys,
            assert_no_stderr=True,
            copy_files=[
                (
                    DATA_PATH / "config" / "pyproject_no_strict_dotted_module_names.toml",
                    tmp_path / "pyproject.toml",
                )
            ],
        )


@pytest.mark.isolate_builtin_formatter_config
def test_main_treat_dot_as_module_preserves_modular_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Preserve explicitly requested module boundaries in text stdout."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
        output_path=None,
        input_file_type="openapi",
        extra_args=["--treat-dot-as-module", "--disable-timestamp", "--formatters", "builtin"],
        stdout_suffix=".py",
        capsys=capsys,
        assert_no_stderr=True,
    )


@pytest.mark.isolate_builtin_formatter_config
def test_main_schema_validators_preserve_invalid_dotted_modules(capsys: pytest.CaptureFixture[str]) -> None:
    """Keep module-level generated-code modes outside the automatic repair."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
        output_path=None,
        input_file_type="openapi",
        extra_args=["--generate-schema-validators", "--disable-timestamp", "--formatters", "builtin"],
        stdout_suffix=".py",
        capsys=capsys,
        assert_no_stderr=True,
    )


@pytest.mark.isolate_builtin_formatter_config
def test_main_generic_base_preserves_invalid_dotted_modules(capsys: pytest.CaptureFixture[str]) -> None:
    """Keep synthetic generic-base models outside the automatic repair."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
        output_path=None,
        input_file_type="openapi",
        extra_args=[
            "--use-generic-base-class",
            "--allow-extra-fields",
            "--base-class",
            "builtins.object",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        stdout_suffix=".py",
        capsys=capsys,
        assert_no_stderr=True,
    )


@pytest.mark.isolate_builtin_formatter_config
def test_main_invalid_dotted_fingerprint_failure_preserves_legacy(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep the completed legacy result when retry input identity cannot be recorded."""

    def fail_pickler(*_: object, **__: object) -> None:
        raise TypeError

    monkeypatch.setattr(pickle, "Pickler", fail_pickler)
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
        output_path=None,
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--formatters", "builtin"],
        stdout_suffix=".py",
        capsys=capsys,
        assert_no_stderr=True,
    )


@pytest.mark.parametrize("retry_outcome", ["build_failure", "source_mismatch"])
@pytest.mark.isolate_builtin_formatter_config
def test_main_invalid_dotted_unsafe_retry_preserves_legacy(
    retry_outcome: str,
    capsys: pytest.CaptureFixture[str],
    mocker: MockerFixture,
) -> None:
    """Keep completed legacy stdout whenever its compatibility retry is unsafe."""
    from datamodel_code_generator.parser.openapi import OpenAPIParser

    datamodel_code_generator_module: Any = sys.modules["datamodel_code_generator"]
    probe: Any = None
    expected_calls: list[Any] = []
    match retry_outcome:
        case "build_failure":
            original_build_parser = datamodel_code_generator_module._build_parser
            probe = mocker.patch("datamodel_code_generator._generation._build_parser", autospec=True)

            def fail_retry(*args: Any, **kwargs: Any) -> Any:
                match probe.call_count:
                    case 1:
                        return original_build_parser(*args, **kwargs)
                    case 2:
                        raise RuntimeError
                message = "unexpected extra parser build"  # pragma: no cover
                raise AssertionError(message)  # pragma: no cover

            probe.side_effect = fail_retry
            expected_call = mocker.call(
                InputFileType.OpenAPI,
                mocker.ANY,
                mocker.ANY,
                mocker.ANY,
                mocker.ANY,
                schema_version=mocker.ANY,
                python_type_expressions=mocker.ANY,
                decoded_input=mocker.ANY,
            )
            expected_calls = [expected_call, expected_call]
        case "source_mismatch":
            probe = mocker.patch.object(OpenAPIParser, "_get_source_data_fingerprint", autospec=True)

            def change_source_fingerprint(_: OpenAPIParser) -> bytes:
                match probe.call_count:
                    case 1:
                        return bytes(32)
                    case 2:
                        return bytes([1]) * 32
                message = "unexpected extra source fingerprint"  # pragma: no cover
                raise AssertionError(message)  # pragma: no cover

            probe.side_effect = change_source_fingerprint
            expected_calls = [mocker.call(mocker.ANY), mocker.call(mocker.ANY)]
        case _:  # pragma: no cover - fixed parametrization
            pytest.fail(f"unexpected retry outcome: {retry_outcome}")

    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
        output_path=None,
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--formatters", "builtin"],
        stdout_suffix=".py",
        capsys=capsys,
        assert_no_stderr=True,
    )
    if probe is None:  # pragma: no cover - fixed parametrization
        pytest.fail(f"retry probe was not configured: {retry_outcome}")
    probe.assert_has_calls(expected_calls)


def test_generate_invalid_dotted_schema_name_default_modules() -> None:
    """Preserve the public generate() multi-module return contract by default."""
    with freeze_time(TIMESTAMP):
        result = generate(
            OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
            input_file_type=InputFileType.OpenAPI,
        )

    assert_generated_modules_output(
        cast("dict[tuple[str, ...], str]", result),
        transform=lambda content: f"{content}\n",
    )


def test_generate_strict_dotted_module_names(output_file: Path) -> None:
    """Expose strict dotted-name inference through the public generate() config."""
    with freeze_time(TIMESTAMP):
        run_generate_file_and_assert(
            input_path=OPEN_API_DATA_PATH / "invalid_dotted_schema_name.yaml",
            output_path=output_file,
            input_file_type=InputFileType.OpenAPI,
            strict_dotted_module_names=True,
        )


@pytest.mark.parametrize("source_type", ["text", "mapping"])
def test_generate_inline_openapi_relative_ref_uses_caller_base(source_type: str, output_file: Path) -> None:
    """Resolve inline OpenAPI refs from the caller cwd when output is elsewhere."""
    input_path = OPEN_API_DATA_PATH / "all_of_with_relative_ref" / "openapi.yaml"
    source = (
        input_path.read_text(encoding="utf-8") if source_type == "text" else load_data_from_path(input_path, "utf-8")
    )

    with chdir(input_path.parent):
        generate(
            source,
            input_file_type=InputFileType.OpenAPI,
            output=output_file,
            input_filename=input_path.name,
            output_model_type=DataModelType.PydanticV2BaseModel,
            keep_model_order=True,
            collapse_root_models=True,
            field_constraints=True,
            use_title_as_name=True,
            field_include_all_keys=True,
            use_field_description=True,
            formatters=[Formatter.BUILTIN],
        )

    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


@pytest.mark.parametrize("source_type", ["text", "mapping"])
def test_generate_invalid_dotted_retry_preserves_relative_ref_base(source_type: str, output_file: Path) -> None:
    """Reuse the first parser base for an invalid-dotted stdout repair retry."""
    input_path = OPEN_API_DATA_PATH / "invalid_dotted_external_relative_ref.yaml"
    source = (
        input_path.read_text(encoding="utf-8") if source_type == "text" else load_data_from_path(input_path, "utf-8")
    )
    config = GenerateConfig(
        input_file_type=InputFileType.OpenAPI,
        output=output_file,
        input_filename=input_path.name,
        disable_timestamp=True,
        formatters=[Formatter.BUILTIN],
    ).model_copy(update={"repair_invalid_dotted_stdout": True})

    with chdir(input_path.parent):
        generate(source, config=config)

    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")
    with chdir(input_path.parent):
        returned = generate(source, config=config.model_copy(update={"output": None}))
    assert_generated_file_matches_output(returned, output_file)


@pytest.mark.isolate_builtin_formatter_config
def test_main_openapi_no_file(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test main function on non-modular file with no output name."""
    monkeypatch.chdir(tmp_path)

    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api.yaml",
            output_path=None,
            stdout_suffix=".py",
            capsys=capsys,
            expected_stderr=inferred_message.format("openapi") + "\n",
        )


@pytest.mark.isolate_builtin_formatter_config
@pytest.mark.cli_doc(
    options=["--extra-template-data"],
    option_description="""Pass custom template variables via inline JSON or a JSON file path.

The `--extra-template-data` flag allows you to provide additional variables
from an inline JSON object or JSON file that can be used in custom templates to configure generated
model settings like Config classes, enabling customization beyond standard options.""",
    input_schema="openapi/api.yaml",
    cli_args=["--extra-template-data", "openapi/extra_data.json"],
    model_outputs={
        "pydantic_v2": "openapi/extra_template_data_config_pydantic_v2.py",
    },
)
def test_main_openapi_extra_template_data_config(
    capsys: pytest.CaptureFixture,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pass custom template variables via inline JSON or a JSON file path.

    The `--extra-template-data` flag allows you to provide additional variables
    from an inline JSON object or JSON file that can be used in custom templates to configure generated
    model settings like Config classes, enabling customization beyond standard options.
    """
    monkeypatch.chdir(tmp_path)
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api.yaml",
            output_path=None,
            stdout_suffix=".py",
            capsys=capsys,
            input_file_type=None,
            extra_args=[
                "--extra-template-data",
                str(OPEN_API_DATA_PATH / "extra_data.json"),
                "--output-model-type",
                "pydantic_v2.BaseModel",
            ],
            expected_stderr=inferred_message.format("openapi") + "\n",
        )


@pytest.mark.isolate_builtin_formatter_config
def test_main_custom_template_dir_old_style(
    capsys: pytest.CaptureFixture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api.yaml",
            output_path=None,
            stdout_suffix=".py",
            capsys=capsys,
            input_file_type=None,
            extra_args=[
                "--custom-template-dir",
                str(DATA_PATH / "templates" / "pydantic"),
                "--extra-template-data",
                str(OPEN_API_DATA_PATH / "extra_data.json"),
            ],
            expected_stderr=inferred_message.format("openapi") + "\n",
        )


@pytest.mark.cli_doc(
    options=["--custom-template-dir"],
    option_description="""Use custom Jinja2 templates for model generation.

The `--custom-template-dir` option allows you to specify a directory containing custom Jinja2 templates
to override the default templates used for generating data models. This enables full customization of
the generated code structure and formatting. Use with `--extra-template-data` to pass additional data
to the templates.""",
    input_schema="openapi/api.yaml",
    cli_args=["--custom-template-dir", "templates", "--extra-template-data", "openapi/extra_data.json"],
    golden_output="openapi/custom_template_dir.py",
)
@pytest.mark.isolate_builtin_formatter_config
def test_main_openapi_custom_template_dir(
    capsys: pytest.CaptureFixture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Use custom Jinja2 templates for model generation.

    The `--custom-template-dir` option allows you to specify a directory containing custom Jinja2 templates
    to override the default templates used for generating data models. This enables full customization of
    the generated code structure and formatting. Use with `--extra-template-data` to pass additional data
    to the templates.
    """
    monkeypatch.chdir(tmp_path)
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api.yaml",
            output_path=None,
            stdout_suffix=".py",
            capsys=capsys,
            input_file_type=None,
            extra_args=[
                "--custom-template-dir",
                str(DATA_PATH / "templates"),
                "--extra-template-data",
                str(OPEN_API_DATA_PATH / "extra_data.json"),
            ],
            expected_stderr=inferred_message.format("openapi") + "\n",
        )


@pytest.mark.isolate_builtin_formatter_config
def test_main_openapi_custom_template_dir_include_override(
    capsys: pytest.CaptureFixture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test custom include lookup when only nested templates are overridden."""
    model_base._get_environment.cache_clear()
    model_base._get_template_with_custom_dir.cache_clear()
    monkeypatch.chdir(tmp_path)
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api.yaml",
            output_path=None,
            stdout_suffix=".py",
            capsys=capsys,
            input_file_type=None,
            extra_args=[
                "--custom-template-dir",
                str(DATA_PATH / "templates_include_only"),
                "--extra-template-data",
                str(OPEN_API_DATA_PATH / "extra_data.json"),
                "--output-model-type",
                "pydantic_v2.BaseModel",
            ],
            expected_stderr=inferred_message.format("openapi") + "\n",
        )


@pytest.mark.isolate_builtin_formatter_config
def test_main_openapi_detects_created_include_only_template_directory(
    capsys: pytest.CaptureFixture,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A newly created include-only directory activates a new cached loader."""
    custom_template_dir = tmp_path / "templates"
    custom_config = custom_template_dir / "pydantic_v2/ConfigDict.jinja2"
    extra_args = [
        "--custom-template-dir",
        str(custom_template_dir),
        "--extra-template-data",
        str(OPEN_API_DATA_PATH / "extra_data.json"),
        "--output-model-type",
        "pydantic_v2.BaseModel",
    ]
    monkeypatch.chdir(tmp_path)

    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api.yaml",
            output_path=None,
            stdout_suffix=".py",
            capsys=capsys,
            input_file_type=None,
            extra_args=extra_args,
            expected_stderr=inferred_message.format("openapi") + "\n",
        )
        custom_config.parent.mkdir(parents=True)
        shutil.copyfile(DATA_PATH / "templates_include_only/pydantic_v2/ConfigDict.jinja2", custom_config)
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api.yaml",
            output_path=None,
            stdout_suffix=".py",
            capsys=capsys,
            input_file_type=None,
            extra_args=extra_args,
            expected_stderr=inferred_message.format("openapi") + "\n",
            name="created",
        )


@pytest.mark.isolate_builtin_formatter_config
def test_main_openapi_schema_extensions(
    capsys: pytest.CaptureFixture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that schema extensions (x-* fields) are passed to custom templates."""
    model_base._get_environment.cache_clear()
    model_base._get_template_with_custom_dir.cache_clear()
    monkeypatch.chdir(tmp_path)
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "schema_extensions.yaml",
            output_path=None,
            stdout_suffix=".py",
            capsys=capsys,
            input_file_type=None,
            extra_args=[
                "--custom-template-dir",
                str(DATA_PATH / "templates_extensions"),
                "--output-model-type",
                "pydantic_v2.BaseModel",
            ],
            expected_stderr=inferred_message.format("openapi") + "\n",
        )


@pytest.mark.isolate_builtin_formatter_config
def test_main_openapi_schema_extensions_enum(
    capsys: pytest.CaptureFixture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that enum schema extensions (x-* fields) are passed to custom enum templates."""
    model_base._get_environment.cache_clear()
    model_base._get_template_with_custom_dir.cache_clear()
    monkeypatch.chdir(tmp_path)
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "schema_extensions_enum.yaml",
            output_path=None,
            stdout_suffix=".py",
            capsys=capsys,
            input_file_type=None,
            extra_args=[
                "--custom-template-dir",
                str(DATA_PATH / "templates_extensions"),
                "--output-model-type",
                "pydantic_v2.BaseModel",
            ],
            expected_stderr=inferred_message.format("openapi") + "\n",
        )


@needs("black-before-24")
def test_pyproject(tmp_path: Path) -> None:
    """Test code generation using pyproject.toml configuration."""
    if platform.system() == "Windows":  # pragma: no cover

        def get_path(path: str) -> str:
            return str(path).replace("\\", "\\\\")

    else:

        def get_path(path: str) -> str:
            return str(path)

    output_file: Path = tmp_path / "output.py"
    (empty := tmp_path / "empty.json").write_text("{}\n", encoding="utf-8")
    pyproject_toml_path = Path(DATA_PATH) / "project" / "pyproject.toml"
    pyproject_toml = (
        pyproject_toml_path
        .read_text()
        .replace("INPUT_PATH", get_path(OPEN_API_DATA_PATH / "api.yaml"))
        .replace("OUTPUT_PATH", get_path(output_file))
        .replace("ALIASES_PATH", get_path(empty))
        .replace("EXTRA_TEMPLATE_DATA_PATH", get_path(empty))
        .replace("CUSTOM_TEMPLATE_DIR_PATH", get_path(tmp_path))
    )
    (tmp_path / "pyproject.toml").write_text(pyproject_toml)

    with chdir(tmp_path):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api.yaml",
            output_path=output_file,
            input_file_type=None,
        )


def test_pyproject_not_found(tmp_path: Path) -> None:
    """Test code generation when pyproject.toml is not found."""
    output_file: Path = tmp_path / "output.py"
    with chdir(tmp_path):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api.yaml",
            output_path=output_file,
            input_file_type=None,
        )


def test_stdin(monkeypatch: pytest.MonkeyPatch, output_file: Path) -> None:
    """Test OpenAPI code generation from stdin input."""
    run_main_and_assert(
        stdin_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        monkeypatch=monkeypatch,
        input_file_type=None,
        transform=lambda s: s.replace("#   filename:  <stdin>", "#   filename:  api.yaml"),
    )


@pytest.mark.cli_doc(
    options=["--validation"],
    option_description="""Enable validation constraints (deprecated, use --field-constraints).

The `--validation` flag configures the code generation behavior.""",
    input_schema="openapi/api.yaml",
    cli_args=["--validation"],
    golden_output="openapi/main_openapi/validation.py",
)
def test_validation(mocker: MockerFixture, output_file: Path) -> None:
    """Enable validation constraints (deprecated, use --field-constraints).

    The `--validation` flag configures the code generation behavior.
    """
    mock_prance = mocker.patch("prance.BaseParser")
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--validation"],
    )
    mock_prance.assert_called_once()


def test_validation_refused_with_no_allow_remote_refs(output_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Refuse --validation with --no-allow-remote-refs: its validator fetches the references of the document itself."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type="openapi",
        expected_exit=Exit.ERROR,
        extra_args=["--validation", "--no-allow-remote-refs"],
    )
    assert_output(capsys.readouterr().err)


def test_validation_failed(mocker: MockerFixture, output_file: Path) -> None:
    """Test OpenAPI code generation with validation failure."""
    mock_prance = mocker.patch("prance.BaseParser", side_effect=Exception("error"))
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "invalid.yaml",
        output_path=output_file,
        input_file_type="openapi",
        expected_exit=Exit.ERROR,
        extra_args=["--validation"],
    )
    mock_prance.assert_called_once()


@pytest.mark.parametrize(
    ("output_model", "args"),
    [
        ("pydantic_v2.BaseModel", []),
        (
            "pydantic_v2.BaseModel",
            ["--use-generic-container-types"],
        ),
        (
            "pydantic_v2.BaseModel",
            ["--use-generic-container-types", "--use-unique-items-as-set"],
        ),
        (
            "pydantic_v2.BaseModel",
            [
                "--use-standard-collections",
            ],
        ),
        (
            "pydantic_v2.BaseModel",
            ["--use-standard-collections", "--use-unique-items-as-set"],
        ),
    ],
)
@pytest.mark.cli_doc(
    options=["--use-unique-items-as-set"],
    option_description="""Generate set types for arrays with uniqueItems constraint.

The `--use-unique-items-as-set` flag generates Python set types instead of
list types for JSON Schema arrays that have the uniqueItems constraint set
to true, enforcing uniqueness at the type level: a property, a root model,
the member of an anyOf or oneOf, the items of an array and the values of a
map. An array whose items no set can hold, such as objects or arrays, stays
a list. So does a nested array in a union beside another member of its kind
that keeps its lists, an array beside an array or a map beside a map, as a
msgspec union holds one of each.""",
    input_schema="openapi/api_constrained.yaml",
    cli_args=["--use-unique-items-as-set", "--field-constraints"],
    golden_output="openapi/main_openapi/main_with_field_constraints[pydantic_v2.BaseModel-args4].py",
)
def test_main_with_field_constraints(output_model: str, args: list[str], output_file: Path) -> None:
    """Generate set types for arrays with uniqueItems constraint.

    The `--use-unique-items-as-set` flag generates Python set types instead of
    list types for JSON Schema arrays that have the uniqueItems constraint set
    to true, enforcing uniqueness at the type level: a property, a root model,
    the member of an anyOf or oneOf, the items of an array and the values of a
    map. An array whose items no set can hold, such as objects or arrays, stays
    a list. So does a nested array in a union beside another member of its kind
    that keeps its lists, an array beside an array or a map beside a map, as a
    msgspec union holds one of each.
    """
    with pytest.warns(UserWarning, match=r"fields holding AnyUrl are written without min_length; Api\.apiUrl "):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api_constrained.yaml",
            output_path=output_file,
            input_file_type=None,
            extra_args=["--field-constraints", "--output-model-type", output_model, *args],
        )


def test_main_openapi_unique_items_as_set_nullable_alias_items(tmp_path: Path, output_file: Path) -> None:
    """Write a uniqueItems array of nullable type aliases as a set, as 0.89.0 did, as their None can be a member.

    ``X`` is an array and ``S`` a string with ``nullable: true``, whose None the alias's field holds; a set can hold
    the None of ``X``, which takes no other value that hashes, and every value of ``S``.
    """
    input_file = tmp_path / "unique_items_nullable_alias_items.json"
    input_file.write_text(
        json.dumps({
            "openapi": "3.0.3",
            "info": {"title": "t", "version": "1"},
            "paths": {},
            "components": {
                "schemas": {
                    "X": {"type": "array", "nullable": True, "items": {"type": "integer"}},
                    "S": {"type": "string", "nullable": True},
                    "Holder": {
                        "type": "object",
                        "properties": {
                            "xs": {"type": "array", "uniqueItems": True, "items": {"$ref": "#/components/schemas/X"}},
                            "ss": {"type": "array", "uniqueItems": True, "items": {"$ref": "#/components/schemas/S"}},
                        },
                    },
                }
            },
        }),
        encoding="utf-8",
    )
    run_main_and_assert(
        input_path=input_file,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--use-type-alias", "--use-unique-items-as-set", "--disable-timestamp", "--formatters", "builtin"],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="unique_items_nullable_alias_items",
        model_name="Holder",
        valid_json='{"xs": [null, null], "ss": ["a", "a"]}',
        invalid_json='{"ss": [1]}',
        expected_error_type="string_type",
        expected_repr="Holder(xs={None}, ss={'a'})",
    )


@pytest.mark.cli_doc(
    options=["--field-constraints"],
    option_description="""Generate Field() with validation constraints from schema.

The `--field-constraints` flag generates Pydantic Field() definitions with
validation constraints (min/max length, pattern, etc.) from the schema.""",
    input_schema="openapi/api_constrained.yaml",
    cli_args=["--field-constraints"],
    model_outputs={
        "pydantic_v2": "main/openapi/main_openapi/main_with_field_constraints[pydantic_v2.BaseModel-args0].py",
    },
    primary=True,
)
def test_main_field_constraints_model_outputs(output_file: Path) -> None:
    """Generate Field() with validation constraints from schema.

    The `--field-constraints` flag generates Pydantic Field() definitions with
    validation constraints (min/max length, pattern, etc.) from the schema.
    """
    with pytest.warns(UserWarning, match=r"fields holding AnyUrl are written without min_length; Api\.apiUrl "):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api_constrained.yaml",
            output_path=output_file,
            input_file_type=None,
            extra_args=["--field-constraints"],
        )


def test_main_without_field_constraints(output_file: Path) -> None:
    """Test OpenAPI generation without field constraints."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api_constrained.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.parametrize(
    ("output_model"),
    [
        pytest.param(
            "msgspec.Struct",
            marks=LEGACY_BLACK_SKIP,
        ),
    ],
)
@pytest.mark.cli_doc(
    options=["--aliases"],
    option_description="""Apply custom field and class name aliases via inline JSON or a JSON file path.

The `--aliases` option allows renaming fields and classes via an inline JSON object or JSON mapping file,
providing fine-grained control over generated names independent of schema definitions.""",
    input_schema="openapi/api.yaml",
    cli_args=["--aliases", "openapi/aliases.json", "--target-python-version", "3.10"],
    model_outputs={
        "msgspec": "openapi/main_openapi/main_with_aliases[msgspec.Struct].py",
    },
    primary=True,
)
def test_main_with_aliases(output_model: str, output_file: Path) -> None:
    """Apply custom field and class name aliases via inline JSON or a JSON file path.

    The `--aliases` option allows renaming fields and classes via an inline JSON object or JSON mapping file,
    providing fine-grained control over generated names independent of schema definitions.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=[
            "--aliases",
            str(OPEN_API_DATA_PATH / "aliases.json"),
            "--target-python-version",
            "3.10",
            "--output-model-type",
            output_model,
        ],
    )


def test_main_multiple_aliases_parameters_pydantic_v2(output_file: Path) -> None:
    """Test OpenAPI with multiple aliases for parameters using Pydantic v2 AliasChoices."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "multiple_aliases_parameters.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--aliases",
            str(DATA_PATH / "aliases" / "multiple_aliases_parameters.json"),
            "--openapi-scopes",
            "paths",
            "schemas",
            "parameters",
            "--use-operation-id-as-name",
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


def test_main_openapi_serialization_aliases_parameters_pydantic_v2(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "serialization_aliases_parameters.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--serialization-aliases",
            str(DATA_PATH / "aliases" / "serialization_aliases_parameters.json"),
            "--openapi-scopes",
            "paths",
            "parameters",
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


def test_main_openapi_parameter_content(output_file: Path) -> None:
    """Test OpenAPI parameters defined with content media types."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "parameter_content.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "paths",
            "parameters",
        ],
    )


def test_main_with_bad_aliases(output_file: Path) -> None:
    """Test OpenAPI generation with invalid aliases file."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        expected_exit=Exit.ERROR,
        extra_args=["--aliases", str(OPEN_API_DATA_PATH / "not.json")],
    )


def test_main_with_more_bad_aliases(output_file: Path) -> None:
    """Test OpenAPI generation with malformed aliases file."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        expected_exit=Exit.ERROR,
        extra_args=["--aliases", str(OPEN_API_DATA_PATH / "list.json")],
    )


def test_main_with_bad_extra_data(output_file: Path) -> None:
    """Test OpenAPI generation with invalid extra template data file."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        expected_exit=Exit.ERROR,
        extra_args=["--extra-template-data", str(OPEN_API_DATA_PATH / "not.json")],
    )


@pytest.mark.benchmark
def test_main_with_snake_case_field(output_file: Path) -> None:
    """Test OpenAPI generation with snake case field naming."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--snake-case-field"],
    )


@pytest.mark.benchmark
@pytest.mark.cli_doc(
    options=["--strip-default-none"],
    option_description="""Remove fields with None as default value from generated models.

The `--strip-default-none` option removes fields that have None as their default value from the
generated models. This results in cleaner model definitions by excluding optional fields that
default to None.

The option has no effect on `msgspec.Struct` output. A Struct defaults an omitted field to `UNSET`,
not `None`, so there is no `None` default to strip. Only a field that `nullable: true` makes nullable
under `--strict-nullable` defaults to `None`, and that default stays, as the field's type admits None.""",
    input_schema="openapi/api.yaml",
    cli_args=["--strip-default-none"],
    golden_output="openapi/main_openapi/main_with_strip_default_none.py",
)
def test_main_with_strip_default_none(output_file: Path) -> None:
    """Remove fields with None as default value from generated models.

    The `--strip-default-none` option removes fields that have None as their default value from the
    generated models. This results in cleaner model definitions by excluding optional fields that
    default to None.

    The option has no effect on `msgspec.Struct` output. A Struct defaults an omitted field to `UNSET`,
    not `None`, so there is no `None` default to strip. Only a field that `nullable: true` makes nullable
    under `--strict-nullable` defaults to `None`, and that default stays, as the field's type admits None.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--strip-default-none"],
    )


def test_main_openapi_pydantic_v2_strip_default_none_field_metadata(output_file: Path) -> None:
    """Test strip-default-none removes implicit None defaults from Field metadata."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "strip_default_none_pydantic_v2.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--strip-default-none", "--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.parametrize(
    ("output_model_type", "target_python_version"),
    [
        (
            "dataclasses.dataclass",
            "3.10",
        ),
        (
            "msgspec.Struct",
            "3.10",
        ),
    ],
    ids=["dataclass", "msgspec"],
)
def test_main_openapi_strip_default_none_semantic_default(
    output_model_type: str,
    target_python_version: str,
    output_file: Path,
) -> None:
    """Test strip-default-none treats only actual None defaults as None."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "strip_default_none_semantic.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--strip-default-none",
            "--output-model-type",
            output_model_type,
            "--target-python-version",
            target_python_version,
        ],
    )


@pytest.mark.parametrize("output_model_type", ["pydantic_v2.BaseModel", "pydantic_v2.dataclass"])
def test_main_openapi_strip_default_none_nullable_reference(output_model_type: str, output_file: Path) -> None:
    """Keep the None default of a field naming a nullable model only where the field writes no ``Field()``.

    ``Field()`` decides from the type's None as written before render preparation, which leaves out the None the
    nullable model gives: ``n_1`` and ``n2`` write ``Field()`` without it, while ``n`` keeps ``= None``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "strip_default_none_nullable_reference.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--strict-nullable",
            "--strip-default-none",
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
        ],
    )


@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param("pydantic_v2.dataclass", [], id="pydantic-dataclass"),
        pytest.param("pydantic_v2.dataclass", ["--keyword-only"], id="pydantic-dataclass-keyword-only"),
        pytest.param(
            "pydantic_v2.dataclass",
            ["--keyword-only", "--order-constructor-fields-by", "written-defaults"],
            id="pydantic-dataclass-keyword-only-written-defaults",
        ),
        pytest.param("pydantic_v2.dataclass", ["--use-annotated"], id="pydantic-dataclass-annotated"),
        pytest.param(
            "pydantic_v2.dataclass", ["--target-pydantic-version", "2.14"], id="pydantic-dataclass-target-2.14"
        ),
        pytest.param(
            "pydantic_v2.dataclass",
            ["--type-overrides", '{"Nullable": "decimal.Decimal"}'],
            id="pydantic-dataclass-model-type-override",
        ),
        pytest.param(
            "pydantic_v2.dataclass",
            ["--type-overrides", '{"M.n": "decimal.Decimal"}'],
            id="pydantic-dataclass-field-type-override",
        ),
        pytest.param("msgspec.Struct", ["--order-constructor-fields-by", "written-defaults"], id="msgspec"),
        pytest.param(
            "msgspec.Struct",
            ["--keyword-only", "--order-constructor-fields-by", "written-defaults"],
            id="msgspec-keyword-only",
        ),
        pytest.param("msgspec.Struct", [], id="msgspec-schema-place"),
        pytest.param("msgspec.Struct", ["--keyword-only"], id="msgspec-keyword-only-schema-place"),
        pytest.param("dataclasses.dataclass", [], id="dataclass"),
    ],
)
@pytest.mark.cli_doc(
    options=["--order-constructor-fields-by"],
    option_description="""Order the fields of msgspec.Struct and Pydantic dataclass models by the defaults they write.

The `--order-constructor-fields-by written-defaults` value changes `msgspec.Struct` and `pydantic_v2.dataclass`
output under `--strip-default-none`, and under `--use-default-factory-for-optional-nested-models --strip-default-none`
the order of dataclass and Pydantic dataclass fields beside nested models whose default factory a reference cycle
drops; other runs ignore it.

A Struct writes a default for every optional field: `UNSET`, or `None` when the type admits None, even where
`--strip-default-none` strips the field's `None` default, and a Pydantic dataclass writes `None` for a type that
admits None. Without the value such a field keeps its place among the fields without a default, as in earlier
releases: it is keyword-only after an inherited default, a required field that redeclares it inherits its `None`,
and the fields are reordered or made keyword-only only when a required field would then follow a default (which the
class rejects at import). With the value every optional field of a Struct goes after the required fields, in schema
order, which changes the order of the constructor's positional arguments; such a field stays positional after an
inherited default (for a Pydantic dataclass together with `final-names`), and a required Pydantic dataclass field
that redeclares it is written `Field(...)` (a Struct writes the bare annotation).""",
    input_schema="openapi/strip_default_none_constructor_order.yaml",
    cli_args=[
        "--output-model-type",
        "msgspec.Struct",
        "--strip-default-none",
        "--target-python-version",
        "3.10",
        "--order-constructor-fields-by",
        "written-defaults",
    ],
    golden_output="main/openapi/main_openapi/strip_default_none_constructor_order[msgspec].py",
    comparison_output="main/openapi/main_openapi/strip_default_none_constructor_order[msgspec-schema-place].py",
)
def test_main_openapi_strip_default_none_constructor_order(
    output_model_type: str, extra_args: list[str], output_file: Path
) -> None:
    """Order constructor fields by the defaults the class body writes under --strip-default-none.

    A Pydantic dataclass keeps ``= None`` where the rendered type admits None: an ``anyOf`` null branch,
    ``type: [..., "null"]``, a nullable model it names (defined before or after it) or a union member naming one.
    Such a field follows the fields without a default and precedes the other defaults, whatever the null spelling;
    a keyword-only model keeps it among the fields without a default. After an inherited default it is keyword-only,
    as it takes its place as a field without a default, and a required field that redeclares an inherited one
    inherits that ``None`` default, as in earlier releases, and is assigned ``Field(...)`` under
    --order-constructor-fields-by written-defaults so that the inherited ``None`` does not become its default.
    Pydantic 2.14 targets put a required aliased ``Field(...)`` field before it. msgspec.Struct writes every default;
    --order-constructor-fields-by written-defaults puts its optional fields after the required ones, and without it a
    stripped field keeps its schema place unless a required field would follow it.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "strip_default_none_constructor_order.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--strip-default-none",
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
            *extra_args,
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "input_name",
    [
        pytest.param("allof_required_inherited_dataclass_metadata.yaml", id="inherited-factory"),
        pytest.param("allof_required_inherited_model_references.yaml", id="inherited-field-call"),
    ],
)
def test_main_openapi_strip_default_none_inherited_field_call(input_name: str, output_file: Path) -> None:
    """Assign ``Field(...)`` to a required Pydantic dataclass field that redeclares an inherited field call.

    Under --strip-default-none a base field written as a call, ``Field(default_factory=list)`` or
    ``Field(kw_only=True)``, takes its place in the constructor, so the redeclaring field is required as in 0.86.0
    instead of inheriting the call; only a stripped ``None`` written as ``= None`` is inherited.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_name,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.dataclass",
            "--strip-default-none",
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("extra_args", "warning"),
    [
        pytest.param(
            ["--strip-default-none", "--type-overrides", '{"TwoKept.n2": "decimal.Decimal"}'],
            None,
            id="strip-default-none-field-type-override",
        ),
        pytest.param(
            ["--field-constraints", "--type-overrides", '{"Constrained.n": "builtins.str"}'],
            r"Pydantic does not take ge on str",
            id="field-constraints-field-type-override",
        ),
        pytest.param(
            ["--strip-default-none", "--field-constraints", "--type-overrides", '{"Constrained.n": "builtins.str"}'],
            r"Pydantic does not take ge on str",
            id="strip-default-none-field-constraints-field-type-override",
        ),
        pytest.param(
            ["--type-overrides", '{"Gain.g": "decimal.Decimal"}'], None, id="field-type-override-gains-field-argument"
        ),
        pytest.param(
            ["--field-constraints", "--type-overrides", '{"Gain.g": "decimal.Decimal"}'],
            None,
            id="field-constraints-field-type-override-gains-field-argument",
        ),
        pytest.param(["--type-overrides", '{"Base": "decimal.Decimal"}'], None, id="base-class-type-override"),
    ],
)
def test_main_openapi_type_overrides_constructor_order(
    extra_args: list[str], warning: str | None, output_file: Path
) -> None:
    """Order Pydantic dataclass fields by the field types and ``Field()`` arguments left by --type-overrides.

    An override that replaces the type of the second of two kept ``None`` defaults under --strip-default-none
    leaves it without a default, so it precedes the first. An override that drops the only ``Field()`` constraint
    of a required field under --field-constraints leaves it without an assignment, so it precedes the default.
    An override to a type that takes a number constraint the declared array type left out gives the required field
    a ``Field(..., ge=...)``, so it follows the required field without an assignment. A base class that an override
    replaces stays the generated model for ordering, so a subclass field without a default after an inherited
    default stays keyword-only.
    """
    with pytest.warns(UserWarning, match=warning) if warning else contextlib.nullcontext():
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "type_overrides_constructor_order.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "pydantic_v2.dataclass",
                "--target-python-version",
                "3.10",
                "--formatters",
                "builtin",
                *extra_args,
            ],
            force_exec_validation=True,
        )


_TYPE_OVERRIDES_CONSTRUCTOR_ORDER_MODULES = [
    pytest.param(["--type-overrides", '{"Gain.g": "decimal.Decimal"}'], id="base-override-gains-field-argument"),
    pytest.param(
        ["--strip-default-none", "--type-overrides", '{"Child.n": "decimal.Decimal", "Base.b": "decimal.Decimal"}'],
        id="base-override-drops-inherited-default",
    ),
]


@pytest.mark.parametrize("extra_args", _TYPE_OVERRIDES_CONSTRUCTOR_ORDER_MODULES)
def test_main_openapi_type_overrides_constructor_order_modules(extra_args: list[str], output_dir: Path) -> None:
    """Order a subclass by the fields its base has after the base's own module applied --type-overrides.

    The base lives in a module processed after the subclass's. A field-type override that gives the base's required
    field a ``Field()`` argument makes the subclass's required field keyword-only, so the package imports; an override
    that removes the inherited default leaves the subclass's fields positional.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_overrides_constructor_order_modules.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.dataclass",
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            "--order-constructor-fields-by",
            "final-names",
            *extra_args,
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize("extra_args", _TYPE_OVERRIDES_CONSTRUCTOR_ORDER_MODULES)
def test_main_openapi_type_overrides_constructor_order_modules_default(extra_args: list[str], output_dir: Path) -> None:
    """Order a subclass while the modules are processed: the base's own module has not applied --type-overrides yet.

    The ordering then counts the ``None`` default that ``--strip-default-none`` may keep as no default, so the
    subclass's fields stay positional, as with ``--order-constructor-fields-by final-names``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_overrides_constructor_order_modules.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.dataclass",
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            *extra_args,
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "output_model_type",
    [
        pytest.param(DataModelType.PydanticV2Dataclass, id="pydantic-dataclass"),
        pytest.param(DataModelType.DataclassesDataclass, id="dataclass"),
    ],
)
def test_main_openapi_type_overrides_constructor_order_deep_base(
    output_model_type: DataModelType, output_file: Path
) -> None:
    """Order a model by the generated base that --type-overrides replaced two levels above it.

    ``Base`` is replaced by another class, yet the fields it generated still decide the order of ``Child``, whose
    required field stays keyword-only after the default of ``Base`` as it is in ``Mid``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_overrides_constructor_order_deep_base.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type.value,
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            "--type-overrides",
            '{"Base": "decimal.Decimal"}',
        ],
        force_exec_validation=True,
    )


def test_disable_timestamp(output_file: Path) -> None:
    """Test OpenAPI generation with timestamp disabled."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--disable-timestamp"],
    )


@pytest.mark.cli_doc(
    options=["--enable-version-header"],
    option_description="""Include tool version information in file header.

The `--enable-version-header` flag configures the code generation behavior.""",
    input_schema="openapi/api.yaml",
    cli_args=["--enable-version-header"],
    golden_output="openapi/main_openapi/enable_version_header.py",
)
def test_enable_version_header(output_file: Path) -> None:
    """Include tool version information in file header.

    The `--enable-version-header` flag configures the code generation behavior.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--enable-version-header"],
        transform=lambda s: s.replace(f"#   version:   {get_version()}", "#   version:   0.0.0"),
    )


@pytest.mark.cli_doc(
    options=["--enable-command-header"],
    option_description="""Include command-line options in file header for reproducibility.

The `--enable-command-header` flag adds the full command-line used to generate
the file to the header, making it easy to reproduce the generation. `--http-headers` and `--http-query-parameters`
values are shown as `<redacted>`, and `--url` like the `filename` line without its userinfo, query or fragment.""",
    input_schema="openapi/api.yaml",
    cli_args=["--enable-command-header"],
    golden_output="openapi/main_openapi/enable_command_header.py",
)
def test_enable_command_header(output_file: Path) -> None:
    """Include command-line options in file header for reproducibility.

    The `--enable-command-header` flag adds the full command-line used to generate
    the file to the header, making it easy to reproduce the generation.
    """

    def normalize_command(s: str) -> str:
        # Replace the actual command line with a placeholder for consistent testing
        return re.sub(r"#   command:   datamodel-codegen .*", "#   command:   datamodel-codegen [COMMAND]", s)

    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--enable-command-header"],
        transform=normalize_command,
    )


@pytest.mark.parametrize(
    ("header_args", "expected_visible"),
    [
        (["--http-headers", "Authorization: Bearer secret-token"], None),
        (["--http-headers=Authorization: Bearer secret-token"], None),
        (["--http-headers", "Authorization: Bearer secret-token", "--encoding", "utf-8"], "utf-8"),
        (["--http-query-parameters", "api_key=secret-token"], None),
        (["--http-query-parameters=api_key=secret-token"], None),
    ],
)
def test_enable_command_header_redacts_http_headers(
    output_file: Path, header_args: list[str], expected_visible: str | None
) -> None:
    """Redact sensitive HTTP headers from reproducibility command headers."""

    def normalize_command(s: str) -> str:
        return re.sub(r"#   command:   datamodel-codegen .*", "#   command:   datamodel-codegen [COMMAND]", s)

    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--enable-command-header", *header_args],
        transform=normalize_command,
    )
    content = output_file.read_text(encoding="utf-8")
    command_line = next(line for line in content.splitlines() if line.startswith("#   command:"))
    following_option_preserved = expected_visible is None or expected_visible in command_line
    assert_output(
        "\n".join([
            f"redacted={'yes' if '<redacted>' in command_line else 'no'}",
            f"secret_absent={'yes' if 'secret-token' not in command_line else 'no'}",
            f"following_option_preserved={'yes' if following_option_preserved else 'no'}",
        ])
        + "\n",
        name="enable_command_header_redacts_http_headers",
    )


@pytest.mark.cli_doc(
    options=["--allow-population-by-field-name"],
    option_description="""Allow Pydantic model population by field name (not just alias).

The `--allow-population-by-field-name` flag configures the code generation behavior.""",
    input_schema="openapi/api.yaml",
    cli_args=["--allow-population-by-field-name"],
    model_outputs={
        "pydantic_v2": "openapi/main_openapi/allow_population_by_field_name.py",
    },
)
def test_allow_population_by_field_name(output_file: Path) -> None:
    """Allow Pydantic model population by field name (not just alias).

    The `--allow-population-by-field-name` flag configures the code generation behavior.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--allow-population-by-field-name", "--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.cli_doc(
    options=["--allow-extra-fields"],
    option_description="""Allow extra fields in generated Pydantic models (extra='allow').

The `--allow-extra-fields` flag configures the code generation behavior.""",
    input_schema="openapi/api.yaml",
    cli_args=["--allow-extra-fields"],
    model_outputs={
        "pydantic_v2": "openapi/main_openapi/allow_extra_fields.py",
    },
)
def test_allow_extra_fields(output_file: Path) -> None:
    """Allow extra fields in generated Pydantic models (extra='allow').

    The `--allow-extra-fields` flag configures the code generation behavior.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--allow-extra-fields", "--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.cli_doc(
    options=["--enable-faux-immutability"],
    option_description="""Enable faux immutability in Pydantic models (frozen=True).

The `--enable-faux-immutability` flag configures the code generation behavior.""",
    input_schema="openapi/api.yaml",
    cli_args=["--enable-faux-immutability"],
    model_outputs={
        "pydantic_v2": "openapi/main_openapi/enable_faux_immutability.py",
    },
)
def test_enable_faux_immutability(output_file: Path) -> None:
    """Enable faux immutability in Pydantic models (frozen=True).

    The `--enable-faux-immutability` flag configures the code generation behavior.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--enable-faux-immutability", "--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.benchmark
def test_use_default(output_file: Path) -> None:
    """Test OpenAPI generation with use default option."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--use-default"],
    )


@pytest.mark.cli_doc(
    options=["--force-optional"],
    option_description="""Force all fields to be Optional regardless of required status.

The `--force-optional` flag configures the code generation behavior.""",
    input_schema="openapi/api.yaml",
    cli_args=["--force-optional"],
    golden_output="openapi/main_openapi/force_optional.py",
)
@pytest.mark.benchmark
def test_force_optional(output_file: Path) -> None:
    """Force all fields to be Optional regardless of required status.

    The `--force-optional` flag configures the code generation behavior.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--force-optional"],
    )


def test_main_with_exclusive(output_file: Path) -> None:
    """Test OpenAPI generation with exclusive keywords."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "exclusive.yaml",
        output_path=output_file,
        input_file_type=None,
    )


def test_main_subclass_enum(output_file: Path) -> None:
    """Test OpenAPI generation with subclass enum."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "subclass_enum.json",
        output_path=output_file,
        input_file_type=None,
    )


@pytest.mark.skipif(
    black.__version__.split(".")[0] == "22",
    reason="Installed black doesn't support the old style",
)
def test_main_specialized_enum(output_file: Path) -> None:
    """Test OpenAPI generation with specialized enum."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "subclass_enum.json",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--target-python-version", "3.11"],
    )


@pytest.mark.skipif(
    black.__version__.split(".")[0] == "22",
    reason="Installed black doesn't support the old style",
)
@pytest.mark.cli_doc(
    options=["--no-use-specialized-enum"],
    option_description="""Disable specialized Enum classes for Python 3.11+ code generation.

The `--no-use-specialized-enum` flag prevents the generator from using
specialized Enum classes (StrEnum, IntEnum) when generating code for
Python 3.11+, falling back to standard Enum classes instead.""",
    input_schema="openapi/subclass_enum.json",
    cli_args=["--target-python-version", "3.11", "--no-use-specialized-enum"],
    golden_output="openapi/subclass_enum.py",
    related_options=["--use-specialized-enum", "--target-python-version"],
)
def test_main_specialized_enums_disabled(output_file: Path) -> None:
    """Disable specialized Enum classes for Python 3.11+ code generation.

    The `--no-use-specialized-enum` flag prevents the generator from using
    specialized Enum classes (StrEnum, IntEnum) when generating code for
    Python 3.11+, falling back to standard Enum classes instead.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "subclass_enum.json",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--target-python-version", "3.11", "--no-use-specialized-enum"],
    )


def test_main_use_standard_collections(output_dir: Path) -> None:
    """Test OpenAPI generation with standard collections."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "modular.yaml",
            output_path=output_dir,
            extra_args=["--use-standard-collections"],
        )


@needs("black-before-24")
def test_main_use_generic_container_types(output_dir: Path) -> None:
    """Test OpenAPI generation with generic container types."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "modular.yaml",
            output_path=output_dir,
            extra_args=["--use-generic-container-types"],
        )


@needs("black-before-24")
@pytest.mark.benchmark
def test_main_use_generic_container_types_standard_collections(
    output_dir: Path,
) -> None:
    """Test OpenAPI generation with generic container types and standard collections."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "modular.yaml",
            output_path=output_dir,
            extra_args=["--use-generic-container-types", "--use-standard-collections"],
        )


def test_main_original_field_name_delimiter_without_snake_case_field(
    capsys: pytest.CaptureFixture, output_file: Path
) -> None:
    """Test OpenAPI generation with original field name delimiter error."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "modular.yaml",
        output_path=output_file,
        input_file_type=None,
        expected_exit=Exit.ERROR,
        extra_args=["--original-field-name-delimiter", "-"],
        capsys=capsys,
        expected_stderr_contains="`--original-field-name-delimiter` can not be used without `--snake-case-field`.",
    )


@pytest.mark.parametrize(
    ("output_model", "date_type"),
    [
        ("pydantic_v2.BaseModel", "AwareDatetime"),
        ("pydantic_v2.BaseModel", "datetime"),
        ("pydantic_v2.BaseModel", "PastDatetime"),
        ("pydantic_v2.BaseModel", "FutureDatetime"),
        ("dataclasses.dataclass", "datetime"),
        ("msgspec.Struct", "datetime"),
    ],
)
@pytest.mark.cli_doc(
    options=["--output-datetime-class"],
    option_description="""Specify datetime class type for date-time schema fields.

The `--output-datetime-class` flag controls which datetime type to use for fields
with date-time format. Options include 'AwareDatetime' for timezone-aware datetimes
or 'datetime' for standard Python datetime objects.""",
    input_schema="openapi/datetime.yaml",
    cli_args=["--output-datetime-class", "AwareDatetime"],
    golden_output="openapi/datetime_pydantic_v2.py",
)
def test_main_openapi_aware_datetime(output_model: str, date_type: str, output_file: Path) -> None:
    """Specify datetime class type for date-time schema fields.

    The `--output-datetime-class` flag controls which datetime type to use for fields
    with date-time format. Options include 'AwareDatetime' for timezone-aware datetimes
    or 'datetime' for standard Python datetime objects.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "datetime.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-datetime-class", date_type, "--output-model-type", output_model],
    )


def test_main_openapi_datetime(output_file: Path) -> None:
    """Test OpenAPI generation with datetime types."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "datetime.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.parametrize(
    ("date_class"),
    [
        ("PastDate"),
        ("FutureDate"),
    ],
)
@pytest.mark.cli_doc(
    options=["--output-date-class"],
    option_description="""Specify date class type for date schema fields.

The `--output-date-class` flag controls which date type to use for fields
with date format. Options include 'PastDate' for past dates only
or 'FutureDate' for future dates only. This is a Pydantic v2 only feature.""",
    input_schema="openapi/date_class.yaml",
    cli_args=["--output-date-class", "PastDate"],
    golden_output="openapi/main_openapi/date_class[PastDate].py",
)
@freeze_time(TIMESTAMP)
def test_main_openapi_date_class(date_class: str, output_file: Path) -> None:
    """Specify date class type for date schema fields.

    The `--output-date-class` flag controls which date type to use for fields
    with date format. Options include 'PastDate' for past dates only
    or 'FutureDate' for future dates only. This is a Pydantic v2 only feature.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "date_class.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-date-class", date_class, "--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.parametrize(
    ("input_name", "extra_args"),
    [
        pytest.param("no_components.yaml", [], id="default"),
        pytest.param("no_components.yaml", ["--treat-dot-as-module"], id="treat-dot-as-module"),
        pytest.param("paths_external_ref", ["--treat-dot-as-module"], id="treat-dot-as-module-directory"),
    ],
)
def test_main_models_not_found(
    capsys: pytest.CaptureFixture, output_file: Path, input_name: str, extra_args: list[str]
) -> None:
    """Test OpenAPI generation with models not found error.

    ``--treat-dot-as-module`` has no package to write either, and fails the same way (#6087).
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_name,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=extra_args,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Models not found in the input data",
    )


@pytest.mark.cli_doc(
    options=["--enum-field-as-literal"],
    option_description="""Convert single-member enums to Literal types in OpenAPI schemas.

The `--enum-field-as-literal one` flag converts enums with a single member
to Literal type annotations while keeping multi-member enums as Enum classes.""",
    input_schema="openapi/enum_models.yaml",
    cli_args=["--enum-field-as-literal", "one"],
    golden_output="openapi/main_openapi/enum_models_as_literal_one.py",
)
def test_main_openapi_enum_models_as_literal_one(min_version: str, output_file: Path) -> None:
    """Convert single-member enums to Literal types in OpenAPI schemas.

    The `--enum-field-as-literal one` flag converts enums with a single member
    to Literal type annotations while keeping multi-member enums as Enum classes.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "enum_models.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--enum-field-as-literal", "one", "--target-python-version", min_version],
    )


@pytest.mark.parametrize(
    ("input_path", "extra_args"),
    [
        pytest.param("single_value_enum_as_const/api.yaml", ["--use-single-value-enum-as-const"], id="enum"),
        pytest.param("single_value_enum_as_const/written_as_const/api.yaml", [], id="written-as-const"),
    ],
)
@pytest.mark.parametrize(
    ("scopes"),
    [
        pytest.param(["schemas", "paths", "parameters"], id="schemas-paths-parameters"),
        pytest.param(["api"], id="api"),
    ],
)
def test_main_openapi_single_value_enum_as_const(
    input_path: str, extra_args: list[str], scopes: list[str], output_file: Path
) -> None:
    """Read the single-value enums of schemas, headers, webhooks and callbacks as the const they equal.

    Entries named like keywords, such as the default response, a header named server or a webhook named default,
    are read as entries, while server variables, link parameters and a header kept under an extension key of a
    referenced document stay as written.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_path,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--openapi-scopes",
            *scopes,
            *extra_args,
        ],
    )


@pytest.mark.parametrize(
    ("input_path", "output_model", "extra_args"),
    [
        pytest.param(
            "single_value_enum_as_const/null_branch.yaml",
            "pydantic_v2.BaseModel",
            ["--use-single-value-enum-as-const"],
            id="enum",
        ),
        pytest.param(
            "single_value_enum_as_const/null_branch.yaml",
            "pydantic_v2.BaseModel",
            ["--use-single-value-enum-as-const", "--enum-field-as-literal", "one"],
            id="enum-literal-one",
        ),
        pytest.param(
            "single_value_enum_as_const/written_as_const/null_branch.yaml",
            "pydantic_v2.BaseModel",
            ["--use-single-value-enum-as-const"],
            id="written-as-const",
        ),
        pytest.param(
            "single_value_enum_as_const/null_branch.yaml",
            "pydantic_v2.BaseModel",
            ["--enum-field-as-literal", "one"],
            id="without-option-literal-one",
        ),
        pytest.param(
            "single_value_enum_as_const/written_as_const/null_branch.yaml",
            "pydantic_v2.BaseModel",
            [],
            id="written-as-const-without-option",
        ),
        pytest.param(
            "single_value_enum_as_const/null_branch.yaml",
            "msgspec.Struct",
            ["--use-single-value-enum-as-const"],
            id="msgspec",
        ),
        pytest.param(
            "single_value_enum_as_const/extension_keys.yaml",
            "pydantic_v2.BaseModel",
            ["--use-single-value-enum-as-const"],
            id="extension-keys",
        ),
        pytest.param(
            "single_value_enum_as_const/extension_keys.yaml",
            "pydantic_v2.BaseModel",
            [],
            id="extension-keys-without-option",
        ),
        pytest.param(
            "single_value_enum_as_const/paths_scope.yaml",
            "pydantic_v2.BaseModel",
            ["--use-single-value-enum-as-const", "--openapi-scopes", "schemas", "paths"],
            id="paths-scope",
        ),
        pytest.param(
            "single_value_enum_as_const/paths_scope.yaml",
            "pydantic_v2.BaseModel",
            ["--openapi-scopes", "schemas", "paths"],
            id="paths-scope-without-option",
        ),
        pytest.param(
            "single_value_enum_as_const/paths_scope.yaml",
            "msgspec.Struct",
            ["--use-single-value-enum-as-const", "--openapi-scopes", "schemas", "paths"],
            id="paths-scope-msgspec",
        ),
    ],
)
def test_main_openapi_single_value_enum_as_const_null_branch(
    input_path: str, output_model: str, extra_args: list[str], output_file: Path
) -> None:
    """Type one value beside a null branch as Literal[...] | None under --use-single-value-enum-as-const.

    Without the option, const branches beside a null branch still merge into an Enum and a root model, as they do
    under an extension key, which the option reads as written, while a property, path or parameter named like a
    keyword or an extension is read.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_path,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", output_model, "--formatters", "builtin", *extra_args],
    )


@pytest.mark.parametrize(
    ("input_name", "output_model", "extra_args"),
    [
        pytest.param("nullable", "pydantic_v2.BaseModel", [], id="pydantic-v2"),
        pytest.param("nullable", "pydantic_v2.BaseModel", ["--strict-nullable"], id="strict-nullable"),
        pytest.param(
            "nullable",
            "pydantic_v2.BaseModel",
            ["--use-missing-sentinel"],
            id="missing-sentinel",
            marks=EXPERIMENTAL_MISSING_IMPORT_WARNING,
        ),
        pytest.param("nullable", "msgspec.Struct", ["--strict-nullable"], id="msgspec-strict-nullable"),
        pytest.param("nullable_branches", "pydantic_v2.BaseModel", [], id="branches"),
    ],
)
@pytest.mark.parametrize("option_args", [["--use-single-value-enum-as-const"], []], ids=["option", "without-option"])
def test_main_openapi_single_value_enum_as_const_nullable(
    input_name: str, output_model: str, extra_args: list[str], option_args: list[str], output_file: Path
) -> None:
    """Read a one-value enum with nullable true as written under --use-single-value-enum-as-const.

    Such a schema gets the models it gets without the option, also as a $ref target, an array item or a branch
    beside a null branch. Beside such a oneOf/anyOf branch, the branches the option reads as const are typed as
    written instead of merging, while an enum of null with nullable true is read as const and merges.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "single_value_enum_as_const" / f"{input_name}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", output_model, "--formatters", "builtin", *extra_args, *option_args],
    )


@pytest.mark.parametrize(
    ("input_path", "output_model", "extra_args"),
    [
        pytest.param(
            "single_value_enum_as_const/mixed_types.yaml",
            "pydantic_v2.BaseModel",
            ["--use-single-value-enum-as-const"],
            id="enum",
        ),
        pytest.param(
            "single_value_enum_as_const/mixed_types.yaml",
            "pydantic_v2.BaseModel",
            ["--use-single-value-enum-as-const", "--enum-field-as-literal", "one"],
            id="enum-literal-one",
        ),
        pytest.param(
            "single_value_enum_as_const/written_as_const/mixed_types.yaml",
            "pydantic_v2.BaseModel",
            ["--use-single-value-enum-as-const"],
            id="written-as-const",
        ),
        pytest.param(
            "single_value_enum_as_const/written_as_const/mixed_types.yaml",
            "pydantic_v2.BaseModel",
            [],
            id="written-as-const-without-option",
        ),
        pytest.param(
            "single_value_enum_as_const/mixed_types.yaml",
            "msgspec.Struct",
            ["--use-single-value-enum-as-const"],
            id="msgspec",
        ),
    ],
)
def test_main_openapi_single_value_enum_as_const_mixed_types(
    input_path: str, output_model: str, extra_args: list[str], output_file: Path
) -> None:
    """Keep one-value branches of different JSON types apart under --use-single-value-enum-as-const.

    One Enum of str and int values cannot be decoded by msgspec, so each branch is typed as its const, while branches
    of one JSON type still merge. Without the option, const branches of different JSON types still merge.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_path,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", output_model, "--formatters", "builtin", *extra_args],
    )


@pytest.mark.cli_doc(
    options=["--use-one-literal-as-default"],
    option_description="""Use single literal value as default when enum has only one option.

The `--use-one-literal-as-default` flag configures the code generation behavior.""",
    input_schema="openapi/enum_models.yaml",
    cli_args=["--use-one-literal-as-default", "--enum-field-as-literal", "one"],
    golden_output="openapi/main_openapi/use_one_literal_as_default.py",
)
def test_main_openapi_use_one_literal_as_default(min_version: str, output_file: Path) -> None:
    """Use single literal value as default when enum has only one option.

    The `--use-one-literal-as-default` flag configures the code generation behavior.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "enum_models.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--enum-field-as-literal",
            "one",
            "--target-python-version",
            min_version,
            "--use-one-literal-as-default",
        ],
    )


def test_main_openapi_use_one_literal_as_default_keeps_nullable(output_file: Path) -> None:
    """A required one-value enum declared nullable takes its literal as default and keeps None."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "one_literal_as_default_nullable.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--enum-field-as-literal", "one", "--use-one-literal-as-default", "--strict-nullable"],
    )


@needs("black-before-24")
def test_main_openapi_enum_models_as_literal_all(min_version: str, output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "enum_models.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--enum-field-as-literal", "all", "--target-python-version", min_version],
    )


@needs("black-before-24")
def test_main_openapi_enum_models_as_literal(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "enum_models.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--enum-field-as-literal", "all", "--target-python-version", f"3.{MIN_VERSION}"],
    )


@pytest.mark.benchmark
def test_main_openapi_all_of_required(output_file: Path) -> None:
    """Test OpenAPI generation with allOf required fields."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


@pytest.mark.parametrize(
    ("output_model_type"),
    [
        pytest.param(DataModelType.PydanticV2BaseModel.value, id="pydantic-v2"),
        pytest.param(
            DataModelType.PydanticV2Dataclass.value,
            id="pydantic-v2-dataclass",
        ),
        pytest.param(DataModelType.DataclassesDataclass.value, id="dataclass"),
        pytest.param(DataModelType.TypingTypedDict.value, id="typed-dict"),
        pytest.param(DataModelType.MsgspecStruct.value, id="msgspec"),
    ],
)
def test_main_openapi_allof_scalar_roots(output_file: Path, output_model_type: str) -> None:
    """Generate the scalar root a schema, parameter or header allOf describes instead of an empty class."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_scalar_roots.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--openapi-scopes",
            "schemas",
            "api",
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--intersect-allof-keywords",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "output_model_type",
    [
        DataModelType.PydanticV2BaseModel.value,
        DataModelType.PydanticV2Dataclass.value,
        DataModelType.DataclassesDataclass.value,
        DataModelType.TypingTypedDict.value,
        DataModelType.MsgspecStruct.value,
    ],
)
def test_main_openapi_allof_scalar_roots_without_option(output_file: Path, output_model_type: str) -> None:
    """Write the empty class of an allOf scalar root without --intersect-allof-keywords, as 0.86.0 does."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_scalar_roots.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--openapi-scopes",
            "schemas",
            "api",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )


@pytest.mark.benchmark
def test_main_openapi_nullable(output_file: Path) -> None:
    """Test OpenAPI generation with nullable types."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


@EXPERIMENTAL_MISSING_IMPORT_WARNING
def test_main_openapi_use_missing_sentinel_nullable_keyword(output_file: Path) -> None:
    """Test --use-missing-sentinel preserves OpenAPI nullable keyword fields."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "missing_sentinel_nullable.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--use-missing-sentinel"],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="missing_sentinel_nullable",
        model_name="MissingSentinelNullable",
        valid_json='{"requiredNullable": null, "nullableUnrequired": null}',
        invalid_json='{"requiredNullable": {}}',
        expected_error_type="int_type",
        expected_attribute_path=("nullableUnrequired",),
    )


@pytest.mark.cli_doc(
    options=["--strict-nullable"],
    option_description="""Treat default field as a non-nullable field.

The `--strict-nullable` flag ensures that fields with default values are generated
with their exact schema type (non-nullable), rather than being made nullable.

This is particularly useful when combined with `--use-default` to generate models
where optional fields have defaults but cannot accept `None` values.""",
    input_schema="openapi/nullable.yaml",
    cli_args=["--strict-nullable"],
    golden_output="openapi/main_openapi/nullable_strict_nullable.py",
    related_options=["--use-default"],
)
def test_main_openapi_nullable_strict_nullable(output_file: Path) -> None:
    """Treat default field as a non-nullable field.

    The `--strict-nullable` flag ensures that fields with default values are generated
    with their exact schema type (non-nullable), rather than being made nullable.

    This is particularly useful when combined with `--use-default` to generate models
    where optional fields have defaults but cannot accept `None` values.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--strict-nullable"],
    )


@pytest.mark.parametrize(
    ("extra_args"),
    [
        pytest.param(
            ["--output-model-type", DataModelType.PydanticV2BaseModel.value],
            id="pydantic-v2",
        ),
        pytest.param(
            ["--output-model-type", DataModelType.PydanticV2Dataclass.value],
            id="pydantic-v2-dataclass",
        ),
        pytest.param(
            ["--output-model-type", DataModelType.DataclassesDataclass.value],
            id="dataclass",
        ),
        pytest.param(
            ["--output-model-type", DataModelType.TypingTypedDict.value],
            id="typed-dict",
        ),
        pytest.param(
            ["--output-model-type", DataModelType.MsgspecStruct.value],
            id="msgspec",
        ),
        pytest.param(
            ["--output-model-type", DataModelType.PydanticV2BaseModel.value, "--no-use-standard-collections"],
            id="no-use-standard-collections",
        ),
        pytest.param(
            ["--output-model-type", DataModelType.PydanticV2BaseModel.value, "--use-generic-container-types"],
            id="use-generic-container-types",
        ),
        pytest.param(
            ["--output-model-type", DataModelType.PydanticV2BaseModel.value, "--strict-nullable"],
            id="strict-nullable",
        ),
    ],
)
def test_main_openapi_nullable_map_value_types(output_file: Path, extra_args: list[str]) -> None:
    """Keep the additionalProperties value type of maps declared with an object and null type array."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_types.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *extra_args,
            "--openapi-scopes",
            "schemas",
            "api",
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("input_file"),
    [
        pytest.param("nullable_map_value_types.yaml", id="types"),
        pytest.param("nullable_map_value_parameter_nested.yaml", id="nested"),
        pytest.param("nullable_map_value_parameter_refs/api.yaml", id="refs"),
    ],
)
def test_main_openapi_nullable_map_value_types_parameters_scope(output_file: Path, input_file: str) -> None:
    """Load the components that parameters reference, also through nullable maps, with paths and parameters only."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_file,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--openapi-scopes",
            "paths",
            "parameters",
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "output_model_type",
    [
        pytest.param(DataModelType.PydanticV2BaseModel.value, id="pydantic-v2"),
        pytest.param(DataModelType.PydanticV2Dataclass.value, id="pydantic-v2-dataclass"),
        pytest.param(DataModelType.DataclassesDataclass.value, id="dataclass"),
        pytest.param(DataModelType.TypingTypedDict.value, id="typed-dict"),
        pytest.param(DataModelType.MsgspecStruct.value, id="msgspec"),
    ],
)
def test_main_openapi_nullable_map_value_names(output_dir: Path, output_model_type: str) -> None:
    """Keep the names of nullable maps and of later models, and name the map value models after them."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_names.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_nullable_map_value_layout_collapse_root_models(output_file: Path) -> None:
    """Write one file, as before typed values, when typing the values of collapsed dotted maps needs a module."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_layout.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--collapse-root-models",
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_nullable_map_value_layout_modules(output_dir: Path) -> None:
    """Write the modules written before typed values when typing the values of dotted maps needs another one."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_layout.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", ["--collapse-reuse-models"], id="collapse"),
        pytest.param("typing.TypedDict", [], id="typed-dict"),
    ],
)
def test_main_openapi_nullable_reuse_tree(output_dir: Path, output_model_type: str, extra_args: list[str]) -> None:
    """Keep a reference rejecting null as its schema does after tree-scope reuse merges its model into a nullable one.

    ``a.Person.place`` names the ``a.Place`` that rejects null, removed for the nullable ``b.Place`` of the shared
    module, so it rejects null; ``b.Person.place`` keeps its None.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_reuse_tree.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--strict-nullable",
            "--reuse-model",
            "--reuse-scope",
            "tree",
            *extra_args,
            "--disable-timestamp",
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        *(
            pytest.param(model_type, ["--reuse-model", "--collapse-reuse-models"], id=f"collapse-{model_type}")
            for model_type in (
                "pydantic_v2.BaseModel",
                "pydantic_v2.dataclass",
                "dataclasses.dataclass",
                "typing.TypedDict",
                "msgspec.Struct",
            )
        ),
        pytest.param("pydantic_v2.BaseModel", ["--use-title-as-name"], id="same-name"),
    ],
)
def test_main_openapi_nullable_reuse_collapse(output_file: Path, output_model_type: str, extra_args: list[str]) -> None:
    """Keep a reference rejecting null when its schema does, after its model is merged into an equal nullable one.

    ``work``, the items of ``works`` and ``second`` name ``Home`` and ``First`` and reject null, as in 0.83.0; ``shop``
    keeps the None of the nullable ``Shop`` merged into ``Office``. ``WorkVisit`` stays apart from ``HomeVisit``, as
    its ``address`` rejects null.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_reuse_collapse.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--strict-nullable",
            *extra_args,
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("reuse_args"),
    [
        pytest.param(["--reuse-model"], id="reuse-model"),
        pytest.param(
            ["--reuse-model", "--collapse-reuse-models"],
            id="collapse-reuse-models",
        ),
    ],
)
def test_main_openapi_nullable_map_value_reuse_model(output_file: Path, reuse_args: list[str]) -> None:
    """Reuse the model a map value duplicates, so models and nullable maps are reused as before typed values."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_reuse.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            *reuse_args,
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "reuse_args",
    [
        pytest.param(["--reuse-model"], id="reuse-model"),
        pytest.param(["--reuse-model", "--collapse-reuse-models"], id="collapse-reuse-models"),
    ],
)
def test_main_openapi_nullable_map_value_reuse_across_modules(output_dir: Path, reuse_args: list[str]) -> None:
    """Keep a map value that a module written earlier names, which a collapsed root model's field does."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_reuse_modules.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--collapse-root-models",
            *reuse_args,
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_nullable_map_value_import_cycle(output_dir: Path) -> None:
    """Keep each model in the module it had before typed values when a typed value would join an import cycle."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_cycle.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_nullable_map_value_import_cycle_warnings(output_dir: Path) -> None:
    """Warn once, although the values are parsed again untyped."""
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "nullable_map_value_cycle.yaml",
            output_path=output_dir,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                DataModelType.PydanticV2Dataclass.value,
                "--field-constraints",
                "--use-typed-nullable-map-values",
                "--disable-timestamp",
                "--formatters",
                "builtin",
            ],
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
    )


@pytest.mark.isolate_builtin_formatter_config
def test_main_openapi_nullable_map_value_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Print one module, as before typed values, when the stdout output folds invalid module names."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_stdout.yaml",
        output_path=None,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        stdout_suffix=".py",
        capsys=capsys,
    )


def test_main_openapi_nullable_map_value_recursive_collapse_root_models(output_file: Path) -> None:
    """Collapse a nullable map that only its typed values make recursive, as before typed values."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_recursive.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--collapse-root-models",
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_nullable_map_value_module_names(output_dir: Path) -> None:
    """Keep the names a module gives its maps and models when root models share them, naming map values after."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_module_names.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_nullable_map_value_read_write_models(output_file: Path) -> None:
    """Name the request and response models of a map value after those of the models named before it."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_read_write.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--read-only-write-only-model-type",
            "request-response",
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("model_name_map"),
    [
        pytest.param('{"Tags": "Label"}', id="schema-name"),
        pytest.param('{"Tags1": "Entry"}', id="value-name"),
    ],
)
def test_main_openapi_nullable_map_value_model_name_map(output_file: Path, model_name_map: str) -> None:
    """Rename by a model name the model that had it before typed values, and a map value by its final name."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_model_name_map.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--model-name-map",
            model_name_map,
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    (
        "input_path",
        "input_file_type",
        "model_name_map",
        "extra_args",
        "model_name",
        "valid_json",
        "invalid_json",
        "error_type",
    ),
    [
        pytest.param(
            OPEN_API_DATA_PATH / "model_name_map_numbered_variants.yaml",
            "openapi",
            '{"Shape1": "Circle"}',
            [],
            "Shape",
            '{"radius":1.5}',
            "[]",
            "model_type",
            id="first-variant",
        ),
        pytest.param(
            OPEN_API_DATA_PATH / "model_name_map_numbered_variants.yaml",
            "openapi",
            '{"Shape1": "Circle", "Shape2": "Rectangle"}',
            [],
            "Shape",
            '{"width":1.5}',
            "[]",
            "model_type",
            id="both-variants",
        ),
        pytest.param(
            OPEN_API_DATA_PATH / "model_name_map_same_name_documents" / "openapi.yaml",
            "openapi",
            '{"Pet": "Cat"}',
            [],
            "Holder",
            '{"first":{"first":"a"},"second":{"second":"b"}}',
            '{"first":{"first":1}}',
            "string_type",
            id="same-name-documents",
        ),
        pytest.param(
            OPEN_API_DATA_PATH / "model_name_map_same_name_documents" / "openapi.yaml",
            "openapi",
            '{"Pet": "Cat"}',
            ["--class-name-prefix", "P", "--class-name-affix-scope", "models"],
            "PHolder",
            '{"first":{"first":"a"},"second":{"second":"b"}}',
            '{"first":{"first":1}}',
            "string_type",
            id="same-name-documents-with-class-name-prefix",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "model_name_map_key_of_map_value.json",
            "jsonschema",
            '{"Tag1": "Y"}',
            ["--use-typed-nullable-map-values"],
            "Model",
            '{"a":{"tag":{"k":{"m":1}}}}',
            '{"a":{"tag":{"k":{"m":"z"}}}}',
            "int_parsing",
            id="map-value-takes-released-name",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "model_name_map_key_of_nested_titles.json",
            "jsonschema",
            '{"Pet": "Cat"}',
            ["--use-title-as-name"],
            "Root",
            '{"p1":{"pet":{"x":"a"}},"p2":{"pet":{"y":1}}}',
            '{"p2":{"pet":{"y":"z"}}}',
            "int_parsing",
            id="nested-models-of-one-title",
        ),
        pytest.param(
            OPEN_API_DATA_PATH / "model_name_map_same_name_documents" / "openapi.yaml",
            "openapi",
            '{"Pet": "Cat"}',
            ["--class-name-prefix", "P"],
            "PHolder",
            '{"first":{"first":"a"},"second":{"second":"b"}}',
            '{"first":{"first":1}}',
            "string_type",
            id="same-name-documents-with-class-name-prefix-of-all-names",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "model_name_map_value_is_a_key.json",
            "jsonschema",
            '{"Foo": "Bar", "Bar": "Baz"}',
            [],
            "Root",
            '{"foo":{"x":"a"},"bar":{"y":"b"}}',
            '{"bar":{"y":1}}',
            "string_type",
            id="value-is-another-key",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "naming_strategy" / "primary_first_multi_file" / "main.json",
            "jsonschema",
            '{"Target2": "Inline"}',
            ["--naming-strategy", "primary-first"],
            "Wrapper",
            '{"target":{"source":"inline"}}',
            '{"target":{"source":"main"}}',
            "literal_error",
            id="primary-first-late-rename-beside-a-renamed-model",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "naming_strategy" / "primary_first_multi_file" / "main.json",
            "jsonschema",
            '{"Target3": "Zz3"}',
            ["--naming-strategy", "primary-first"],
            "Zz3",
            '{"source":"external1"}',
            '{"source":"external2"}',
            "literal_error",
            id="primary-first-late-rename",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "model_name_map_duplicate_suffix" / "main.json",
            "jsonschema",
            '{"TagModel": "Second"}',
            ["--duplicate-name-suffix", '{"model": "Model"}'],
            "Model",
            '{"tag":{"second":"a"},"external":{"external":"b"}}',
            '{"external":{"external":1}}',
            "string_type",
            id="duplicate-name-suffix-in-module",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "model_name_map.json",
            "jsonschema",
            '{"#/definitions/Bar": "Foo", "Foo": "Qux"}',
            [],
            "Model",
            '{"related":{"foo":{"value":"a"}}}',
            '{"related":{"foo":{"value":1}}}',
            "string_type",
            id="path-key-needs-the-class-name-key",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "model_name_map_keys_as_written.json",
            "jsonschema",
            '{"#/definitions/Bar": "Foo", "Foo": "Qux", "Pet": "Cat"}',
            [],
            "Model",
            '{"foo":{"inline":1},"related":{"bar":true},"other":{"age":2}}',
            '{"other":{"age":"a"}}',
            "int_parsing",
            id="keys-as-written-beside-later-models-of-their-names",
        ),
        pytest.param(
            OPEN_API_DATA_PATH / "model_name_map_read_write_variant.yaml",
            "openapi",
            '{"PetRequest": "Note"}',
            ["--read-only-write-only-model-type", "request-response"],
            "PetRequest1",
            '{"name":"a","request":{"note":"b"}}',
            '{"request":{"note":1}}',
            "string_type",
            id="read-write-variant-beside-a-renamed-model",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "model_name_map_deleted_common_part.json",
            "jsonschema",
            '{"Pet1": "Animal"}',
            [],
            "Other",
            '{"pet":{"w":1}}',
            '{"pet":{"w":"a"}}',
            "int_parsing",
            id="name-of-a-deleted-common-part",
        ),
    ],
)
def test_main_openapi_model_name_map_key_of_numbered_name(
    output_file: Path,
    input_path: Path,
    input_file_type: str,
    model_name_map: str,
    extra_args: list[str],
    model_name: str,
    valid_json: str,
    invalid_json: str,
    error_type: str,
) -> None:
    """Rename by a class name key the model that has the name without the map; the others keep their names there.

    Where the run without the class name keys fails (a path key takes the name a class name key frees), the keys apply
    as written: each renames the first model generated under its name, as up to 0.88.0.
    """
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type=input_file_type,
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--model-name-map",
            model_name_map,
            *extra_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="generated_model_name_map_key_of_numbered_name",
        model_name=model_name,
        valid_json=valid_json,
        invalid_json=invalid_json,
        expected_error_type=error_type,
    )


@pytest.mark.parametrize("class_name", ["Tags", "Tags1"])
def test_main_openapi_nullable_map_value_class_keyed_options(output_file: Path, class_name: str) -> None:
    """Apply options keyed by class name to the model with that final name, not to a map value named so before."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_class_keys.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--base-class-map",
            json.dumps({class_name: "base.Base"}),
            "--aliases",
            json.dumps({f"{class_name}.label": "tag_label"}),
            "--serialization-aliases",
            json.dumps({f"{class_name}.color": "colour"}),
            "--default-values",
            json.dumps({f"{class_name}.color": "red"}),
            "--extra-template-data",
            str(OPEN_API_DATA_PATH / "nullable_map_value_class_keys" / f"{class_name}_extra_data.json"),
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )


def test_main_openapi_nullable_map_value_dotted_field_keys(output_file: Path) -> None:
    """Apply ``Class.field`` keys whose field name holds a dot to a map value model under its final name."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_dotted_field_keys.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--aliases",
            json.dumps({"Tags1.a.b": "ab"}),
            "--serialization-aliases",
            json.dumps({"Tags1.c.d": "cd"}),
            "--default-values",
            json.dumps({"Tags1.a.b": "x"}),
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_nullable_map_value_primary_first(output_file: Path) -> None:
    """Keep the 0.83.0 name of a primary model that an external map value took first under primary-first naming."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_primary_first" / "main.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--naming-strategy",
            "primary-first",
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_nullable_map_value_all_of_duplicate(output_file: Path) -> None:
    """Free the name of a map value model dropped as an allOf duplicate for a later model."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_all_of_duplicate.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.cli_doc(
    options=["--use-typed-nullable-map-values"],
    option_description="""Type the values of nullable maps as their schemas say instead of Any.

A nullable map here is a schema whose type array lists `object` alone or with `null`, such as
`type: [object, "null"]` or `type: [object]`, and that declares its values with `additionalProperties`. Without the
`--use-typed-nullable-map-values` flag the output keeps the 0.83.0 form, `dict[str, Any] | None`, or
`dict[str, Any]` when the type array has no `null`, whatever the values are. A map made nullable by `nullable: true`
and a map typed `type: object` keep their typed values either way. The maps of type arrays that list `object`
beside other types, such as `type: [object, string]`, are typed only with
`--use-typed-map-values-beside-other-types` too.

With the flag the values follow their schema, such as `dict[str, int] | None` or `dict[str, Player] | None`, and an
object value gets a model named after the map, such as `Teams1` for the values of `Teams`. Those value models take
the names left free, so the other models keep their 0.83.0 names, and options keyed by class name, such as
`--base-class-map` or `--aliases`, apply to the final names. Typed values change more than the maps themselves:
`--reuse-model` makes a value model and the models equal to it one model, which can leave out a schema's class, and
no longer makes nullable maps with different values subclasses of each other, and `--collapse-root-models` collapses
the root models that the values use. When typing the values would change the modules written, the values of the
whole run stay untyped.""",
    input_schema="openapi/nullable_map_value_types.yaml",
    cli_args=["--use-typed-nullable-map-values", "--output-model-type", "pydantic_v2.BaseModel"],
    golden_output="openapi/main_openapi/use_typed_nullable_map_values.py",
    comparison_output="openapi/main_openapi/nullable_map_values_untyped[types].py",
)
def test_main_openapi_use_typed_nullable_map_values(output_file: Path) -> None:
    """Type the values of nullable maps as their schemas say instead of Any.

    The `--use-typed-nullable-map-values` flag types the map values as their schema says, with models for objects.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_types.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--use-typed-nullable-map-values",
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("input_file", "extra_args"),
    [
        pytest.param(
            "nullable_map_value_types.yaml",
            [],
            id="types",
        ),
        pytest.param(
            "nullable_map_value_types.yaml",
            ["--openapi-scopes", "paths", "parameters"],
            id="parameters-scope",
        ),
        pytest.param(
            "nullable_map_value_types.yaml",
            ["--reuse-model"],
            id="types-reuse-model",
        ),
        pytest.param(
            "nullable_map_value_types.yaml",
            ["--output-model-type", DataModelType.TypingTypedDict.value, "--reuse-model"],
            id="types-typed-dict-reuse-model",
        ),
        pytest.param(
            "nullable_map_value_reuse_component.yaml",
            ["--reuse-model"],
            id="reuse-component",
        ),
        pytest.param(
            "nullable_map_value_reuse_component.yaml",
            ["--reuse-model", "--collapse-reuse-models"],
            id="reuse-component-collapse-reuse-models",
        ),
        pytest.param(
            "nullable_map_value_collapse_roots.yaml",
            ["--collapse-root-models"],
            id="collapse-roots",
        ),
        pytest.param(
            "nullable_map_value_collapse_roots.yaml",
            ["--output-model-type", DataModelType.MsgspecStruct.value, "--collapse-root-models", "--reuse-model"],
            id="collapse-roots-msgspec-reuse-model",
        ),
        pytest.param(
            "nullable_map_value_parameter_nested.yaml",
            ["--openapi-scopes", "paths", "parameters"],
            id="parameter-nested",
        ),
        pytest.param(
            "nullable_map_value_parameter_refs/api.yaml",
            ["--openapi-scopes", "paths", "parameters"],
            id="parameter-refs",
        ),
    ],
)
def test_main_openapi_nullable_map_values_untyped(output_file: Path, input_file: str, extra_args: list[str]) -> None:
    """Keep the 0.83.0 output of nullable maps, dict[str, Any] | None, without --use-typed-nullable-map-values.

    Where 0.83.0 failed on models that parameters reference, only the models the output uses are loaded.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_file,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*extra_args, "--disable-timestamp", "--formatters", "builtin"],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("input_file", "extra_args"),
    [
        pytest.param("nullable_map_value_cycle_reuse.yaml", ["--reuse-model"], id="cycle-reuse"),
        pytest.param(
            "nullable_map_value_cycle_reuse.yaml",
            ["--reuse-model", "--collapse-reuse-models"],
            id="cycle-reuse-collapse-reuse-models",
        ),
        pytest.param(
            "nullable_map_value_layout.yaml",
            ["--output-model-type", DataModelType.TypingTypedDict.value, "--reuse-model"],
            id="layout-typed-dict-reuse-model",
        ),
        pytest.param(
            "nullable_map_value_cycle.yaml",
            ["--collapse-root-models", "--reuse-model", "--reuse-scope", "tree"],
            id="cycle-collapse-root-models-reuse-tree",
        ),
    ],
)
def test_main_openapi_nullable_map_values_untyped_modules(
    output_dir: Path, input_file: str, extra_args: list[str]
) -> None:
    """Keep the 0.83.0 modules and models of nullable maps without --use-typed-nullable-map-values.

    An import cycle's internal module re-exports only the models it still defines, which 0.83.0 did not.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_file,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[*extra_args, "--disable-timestamp", "--formatters", "builtin"],
    )


@pytest.mark.parametrize(
    "typed_args",
    [
        pytest.param([], id="untyped"),
        pytest.param(["--use-typed-nullable-map-values"], id="typed-falls-back"),
    ],
)
def test_main_openapi_nullable_map_values_untyped_parameter_layout(output_dir: Path, typed_args: list[str]) -> None:
    """Write the untyped modules without the models only typed values use when typed parameter maps move models.

    With --use-typed-nullable-map-values the typed values would add Value beside the parameters, so the output falls
    back to the untyped parse, which loads only what the untyped parameter models use.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_map_value_parameter_layout.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "paths",
            "parameters",
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            *typed_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )


@pytest.mark.parametrize(
    ("input_file", "output_model_type"),
    [
        pytest.param(
            "nullable_map_value_cycle_reuse.yaml",
            DataModelType.PydanticV2BaseModel.value,
            id="cycle-reuse",
        ),
        pytest.param(
            "nullable_map_value_layout.yaml",
            DataModelType.TypingTypedDict.value,
            id="layout-typed-dict",
        ),
    ],
)
def test_main_openapi_nullable_map_value_import_cycle_reuse_model(
    output_dir: Path, input_file: str, output_model_type: str
) -> None:
    """Re-export from an import cycle's internal module only the models reuse left there, so every module imports."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_file,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--reuse-model",
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("input_file", "extra_args"),
    [
        pytest.param(
            "nullable_map_value_reuse_component.yaml",
            ["--reuse-model"],
            id="reuse-component",
        ),
        pytest.param(
            "nullable_map_value_collapse_roots.yaml",
            ["--collapse-root-models"],
            id="collapse-roots",
        ),
    ],
)
def test_main_openapi_nullable_map_value_typed_reuse_and_collapse(
    output_file: Path, input_file: str, extra_args: list[str]
) -> None:
    """Merge an equal component into the typed value model, and collapse the root models that typed values use."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_file,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *extra_args,
            "--use-typed-nullable-map-values",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_ref_nullable_strict_nullable(output_file: Path) -> None:
    """Test that nullable attribute from $ref schema is propagated."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "ref_nullable.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--strict-nullable", "--use-union-operator"],
    )


@pytest.mark.parametrize(
    ("extra_args"),
    [
        pytest.param([], id="union-operator"),
        pytest.param(
            ["--no-use-union-operator", "--target-python-version", "3.10"],
            id="no-use-union-operator",
        ),
    ],
)
def test_main_openapi_msgspec_ref_nullable_strict_nullable(output_file: Path, extra_args: list[str]) -> None:
    """Write None once for references to nullable models and for described nullable inline objects."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "ref_nullable.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.MsgspecStruct.value,
            "--strict-nullable",
            *extra_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@LEGACY_BLACK_SKIP
@pytest.mark.parametrize(
    "output_model",
    [
        "pydantic_v2.BaseModel",
        "msgspec.Struct",
    ],
)
def test_main_openapi_pattern(output_model: str, output_file: Path) -> None:
    """Test OpenAPI generation with pattern validation."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "pattern.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--target-python-version", "3.10", "--output-model-type", output_model],
        transform=lambda s: s.replace("pattern.yaml", "pattern.json"),
    )


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--field-constraints"],
    ],
)
def test_main_openapi_pattern_with_lookaround_pydantic_v2(args: list[str], output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "pattern_lookaround.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--target-python-version", "3.10", "--output-model-type", "pydantic_v2.BaseModel", *args],
    )


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--field-constraints"],
    ],
)
def test_main_openapi_pattern_with_lookaround_pydantic_v2_dataclass(args: list[str], output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "pattern_lookaround.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--target-python-version", "3.10", "--output-model-type", "pydantic_v2.dataclass", *args],
        force_exec_validation=True,
    )


def test_main_openapi_pattern_with_backreference_pydantic_v2(output_file: Path) -> None:
    """OpenAPI patterns with backreferences select Python's regex engine for RootModel and BaseModel output."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "pattern_backreference.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
        force_exec_validation=True,
    )
    for model_name, valid, invalid, path in (
        ("Doubled", "aa", "ab", ("root",)),
        ("Info", {"pair": "aa"}, {"pair": "ab"}, ("pair",)),
    ):
        assert_generated_model_json_validation(
            output_file,
            module_name=f"pattern_with_backreference_{model_name}",
            model_name=model_name,
            valid_json=json.dumps(valid),
            invalid_json=json.dumps(invalid),
            expected_error_type="string_pattern_mismatch",
            expected_attribute_path=path,
            expected_attribute_value="aa",
        )


def test_main_generate_custom_class_name_generator_modular(
    tmp_path: Path,
) -> None:
    """Test OpenAPI generation with custom class name generator in modular mode."""
    output_path = tmp_path / "model"

    def custom_class_name_generator(name: str) -> str:
        return f"Custom{name[0].upper() + name[1:]}"

    with freeze_time(TIMESTAMP):
        input_ = (OPEN_API_DATA_PATH / "modular.yaml").relative_to(Path.cwd())
        generate(
            input_=input_,
            input_file_type=InputFileType.OpenAPI,
            output=output_path,
            custom_class_name_generator=custom_class_name_generator,
        )

        assert_directory_content(output_path)


def test_main_http_openapi(mock_httpx_get: HttpxGetMockFactory, output_file: Path) -> None:
    """Test OpenAPI code generation from HTTP URL."""
    httpx_get_mock = mock_httpx_get(
        MockHttpxResponse("https://example.com/refs.yaml", OPEN_API_DATA_PATH / "refs.yaml"),
        MockHttpxResponse(
            "https://teamdigitale.github.io/openapi/0.0.6/definitions.yaml",
            OPEN_API_DATA_PATH / "definitions.yaml",
        ),
    )

    run_main_url_and_assert(
        url="https://example.com/refs.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )
    assert_httpx_get_kwargs(
        httpx_get_mock,
        expected_urls=[
            "https://example.com/refs.yaml",
            "https://teamdigitale.github.io/openapi/0.0.6/definitions.yaml",
        ],
    )


def test_main_http_openapi_with_custom_port(mock_httpx_get: HttpxGetMockFactory, output_file: Path) -> None:
    """Test OpenAPI code generation from HTTP URL with custom port preserves port in refs."""
    httpx_get_mock = mock_httpx_get(
        MockHttpxResponse(
            "https://example.com:8123/openapi.json",
            OPEN_API_DATA_PATH / "http_openapi_with_custom_port.yaml",
        )
    )

    run_main_url_and_assert(
        url="https://example.com:8123/openapi.json",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--disable-timestamp"],
    )

    assert_httpx_get_kwargs(httpx_get_mock, expected_url="https://example.com:8123/openapi.json")


def test_main_http_openapi_with_query_reads_local_refs_from_the_fetched_document(
    mock_httpx_get: HttpxGetMockFactory, output_file: Path
) -> None:
    """A URL whose query carries a token is fetched once: a local ref to a later schema reads the fetched document."""
    httpx_get_mock = mock_httpx_get(
        MockHttpxResponse("https://example.com/api.yaml?token=secret", OPEN_API_DATA_PATH / "lazy_resolved_models.yaml")
    )

    run_main_url_and_assert(
        url="https://example.com/api.yaml?token=secret",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--disable-timestamp"],
    )

    assert_httpx_get_kwargs(httpx_get_mock, expected_url="https://example.com/api.yaml?token=secret", call_count=1)


def test_main_http_openapi_with_url_parameters_reads_local_refs_from_the_fetched_document(
    mock_httpx_get: HttpxGetMockFactory, output_file: Path
) -> None:
    """A URL with path parameters and a query is fetched once: a local ref to a later schema reads that document."""
    url = "https://example.com/api.yaml;version=2?token=secret"
    httpx_get_mock = mock_httpx_get(MockHttpxResponse(url, OPEN_API_DATA_PATH / "lazy_resolved_models.yaml"))

    run_main_url_and_assert(
        url=url,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--disable-timestamp"],
    )

    assert_httpx_get_kwargs(httpx_get_mock, expected_url=url, call_count=1)


@pytest.mark.allow_direct_assert("A public classmethod's return is compared with the value 0.113.0 returned.")
@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://example.com/api.yaml?token=secret", ["https://example.com", "api.yaml"]),
        ("https://example.com/schemas/api.yaml", ["https://example.com", "schemas", "api.yaml"]),
        ("https://example.com/schemas/", ["https://example.com", "schemas", ""]),
    ],
)
def test_get_url_path_parts_splits_host_and_path_without_the_query(url: str, expected: list[str]) -> None:
    """The public hook returns the scheme and host, then the path segments; the query is not one of them."""
    assert Parser.get_url_path_parts(urlparse(url)) == expected


@pytest.mark.cli_doc(
    options=["--disable-appending-item-suffix"],
    option_description="""Disable appending 'Item' suffix to array item types.

The `--disable-appending-item-suffix` flag configures the code generation behavior.""",
    input_schema="openapi/api_constrained.yaml",
    cli_args=["--disable-appending-item-suffix", "--field-constraints"],
    golden_output="openapi/main_openapi/main_disable_appending_item_suffix.py",
)
def test_main_disable_appending_item_suffix(output_file: Path) -> None:
    """Disable appending 'Item' suffix to array item types.

    The `--disable-appending-item-suffix` flag configures the code generation behavior.
    """
    with pytest.warns(UserWarning, match=r"fields holding AnyUrl are written without min_length; Api\.apiUrl "):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api_constrained.yaml",
            output_path=output_file,
            input_file_type=None,
            extra_args=["--field-constraints", "--disable-appending-item-suffix"],
        )


@pytest.mark.cli_doc(
    options=["--openapi-scopes"],
    option_description="""Specify OpenAPI scopes to generate (schemas, paths, parameters).

The `--openapi-scopes` flag configures the code generation behavior.""",
    input_schema="openapi/body_and_parameters.yaml",
    cli_args=["--openapi-scopes", "paths", "schemas"],
    golden_output="openapi/main_openapi/body_and_parameters.py",
)
def test_main_openapi_body_and_parameters(output_file: Path) -> None:
    """Specify OpenAPI scopes to generate (schemas, paths, parameters).

    The `--openapi-scopes` flag configures the code generation behavior.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "body_and_parameters.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "paths", "schemas"],
    )


def test_main_openapi_body_and_parameters_remote_ref(mock_httpx_get: HttpxGetMockFactory, output_file: Path) -> None:
    """Test OpenAPI generation with body and parameters remote reference."""
    input_path = OPEN_API_DATA_PATH / "body_and_parameters_remote_ref.yaml"
    httpx_get_mock = mock_httpx_get(MockHttpxResponse("https://schema.example", input_path))

    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "paths", "schemas", "--allow-remote-refs"],
    )
    assert_httpx_get_kwargs(httpx_get_mock, expected_url="https://schema.example")


def test_main_openapi_body_and_parameters_only_paths(output_file: Path) -> None:
    """Test OpenAPI generation with only paths scope."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "body_and_parameters.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "paths"],
    )


def test_main_openapi_body_and_parameters_only_schemas(output_file: Path) -> None:
    """Test OpenAPI generation with only schemas scope."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "body_and_parameters.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "schemas"],
    )


def test_main_openapi_content_in_parameters(output_file: Path) -> None:
    """Test OpenAPI generation with content in parameters."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "content_in_parameters.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_oas_response_reference(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "oas_response_reference.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "paths", "schemas"],
    )


def test_main_openapi_json_pointer(output_file: Path) -> None:
    """Test OpenAPI generation with JSON pointer references."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "json_pointer.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_json_pointer_through_scalar(output_file: Path) -> None:
    """A pointer through a scalar names nothing, as a missing member does."""
    with warnings.catch_warnings(record=True) as warning_records:
        warnings.simplefilter("always", DanglingRefWarning)
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "json_pointer_through_scalar.yaml",
            output_path=output_file,
            input_file_type="openapi",
        )

    assert_warnings_contain(warning_records, "#/x-ext/k/j", "#/x-ext/items/0/j")


@pytest.mark.parametrize("scopes", [[], ["--openapi-scopes", "schemas", "api"]], ids=["models", "api-scope"])
def test_main_openapi_pointer_into_document_with_integer_top_level_key(output_file: Path, scopes: list[str]) -> None:
    """Read the member a pointer names of a document whose top level has an integer key, `404:` (#6092).

    The root of a document that a pointer enters is read by its string keys, so the integer key beside the member is
    no schema error; up to 0.88.0 the root was validated as a schema and the generation stopped with a validation error.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "pointer_into_integer_keyed_document" / "openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *scopes,
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_pointer_into_integer_keyed_document",
        model_name="Reply",
        valid_json='{"code": "abc"}',
        invalid_json='{"code": "abcd"}',
        expected_error_type="string_too_long",
    )


@pytest.mark.cli_doc(
    options=["--use-annotated"],
    option_description="""Use typing.Annotated for field constraints in OpenAPI schemas.

The `--use-annotated` flag wraps field types with `typing.Annotated` to
include constraint metadata, enabling runtime validation frameworks to
access constraints directly from type annotations.

`--use-annotated` alone does not preserve `uniqueItems: true` as set semantics.
Use [`--use-unique-items-as-set`](#use-unique-items-as-set) when you need the
generated type to enforce uniqueness for array schemas like `Pets`.""",
    input_schema="openapi/api_constrained.yaml",
    cli_args=["--field-constraints", "--use-annotated"],
    golden_output="openapi/main_openapi/main_use_annotated_with_field_constraints.py",
    related_options=["--field-constraints"],
)
def test_main_use_annotated_with_field_constraints(min_version: str, output_file: Path) -> None:
    """Use typing.Annotated for field constraints in OpenAPI schemas.

    The `--use-annotated` flag wraps field types with `typing.Annotated` to
    include constraint metadata, enabling runtime validation frameworks to
    access constraints directly from type annotations.

    `--use-annotated` alone does not preserve `uniqueItems: true` as set semantics.
    Use `--use-unique-items-as-set` when you need the generated type to enforce
    uniqueness for array schemas like `Pets`.
    """
    with pytest.warns(UserWarning, match=r"fields holding AnyUrl are written without min_length; Api\.apiUrl "):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "api_constrained.yaml",
            output_path=output_file,
            input_file_type=None,
            extra_args=[
                "--field-constraints",
                "--use-annotated",
                "--target-python-version",
                min_version,
                "--output-model-type",
                "pydantic_v2.BaseModel",
            ],
        )


def test_main_nested_enum(output_file: Path) -> None:
    """Test OpenAPI generation with nested enum."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nested_enum.json",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_openapi_special_yaml_keywords(mocker: MockerFixture, output_file: Path) -> None:
    mock_prance = mocker.patch("prance.BaseParser")
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "special_yaml_keywords.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--validation"],
    )
    mock_prance.assert_called_once()


def test_main_openapi_nullable_use_union_operator(output_file: Path) -> None:
    """Test OpenAPI generation with nullable using union operator."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--use-union-operator", "--strict-nullable"],
    )


def test_external_relative_ref(tmp_path: Path) -> None:
    """Test OpenAPI generation with external relative references."""
    with pytest.warns(FutureWarning, match=r"outside the input base path"):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "external_relative_ref" / "model_b",
            output_path=tmp_path,
        )


def test_paths_external_ref(output_file: Path) -> None:
    """Test OpenAPI generation with external refs in paths without components/schemas."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "paths_external_ref" / "openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "paths"],
    )


def test_paths_ref_with_external_schema(output_file: Path) -> None:
    """Test OpenAPI generation with $ref to external path file containing relative schema refs."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "paths_ref_with_external_schema" / "openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "schemas", "paths"],
    )


@LEGACY_BLACK_SKIP
@pytest.mark.benchmark
@pytest.mark.cli_doc(
    options=["--collapse-root-models"],
    option_description="""Inline root model definitions into their referencing locations.

The `--collapse-root-models` flag collapses root model definitions by
inlining their types directly where they are referenced, reducing the
number of generated classes.""",
    input_schema="openapi/not_real_string.json",
    cli_args=["--collapse-root-models"],
    golden_output="openapi/not_real_string_collapse_root_models.py",
)
def test_main_collapse_root_models(output_file: Path) -> None:
    """Inline root model definitions into their referencing locations.

    The `--collapse-root-models` flag collapses root model definitions by
    inlining their types directly where they are referenced, reducing the
    number of generated classes.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "not_real_string.json",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--collapse-root-models"],
    )


def test_main_collapse_root_models_field_constraints(output_file: Path) -> None:
    """Test OpenAPI generation with collapsed root models and field constraints."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "not_real_string.json",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--collapse-root-models", "--field-constraints"],
    )


def test_main_collapse_root_models_with_references_to_flat_types(output_file: Path) -> None:
    """Test OpenAPI generation with collapsed root models referencing flat types."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "flat_type.jsonschema",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--collapse-root-models"],
    )


@pytest.mark.cli_doc(
    options=["--filter-literal-values"],
    option_description="""Keep only the values of a `const` or an `enum` that meet the constraints beside them.

JSON Schema validates a value against the `enum` and the keywords beside it, so `{"enum": ["hello", "goodbye"],
"maxLength": 5}` admits `hello` only. With `--filter-literal-values`, the `Literal` or the Enum of a `const` or
an `enum` holds the values that meet the `minLength`, `maxLength`, `minimum`, `maximum`, `exclusiveMinimum`,
`exclusiveMaximum`, `multipleOf` and `pattern` keywords beside them, as far as the generator can decide them (a
`pattern` only where every regular expression engine reads it alike). A schema none of whose values meets them
admits no value: it stays as written, with a warning. A field that writes a constraint itself, such as
`Field(min_length=...)`, keeps the values that constraint checks. `--omit-redundant-constraints` includes this
check. Without the option, every value stays and the keywords are written beside the type.""",
    input_schema="openapi/max_items_enum.yaml",
    cli_args=["--filter-literal-values"],
    golden_output="main/openapi/main_openapi/max_items_enum.py",
)
def test_main_openapi_max_items_enum(output_file: Path) -> None:
    """Keep only the enum values that meet maxLength with --filter-literal-values."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "max_items_enum.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--filter-literal-values"],
    )


def test_main_openapi_max_items_enum_without_option(output_file: Path) -> None:
    """Keep every enum value without --filter-literal-values, as 0.86.0 does."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "max_items_enum.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_const(output_file: Path) -> None:
    """Test OpenAPI generation with const values."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "const.json",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_const_optional_values(output_file: Path) -> None:
    """Do not treat optional non-literal const values as schema defaults."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "const_optional_values_31.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


@pytest.mark.parametrize(
    "output_model",
    [
        "pydantic_v2.BaseModel",
        "msgspec.Struct",
        "typing.TypedDict",
        "dataclasses.dataclass",
    ],
)
@pytest.mark.cli_doc(
    options=["--collapse-root-models"],
    option_description="""Inline root model definitions instead of creating separate wrapper classes.

The `--collapse-root-models` option generates simpler output by inlining root models
directly instead of creating separate wrapper types. This shows how different output
model types (Pydantic v2, dataclass, TypedDict, msgspec) handle const fields.""",
    input_schema="openapi/const.yaml",
    cli_args=["--collapse-root-models"],
    model_outputs={
        "pydantic_v2": "openapi/main_openapi/const_field[pydantic_v2.BaseModel].py",
        "msgspec": "openapi/main_openapi/const_field[msgspec.Struct].py",
        "typeddict": "openapi/main_openapi/const_field[typing.TypedDict].py",
        "dataclass": "openapi/main_openapi/const_field[dataclasses.dataclass].py",
    },
    comparison_output="openapi/main_openapi/const_field_without_collapse.py",
    primary=True,
)
def test_main_openapi_const_field(output_model: str, output_file: Path) -> None:
    """Inline root model definitions instead of creating separate wrapper classes.

    The `--collapse-root-models` option generates simpler output by inlining root models
    directly instead of creating separate wrapper types. This shows how different output
    model types (Pydantic v2, dataclass, TypedDict, msgspec) handle const fields.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "const.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", output_model, "--collapse-root-models"],
    )


def test_main_openapi_const_field_without_collapse(output_file: Path) -> None:
    """Generate the root models of const fields that the --collapse-root-models docs compare with."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "const.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_const_field_type_override(output_file: Path) -> None:
    """Import only the override type for a field whose const literal is overridden."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "const.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--collapse-root-models",
            "--type-overrides",
            '{"Api.version": "my_app.types.Version"}',
        ],
    )


def test_main_openapi_complex_reference(output_file: Path) -> None:
    """Test OpenAPI generation with complex references."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "complex_reference.json",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_reference_to_object_properties(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "reference_to_object_properties.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_reference_to_object_properties_collapse_root_models(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "reference_to_object_properties.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--collapse-root-models"],
    )


def test_main_openapi_override_required_all_of_field(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "override_required_all_of.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--collapse-root-models"],
    )


def test_main_openapi_allof_with_required_inherited_fields(output_file: Path) -> None:
    """Test OpenAPI generation with allOf where required includes inherited fields."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_with_required_inherited_fields.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_allof_with_required_inherited_fields_force_optional(output_file: Path) -> None:
    """Test OpenAPI generation with allOf and --force-optional flag."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_with_required_inherited_fields.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--force-optional"],
    )


def test_main_openapi_allof_with_required_inherited_nested_object(output_file: Path) -> None:
    """Test OpenAPI generation with allOf where required includes inherited nested object fields."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_with_required_inherited_nested_object.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_allof_with_required_inherited_complex_allof(output_file: Path) -> None:
    """Test OpenAPI generation with allOf where required includes complex allOf fields."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_with_required_inherited_complex_allof.yaml",
        output_path=output_file,
        input_file_type="openapi",
        force_exec_validation=True,
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_complex_mapping",
        model_name="Item",
        invalid_json='{"id":1,"code":"ok","score":50,"config":{},"metadata":{"key":""}}',
        expected_error_type="string_too_short",
    )


def test_main_openapi_allof_with_required_inherited_comprehensive(output_file: Path) -> None:
    """Test OpenAPI generation with allOf covering all type inheritance scenarios."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_with_required_inherited_comprehensive.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


@pytest.mark.parametrize(
    ("output_model_type", "expected_name"),
    [
        *BACKEND_GOLDEN_CASES,
        pytest.param(
            DataModelType.PydanticV2Dataclass.value,
            "pydantic_v2_dataclass",
            id="pydantic-v2-dataclass",
        ),
        pytest.param(
            DataModelType.DataclassesDataclass.value,
            "dataclasses_dataclass_keyword_only",
            id="dataclass-keyword-only",
        ),
        pytest.param(
            DataModelType.PydanticV2Dataclass.value,
            "pydantic_v2_dataclass_keyword_only",
            id="pydantic-v2-dataclass-keyword-only",
        ),
    ],
)
def test_main_openapi_allof_required_inherited_model_references(
    output_file: Path,
    output_model_type: str,
    expected_name: str,
) -> None:
    """Preserve generated model references for required inherited fields across output backends."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_model_references.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *BACKEND_GOLDEN_TARGET_ARGS,
            "--formatters",
            "builtin",
            "--output-model-type",
            output_model_type,
            "--snake-case-field",
            "--use-default",
            "--default-values",
            str(DEFAULT_VALUES_DATA_PATH / "allof_required_inherited_model_references.json"),
            *(["--keyword-only"] if expected_name.endswith("_keyword_only") else []),
        ],
        force_exec_validation=True,
    )

    match model_type := DataModelType(output_model_type):
        case DataModelType.DataclassesDataclass:
            valid_payload = {
                "contact_details": {"name": "Ada"},
                "events": [{"latitude": 45}],
                "packages": [{"label_id": "label-1", "alternative_identifiers": ["alt-1"]}],
                "package": {"sku": "sku-1"},
                "tracking_code": "track-1",
                "pickup_window": {"start_at": 1, "end_at": 2},
                "fallback_field": True,
            }
        case DataModelType.PydanticV2BaseModel | DataModelType.PydanticV2Dataclass:
            valid_payload = {
                "contactDetails": {"name": "Ada"},
                "events": [{"latitude": 45}],
                "packages": [{"labelId": "label-1", "alternativeIdentifiers": ["alt-1"]}],
                "package": {"sku": "sku-1"},
                "trackingCode": "track-1",
                "pickupWindow": {"startAt": 1, "endAt": 2},
                "fallbackField": True,
            }
        case _:
            return

    for required_field in valid_payload:
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"allof_required_inherited_{expected_name}_{required_field}",
            model_name="ScheduledPickup",
            invalid_json=json.dumps({
                field_name: value for field_name, value in valid_payload.items() if field_name != required_field
            }),
            expected_error_type="missing",
        )
    if model_type is DataModelType.DataclassesDataclass:
        return

    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_contact",
        model_name="ScheduledPickup",
        valid_json=json.dumps(valid_payload),
        invalid_json=json.dumps({**valid_payload, "contactDetails": {"name": ""}}),
        expected_error_type="string_too_short",
        expected_attribute_path=("mode",),
        expected_attribute_value="scheduled",
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_event",
        model_name="ScheduledPickup",
        invalid_json=json.dumps({**valid_payload, "events": [{"latitude": 91}]}),
        expected_error_type="less_than_equal",
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_package_extension",
        model_name="ScheduledPickup",
        invalid_json=json.dumps({**valid_payload, "packages": [{"labelId": "label-1"}]}),
        expected_error_type="missing",
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_direct_reference",
        model_name="ScheduledPickup",
        invalid_json=json.dumps({**valid_payload, "package": {"sku": ""}}),
        expected_error_type="string_too_short",
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_pickup_window",
        model_name="ScheduledPickup",
        invalid_json=json.dumps({**valid_payload, "pickupWindow": {"startAt": "bad", "endAt": 2}}),
        expected_error_type="int_parsing",
    )
    forward_payload = {
        "detail": {"code": "ready"},
        "forwardEvents": [{"latitude": 45}],
        "forwardWindow": {"startAt": 1},
    }
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_forward_declared",
        model_name="ForwardDeclaredPickup",
        valid_json=json.dumps(forward_payload),
        invalid_json=json.dumps({**forward_payload, "detail": {"code": ""}}),
        expected_error_type="string_too_short",
        expected_attribute_path=("detail", "code"),
        expected_attribute_value="ready",
    )
    for model_name in ("ForwardDeclaredPickup", "ForwardInlineRequiredPickup"):
        for required_field in forward_payload:
            assert_generated_model_json_invalid(
                output_file,
                module_name=f"allof_required_inherited_{expected_name}_{model_name}_{required_field}",
                model_name=model_name,
                invalid_json=json.dumps({
                    field_name: value for field_name, value in forward_payload.items() if field_name != required_field
                }),
                expected_error_type="missing",
            )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_forward_inline",
        model_name="ForwardInlineRequiredPickup",
        invalid_json=json.dumps({**forward_payload, "forwardEvents": [{"latitude": 91}]}),
        expected_error_type="less_than_equal",
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_forward_partial",
        model_name="ForwardPartialPickup",
        invalid_json=json.dumps({**forward_payload, "detail": {"code": ""}}),
        expected_error_type="string_too_short",
    )
    reverse_payload = {
        "contactDetails": {"name": "Ada"},
        "events": [{"latitude": 45}],
        "packages": [{"labelId": "label-1", "alternativeIdentifiers": ["alt-1"]}],
    }
    for required_field in reverse_payload:
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"allof_required_inherited_{expected_name}_reverse_{required_field}",
            model_name="ReverseScheduledPickup",
            invalid_json=json.dumps({
                field_name: value for field_name, value in reverse_payload.items() if field_name != required_field
            }),
            expected_error_type="missing",
        )


@pytest.mark.parametrize(
    ("output_model_type", "expected_name", "additional_args"),
    [
        *(
            pytest.param(*backend_case.values, (), id=backend_case.id, marks=backend_case.marks)
            for backend_case in BACKEND_GOLDEN_CASES
        ),
        pytest.param(
            DataModelType.PydanticV2Dataclass.value,
            "pydantic_v2_dataclass",
            (),
            id="pydantic-v2-dataclass",
        ),
        pytest.param(
            DataModelType.PydanticV2Dataclass.value,
            "pydantic_v2_dataclass_annotated",
            ("--use-annotated", "--field-constraints"),
            id="pydantic-v2-dataclass-annotated",
        ),
        pytest.param(
            DataModelType.PydanticV2Dataclass.value,
            "pydantic_v2_dataclass_annotated",
            (
                "--use-annotated",
                "--field-constraints",
                "--custom-template-dir",
                str(DATA_PATH / "templates_pydantic_v2_dataclass_legacy"),
            ),
            id="pydantic-v2-dataclass-annotated-legacy-template",
        ),
        pytest.param(
            DataModelType.PydanticV2Dataclass.value,
            "pydantic_v2_dataclass_alias_fallback",
            ("--target-pydantic-version", "2"),
            id="pydantic-v2-dataclass-target-2",
        ),
        pytest.param(
            DataModelType.PydanticV2Dataclass.value,
            "pydantic_v2_dataclass_annotated_alias_fallback",
            ("--use-annotated", "--field-constraints", "--target-pydantic-version", "2"),
            id="pydantic-v2-dataclass-annotated-target-2",
        ),
    ],
)
def test_main_openapi_allof_required_inherited_dataclass_metadata(
    output_file: Path,
    output_model_type: str,
    expected_name: str,
    additional_args: tuple[str, ...],
) -> None:
    """Preserve explicit field metadata and exact dataclass ordering across required overrides."""
    runs = output_model_type != DataModelType.PydanticV2Dataclass.value or installed_pydantic_runs_target(
        "2" if "--target-pydantic-version" in additional_args else None
    )
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_dataclass_metadata.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *BACKEND_GOLDEN_TARGET_ARGS,
            "--formatters",
            "builtin",
            "--output-model-type",
            output_model_type,
            "--field-extra-keys",
            "init",
            "default_factory",
            "repr",
            "kw_only",
            *additional_args,
            "--disable-timestamp",
        ],
        force_exec_validation=True,
        skip_code_validation=not runs,
    )
    if not runs:
        return

    match model_type := DataModelType(output_model_type):
        case DataModelType.PydanticV2BaseModel | DataModelType.PydanticV2Dataclass | DataModelType.DataclassesDataclass:
            pass
        case DataModelType.TypingTypedDict if sys.version_info >= (3, 12):
            assert_generated_model_json_validation(
                output_file,
                module_name="allof_required_dataclass_metadata_typed_dict",
                model_name="InheritedInitDefaultChild",
                valid_json='{"newAfterInheritedInit":1}',
                invalid_json="{}",
                expected_error_type="missing",
                expected_attribute_path=("newAfterInheritedInit",),
                expected_attribute_value=1,
            )
            return
        case DataModelType.TypingTypedDict:
            return
        case _:
            return

    base_invalid_json, base_error_type = (
        ("[]", "dataclass_type")
        if model_type is DataModelType.DataclassesDataclass
        else ('{"inheritedFactory":[1]}', "string_type")
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_dataclass_metadata_{expected_name}_base_defaults",
        model_name="InitBase",
        valid_json="{}",
        invalid_json=base_invalid_json,
        expected_error_type=base_error_type,
        expected_attribute_path=("inheritedMetadata",),
        expected_attribute_value=None,
        expected_repr=(
            "InitBase(inheritedScalar='inherited', inheritedFactory=[], inheritedMetadata=None)"
            if model_type is DataModelType.DataclassesDataclass
            else None
        ),
    )

    required_override_payload = {
        "inheritedScalar": "fresh",
        "inheritedFactory": ["item"],
        "inheritedMetadata": "metadata",
        "newRequired": 1,
    }
    for required_field in required_override_payload:
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"allof_required_dataclass_metadata_{expected_name}_{required_field}",
            model_name="RequiredOverrideChild",
            invalid_json=json.dumps({
                field_name: value
                for field_name, value in required_override_payload.items()
                if field_name != required_field
            }),
            expected_error_type="missing",
        )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_dataclass_metadata_{expected_name}_override",
        model_name="RequiredOverrideChild",
        valid_json=json.dumps(required_override_payload),
        invalid_json=json.dumps({**required_override_payload, "inheritedFactory": [1]}),
        expected_error_type="string_type",
        expected_attribute_path=("inheritedScalar",),
        expected_attribute_value="fresh",
    )

    literal_default_payload = {
        "literalDefault": "fresh",
        "afterLiteral": 1,
    }
    for required_field in literal_default_payload:
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"allof_required_dataclass_metadata_{expected_name}_literal_{required_field}",
            model_name="LiteralDefaultChild",
            invalid_json=json.dumps({
                field_name: value
                for field_name, value in literal_default_payload.items()
                if field_name != required_field
            }),
            expected_error_type="missing",
        )
    if additional_args:
        assert_generated_model_json_invalid(
            output_file,
            module_name="allof_required_dataclass_metadata_annotated_constraint",
            model_name="RequiredOverrideChild",
            invalid_json=json.dumps({**required_override_payload, "inheritedScalar": "x"}),
            expected_error_type="string_too_short",
        )

    alias_field = "aliased_value" if model_type is DataModelType.DataclassesDataclass else "aliased-value"
    alias_payload = {alias_field: "alias", "newAfterAlias": 1}
    for required_field in alias_payload:
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"allof_required_dataclass_alias_{expected_name}_{required_field}",
            model_name="RequiredAliasChild",
            invalid_json=json.dumps({
                field_name: value for field_name, value in alias_payload.items() if field_name != required_field
            }),
            expected_error_type="missing",
        )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_dataclass_alias_{expected_name}_valid",
        model_name="RequiredAliasChild",
        valid_json=json.dumps(alias_payload),
        invalid_json=json.dumps({**alias_payload, "newAfterAlias": "bad"}),
        expected_error_type="int_parsing",
        expected_attribute_path=("newAfterAlias",),
        expected_attribute_value=1,
    )

    metadata_payload = {"requiredMetadata": "metadata", "newAfterMetadata": 1}
    for required_field in metadata_payload:
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"allof_required_dataclass_structural_{expected_name}_{required_field}",
            model_name="RequiredMetadataChild",
            invalid_json=json.dumps({
                field_name: value for field_name, value in metadata_payload.items() if field_name != required_field
            }),
            expected_error_type="missing",
        )

    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_dataclass_keyword_override_{expected_name}",
        model_name="KeywordOverrideChild",
        valid_json='{"positionalOverride":"fresh"}',
        invalid_json="{}",
        expected_error_type="missing",
        expected_attribute_path=("positionalOverride",),
        expected_attribute_value="fresh",
        expected_keyword_only_fields=(
            {"positionalOverride"}
            if model_type in {DataModelType.PydanticV2Dataclass, DataModelType.DataclassesDataclass}
            else None
        ),
    )

    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_dataclass_explicit_init_{expected_name}",
        model_name="ExplicitInitChild",
        valid_json='{"explicitInit":"fresh","newAfterExplicitInit":1}',
        invalid_json='{"explicitInit":"fresh"}',
        expected_error_type="missing",
        expected_attribute_path=("newAfterExplicitInit",),
        expected_attribute_value=1,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_dataclass_inherited_init_{expected_name}",
        model_name="InheritedInitDefaultChild",
        valid_json='{"newAfterInheritedInit":1}',
        invalid_json="{}",
        expected_error_type="missing",
        expected_attribute_path=("inheritedMetadata",),
        expected_attribute_value=None,
        expected_repr=(
            "InheritedInitDefaultChild(inheritedScalar='inherited', inheritedFactory=[], "
            "inheritedMetadata=None, newAfterInheritedInit=1)"
            if model_type is DataModelType.DataclassesDataclass
            else None
        ),
    )

    ordering_payload = {
        "earlyFactory": ["early"],
        "lateFactory": ["late"],
        "newRequired": 1,
    }
    for required_field in ordering_payload:
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"allof_required_dataclass_ordering_{expected_name}_{required_field}",
            model_name="OrderingChild",
            invalid_json=json.dumps({
                field_name: value for field_name, value in ordering_payload.items() if field_name != required_field
            }),
            expected_error_type="missing",
        )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_dataclass_ordering_{expected_name}_valid",
        model_name="OrderingChild",
        valid_json=json.dumps(ordering_payload),
        invalid_json=json.dumps({**ordering_payload, "newRequired": "bad"}),
        expected_error_type="int_parsing",
        expected_attribute_path=("earlyFactory",),
        expected_attribute_value=["early"],
        expected_keyword_only_fields=(
            {"lateFactory", "newRequired"}
            if model_type in {DataModelType.PydanticV2Dataclass, DataModelType.DataclassesDataclass}
            else None
        ),
    )


def test_main_openapi_allof_required_inherited_metadata_literal(output_file: Path) -> None:
    """Do not interpret dataclass metadata text as a constructor default."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_metadata_literal.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *BACKEND_GOLDEN_TARGET_ARGS,
            "--formatters",
            "builtin",
            "--output-model-type",
            DataModelType.DataclassesDataclass.value,
            "--field-extra-keys",
            "metadata",
            "--strip-default-none",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_metadata_literal_dataclasses_dataclass",
        model_name="MetadataLiteralChild",
        valid_json='{"metadataOnly": null, "newRequired": 1}',
        invalid_json="[]",
        expected_error_type="dataclass_type",
        expected_attribute_path=("mutableWithMetadata",),
        expected_attribute_value=[],
        expected_keyword_only_fields={"newRequired"},
    )


def test_main_openapi_dataclass_optional_metadata_defaults(output_file: Path) -> None:
    """Preserve optional None and computed factory defaults behind dataclass field metadata."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dataclass_optional_metadata_defaults.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *BACKEND_GOLDEN_TARGET_ARGS,
            "--formatters",
            "builtin",
            "--output-model-type",
            DataModelType.DataclassesDataclass.value,
            "--field-extra-keys",
            "init",
            "repr",
            "kw_only",
            "--use-default-factory-for-optional-nested-models",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="dataclass_optional_metadata_defaults",
        model_name="Model",
        valid_json="{}",
        invalid_json="[]",
        expected_error_type="dataclass_type",
        expected_attribute_path=("nested", "value"),
        expected_attribute_value=None,
        expected_keyword_only_fields={"keywordOnly"},
        expected_repr="Model(keywordOnly=None, nested=Nested(value=None))",
    )


def test_main_openapi_allof_required_inherited_model_references_force_optional(output_file: Path) -> None:
    """Keep inherited model types while forcing every required field to remain optional."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_model_references.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--snake-case-field",
            "--use-default",
            "--force-optional",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_force_optional",
        model_name="ScheduledPickup",
        valid_json="{}",
        invalid_json='{"contactDetails":{"name":""}}',
        expected_error_type="string_too_short",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_force_optional_forward",
        model_name="ForwardDeclaredPickup",
        valid_json="{}",
        invalid_json='{"detail":{"code":""}}',
        expected_error_type="string_too_short",
    )


@pytest.mark.parametrize(
    "allof_merge_mode",
    [
        pytest.param(None, id="constraints"),
        pytest.param("all", id="all"),
    ],
)
def test_main_openapi_allof_required_inherited_options(
    output_file: Path,
    allof_merge_mode: str | None,
) -> None:
    """Keep class-scoped field options stable regardless of component order."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_options.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--use-default",
            "--allof-class-hierarchy",
            "always",
            "--aliases",
            str(ALIASES_DATA_PATH / "allof_required_inherited_options.json"),
            "--serialization-aliases",
            str(ALIASES_DATA_PATH / "allof_required_inherited_serialization_options.json"),
            "--default-values",
            str(DEFAULT_VALUES_DATA_PATH / "allof_required_inherited_options.json"),
            "--intersect-allof-keywords",
            *([] if allof_merge_mode is None else ["--allof-merge-mode", allof_merge_mode]),
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_options_base_first",
        model_name="DerivedBaseFirst",
        valid_json='{"x-field":"ready"}',
        invalid_json='{"x-field":""}',
        expected_error_type="string_too_short",
        expected_attribute_path=("mode",),
        expected_attribute_value="schema",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_options_base_first_scoped",
        model_name="ScopedDerivedBaseFirst",
        valid_json='{"x-field":"ready"}',
        invalid_json='{"x-field":""}',
        expected_error_type="string_too_short",
        expected_attribute_path=("mode",),
        expected_attribute_value="derived",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_options_forward",
        model_name="ForwardDerived",
        valid_json='{"x-field":"ready"}',
        invalid_json='{"x-field":""}',
        expected_error_type="string_too_short",
        expected_attribute_path=("forward_base_name",),
        expected_attribute_value="ready",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_options_forward_scoped",
        model_name="ForwardScopedDerived",
        valid_json='{"x-field":"ready"}',
        invalid_json='{"x-field":""}',
        expected_error_type="string_too_short",
        expected_attribute_path=("mode",),
        expected_attribute_value="forward-derived",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_options_collision",
        model_name="CollisionDerived",
        valid_json='{"x_y":1,"x-y":"ready"}',
        invalid_json='{"x_y":1,"x-y":""}',
        expected_error_type="string_too_short",
        expected_attribute_path=("x_y_1",),
        expected_attribute_value="ready",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_options_forward_collision",
        model_name="ForwardCollisionDerived",
        valid_json='{"x_y":1,"x-y":"ready"}',
        invalid_json='{"x_y":1,"x-y":""}',
        expected_error_type="string_too_short",
        expected_attribute_path=("x_y_1",),
        expected_attribute_value="ready",
    )
    for model_name in ("C3Derived", "C3DirectDerived"):
        assert_generated_model_json_validation(
            output_file,
            module_name=f"allof_required_inherited_options_{model_name}",
            model_name=model_name,
            valid_json='{"value":1}',
            invalid_json='{"value":0}',
            expected_error_type="greater_than_equal",
            expected_attribute_path=("value",),
            expected_attribute_value=1,
        )
    partial_payload = {
        "inline": {"code": "ok"},
        "mapping": {"item": {"code": "ok"}},
        "unionValue": {"code": "ok"},
        "booleanUnionValue": {"code": "ok"},
        "text": "abz",
        "number": 6,
    }
    for model_name in ("PartialContainerDerived", "ForwardPartialContainerDerived"):
        assert_generated_model_json_validation(
            output_file,
            module_name=f"allof_required_inherited_options_{model_name}",
            model_name=model_name,
            valid_json=json.dumps(partial_payload),
            invalid_json=json.dumps({**partial_payload, "mapping": {"item": {"code": "x"}}}),
            expected_error_type="string_too_short",
            expected_attribute_path=("unionValue", "code"),
            expected_attribute_value="ok",
        )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_options_partial_pattern",
        model_name="PartialContainerDerived",
        invalid_json=json.dumps({**partial_payload, "text": "abx"}),
        expected_error_type="string_pattern_mismatch",
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_options_partial_boolean_schema",
        model_name="PartialContainerDerived",
        invalid_json=json.dumps({**partial_payload, "booleanUnionValue": {"code": "x"}}),
        expected_error_type="string_too_short",
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_options_partial_max_length",
        model_name="PartialContainerDerived",
        invalid_json=json.dumps({**partial_payload, "text": "abcdefz"}),
        expected_error_type="string_too_long",
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_options_partial_multiple",
        model_name="PartialContainerDerived",
        invalid_json=json.dumps({**partial_payload, "number": 4}),
        expected_error_type="multiple_of",
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_options_partial_required",
        model_name="PartialContainerDerived",
        invalid_json=json.dumps({key: value for key, value in partial_payload.items() if key != "inline"}),
        expected_error_type="missing",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_options_c3_stable_order",
        model_name="C3StableOrderDerived",
        valid_json='{"orderedValue":true}',
        invalid_json='{"orderedValue":2}',
        expected_error_type="bool_parsing",
        expected_attribute_path=("orderedValue",),
        expected_attribute_value=True,
    )


@pytest.mark.parametrize("allof_merge_mode", [pytest.param(None, id="constraints"), pytest.param("all", id="all")])
def test_main_openapi_allof_required_inherited_options_without_option(
    output_file: Path, allof_merge_mode: str | None
) -> None:
    """Write the output of 0.86.0 for inherited field options without --intersect-allof-keywords."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_options.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--use-default",
            "--allof-class-hierarchy",
            "always",
            "--aliases",
            str(ALIASES_DATA_PATH / "allof_required_inherited_options.json"),
            "--serialization-aliases",
            str(ALIASES_DATA_PATH / "allof_required_inherited_serialization_options.json"),
            "--default-values",
            str(DEFAULT_VALUES_DATA_PATH / "allof_required_inherited_options.json"),
            *([] if allof_merge_mode is None else ["--allof-merge-mode", allof_merge_mode]),
        ],
    )


def test_main_openapi_allof_required_inherited_collision_msgspec(output_file: Path) -> None:
    """Keep inherited wire aliases distinct after resolving colliding Python field names."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_collision.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.MsgspecStruct.value,
            "--target-python-version",
            "3.11",
            "--allof-class-hierarchy",
            "always",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_allof_required_inherited_collisions_msgspec(output_file: Path) -> None:
    """Keep the Python name of every required inherited field that a derived property's name collides with."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_collisions.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *("--output-model-type", DataModelType.MsgspecStruct.value, "--target-python-version", "3.11"),
            *("--disable-timestamp", "--formatters", "builtin"),
        ],
    )
    with _generated_model(output_file, "allof_required_inherited_collisions", "CollisionDerived") as derived:
        decoded = msgspec.json.decode(b'{"x-y":"s","a-b":"t","x_y":1,"a_b":2}', type=derived)
        with pytest.raises(msgspec.ValidationError) as missing:
            msgspec.json.decode(b'{"x-y":"s"}', type=derived)
    assert_output(f"{decoded!r}\n{msgspec.json.encode(decoded).decode()}\n{missing.value}\n", name="payloads")


@pytest.mark.parametrize(
    ("read_write_mode"),
    [
        pytest.param("all", id="all"),
        pytest.param(
            "request-response",
            id="request-response",
        ),
    ],
)
def test_main_openapi_allof_required_inherited_rw_c3(
    output_file: Path,
    read_write_mode: str,
) -> None:
    """Flatten Request/Response fields with C3 winners and declaration-owner metadata."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_rw_c3.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--allof-class-hierarchy",
            "always",
            "--read-only-write-only-model-type",
            read_write_mode,
            "--use-title-as-name",
            "--aliases",
            str(ALIASES_DATA_PATH / "allof_required_inherited_rw_c3.json"),
            "--serialization-aliases",
            str(ALIASES_DATA_PATH / "allof_required_inherited_rw_c3_serialization.json"),
            "--use-serialization-alias",
        ],
        force_exec_validation=True,
    )
    for model_name, payload in (
        ("RwC3CombinedRequest", '{"c3Value":"ok","requestOnly":"request"}'),
        ("RwC3CombinedResponse", '{"c3Value":"ok","responseOnly":"response"}'),
    ):
        assert_generated_model_json_validation(
            output_file,
            module_name=f"allof_required_inherited_rw_c3_{model_name}",
            model_name=model_name,
            valid_json=payload,
            invalid_json='{"c3Value":"x"}',
            expected_error_type="string_too_short",
            expected_attribute_path=("c3Value",),
            expected_attribute_value="ok",
        )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_inherited_rw_c3_reversed_{read_write_mode}",
        model_name="RwC3ReversedRequest",
        valid_json='{"c3Value":2}',
        invalid_json='{"c3Value":"bad"}',
        expected_error_type="int_parsing",
        expected_attribute_path=("c3Value",),
        expected_attribute_value=2,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_inherited_rw_c3_diamond_{read_write_mode}",
        model_name="DiamondDerivedRequest",
        valid_json='{"diamondValue":2}',
        invalid_json='{"diamondValue":"bad"}',
        expected_error_type="int_parsing",
        expected_attribute_path=("diamondValue",),
        expected_attribute_value=2,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_inherited_rw_required_only_{read_write_mode}",
        model_name="RequiredOnlyDerivedRequest",
        valid_json='{"legacyValue":"ok"}',
        invalid_json='{"legacyValue":"x"}',
        expected_error_type="string_too_short",
        expected_attribute_path=("legacyValue",),
        expected_attribute_value="ok",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_inherited_rw_title_{read_write_mode}",
        model_name="TitleDerivedRequest",
        valid_json='{"renamedValue":"ok"}',
        invalid_json='{"renamedValue":"x"}',
        expected_error_type="string_too_short",
        expected_attribute_path=("renamedValue",),
        expected_attribute_value="ok",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_inherited_rw_chain_{read_write_mode}",
        model_name="ChainDerivedRequest",
        valid_json='{"detail":{"code":"ok"}}',
        invalid_json='{"detail":{"code":"x"}}',
        expected_error_type="string_too_short",
        expected_attribute_path=("detail", "code"),
        expected_attribute_value="ok",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_inherited_rw_mixed_{read_write_mode}",
        model_name="MixedGeneratedForwardDerivedRequest",
        valid_json='{"mixedValue":2}',
        invalid_json='{"mixedValue":0}',
        expected_error_type="greater_than_equal",
        expected_attribute_path=("mixedValue",),
        expected_attribute_value=2,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_inherited_rw_boolean_{read_write_mode}",
        model_name="BooleanDerivedRequest",
        valid_json='{"acceptsAnything":{"nested":true}}',
        invalid_json="{}",
        expected_error_type="missing",
    )


@pytest.mark.parametrize(
    "extra_args",
    [pytest.param([], id="required"), pytest.param(["--force-optional"], id="force-optional")],
)
def test_main_openapi_allof_required_inherited_rw_c3_dedupe_variants(output_file: Path, extra_args: list[str]) -> None:
    """Read the read/write facts of a base from its properties and its required names, unless --force-optional.

    With --dedupe-request-response-variants the schema graph decides which models split. Required names that the
    base does not declare count as fields without read/write flags, and --force-optional makes every field optional.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_rw_c3.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--allof-class-hierarchy",
            "always",
            "--read-only-write-only-model-type",
            "all",
            "--dedupe-request-response-variants",
            *extra_args,
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize("merge_mode", ["constraints", "all", "none"])
@pytest.mark.parametrize(
    ("read_write_mode", "force_optional"),
    [
        pytest.param(
            "all",
            False,
            id="all",
        ),
        pytest.param(
            "request-response",
            False,
            id="request-response",
        ),
        pytest.param(
            "all",
            True,
            id="all-force-optional",
        ),
        pytest.param(
            "request-response",
            True,
            id="request-response-force-optional",
        ),
    ],
)
def test_main_openapi_allof_required_inherited_nested_inline(
    output_file: Path,
    merge_mode: str,
    read_write_mode: str,
    force_optional: bool,
) -> None:
    """Resolve nested inline allOf parents before parsing sibling partial properties."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_nested_inline.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--allof-class-hierarchy",
            "always",
            "--allof-merge-mode",
            merge_mode,
            "--read-only-write-only-model-type",
            read_write_mode,
            *(["--force-optional"] if force_optional else []),
        ],
        force_exec_validation=True,
    )
    for model_name in (
        "BaseFirstDerivedRequest",
        "BaseFirstGrandchildRequest",
        "ForwardDerivedRequest",
        "ForwardGrandchildRequest",
        "DeepDerivedRequest",
        "DiamondDerivedRequest",
    ):
        assert_generated_model_json_validation(
            output_file,
            module_name=(
                f"allof_required_inherited_nested_inline_{read_write_mode}_{force_optional}_{merge_mode}_{model_name}"
            ),
            model_name=model_name,
            valid_json='{"detail":{"id":1}}',
            invalid_json='{"detail":{"id":"bad"}}',
            expected_error_type="int_parsing",
            expected_attribute_path=("detail", "id"),
            expected_attribute_value=1,
        )


def test_main_openapi_allof_required_inherited_rw_cycle(output_file: Path) -> None:
    """Terminate cyclic raw inheritance while retaining each declared request field."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_rw_cycle.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--allof-class-hierarchy",
            "always",
            "--read-only-write-only-model-type",
            "request-response",
        ],
        force_exec_validation=True,
    )
    valid_payload = '{"a":"ok","b":1}'
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_rw_cycle_a",
        model_name="CycleARequest",
        valid_json=valid_payload,
        invalid_json='{"a":"x","b":1}',
        expected_error_type="string_too_short",
        expected_attribute_path=("b",),
        expected_attribute_value=1,
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_rw_cycle_b",
        model_name="CycleARequest",
        invalid_json='{"a":"ok","b":0}',
        expected_error_type="greater_than_equal",
    )


@pytest.mark.parametrize(
    ("read_write_mode"),
    [
        pytest.param(None, id="standard"),
        pytest.param("all", id="read-write-all"),
        pytest.param(
            "request-response",
            id="request-response",
        ),
    ],
)
def test_main_openapi_allof_required_inherited_external(
    output_file: Path,
    read_write_mode: str | None,
) -> None:
    """Resolve inherited partial fields and nested references in their external document context."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_external" / "openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            *([] if read_write_mode is None else ["--read-only-write-only-model-type", read_write_mode]),
        ],
        force_exec_validation=True,
    )
    valid_payload = {
        "detail": {"code": "ok"},
        "mapping": {"item": {"code": "ok"}},
    }
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_inherited_external_{read_write_mode or 'standard'}",
        model_name="ExternalDerived",
        valid_json=json.dumps(valid_payload),
        invalid_json=json.dumps({**valid_payload, "mapping": {"item": {"code": "x"}}}),
        expected_error_type="string_too_short",
        expected_attribute_path=("detail", "code"),
        expected_attribute_value="ok",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_inherited_external_nested_{read_write_mode or 'standard'}",
        model_name="ExternalNestedWrapper" if read_write_mode is None else "ExternalNestedWrapperRequest",
        valid_json=json.dumps(valid_payload),
        invalid_json=json.dumps({**valid_payload, "detail": {"code": "x"}}),
        expected_error_type="string_too_short",
        expected_attribute_path=("mapping", "item", "code"),
        expected_attribute_value="ok",
    )
    if read_write_mode == "request-response":
        assert_generated_model_json_validation(
            output_file,
            module_name="allof_required_inherited_external_nested_response",
            model_name="ExternalNestedWrapperResponse",
            valid_json=json.dumps({**valid_payload, "responseOnly": "visible"}),
            invalid_json=json.dumps({**valid_payload, "responseOnly": 1}),
            expected_error_type="string_type",
            expected_attribute_path=("responseOnly",),
            expected_attribute_value="visible",
        )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_inherited_external_write_response_{read_write_mode or 'standard'}",
        model_name=("ExternalWriteOnlyWrapper" if read_write_mode is None else "ExternalWriteOnlyWrapperResponse"),
        valid_json=json.dumps(valid_payload),
        invalid_json=json.dumps({**valid_payload, "detail": {"code": "x"}}),
        expected_error_type="string_too_short",
        expected_attribute_path=("mapping", "item", "code"),
        expected_attribute_value="ok",
    )
    if read_write_mode == "request-response":
        assert_generated_model_json_validation(
            output_file,
            module_name="allof_required_inherited_external_write_request",
            model_name="ExternalWriteOnlyWrapperRequest",
            valid_json=json.dumps({**valid_payload, "requestOnly": "secret"}),
            invalid_json=json.dumps({**valid_payload, "requestOnly": 1}),
            expected_error_type="string_type",
            expected_attribute_path=("requestOnly",),
            expected_attribute_value="secret",
        )


def test_main_openapi_allof_boolean_member(output_file: Path) -> None:
    """Read a true member of allOf as no constraint, in local and external component schemas."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_boolean_member" / "openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "schemas",
            "paths",
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_boolean_member_owner",
        model_name="Owner",
        valid_json=json.dumps({"pet": {"kind": "Cat", "meow": True}}),
        invalid_json=json.dumps({"pet": {"kind": "Cat", "meow": "x"}}),
        expected_error_type="bool_parsing",
        expected_attribute_path=("pet", "meow"),
        expected_attribute_value=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_boolean_member_tag",
        model_name="Tag",
        valid_json=json.dumps({"name": "a"}),
        invalid_json=json.dumps({}),
        expected_error_type="missing",
        expected_attribute_path=("name",),
        expected_attribute_value="a",
    )


def test_main_openapi_allof_boolean_false_member_errors(output_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Reject a component schema whose allOf has a false member, which no value satisfies."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_boolean_false_member.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--formatters", "builtin"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="allOf contains a boolean false schema that makes the schema unsatisfiable",
        output_should_not_exist=True,
    )


@pytest.mark.parametrize("name", ["false_all_of_values", "false_values"])
def test_main_openapi_false_all_of_values(output_file: Path, name: str) -> None:
    """Read the additionalProperties and items that are an allOf holding false as false, in every schema site.

    ``false_all_of_values`` writes them as an allOf that holds false and ``false_values`` as false: both give the same
    module for component schemas, request and response bodies, and parameters with a schema or a content.
    """
    input_path = OPEN_API_DATA_PATH / f"{name}.yaml"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "schemas",
            "paths",
            "parameters",
            "--formatters",
            "builtin",
            "--custom-file-header",
            "# generated by datamodel-codegen",
        ],
    )
    operation = yaml.safe_load(input_path.read_text())["paths"]["/maps"]["put"]
    validator = Draft202012Validator(operation["parameters"][0]["schema"])
    validator.validate([])
    with pytest.raises(SchemaValidationError):
        validator.validate([1])
    validator = Draft202012Validator(operation["requestBody"]["content"]["application/json"]["schema"])
    validator.validate({})
    with pytest.raises(SchemaValidationError):
        validator.validate({"a": 1})
    assert_generated_model_json_validation(
        output_file,
        module_name=f"{name}_query",
        model_name="MapsPutParametersQuery",
        valid_json=json.dumps({"ids": [], "filter": {}}),
        invalid_json=json.dumps({"ids": [1]}),
        expected_error_type="too_long",
        expected_attribute_path=("ids",),
        expected_attribute_value=[],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"{name}_request",
        model_name="MapsPutRequest",
        valid_json=json.dumps({}),
        invalid_json=json.dumps({"a": 1}),
        expected_error_type="extra_forbidden",
    )


@pytest.mark.parametrize("name", ["false_all_of_keywords", "false_keywords"])
def test_main_openapi_false_all_of_keywords(output_file: Path, name: str) -> None:
    """Read the unevaluatedItems, patternProperties values and propertyNames that are an allOf holding false as false.

    ``false_all_of_keywords`` writes them as an allOf that holds false and ``false_keywords`` as false: both give the
    same module for component schemas, request and response bodies, and parameters with a schema or a content.
    """
    input_path = OPEN_API_DATA_PATH / f"{name}.yaml"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "schemas",
            "paths",
            "parameters",
            "--formatters",
            "builtin",
            "--custom-file-header",
            "# generated by datamodel-codegen",
        ],
    )
    operation = yaml.safe_load(input_path.read_text())["paths"]["/maps"]["put"]
    validator = Draft202012Validator(operation["parameters"][0]["schema"])
    validator.validate(["a"])
    with pytest.raises(SchemaValidationError):
        validator.validate(["a", "b"])
    validator = Draft202012Validator(operation["requestBody"]["content"]["application/json"]["schema"])
    validator.validate({"xa": "t"})
    with pytest.raises(SchemaValidationError):
        validator.validate({"ya": "t"})
    assert_generated_model_json_validation(
        output_file,
        module_name=f"{name}_query",
        model_name="MapsPutParametersQuery",
        valid_json=json.dumps({"ids": ["a"], "filter": {}}),
        invalid_json=json.dumps({"ids": ["a", "b"]}),
        expected_error_type="too_long",
        expected_attribute_path=("ids",),
        expected_attribute_value=["a"],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"{name}_request",
        model_name="MapsPutRequest",
        valid_json=json.dumps({"xa": "t"}),
        invalid_json=json.dumps({"ya": "t"}),
        expected_error_type="string_pattern_mismatch",
    )


@pytest.mark.parametrize(
    "schema_name",
    [
        pytest.param("allof_no_merge_boolean_false_literal", id="literal"),
        pytest.param("allof_no_merge_boolean_false_ref", id="ref"),
        pytest.param("allof_no_merge_boolean_false_nested", id="nested-ref"),
    ],
)
@pytest.mark.parametrize(
    ("field_constraints", "use_annotated"),
    [(False, False), (True, False), (True, True)],
    ids=["standard", "field-constraints", "annotated"],
)
def test_main_openapi_allof_no_merge_boolean_false_schema_errors(
    output_file: Path,
    schema_name: str,
    *,
    field_constraints: bool,
    use_annotated: bool,
) -> None:
    """Reject literal, referenced, and nested false branches in inherited allOf schemas."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{schema_name}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--allof-merge-mode",
            "none",
            *(["--field-constraints"] if field_constraints else []),
            *(["--use-annotated"] if use_annotated else []),
        ],
        expected_exit=Exit.ERROR,
        output_should_not_exist=True,
    )


@pytest.mark.parametrize(
    ("field_constraints", "use_annotated", "expected_suffix"),
    [
        (False, False, "standard"),
        (True, False, "field_constraints"),
        (True, True, "annotated"),
    ],
    ids=["standard", "field-constraints", "annotated"],
)
def test_main_openapi_allof_no_merge_external_relative_nested_ref(
    output_file: Path,
    expected_suffix: str,
    *,
    field_constraints: bool,
    use_annotated: bool,
) -> None:
    """Resolve nested inherited refs once in the external schema's defining scope."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_no_merge_external_relative" / "openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--allof-merge-mode",
            "none",
            *(["--field-constraints"] if field_constraints else []),
            *(["--use-annotated"] if use_annotated else []),
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_no_merge_external_relative_nested_ref_{expected_suffix}",
        model_name="ScopedChild",
        valid_json='{"values":["x"]}',
        invalid_json='{"values":[""]}',
        expected_error_type="string_too_short",
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name=f"allof_no_merge_external_relative_nested_ref_type_{expected_suffix}",
        model_name="ScopedChild",
        invalid_json='{"values":[1]}',
        expected_error_type="string_type",
    )


@pytest.mark.parametrize(
    ("field_constraints", "use_annotated", "expected_suffix"),
    [
        (False, False, "standard"),
        (True, False, "field_constraints"),
        (True, True, "annotated"),
    ],
    ids=["standard", "field-constraints", "annotated"],
)
def test_main_openapi_allof_no_merge_recursive_constraints(
    output_file: Path,
    expected_suffix: str,
    *,
    field_constraints: bool,
    use_annotated: bool,
) -> None:
    """Apply finite child override paths through recursive inherited types."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_no_merge_recursive_constraints.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--allof-merge-mode",
            "none",
            *(["--field-constraints"] if field_constraints else []),
            *(["--use-annotated"] if use_annotated else []),
        ],
        force_exec_validation=True,
    )
    valid_payload = {
        "nextValue": {
            "name": "root",
            "count": 1,
            "next": {"name": "ok", "count": 2},
        },
        "childrenValue": {
            "name": "root",
            "count": 1,
            "children": [{"name": "ok", "count": 2}],
        },
        "deepValue": {
            "name": "root",
            "count": 1,
            "next": {
                "name": "middle",
                "count": 2,
                "children": [
                    {
                        "name": "leaf",
                        "count": 3,
                        "next": {"name": "ok", "count": 4},
                    }
                ],
            },
        },
    }
    module_suffix = f"allof_no_merge_recursive_constraints_{expected_suffix}"
    assert_generated_model_json_validation(
        output_file,
        module_name=module_suffix,
        model_name="RecursiveChild",
        valid_json=json.dumps(valid_payload),
        invalid_json=json.dumps({
            **valid_payload,
            "nextValue": {
                **valid_payload["nextValue"],
                "next": {"name": "x", "count": 2},
            },
        }),
        expected_error_type="string_too_short",
    )
    for case_name, field_name, invalid_value, expected_error_type in (
        (
            "children",
            "childrenValue",
            {
                **valid_payload["childrenValue"],
                "children": [{"name": "x", "count": 2}],
            },
            "string_too_short",
        ),
        (
            "deep",
            "deepValue",
            {
                **valid_payload["deepValue"],
                "next": {
                    **valid_payload["deepValue"]["next"],
                    "children": [
                        {
                            "name": "leaf",
                            "count": 3,
                            "next": {"name": "x", "count": 4},
                        }
                    ],
                },
            },
            "string_too_short",
        ),
        (
            "required",
            "nextValue",
            {
                **valid_payload["nextValue"],
                "next": {"name": "ok"},
            },
            "missing",
        ),
    ):
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"{module_suffix}_{case_name}",
            model_name="RecursiveChild",
            invalid_json=json.dumps({**valid_payload, field_name: invalid_value}),
            expected_error_type=expected_error_type,
        )


@pytest.mark.parametrize("merge_mode", ["constraints", "all", "none"])
@pytest.mark.parametrize(
    ("field_constraints", "use_annotated"),
    [(False, False), (True, False), (True, True)],
    ids=["standard", "field-constraints", "annotated"],
)
def test_main_openapi_allof_partial_unconstrained_schemas(
    output_file: Path,
    merge_mode: str,
    *,
    field_constraints: bool,
    use_annotated: bool,
) -> None:
    """Preserve inherited types while honoring child partial-schema precedence."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_partial_unconstrained_schemas.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--allof-merge-mode",
            merge_mode,
            "--strict-nullable",
            "--use-tuple-for-fixed-items",
            "--intersect-allof-keywords",
            *(["--field-constraints"] if field_constraints else []),
            *(["--use-annotated"] if use_annotated else []),
        ],
        force_exec_validation=True,
    )
    valid_payload = {
        "arrayValue": [{"code": "ok"}],
        "mappingValue": {"item": {"code": "ok"}},
        "anyEmptyValue": {"code": "ok"},
        "anyTrueValue": {"code": "ok"},
        "oneEmptyValue": {"code": "ok"},
        "oneTrueValue": {"code": "ok"},
        "allEmptyValue": {"code": "ok"},
        "allTrueValue": {"code": "ok"},
        "nullableValue": {"code": "ok"},
        "nullableObjectValue": {"code": "ok"},
        "directScalarValue": "ab",
        "directScalarInferred": "ab",
        "inlineScalarInferred": "ab",
        "scalarArrayInferred": ["ab"],
        "scalarMappingInferred": {"item": "ab"},
        "scalarDeepInferred": [["ab"]],
        "scalarArrayRootInferred": ["ab", "cd"],
        "scalarMappingRootInferred": {"item": "ab", "other": "cd"},
        "arrayNeutralComposition": [{"code": "ok"}],
        "mappingNeutralComposition": {"item": {"code": "ok"}},
        "deepArrayNeutralComposition": [[{"code": "ok"}]],
        "scalarArrayWeaker": ["ab"],
        "scalarMappingWeaker": {"item": "ab"},
        "scalarDeepWeaker": [["ab"]],
        "prefixItemsNeutral": ["ab", 1],
        "legacyItemsNeutral": ["ab", 1],
        "unevaluatedItemsNeutral": ["ab", 1],
        "inlineObjectNeutral": {"code": "ab"},
        "refObjectNeutral": {"code": "ab"},
    }
    constraint_style = "annotated" if use_annotated else "field_constraints" if field_constraints else "standard"
    module_suffix = f"{merge_mode}_{constraint_style}"
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_partial_unconstrained_{module_suffix}",
        model_name="Child",
        valid_json=json.dumps(valid_payload),
        invalid_json=json.dumps({
            field_name: value for field_name, value in valid_payload.items() if field_name != "directScalarValue"
        }),
        expected_error_type="missing",
        expected_attribute_path=("directScalarValue",),
        expected_attribute_value="ab",
    )
    for field_name in (
        "directScalarInferred",
        "inlineScalarInferred",
        "scalarArrayInferred",
        "scalarMappingInferred",
        "scalarDeepInferred",
        "scalarArrayRootInferred",
        "scalarMappingRootInferred",
    ):
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"allof_partial_unconstrained_{module_suffix}_{field_name}_missing",
            model_name="Child",
            invalid_json=json.dumps({name: value for name, value in valid_payload.items() if name != field_name}),
            expected_error_type="missing",
        )
    invalid_values_by_field: dict[str, object] = {
        "arrayValue": [{"code": "x"}],
        "mappingValue": {"item": {"code": "x"}},
        "anyEmptyValue": {"code": "x"},
        "anyTrueValue": {"code": "x"},
        "oneEmptyValue": {"code": "x"},
        "oneTrueValue": {"code": "x"},
        "allEmptyValue": {"code": "x"},
        "allTrueValue": {"code": "x"},
        "nullableValue": {"code": "x"},
        "nullableObjectValue": {"code": "x"},
        "directScalarValue": "",
        "directScalarInferred": "",
        "inlineScalarInferred": "",
        "scalarArrayInferred": [""],
        "scalarMappingInferred": {"item": ""},
        "scalarDeepInferred": [[""]],
        "arrayNeutralComposition": [{"code": "x"}],
        "mappingNeutralComposition": {"item": {"code": "x"}},
        "deepArrayNeutralComposition": [[{"code": "x"}]],
        "scalarArrayWeaker": [""],
        "scalarMappingWeaker": {"item": ""},
        "scalarDeepWeaker": [[""]],
        "inlineObjectNeutral": {"code": "x"},
        "refObjectNeutral": {"code": "x"},
    }
    for field_name in valid_payload:
        if (invalid_value := invalid_values_by_field.get(field_name)) is None:
            continue
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"allof_partial_unconstrained_{module_suffix}_{field_name}",
            model_name="Child",
            invalid_json=json.dumps({**valid_payload, field_name: invalid_value}),
            expected_error_type="string_too_short",
        )
    type_errors_by_field: dict[str, object] = {
        "directScalarInferred": 1,
        "inlineScalarInferred": 1,
        "scalarArrayInferred": [1],
        "scalarMappingInferred": {"item": 1},
        "scalarDeepInferred": [[1]],
        "scalarArrayRootInferred": [1],
        "scalarMappingRootInferred": {"item": 1},
    }
    for field_name, invalid_value in type_errors_by_field.items():
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"allof_partial_unconstrained_{module_suffix}_{field_name}_type",
            model_name="Child",
            invalid_json=json.dumps({**valid_payload, field_name: invalid_value}),
            expected_error_type="string_type",
        )
    for field_name, invalid_value in (
        ("scalarArrayRootInferred", []),
        ("scalarMappingRootInferred", {}),
    ):
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"allof_partial_unconstrained_{module_suffix}_{field_name}_length",
            model_name="Child",
            invalid_json=json.dumps({**valid_payload, field_name: invalid_value}),
            expected_error_type="too_short",
        )

    for field_name in ("prefixItemsNeutral", "legacyItemsNeutral", "unevaluatedItemsNeutral"):
        for case_name, invalid_value, expected_error_type in (
            ("tail", ["ab", 1, "tail"], "too_long"),
            ("item", ["x", 1], "string_too_short"),
        ):
            assert_generated_model_json_invalid(
                output_file,
                module_name=f"allof_partial_unconstrained_{module_suffix}_{field_name}_{case_name}",
                model_name="Child",
                invalid_json=json.dumps({**valid_payload, field_name: invalid_value}),
                expected_error_type=expected_error_type,
            )


@pytest.mark.parametrize("merge_mode", ["constraints", "all", "none"])
@pytest.mark.parametrize(
    ("field_constraints", "use_annotated"),
    [(False, False), (True, False), (True, True)],
    ids=["standard", "field-constraints", "annotated"],
)
def test_main_openapi_allof_partial_unconstrained_schemas_without_option(
    output_file: Path,
    merge_mode: str,
    *,
    field_constraints: bool,
    use_annotated: bool,
) -> None:
    """Write the output of 0.86.0 for partial allOf schemas without --intersect-allof-keywords.

    The keyword of the last part wins, so the inherited constraints of a property stay out of its override.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_partial_unconstrained_schemas.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--allof-merge-mode",
            merge_mode,
            "--strict-nullable",
            "--use-tuple-for-fixed-items",
            *(["--field-constraints"] if field_constraints else []),
            *(["--use-annotated"] if use_annotated else []),
        ],
    )


@pytest.mark.parametrize(
    ("field_constraints", "use_annotated", "expected_suffix"),
    [
        (False, False, "standard"),
        (True, False, "field_constraints"),
        (True, True, "annotated"),
    ],
    ids=["standard", "field-constraints", "annotated"],
)
def test_main_openapi_allof_no_merge_constraint_type_shape(
    output_file: Path,
    expected_suffix: str,
    *,
    field_constraints: bool,
    use_annotated: bool,
) -> None:
    """Apply child constraints only to compatible inherited JSON type shapes.

    A UUID takes no length, so the ``minLength`` beside a reference to one is left out with a warning.
    """
    with warnings.catch_warnings(record=True) as recorded_warnings:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "allof_no_merge_constraint_type_shape.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                DataModelType.PydanticV2BaseModel.value,
                "--target-python-version",
                "3.10",
                "--formatters",
                "builtin",
                "--allof-merge-mode",
                "none",
                "--use-tuple-for-fixed-items",
                *(["--field-constraints"] if field_constraints else []),
                *(["--use-annotated"] if use_annotated else []),
            ],
            force_exec_validation=True,
        )
    if field_constraints:
        assert_warnings_contain(recorded_warnings, "Pydantic does not take min_length on UUID; RefSiblingValue ")
    valid_payload = {
        "enumValue": "a",
        "constValue": "a",
        "uuidValue": "a",
        "singleAnyValue": "a",
        "singleOneValue": "a",
        "mixedValue": "a",
        "integerValue": 1,
        "stringValue": "a",
        "arrayValue": [1],
        "numberValue": 1.5,
        "booleanValue": True,
        "tupleValue": ["a", 1],
        "containsTrueValue": ["a"],
        "containsFalseValue": ["a"],
        "containsCountValue": ["a", "b"],
        "propertyNamesValue": {"key": "value"},
        "nullableValue": None,
        "nonNullableValue": "a",
        "refSiblingValue": "a",
        "unconstrainedUnionValue": 1,
        "mixedUntypedEnumValue": "a",
        "nullableTypeListValue": "a",
        "nullableAnyValue": "a",
        "nullableOneValue": "a",
        "nullableArrayValue": ["a"],
        "nullableMappingValue": {"key": "a"},
        "unionArrayItemsValue": ["a"],
        "unionArrayContainsValue": ["a"],
        "unionArrayLengthValue": ["a"],
        "unionObjectValuesValue": {"key": "a"},
        "unionObjectNamesValue": {"key": "a"},
        "unionObjectCountValue": {"key": "a"},
        "nestedObjectValue": {
            "detail": {"code": "a", "count": 1},
            "label": "node",
        },
        "itemsTrueValue": [1],
        "mappingTrueValue": {"key": 1},
        "directTrueValue": 1,
        "anyFalseValue": "a",
        "oneFalseValue": "a",
    }
    module_suffix = f"allof_no_merge_constraint_type_shape_{expected_suffix}"
    assert_generated_model_json_validation(
        output_file,
        module_name=module_suffix,
        model_name="Child",
        valid_json=json.dumps(valid_payload),
        invalid_json=json.dumps({**valid_payload, "enumValue": ""}),
        expected_error_type="string_too_short",
        expected_attribute_path=("integerValue",),
        expected_attribute_value=1,
    )
    for field_name, expected_error_type in (
        ("constValue", "string_too_short"),
        ("uuidValue", "string_too_short"),
        ("singleAnyValue", "string_too_short"),
        ("singleOneValue", "string_too_short"),
        ("mixedValue", "string_too_short"),
        ("refSiblingValue", "string_too_short"),
        ("mixedUntypedEnumValue", "int_parsing"),
    ):
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"{module_suffix}_{field_name}",
            model_name="Child",
            invalid_json=json.dumps({**valid_payload, field_name: ""}),
            expected_error_type=expected_error_type,
        )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"{module_suffix}_mixed_integer",
        model_name="Child",
        valid_json=json.dumps({**valid_payload, "mixedValue": 1}),
        invalid_json=json.dumps({**valid_payload, "mixedValue": ""}),
        expected_error_type="string_too_short",
        expected_attribute_path=("integerValue",),
        expected_attribute_value=1,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"{module_suffix}_unconstrained_null",
        model_name="Child",
        valid_json=json.dumps({**valid_payload, "unconstrainedUnionValue": None}),
        invalid_json=json.dumps({
            name: value for name, value in valid_payload.items() if name != "unconstrainedUnionValue"
        }),
        expected_error_type="missing",
        expected_attribute_path=("integerValue",),
        expected_attribute_value=1,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"{module_suffix}_mixed_untyped_integer",
        model_name="Child",
        valid_json=json.dumps({**valid_payload, "mixedUntypedEnumValue": 1}),
        invalid_json=json.dumps({**valid_payload, "mixedUntypedEnumValue": ""}),
        expected_error_type="int_parsing",
        expected_attribute_path=("integerValue",),
        expected_attribute_value=1,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"{module_suffix}_boolean_true",
        model_name="Child",
        valid_json=json.dumps({
            **valid_payload,
            "itemsTrueValue": [None, 1, {}],
            "mappingTrueValue": {"none": None, "integer": 1, "object": {}},
            "directTrueValue": None,
        }),
        invalid_json=json.dumps({name: value for name, value in valid_payload.items() if name != "directTrueValue"}),
        expected_error_type="missing",
        expected_attribute_path=("integerValue",),
        expected_attribute_value=1,
    )
    for field_name, invalid_value, expected_error_type in (
        ("nullableValue", "", "string_too_short"),
        ("nonNullableValue", None, "string_type"),
        ("nullableTypeListValue", None, "string_type"),
        ("nullableAnyValue", None, "string_type"),
        ("nullableOneValue", None, "string_type"),
        ("nullableArrayValue", [None], "string_type"),
        ("nullableMappingValue", {"key": None}, "string_type"),
        ("unionArrayItemsValue", [""], "string_too_short"),
        ("unionArrayContainsValue", [], "too_short"),
        ("unionArrayLengthValue", [], "too_short"),
        ("unionObjectValuesValue", {"key": ""}, "string_too_short"),
        ("unionObjectNamesValue", {"": "value"}, "string_too_short"),
        ("unionObjectCountValue", {}, "too_short"),
        ("containsTrueValue", [], "too_short"),
        ("containsCountValue", ["a"], "too_short"),
        ("containsFalseValue", "a", "list_type"),
        ("propertyNamesValue", {"": "value"}, "string_too_short"),
        ("propertyNamesValue", {"key": 1}, "string_type"),
        ("anyFalseValue", "", "string_too_short"),
        ("oneFalseValue", "", "string_too_short"),
    ):
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"{module_suffix}_{field_name}_{expected_error_type}",
            model_name="Child",
            invalid_json=json.dumps({**valid_payload, field_name: invalid_value}),
            expected_error_type=expected_error_type,
        )
    for field_name in (
        "unionArrayItemsValue",
        "unionArrayContainsValue",
        "unionArrayLengthValue",
        "unionObjectValuesValue",
        "unionObjectNamesValue",
        "unionObjectCountValue",
    ):
        assert_generated_model_json_validation(
            output_file,
            module_name=f"{module_suffix}_{field_name}_scalar_branch",
            model_name="Child",
            valid_json=json.dumps({**valid_payload, field_name: "a"}),
            invalid_json=json.dumps({**valid_payload, field_name: None}),
            expected_error_type="list_type" if "Array" in field_name else "dict_type",
            expected_attribute_path=("integerValue",),
            expected_attribute_value=1,
        )
    for case_name, nested_value, expected_error_type in (
        (
            "code_constraint",
            {"detail": {"code": "", "count": 1}, "label": "node"},
            "string_too_short",
        ),
        (
            "detail_required",
            {"detail": {"code": "a"}, "label": "node"},
            "missing",
        ),
        (
            "node_required",
            {"detail": {"code": "a", "count": 1}},
            "missing",
        ),
    ):
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"{module_suffix}_nested_object_{case_name}",
            model_name="Child",
            invalid_json=json.dumps({**valid_payload, "nestedObjectValue": nested_value}),
            expected_error_type=expected_error_type,
        )
    for invalid_tuple, expected_error_type in (
        (["", 1], "string_too_short"),
        ([1, "a"], "string_type"),
        ([], "missing"),
    ):
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"{module_suffix}_tuple_{expected_error_type}",
            model_name="Child",
            invalid_json=json.dumps({**valid_payload, "tupleValue": invalid_tuple}),
            expected_error_type=expected_error_type,
        )


@pytest.mark.parametrize(
    ("output_model_type", "expected_name"),
    [
        *BACKEND_GOLDEN_CASES,
        pytest.param(
            DataModelType.PydanticV2Dataclass.value,
            "pydantic_v2_dataclass",
            id="pydantic-v2-dataclass",
        ),
    ],
)
def test_main_openapi_allof_no_merge_backend_types(
    output_file: Path,
    output_model_type: str,
    expected_name: str,
) -> None:
    """Keep inferred no-merge scalar and container types across output backends."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_no_merge_backend_types.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *BACKEND_GOLDEN_TARGET_ARGS,
            "--output-model-type",
            output_model_type,
            "--allof-merge-mode",
            "none",
        ],
        force_exec_validation=True,
    )
    match DataModelType(output_model_type):
        case DataModelType.PydanticV2BaseModel | DataModelType.PydanticV2Dataclass:
            pass
        case _:
            return
    valid_payload = {
        "direct": "a",
        "inline": "a",
        "array": ["a"],
        "mapping": {"item": "a"},
        "deep": [["a"]],
        "arrayRoot": ["ab"],
        "mappingRoot": {"item": "ab"},
    }
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_no_merge_backend_types_{expected_name}",
        model_name="Child",
        valid_json=json.dumps(valid_payload),
        invalid_json=json.dumps({**valid_payload, "direct": ""}),
        expected_error_type="string_too_short",
        expected_attribute_path=("inline",),
        expected_attribute_value="a",
    )


def test_main_openapi_allof_inherited_constraint_composition_isolation(
    output_file: Path,
) -> None:
    """Keep child-only composition output independent from unrelated inheritance."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_inherited_constraint_composition_isolation.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--allof-class-hierarchy",
            "always",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("read_write_mode"),
    [
        pytest.param("all", id="all"),
        pytest.param(
            "request-response",
            id="request-response",
        ),
    ],
)
def test_main_openapi_allof_required_inherited_model_references_read_write(
    output_file: Path,
    read_write_mode: str,
) -> None:
    """Preserve inherited models when read-only and write-only variants are split."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_model_references.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--snake-case-field",
            "--use-default",
            "--default-values",
            str(DEFAULT_VALUES_DATA_PATH / "allof_required_inherited_model_references.json"),
            "--read-only-write-only-model-type",
            read_write_mode,
        ],
        force_exec_validation=True,
    )
    request_payload = {
        "contactDetails": {"name": "Ada"},
        "packages": [{"labelId": "label-1", "alternativeIdentifiers": ["alt-1"]}],
        "package": {"sku": "sku-1"},
        "trackingCode": "track-1",
        "pickupWindow": {"startAt": 1, "endAt": 2},
        "fallbackField": True,
    }
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_request",
        model_name="ScheduledPickupRequest",
        valid_json=json.dumps(request_payload),
        invalid_json=json.dumps({**request_payload, "contactDetails": {"name": ""}}),
        expected_error_type="string_too_short",
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_request_parent_field",
        model_name="ScheduledPickupRequest",
        invalid_json=json.dumps({**request_payload, "contactDetails": {"name": "Ada", "legacyName": 1}}),
        expected_error_type="string_type",
    )
    response_payload = {
        "contactDetails": {"name": "Ada"},
        "events": [{"latitude": 45}],
        "packages": [{"labelId": "label-1", "alternativeIdentifiers": ["alt-1"]}],
        "package": {"sku": "sku-1"},
        "trackingCode": "track-1",
        "fallbackField": True,
    }
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_response",
        model_name="ScheduledPickupResponse",
        valid_json=json.dumps(response_payload),
        invalid_json=json.dumps({**response_payload, "events": [{"latitude": 91}]}),
        expected_error_type="less_than_equal",
    )
    forward_request_payload = {
        "detail": {"code": "ready"},
        "forwardWindow": {"startAt": 1},
    }
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_forward_request",
        model_name="ForwardDeclaredPickupRequest",
        valid_json=json.dumps(forward_request_payload),
        invalid_json=json.dumps({**forward_request_payload, "detail": {"code": ""}}),
        expected_error_type="string_too_short",
    )
    forward_response_payload = {
        "detail": {"code": "ready"},
        "forwardEvents": [{"latitude": 45}],
    }
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_forward_response",
        model_name="ForwardDeclaredPickupResponse",
        valid_json=json.dumps(forward_response_payload),
        invalid_json=json.dumps({**forward_response_payload, "forwardEvents": [{"latitude": 91}]}),
        expected_error_type="less_than_equal",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_forward_base_request",
        model_name="ForwardBasePickupRequest",
        valid_json=json.dumps(forward_request_payload),
        invalid_json=json.dumps({**forward_request_payload, "forwardWindow": {"startAt": -1}}),
        expected_error_type="greater_than_equal",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_forward_base_response",
        model_name="ForwardBasePickupResponse",
        valid_json=json.dumps(forward_response_payload),
        invalid_json=json.dumps({**forward_response_payload, "forwardEvents": [{"latitude": 91}]}),
        expected_error_type="less_than_equal",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_forward_partial_request",
        model_name="ForwardPartialPickupRequest",
        valid_json=json.dumps(forward_request_payload),
        invalid_json=json.dumps({**forward_request_payload, "detail": {"code": ""}}),
        expected_error_type="string_too_short",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="allof_required_inherited_forward_partial_response",
        model_name="ForwardPartialPickupResponse",
        valid_json=json.dumps(forward_response_payload),
        invalid_json=json.dumps({**forward_response_payload, "forwardEvents": [{"latitude": 91}]}),
        expected_error_type="less_than_equal",
    )


@pytest.mark.parametrize(
    ("read_write_mode"),
    [
        pytest.param(
            "all",
            id="all",
        ),
        pytest.param(
            "request-response",
            id="request-response",
        ),
    ],
)
def test_main_openapi_allof_required_inherited_model_references_read_write_reuse(
    output_file: Path,
    read_write_mode: str,
) -> None:
    """Keep variant references canonical when reused models are collapsed."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_model_references.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--snake-case-field",
            "--use-default",
            "--default-values",
            str(DEFAULT_VALUES_DATA_PATH / "allof_required_inherited_model_references.json"),
            "--read-only-write-only-model-type",
            read_write_mode,
            "--reuse-model",
            "--collapse-reuse-models",
        ],
        force_exec_validation=True,
    )
    request_payload = {
        "contactDetails": {"name": "Ada"},
        "packages": [{"labelId": "label-1", "alternativeIdentifiers": ["alt-1"]}],
        "package": {"sku": "sku-1"},
        "trackingCode": "track-1",
        "pickupWindow": {"startAt": 1, "endAt": 2},
        "fallbackField": True,
    }
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_inherited_read_write_reuse_request_{read_write_mode}",
        model_name="ScheduledPickupRequest",
        valid_json=json.dumps(request_payload),
        invalid_json=json.dumps({**request_payload, "contactDetails": {"name": ""}}),
        expected_error_type="string_too_short",
    )
    response_payload = {
        "contactDetails": {"name": "Ada"},
        "events": [{"latitude": 45}],
        "packages": [{"labelId": "label-1", "alternativeIdentifiers": ["alt-1"]}],
        "package": {"sku": "sku-1"},
        "trackingCode": "track-1",
        "fallbackField": True,
    }
    assert_generated_model_json_validation(
        output_file,
        module_name=f"allof_required_inherited_read_write_reuse_response_{read_write_mode}",
        model_name="ScheduledPickupResponse",
        valid_json=json.dumps(response_payload),
        invalid_json=json.dumps({**response_payload, "events": [{"latitude": 91}]}),
        expected_error_type="less_than_equal",
    )


@pytest.mark.parametrize(
    ("option", "read_write_mode", "expected_name"),
    [
        pytest.param("--reuse-model", None, "reuse_model", id="reuse-model"),
        pytest.param(
            "--collapse-root-models",
            None,
            "collapse_root_models",
            id="collapse-root-models",
        ),
        pytest.param(
            "--collapse-root-models",
            "request-response",
            "collapse_root_models_request_response",
            id="collapse-root-models-request-response",
        ),
    ],
)
def test_main_openapi_allof_required_inherited_model_reference_transforms(
    output_file: Path,
    option: str,
    read_write_mode: str | None,
    expected_name: str,
) -> None:
    """Keep canonical inherited references through model reuse and root collapse."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_required_inherited_model_references.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--snake-case-field",
            "--use-default",
            "--default-values",
            str(DEFAULT_VALUES_DATA_PATH / "allof_required_inherited_model_references.json"),
            *([] if read_write_mode is None else ["--read-only-write-only-model-type", read_write_mode]),
            option,
        ],
        force_exec_validation=True,
    )
    payload = {
        "contactDetails": {"name": "Ada"},
        "events": [{"latitude": 45}],
        "packages": [{"labelId": "label-1", "alternativeIdentifiers": ["alt-1"]}],
        "package": {"sku": "sku-1"},
        "trackingCode": "track-1",
        "pickupWindow": {"startAt": 1, "endAt": 2},
        "fallbackField": True,
    }
    expected_error_type = ""
    model_name = "ScheduledPickup"
    match option, read_write_mode:
        case "--reuse-model", None:
            payload["events"] = [{"latitude": 91}]
            expected_error_type = "less_than_equal"
            model_name = "ScheduledPickup"
        case "--collapse-root-models", None:
            payload["trackingCode"] = ""
            expected_error_type = "string_too_short"
            model_name = "ScheduledPickup"
        case "--collapse-root-models", "request-response":
            payload.pop("events")
            payload["trackingCode"] = ""
            expected_error_type = "string_too_short"
            model_name = "ScheduledPickupRequest"
        case _:  # pragma: no cover
            raise ValueError((option, read_write_mode))
    assert_generated_model_json_invalid(
        output_file,
        module_name=f"allof_required_inherited_{expected_name}",
        model_name=model_name,
        invalid_json=json.dumps(payload),
        expected_error_type=expected_error_type,
    )


def test_main_openapi_allof_partial_override_inherited_types(output_file: Path) -> None:
    """Test OpenAPI allOf partial overrides inherit parent field types."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_partial_override_inherited_types.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_allof_partial_override_array_items(output_file: Path) -> None:
    """Test OpenAPI allOf partial overrides inherit parent array item types."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_partial_override_array_items.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_allof_partial_override_array_items_no_parent(output_file: Path) -> None:
    """Test OpenAPI allOf with array field not present in parent schema."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_partial_override_array_items_no_parent.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_allof_partial_override_non_array_field(output_file: Path) -> None:
    """Test OpenAPI allOf partial override with non-array fields for coverage."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_partial_override_non_array_field.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_allof_partial_override_nested_array_items(output_file: Path) -> None:
    """Test OpenAPI allOf partial override with nested arrays for coverage."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_partial_override_nested_array_items.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_allof_partial_override_deeply_nested_array(output_file: Path) -> None:
    """Test OpenAPI allOf partial override with 3-level nested arrays for while loop coverage."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_partial_override_deeply_nested_array.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_allof_partial_override_simple_list_any(output_file: Path) -> None:
    """Test OpenAPI allOf partial override with simple List[Any] - while loop NOT entered."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_partial_override_simple_list_any.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_allof_partial_override_unique_items(output_file: Path) -> None:
    """Test OpenAPI allOf partial override inherits uniqueItems from parent."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_partial_override_unique_items.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--use-unique-items-as-set", "--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.cli_doc(
    options=["--allof-merge-mode"],
    option_description="""Merge all properties from parent schemas in allOf.

The `--allof-merge-mode` flag controls how parent schema properties are merged
in allOf compositions. With `all` mode, constraints plus annotations (default,
examples) are merged from parent properties. This ensures child schemas inherit
all metadata from parents.""",
    input_schema="openapi/allof_materialize_defaults.yaml",
    cli_args=["--allof-merge-mode", "all"],
    golden_output="main/openapi/main_openapi/allof_merge_mode_all.py",
)
def test_main_openapi_allof_merge_mode_all(output_file: Path) -> None:
    """Merge all properties from parent schemas in allOf.

    The `--allof-merge-mode` flag controls how parent schema properties are merged
    in allOf compositions. With `all` mode, constraints plus annotations (default,
    examples) are merged from parent properties. This ensures child schemas inherit
    all metadata from parents.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_materialize_defaults.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--allof-merge-mode", "all"],
    )


@pytest.mark.cli_doc(
    options=["--allof-merge-mode"],
    option_description="""Disable property merging from parent schemas in allOf.

With `none` mode, no fields are merged from parent properties. This is useful
when you want child schemas to define all their own constraints without inheriting
from parents.""",
    input_schema="openapi/allof_merge_mode_none.yaml",
    cli_args=["--allof-merge-mode", "none"],
    golden_output="main/openapi/main_openapi/allof_merge_mode_none.py",
    comparison_output="main/openapi/main_openapi/allof_merge_mode_all.py",
)
def test_main_openapi_allof_merge_mode_none(output_file: Path) -> None:
    """Disable property merging from parent schemas in allOf.

    With `none` mode, no fields are merged from parent properties. This is useful
    when you want child schemas to define all their own constraints without inheriting
    from parents.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_merge_mode_none.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--allof-merge-mode", "none"],
    )


def test_main_openapi_allof_property_bool_schema(output_file: Path) -> None:
    """Test OpenAPI allOf with bool property schema (e.g., `allowed: true`)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_property_bool_schema.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_allof_parent_no_properties(output_file: Path) -> None:
    """Test OpenAPI allOf with parent schema having no properties."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_parent_no_properties.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_allof_parent_bool_property(output_file: Path) -> None:
    """Test OpenAPI allOf with parent having bool property schema (true/false)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_parent_bool_property.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_allof_multiple_parents_same_property(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_multiple_parents_same_property.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_allof_with_required_inherited_edge_cases(output_file: Path) -> None:
    """Test OpenAPI generation with allOf edge cases for branch coverage."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_with_required_inherited_edge_cases.yaml",
        output_path=output_file,
        input_file_type="openapi",
        force_exec_validation=True,
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_required_inherited_additional_properties",
        model_name="MultipleAdditionalProps",
        invalid_json='{"key":{"id":"bad"}}',
        expected_error_type="int_parsing",
    )


@LEGACY_BLACK_SKIP
def test_main_openapi_allof_with_required_inherited_coverage(output_file: Path) -> None:
    """Test OpenAPI generation with allOf coverage for edge case branches."""
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "allof_with_required_inherited_coverage.yaml",
            output_path=output_file,
            input_file_type="openapi",
        )
        # Verify the warning was raised for $ref combined with constraints
        assert_warnings_contain(w, "allOf combines $ref")


def test_main_use_default_kwarg(output_file: Path) -> None:
    """Test OpenAPI generation with use default kwarg."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--use-default-kwarg"],
    )


@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param(
            "pydantic_v2.BaseModel",
            [],
            id="pydantic-base-model",
        ),
        pytest.param(
            "pydantic_v2.dataclass",
            ["--use-annotated"],
            id="pydantic-dataclass-annotated",
        ),
        pytest.param(
            "msgspec.Struct",
            [],
            id="msgspec",
        ),
    ],
)
def test_main_openapi_structured_field_render_plan(
    output_file: Path,
    output_model_type: str,
    extra_args: list[str],
) -> None:
    """Render defaults and syntax-like user values without parsing generated fields.

    The default {} of empty_nested_convert lacks the required field of its model, which every output here validates,
    so generation warns about it.
    """
    with pytest.warns(UserWarning, match=r"^The default of RenderPlan\.empty_nested_convert \(\{\} lacks 'value'"):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "field_render_plan.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                output_model_type,
                "--use-default-kwarg",
                "--use-default-factory-for-optional-nested-models",
                "--field-extra-keys",
                "x-render-marker",
                "x-is-classvar",
                *extra_args,
            ],
            force_exec_validation=True,
        )


@pytest.mark.parametrize(
    ("input_"),
    [
        "discriminator.yaml",
        "discriminator_without_mapping.yaml",
    ],
)
def test_main_openapi_discriminator(input_: str, output_file: Path) -> None:
    """Test OpenAPI generation with discriminator."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_,
        output_path=output_file,
        input_file_type="openapi",
    )


@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param(
            DataModelType.DataclassesDataclass.value,
            [],
            id="dataclass",
        ),
        pytest.param(
            DataModelType.MsgspecStruct.value,
            [],
            id="msgspec",
        ),
        pytest.param(
            DataModelType.MsgspecStruct.value,
            ["--use-msgspec-tagged-unions"],
            id="msgspec-tagged-unions",
        ),
    ],
)
def test_main_openapi_discriminator_constructor_order(
    output_file: Path,
    output_model_type: str,
    extra_args: list[str],
) -> None:
    """Place injected required discriminator fields before optional constructor fields."""
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "discriminator.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                output_model_type,
                "--disable-timestamp",
                "--formatters",
                "builtin",
                *extra_args,
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
    )


def test_main_openapi_discriminator_import_override_removes_original(output_file: Path) -> None:
    """Remove original discriminator imports after applying a module override."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.dataclass",
            "--import-overrides",
            '{"Field": "pydantic.v1"}',
        ],
        force_exec_validation=True,
    )


@freeze_time("2023-07-27")
@pytest.mark.parametrize(
    ("kind", "option", "output_model"),
    [
        ("anyOf", "--collapse-root-models", None),
        ("oneOf", "--collapse-root-models", None),
        ("anyOf", None, None),
        ("oneOf", None, None),
        ("anyOf", "--collapse-root-models", "pydantic_v2.BaseModel"),
        ("oneOf", "--collapse-root-models", "pydantic_v2.BaseModel"),
    ],
)
def test_main_openapi_discriminator_in_array(
    kind: str, option: str | None, output_model: str | None, output_file: Path
) -> None:
    """Test OpenAPI generation with discriminator in array."""
    input_file = f"discriminator_in_array_{kind.lower()}.yaml"
    extra_args = [option] if option else []
    if output_model:
        extra_args.extend(["--output-model-type", output_model])
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_file,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=extra_args,
        transform=lambda s: s.replace(input_file, "discriminator_in_array.yaml"),
    )


@freeze_time("2023-07-27")
def test_main_openapi_discriminator_in_array_underscore(output_file: Path) -> None:
    """Test discriminator with underscore property name generates valid Pydantic v2 code."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_in_array_underscore.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--collapse-root-models"],
    )


@LEGACY_BLACK_SKIP
@freeze_time("2023-07-27")
def test_main_openapi_discriminator_in_array_snake_case(output_file: Path) -> None:
    """Test collapsed list item discriminator uses snake_case field name."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_in_array_snake_case.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.12",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--use-annotated",
            "--snake-case-field",
            "--collapse-root-models",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "output_model",
    [
        "pydantic_v2.BaseModel",
        "msgspec.Struct",
    ],
)
def test_main_openapi_default_object(output_model: str, tmp_path: Path) -> None:
    """Test OpenAPI generation with default object values."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "default_object.yaml",
        output_path=tmp_path,
        input_file_type="openapi",
        extra_args=["--output-model-type", output_model, "--target-python-version", "3.10"],
    )


@pytest.mark.parametrize(
    ("output_model"),
    [
        "pydantic_v2.BaseModel",
        "msgspec.Struct",
    ],
)
def test_main_openapi_union_default_object(output_model: str, output_file: Path) -> None:
    """Test OpenAPI generation with Union type default object values.

    msgspec decodes no union of a dict and a Struct, so msgspec output warns about it.
    """
    with (
        pytest.warns(UserWarning, match=r"it holds the dict-like members dict\[str, str\], Interval")
        if output_model == "msgspec.Struct"
        else contextlib.nullcontext()
    ):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "union_default_object.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                output_model,
                "--target-python-version",
                "3.10",
                "--openapi-scopes",
                "schemas",
            ],
        )


@pytest.mark.parametrize(
    ("output_model"),
    [
        "pydantic_v2.BaseModel",
        "msgspec.Struct",
    ],
)
def test_main_openapi_empty_dict_default(output_model: str, output_file: Path) -> None:
    """Test OpenAPI generation with empty dict default values."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "empty_dict_default.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model,
            "--target-python-version",
            "3.10",
            "--openapi-scopes",
            "schemas",
        ],
    )


def test_main_openapi_empty_list_default(output_file: Path) -> None:
    """Test OpenAPI generation with empty list default values."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "empty_list_default.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--target-python-version",
            "3.10",
            "--openapi-scopes",
            "schemas",
        ],
    )


def test_main_dataclass(output_file: Path) -> None:
    """Test OpenAPI generation with dataclass output."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--output-model-type", "dataclasses.dataclass"],
    )


def test_main_dataclass_base_class(output_file: Path) -> None:
    """Test OpenAPI generation with dataclass base class."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--output-model-type", "dataclasses.dataclass", "--base-class", "custom_base.Base"],
    )


def test_main_openapi_reference_same_hierarchy_directory(tmp_path: Path) -> None:
    output_file: Path = tmp_path / "output.py"
    with (
        chdir(OPEN_API_DATA_PATH / "reference_same_hierarchy_directory"),
        pytest.warns(FutureWarning, match=r"outside the input base path"),
    ):
        run_main_and_assert(
            input_path=Path("./public/entities.yaml"),
            output_path=output_file,
            input_file_type="openapi",
        )


def test_main_multiple_required_any_of(output_file: Path) -> None:
    """Test OpenAPI generation with multiple required anyOf."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "multiple_required_any_of.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--collapse-root-models"],
    )


def test_main_openapi_max_min(output_file: Path) -> None:
    """Test OpenAPI generation with max and min constraints."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "max_min_number.yaml",
        output_path=output_file,
        input_file_type=None,
    )


@pytest.mark.cli_doc(
    options=["--use-operation-id-as-name"],
    option_description="""Use OpenAPI operationId as the generated function/class name.

The `--use-operation-id-as-name` flag configures the code generation behavior.""",
    input_schema="openapi/api.yaml",
    cli_args=["--use-operation-id-as-name", "--openapi-scopes", "paths", "schemas", "parameters"],
    golden_output="openapi/main_openapi/use_operation_id_as_name.py",
)
def test_main_openapi_use_operation_id_as_name(output_file: Path) -> None:
    """Use OpenAPI operationId as the generated function/class name.

    The `--use-operation-id-as-name` flag configures the code generation behavior.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--use-operation-id-as-name", "--openapi-scopes", "paths", "schemas", "parameters"],
    )


@pytest.mark.parametrize(
    ("output_model_type", "expected_name"),
    [
        *BACKEND_GOLDEN_CASES,
        pytest.param(
            DataModelType.PydanticV2Dataclass.value,
            "pydantic_v2_dataclass",
            id="pydantic-v2-dataclass",
        ),
    ],
)
@pytest.mark.benchmark
def test_main_openapi_parameter_field_policy(
    output_model_type: str,
    expected_name: str,
    output_file: Path,
) -> None:
    """Apply schema field policy uniformly to schema and content parameters."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "parameter_field_policy.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *BACKEND_GOLDEN_TARGET_ARGS,
            "--output-model-type",
            output_model_type,
            "--use-operation-id-as-name",
            "--openapi-scopes",
            "paths",
            "schemas",
            "parameters",
            "--use-default-factory-for-optional-nested-models",
            "--use-frozen-field",
        ],
    )
    if output_model_type == DataModelType.DataclassesDataclass.value:
        with _generated_model(
            output_file,
            f"parameter_field_policy_{expected_name}",
            "Defaulted",
        ) as model:
            nested = model().nested
            if type(nested).__name__ != "Nested" or nested.value != "preset":  # pragma: no cover
                pytest.fail(f"Nested mapping default produced an unexpected value: {nested!r}")
        return

    if output_model_type != DataModelType.PydanticV2Dataclass.value:
        return

    with _generated_model(
        output_file,
        f"parameter_field_policy_{expected_name}",
        "ListItemsParametersQuery",
    ) as model:
        signature = inspect.signature(model)
        expected_parameters = (
            "schema_nested",
            "content_nested",
            "schema_read_only",
            "content_read_only",
            "schema_write_only",
            "content_write_only",
            "content_array",
            "content_multi",
        )
        if tuple(signature.parameters) != expected_parameters:  # pragma: no cover
            pytest.fail(f"Unexpected constructor parameter order: {tuple(signature.parameters)!r}")
        if any(
            parameter.kind is not inspect.Parameter.POSITIONAL_OR_KEYWORD for parameter in signature.parameters.values()
        ):  # pragma: no cover
            pytest.fail(f"Unexpected keyword-only constructor parameter: {signature!s}")

        instance = model()
        nested_types = tuple(
            type(getattr(instance, field_name)).__name__
            for field_name in ("schema_nested", "content_nested", "content_multi")
        )
        if nested_types != ("Nested", "ContentNested", "ContentMulti"):  # pragma: no cover
            pytest.fail(f"Nested default factories produced unexpected values: {nested_types!r}")


def test_main_openapi_use_operation_id_as_name_not_found_operation_id(
    capsys: pytest.CaptureFixture, output_file: Path
) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "body_and_parameters.yaml",
        output_path=output_file,
        input_file_type="openapi",
        expected_exit=Exit.ERROR,
        extra_args=["--use-operation-id-as-name", "--openapi-scopes", "paths", "schemas", "parameters"],
        capsys=capsys,
        expected_stderr_contains=(
            "All operations must have an operationId when --use-operation-id-as-name is set. "
            "The following path was missing an operationId: pets\n"
        ),
    )


def test_main_unsorted_optional_fields(output_file: Path) -> None:
    """Test OpenAPI generation with unsorted optional fields."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "unsorted_optional_fields.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--output-model-type", "dataclasses.dataclass"],
    )


def test_main_typed_dict(output_file: Path) -> None:
    """Test OpenAPI generation with TypedDict output."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--output-model-type", "typing.TypedDict"],
    )


def test_main_typed_dict_py(min_version: str, output_file: Path) -> None:
    """Test OpenAPI generation with TypedDict for specific Python version."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--output-model-type", "typing.TypedDict", "--target-python-version", min_version],
    )


@pytest.mark.skipif(
    version.parse(black.__version__) < version.parse("23.3.0"),
    reason="Require Black version 23.3.0 or later ",
)
def test_main_modular_typed_dict(output_dir: Path) -> None:
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "modular.yaml",
            output_path=output_dir,
            extra_args=["--output-model-type", "typing.TypedDict", "--target-python-version", "3.11"],
        )


@pytest.mark.skipif(
    version.parse(black.__version__) < version.parse("23.3.0"),
    reason="Require Black version 23.3.0 or later ",
)
def test_main_typed_dict_nullable(output_file: Path) -> None:
    """Test OpenAPI generation with nullable TypedDict."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--output-model-type", "typing.TypedDict", "--target-python-version", "3.11"],
    )


@LEGACY_BLACK_SKIP
@pytest.mark.skipif(
    version.parse(black.__version__) < version.parse("23.3.0"),
    reason="Require Black version 23.3.0 or later ",
)
def test_main_msgspec_nullable(output_file: Path) -> None:
    """Test OpenAPI generation with nullable msgspec.Struct."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--output-model-type", "msgspec.Struct", "--target-python-version", "3.11"],
    )


@pytest.mark.skipif(
    version.parse(black.__version__) < version.parse("23.3.0"),
    reason="Require Black version 23.3.0 or later ",
)
def test_main_typed_dict_nullable_strict_nullable(output_file: Path) -> None:
    """Test OpenAPI generation with strict nullable TypedDict."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--output-model-type", "typing.TypedDict", "--target-python-version", "3.11", "--strict-nullable"],
    )


@pytest.mark.benchmark
def test_main_openapi_nullable_31(output_file: Path) -> None:
    """Test OpenAPI 3.1 generation with nullable types."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_31.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--strip-default-none", "--use-union-operator"],
    )


def test_main_openapi_nullable_required_annotated(output_file: Path) -> None:
    """Test OpenAPI generation with nullable required fields using annotations."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable_required_annotated.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--strict-nullable",
            "--use-annotated",
            "--snake-case-field",
        ],
    )


@pytest.mark.cli_doc(
    options=["--custom-file-header-path"],
    option_description="""Add custom header content from file to generated code.

The `--custom-file-header-path` flag allows you to specify a file containing
custom header content (like copyright notices, linting directives, or module docstrings)
to be inserted at the top of generated Python files.""",
    input_schema="openapi/api.yaml",
    cli_args=["--custom-file-header-path", "custom_file_header.txt"],
    golden_output="openapi/main_openapi/main_custom_file_header_path.py",
)
def test_main_custom_file_header_path(output_file: Path) -> None:
    """Add custom header content from file to generated code.

    The `--custom-file-header-path` flag allows you to specify a file containing
    custom header content (like copyright notices, linting directives, or module docstrings)
    to be inserted at the top of generated Python files.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--custom-file-header-path", str(DATA_PATH / "custom_file_header.txt")],
    )


@pytest.mark.parametrize("custom_file_header", ["abc", ""])
def test_main_custom_file_header_duplicate_options(
    capsys: pytest.CaptureFixture, output_file: Path, custom_file_header: str
) -> None:
    """Test OpenAPI generation with duplicate custom file header options."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        expected_exit=Exit.ERROR,
        extra_args=[
            "--custom-file-header-path",
            str(DATA_PATH / "custom_file_header.txt"),
            "--custom-file-header",
            custom_file_header,
        ],
        capsys=capsys,
        expected_stderr_contains="`--custom-file-header-path` can not be used with `--custom-file-header`.",
    )


def test_main_custom_file_header_with_docstring(output_file: Path) -> None:
    """Test future import placement after docstring in custom header."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--custom-file-header-path", str(DATA_PATH / "custom_file_header_with_docstring.txt")],
    )


def test_main_custom_file_header_with_import(output_file: Path) -> None:
    """Test future import placement before existing imports in custom header."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--custom-file-header-path", str(DATA_PATH / "custom_file_header_with_import.txt")],
    )


@pytest.mark.parametrize("directory_input", [False, True])
def test_main_custom_file_header_with_docstring_and_import(output_file: Path, directory_input: bool) -> None:
    """Test future import placement with docstring and imports in custom header."""
    input_path = OPEN_API_DATA_PATH / "api.yaml"
    if directory_input:
        input_path = output_file.parent / "schemas"
        input_path.mkdir()
        shutil.copyfile(OPEN_API_DATA_PATH / "api.yaml", input_path / "api.yaml")
        output_file = input_path
    for _ in range(2):
        run_main_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type=None,
            name="model",
            extra_args=[
                "--custom-file-header-path",
                str(DATA_PATH / "custom_file_header_with_docstring_and_import.txt"),
                # Keep helper-created config/parity outputs outside this repeated-input case.
                *(["--formatters", "builtin"] if directory_input else []),
            ],
        )


def test_main_custom_file_header_without_future_imports(output_file: Path) -> None:
    """Test custom header with --disable-future-imports option."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=[
            "--custom-file-header-path",
            str(DATA_PATH / "custom_file_header.txt"),
            "--disable-future-imports",
        ],
    )


def test_main_custom_file_header_empty(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--custom-file-header-path", str(DATA_PATH / "custom_file_header_empty.txt")],
    )


def test_main_custom_file_header_invalid_syntax(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--custom-file-header-path", str(DATA_PATH / "custom_file_header_invalid_syntax.txt")],
        skip_code_validation=True,
    )


def test_main_custom_file_header_comments_only(output_file: Path) -> None:
    """Test custom header with only comments (no statements)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--custom-file-header-path", str(DATA_PATH / "custom_file_header_comments_only.txt")],
    )


def test_main_pydantic_v2(output_file: Path) -> None:
    """Test OpenAPI generation with Pydantic v2 output."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_custom_id_pydantic_v2(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "custom_id.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.cli_doc(
    options=["--use-serialize-as-any"],
    option_description="""Wrap fields with subtypes in Pydantic's SerializeAsAny.

The `--use-serialize-as-any` flag applies Pydantic v2's SerializeAsAny wrapper
to fields that have subtype relationships, ensuring proper serialization of
polymorphic types and inheritance hierarchies.""",
    input_schema="openapi/serialize_as_any.yaml",
    cli_args=["--use-serialize-as-any"],
    golden_output="openapi/main_openapi/serialize_as_any_pydantic_v2.py",
)
def test_main_openapi_serialize_as_any_pydantic_v2(output_file: Path) -> None:
    """Wrap fields with subtypes in Pydantic's SerializeAsAny.

    The `--use-serialize-as-any` flag applies Pydantic v2's SerializeAsAny wrapper
    to fields that have subtype relationships, ensuring proper serialization of
    polymorphic types and inheritance hierarchies.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "serialize_as_any.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--use-serialize-as-any"],
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="released"),
        pytest.param(["--use-serialize-as-any-for-every-subclass"], id="every-subclass"),
        pytest.param(
            ["--use-serialize-as-any-for-every-subclass", "--use-exact-imports", "--collapse-root-models"],
            id="every-subclass-exact-collapsed",
        ),
    ],
)
def test_main_openapi_serialize_as_any_module_qualified(output_dir: Path, extra_args: list[str]) -> None:
    """Wrap a field that names its model through its module in SerializeAsAny under the every-subclass option.

    ``a.Holder.d`` names ``c.Base``, which ``c.Child`` extends, and ``b.Root`` holds a list of it. Without the option
    ``d: c.Base`` and ``root: list[c.Base]`` are not wrapped, as the reference is written through its module (#5595),
    and a ``Child`` serializes as a ``Base``; with it both are, as is the collapsed root under ``--use-exact-imports``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "serialize_as_any_module_qualified.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel", "--use-serialize-as-any"),
            *extra_args,
            *("--formatters", "builtin", "--disable-timestamp"),
        ],
        force_exec_validation=True,
    )
    with _generated_package_module(output_dir, "a") as module:
        child = importlib.import_module(f"{output_dir.name}.c").Child
        holder = module.Holder(d=child(b="1", e="2"), r=[child(b="3", e="4")])
        assert_output(json.dumps(holder.model_dump(mode="json"), sort_keys=True) + "\n", name="dump")


def test_main_openapi_serialize_as_any_module_import_alias_pydantic_v2(output_dir: Path) -> None:
    """Test SerializeAsAny with modular output and dotted schema import aliases."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "serialize_as_any_module_import_alias" / "openapi.json",
        output_path=output_dir,
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--openapi-scopes",
            "schemas",
            "--use-serialize-as-any",
            "--target-python-version",
            "3.10",
        ],
    )


def test_main_openapi_all_of_with_relative_ref(output_file: Path) -> None:
    """Test OpenAPI generation with allOf and relative reference."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "all_of_with_relative_ref" / "openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--keep-model-order",
            "--collapse-root-models",
            "--field-constraints",
            "--use-title-as-name",
            "--field-include-all-keys",
            "--use-field-description",
        ],
    )


def test_main_openapi_keep_model_order_same_short_name_in_another_module(output_dir: Path) -> None:
    """Keep the model order that a same-named model of another module imported as a module gives."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "keep_model_order_same_short_name.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--keep-model-order", "--disable-future-imports", "--disable-timestamp"],
    )


@LEGACY_BLACK_SKIP
def test_main_openapi_msgspec_struct(min_version: str, output_file: Path) -> None:
    """Test OpenAPI generation with msgspec Struct output."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--target-python-version", min_version, "--output-model-type", "msgspec.Struct"],
    )


@LEGACY_BLACK_SKIP
def test_main_openapi_msgspec_struct_snake_case(min_version: str, output_file: Path) -> None:
    """Test OpenAPI generation with msgspec Struct and snake case."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api_ordered_required_fields.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=[
            "--target-python-version",
            min_version,
            "--snake-case-field",
            "--output-model-type",
            "msgspec.Struct",
        ],
    )


@MSGSPEC_LEGACY_BLACK_SKIP
def test_main_openapi_msgspec_use_annotated_with_field_constraints(output_file: Path) -> None:
    """Test OpenAPI generation with msgspec using Annotated and field constraints."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api_constrained.yaml",
        output_path=output_file,
        input_file_type=None,
        extra_args=["--field-constraints", "--target-python-version", "3.10", "--output-model-type", "msgspec.Struct"],
    )

    import msgspec

    cases = json.loads((DATA_PATH / "payloads/openapi_msgspec_numeric_unions.json").read_text())
    actual = []
    with _generated_model(output_file, "openapi_msgspec_numeric_unions", "User") as model:
        decoder = msgspec.json.Decoder(model)
        for case in cases:
            payload = json.dumps(case["input"])
            if case["valid"]:
                actual.append(msgspec.to_builtins(decoder.decode(payload)))
            else:
                with pytest.raises(msgspec.ValidationError):
                    decoder.decode(payload)
    assert_output(
        json.dumps(actual, indent=2) + "\n",
        name="msgspec_numeric_unions_runtime",
    )


@pytest.mark.parametrize(
    ("output_model"),
    [
        ("pydantic_v2.BaseModel"),
        ("dataclasses.dataclass"),
    ],
)
@pytest.mark.cli_doc(
    options=["--use-one-literal-as-default"],
    option_description="""Set default value when only one literal is valid for a discriminator field.

The `--use-one-literal-as-default` flag sets default values for discriminator
fields when only one literal value is valid, reducing boilerplate in model
instantiation.""",
    input_schema="openapi/discriminator_enum.yaml",
    cli_args=["--use-one-literal-as-default"],
    model_outputs={
        "pydantic_v2": "openapi/main_openapi/discriminator_one_literal_as_default[pydantic_v2.BaseModel].py",
        "dataclass": "openapi/discriminator/dataclass_enum_one_literal_as_default.py",
    },
)
def test_main_openapi_discriminator_one_literal_as_default(output_model: str, output_file: Path) -> None:
    """Set default value when only one literal is valid for a discriminator field.

    The `--use-one-literal-as-default` flag sets default values for discriminator
    fields when only one literal value is valid, reducing boilerplate in model
    instantiation.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_enum.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", output_model, "--use-one-literal-as-default"],
    )


@pytest.mark.parametrize(
    ("output_model", "optional_args"),
    [
        ("pydantic_v2.BaseModel", ()),
        (
            "pydantic_v2.BaseModel",
            ("--force-optional",),
        ),
        (
            "pydantic_v2.BaseModel",
            ("--force-optional", "--use-one-literal-as-default"),
        ),
        (
            "pydantic_v2.dataclass",
            ("--force-optional",),
        ),
    ],
)
def test_main_openapi_discriminator_optional_pydantic_v2(
    output_model: str, optional_args: tuple[str, ...], output_file: Path
) -> None:
    """Keep required and force-optional Pydantic v2 discriminator literals importable."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_force_optional.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--formatters",
            "builtin",
            "--target-python-version",
            "3.10",
            "--output-model-type",
            output_model,
            *optional_args,
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("input_name", "output_model", "optional_args"),
    [
        (
            "discriminator_optional_literal",
            "pydantic_v2.BaseModel",
            ("--enum-field-as-literal", "one"),
        ),
        (
            "discriminator_optional_literal",
            "pydantic_v2.dataclass",
            ("--enum-field-as-literal", "one"),
        ),
        (
            "discriminator_optional_literal_nested",
            "pydantic_v2.BaseModel",
            ("--enum-field-as-literal", "one"),
        ),
        (
            "discriminator_optional_literal_nested",
            "pydantic_v2.BaseModel",
            ("--enum-field-as-literal", "one", "--strict-nullable"),
        ),
        pytest.param(
            "discriminator_optional_literal_nested",
            "pydantic_v2.BaseModel",
            ("--enum-field-as-literal", "one", "--use-missing-sentinel"),
            marks=EXPERIMENTAL_MISSING_IMPORT_WARNING,
        ),
        (
            "discriminator_optional_literal_nested",
            "dataclasses.dataclass",
            (),
        ),
        (
            "discriminator_optional_literal_nested",
            "pydantic_v2.BaseModel",
            (),
        ),
        (
            "discriminator_optional_literal_nested",
            "pydantic_v2.dataclass",
            (),
        ),
    ],
)
def test_main_openapi_discriminator_optional_literal(
    input_name: str, output_model: str, optional_args: tuple[str, ...], output_file: Path
) -> None:
    """Give optional one-value Literal discriminator tags their value as default so Pydantic accepts the union.

    Variants that nested choices give the union follow the same rule. A tag the schema declares not nullable keeps
    its ``None`` default unless the ``MISSING`` sentinel would replace it, and a nested tag that is not a ``Literal``
    keeps its type where the output writes no ``discriminator`` argument (``dataclasses.dataclass``).
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{input_name}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--formatters",
            "builtin",
            "--target-python-version",
            "3.10",
            "--output-model-type",
            output_model,
            *optional_args,
        ],
        force_exec_validation=True,
    )


@EXPERIMENTAL_MISSING_IMPORT_WARNING
@pytest.mark.parametrize(
    ("output_model", "extra_args", "target_pydantic_version"),
    [
        ("pydantic_v2.BaseModel", (), None),
        ("pydantic_v2.BaseModel", ("--use-annotated",), None),
        ("pydantic_v2.BaseModel", ("--no-use-union-operator",), None),
        ("pydantic_v2.BaseModel", ("--target-pydantic-version", "2.14"), "2.14"),
        ("pydantic_v2.dataclass", (), None),
        ("pydantic_v2.dataclass", ("--use-annotated",), None),
        ("pydantic_v2.BaseModel", ("--use-default-kwarg",), None),
        ("pydantic_v2.dataclass", ("--use-annotated", "--field-extra-keys", "repr"), None),
        ("pydantic_v2.BaseModel", ("--use-annotated", "--field-extra-keys", "repr"), None),
    ],
)
def test_main_openapi_discriminator_missing_sentinel(
    output_model: str, extra_args: tuple[str, ...], target_pydantic_version: str | None, output_file: Path
) -> None:
    """Write the discriminator of a union field with the ``MISSING`` default on the union, before ``MISSING`` joins it.

    Pydantic before 2.14 refuses ``MISSING`` among the variants of a discriminated union (#7787), so the field writes
    ``Annotated[Cat | Dog, Field(discriminator='kind')] | MISSING``, and its alias and description stay in its own
    ``Field()``; Pydantic 2.14 validates both forms alike.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_missing_sentinel.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--formatters",
            "builtin",
            "--target-python-version",
            "3.10",
            "--output-model-type",
            output_model,
            "--use-missing-sentinel",
            *extra_args,
        ],
        force_exec_validation=True,
        skip_code_validation=not installed_pydantic_runs_target(target_pydantic_version),
    )


@pytest.mark.parametrize(
    ("input_name", "output_model", "extra_args"),
    [
        ("discriminator_enum_single_value", "pydantic_v2.BaseModel", []),
        ("discriminator_enum_single_value", "pydantic_v2.BaseModel", ["--use-annotated"]),
        ("discriminator_enum_single_value", "pydantic_v2.dataclass", []),
        ("discriminator_enum_tag_variants", "pydantic_v2.BaseModel", []),
        ("discriminator_enum_tag_variants", "pydantic_v2.BaseModel", ["--use-annotated"]),
        ("discriminator_enum_tag_variants", "pydantic_v2.BaseModel", ["--enum-field-as-literal", "one"]),
        ("discriminator_enum_tag_variants", "pydantic_v2.dataclass", []),
        ("discriminator_enum_tag_variants", "pydantic_v2.dataclass", ["--use-annotated"]),
    ],
)
def test_main_openapi_discriminator_enum_tag_variants(
    input_name: str, output_model: str, extra_args: list[str], output_file: Path
) -> None:
    """Write the one-value Enum tag of a nested variant as its ``Literal``, and no discriminator for a lone variant.

    Up to 0.86.0 a variant that nested choices give a union, or the one variant a union names, kept the tag typed by
    its Enum, which Pydantic rejects as a discriminator when the module is imported (a Pydantic dataclass failed when
    its type alias was first used). The tag of a nested variant is the one value of the Enum, own or inherited, and
    a tag that is optional takes no default, as the tags of listed variants. The one variant a union names keeps the
    model 0.86.0 wrote, and the union is written without ``discriminator=``. The verdicts of each payload are the
    generated models', and the schema's decides whether the payload is valid.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{input_name}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
            "--output-model-type",
            output_model,
            *extra_args,
        ],
        force_exec_validation=True,
    )
    document = yaml.safe_load((OPEN_API_DATA_PATH / f"{input_name}.yaml").read_text(encoding="utf-8"))

    def schema_decides(validator: Draft202012Validator, kind: str, payload: object) -> None:
        if kind == "valid":
            validator.validate(payload)
        else:
            with pytest.raises(SchemaValidationError):
                validator.validate(payload)

    verdicts = []
    for model_name, cases in json.loads((DATA_PATH / "payloads" / f"{input_name}.json").read_text()).items():
        validator = Draft202012Validator({**document, "$ref": f"#/components/schemas/{model_name}"})
        with _generated_model(output_file, input_name, model_name) as model:
            validate = _model_json_validator(model)
            for kind, payload in ((kind, payload) for kind, payloads in cases.items() for payload in payloads):
                schema_decides(validator, kind, payload)
                try:
                    validate(json.dumps(payload))
                except pydantic.ValidationError:
                    verdict = "rejected"
                else:
                    verdict = "accepted"
                verdicts.append(f"{model_name} {kind} {json.dumps(payload)}: {verdict}\n")
    assert_output("".join(verdicts), name="payloads")


@pytest.mark.parametrize(
    ("output_model", "extra_args"),
    [
        ("pydantic_v2.BaseModel", []),
        ("pydantic_v2.BaseModel", ["--use-annotated"]),
        ("pydantic_v2.dataclass", []),
        ("pydantic_v2.BaseModel", ["--use-enum-values-in-discriminator"]),
        ("pydantic_v2.BaseModel", ["--force-optional"]),
    ],
)
def test_main_openapi_discriminator_lone_variant_tags(
    output_model: str, extra_args: list[str], output_file: Path
) -> None:
    """Write no ``discriminator`` for a union that names one variant by its ``$ref``, where that variant has no tag.

    Up to 0.86.0 the output kept ``discriminator`` there, which Pydantic rejects when the module is imported (a
    Pydantic dataclass failed when its type alias was first used) as the variant has no tag field, or one that is
    not a ``Literal``, or one that is optional. A variant that has a tag keeps it: its own or an inherited
    ``Literal``, a type alias of one, and a tag that another union of the schema writes into it, wherever that
    union is. A RootModel of one is a tag only from Pydantic 2.13, so the union of such a variant is written without
    ``discriminator=`` unless ``--target-pydantic-version`` is 2.14 (#7327). The verdicts of each payload are the
    generated models', and the schema's decides whether the payload is valid.
    """
    input_name = "discriminator_lone_variant_tags"
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{input_name}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
            "--output-model-type",
            output_model,
            *extra_args,
        ],
        force_exec_validation=True,
    )
    document = yaml.safe_load((OPEN_API_DATA_PATH / f"{input_name}.yaml").read_text(encoding="utf-8"))

    def schema_decides(validator: Draft202012Validator, kind: str, payload: object) -> None:
        if kind == "valid":
            validator.validate(payload)
        else:
            with pytest.raises(SchemaValidationError):
                validator.validate(payload)

    verdicts = []
    for model_name, cases in json.loads((DATA_PATH / "payloads" / f"{input_name}.json").read_text()).items():
        validator = Draft202012Validator({**document, "$ref": f"#/components/schemas/{model_name}"})
        with _generated_model(output_file, input_name, model_name) as model:
            validate = _model_json_validator(model)
            for kind, payload in ((kind, payload) for kind, payloads in cases.items() for payload in payloads):
                schema_decides(validator, kind, payload)
                try:
                    validate(json.dumps(payload))
                except pydantic.ValidationError:
                    verdict = "rejected"
                else:
                    verdict = "accepted"
                verdicts.append(f"{model_name} {kind} {json.dumps(payload)}: {verdict}\n")
    assert_output("".join(verdicts), name="payloads")


@pytest.mark.parametrize(
    ("output_model", "extra_args", "model_names"),
    [
        ("pydantic_v2.BaseModel", [], None),
        ("pydantic_v2.BaseModel", ["--reuse-model"], None),
        ("pydantic_v2.BaseModel", ["--collapse-root-models"], None),
        ("pydantic_v2.BaseModel", ["--use-enum-values-in-discriminator"], None),
        ("pydantic_v2.dataclass", [], None),
        pytest.param(
            "msgspec.Struct",
            ["--use-msgspec-tagged-unions"],
            ["LiveEvent"],
            marks=pytest.mark.filterwarnings("ignore:.*cannot be represented as msgspec tags.*"),
        ),
    ],
)
def test_main_openapi_discriminator_inline_variants(
    output_model: str, extra_args: list[str], model_names: list[str] | None, output_file: Path
) -> None:
    """Tag a variant that is an inline ``allOf`` schema by the tag it inherits instead of an internal path marker.

    Up to 0.86.0 such a variant, and a variant that a component of one discriminated union splits off, had a path
    segment as its tag (``Literal['0#-datamodel-code-generator-#-allOf-#-special-#']``), which no payload carries.
    A variant that the same union lists beside another with the same tag, in any union that lists it, keeps the
    marker, as the union would else not be discriminated any more. The verdicts of each payload are the generated
    models', and the schema's decides whether the payload is valid.
    """
    input_name = "discriminator_inline_variants"
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{input_name}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
            "--output-model-type",
            output_model,
            *extra_args,
        ],
        force_exec_validation=True,
    )
    document = yaml.safe_load((OPEN_API_DATA_PATH / f"{input_name}.yaml").read_text(encoding="utf-8"))

    def schema_decides(validator: Draft202012Validator, kind: str, payload: object) -> None:
        if kind == "valid":
            validator.validate(payload)
        else:
            with pytest.raises(SchemaValidationError):
                validator.validate(payload)

    verdicts = []
    for model_name, cases in json.loads((DATA_PATH / "payloads" / f"{input_name}.json").read_text()).items():
        if model_names is not None and model_name not in model_names:
            continue
        validator = Draft202012Validator({**document, "$ref": f"#/components/schemas/{model_name}"})
        with _generated_model(output_file, input_name, model_name) as model:
            if output_model == "msgspec.Struct":
                import msgspec

                def validate(text: str, model: Any = model) -> Any:
                    return msgspec.json.decode(text, type=model)

                rejection: type[Exception] = msgspec.ValidationError
            else:
                validate = _model_json_validator(model)
                rejection = pydantic.ValidationError
            for kind, payload in ((kind, payload) for kind, payloads in cases.items() for payload in payloads):
                schema_decides(validator, kind, payload)
                try:
                    validate(json.dumps(payload))
                except rejection:
                    verdict = "rejected"
                else:
                    verdict = "accepted"
                verdicts.append(f"{model_name} {kind} {json.dumps(payload)}: {verdict}\n")
    assert_output("".join(verdicts), name="payloads")


ALIAS_DEFAULT_WARNING = pytest.mark.filterwarnings("ignore:.*which has no effect.*")
"""Pydantic warns where a type alias writes the default of its root inside ``Annotated`` and a union takes the alias."""


@pytest.mark.parametrize(
    ("input_name", "output_model", "extra_args"),
    [
        ("discriminator_nested_variant_defaults", "pydantic_v2.BaseModel", []),
        ("discriminator_nested_variant_defaults", "pydantic_v2.BaseModel", ["--force-optional"]),
        ("discriminator_nested_variant_defaults", "pydantic_v2.BaseModel", ["--force-optional", "--use-annotated"]),
        (
            "discriminator_nested_variant_defaults",
            "pydantic_v2.BaseModel",
            ["--force-optional", "--strip-default-none"],
        ),
        pytest.param(
            "discriminator_nested_variant_defaults",
            "pydantic_v2.BaseModel",
            ["--force-optional", "--use-type-alias"],
            marks=ALIAS_DEFAULT_WARNING,
        ),
        (
            "discriminator_nested_variant_defaults",
            "pydantic_v2.BaseModel",
            ["--force-optional", "--use-root-model-type-alias"],
        ),
        ("discriminator_nested_variant_defaults", "pydantic_v2.dataclass", []),
        pytest.param(
            "discriminator_nested_variant_defaults",
            "pydantic_v2.dataclass",
            ["--force-optional"],
            marks=ALIAS_DEFAULT_WARNING,
        ),
        ("discriminator_nested_variant_defaults", "pydantic_v2.dataclass", ["--force-optional", "--use-annotated"]),
        ("discriminator_nested_variant_schema_default", "pydantic_v2.BaseModel", []),
        ("discriminator_nested_variant_schema_default", "pydantic_v2.BaseModel", ["--use-annotated"]),
        (
            "discriminator_nested_variant_schema_default",
            "pydantic_v2.BaseModel",
            ["--force-optional", "--strip-default-none"],
        ),
        ("discriminator_ref_variant_default", "pydantic_v2.BaseModel", ["--use-type-alias"]),
        ("discriminator_ref_variant_default", "pydantic_v2.BaseModel", ["--force-optional"]),
        pytest.param(
            "discriminator_ref_variant_default",
            "pydantic_v2.BaseModel",
            ["--force-optional", "--use-type-alias"],
            marks=ALIAS_DEFAULT_WARNING,
        ),
        pytest.param(
            "discriminator_ref_variant_default",
            "pydantic_v2.BaseModel",
            ["--force-optional", "--use-type-alias", "--strip-default-none"],
            marks=ALIAS_DEFAULT_WARNING,
        ),
        pytest.param(
            "discriminator_ref_variant_default",
            "pydantic_v2.BaseModel",
            ["--force-optional", "--use-type-alias", "--target-python-version", "3.13"],
            marks=[
                ALIAS_DEFAULT_WARNING,
                needs("type-statements"),
            ],
        ),
        pytest.param(
            "discriminator_ref_variant_default",
            "pydantic_v2.BaseModel",
            ["--force-optional", "--use-type-alias", "--use-annotated"],
            marks=ALIAS_DEFAULT_WARNING,
        ),
        ("discriminator_collapsed_list_variant_default", "pydantic_v2.BaseModel", ["--collapse-root-models"]),
        (
            "discriminator_collapsed_list_variant_default",
            "pydantic_v2.BaseModel",
            ["--collapse-root-models", "--force-optional"],
        ),
        (
            "discriminator_collapsed_list_variant_default",
            "pydantic_v2.BaseModel",
            ["--collapse-root-models", "--use-annotated"],
        ),
        (
            "discriminator_collapsed_list_variant_default",
            "pydantic_v2.BaseModel",
            ["--collapse-root-models", "--force-optional", "--strip-default-none"],
        ),
        ("discriminator_collapsed_list_variant_default", "pydantic_v2.dataclass", ["--collapse-root-models"]),
    ],
)
def test_main_openapi_discriminator_nested_variant_defaults(
    input_name: str, output_model: str, extra_args: list[str], output_file: Path
) -> None:
    """Write no ``discriminator`` for a union that takes a root model, or a type alias, with a default as a variant.

    Up to 0.86.0 the output kept it, which Pydantic rejects when the module is imported, as the default makes the
    schema of the root a ``default`` schema that no tagged union holds. ``--force-optional`` gives a root a default,
    and so does the default of its schema. A root that writes none keeps the discriminator of the union: with
    ``--strip-default-none`` and ``--use-annotated`` for an alias, which writes no assignment, and in a root model
    written as an alias, which writes no root field. The roots a variant reaches count however deep, and so do the
    unions that ``--collapse-root-models`` inlines into the items of a list. The verdicts of each payload are the
    generated models', and the schema's decides whether the payload is valid.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{input_name}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
            "--output-model-type",
            output_model,
            *extra_args,
        ],
        force_exec_validation=True,
    )
    document = yaml.safe_load((OPEN_API_DATA_PATH / f"{input_name}.yaml").read_text(encoding="utf-8"))

    def schema_decides(validator: Draft202012Validator, kind: str, payload: object) -> None:
        if kind == "valid":
            validator.validate(payload)
        else:
            with pytest.raises(SchemaValidationError):
                validator.validate(payload)

    verdicts = []
    for model_name, cases in json.loads((DATA_PATH / "payloads" / f"{input_name}.json").read_text()).items():
        validator = Draft202012Validator({**document, "$ref": f"#/components/schemas/{model_name}"})
        with _generated_model(output_file, input_name, model_name) as model:
            validate = _model_json_validator(model)
            for kind, payload in ((kind, payload) for kind, payloads in cases.items() for payload in payloads):
                schema_decides(validator, kind, payload)
                try:
                    validate(json.dumps(payload))
                except pydantic.ValidationError:
                    verdict = "rejected"
                else:
                    verdict = "accepted"
                verdicts.append(f"{model_name} {kind} {json.dumps(payload)}: {verdict}\n")
    assert_output("".join(verdicts), name="payloads")


def test_main_openapi_discriminator_one_literal_as_default_dataclass_py310(output_file: Path) -> None:
    """Test OpenAPI generation with discriminator one literal as default for dataclass with Python 3.10+."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_enum.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "dataclasses.dataclass",
            "--use-one-literal-as-default",
            "--target-python-version",
            "3.10",
        ],
    )


def test_main_openapi_dataclass_inheritance_parent_default(output_file: Path) -> None:
    """Test dataclass field ordering fix when parent has default field."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dataclass_inheritance_field_ordering.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "dataclasses.dataclass",
            "--target-python-version",
            "3.10",
        ],
    )


def test_main_openapi_dataclass_inheritance_parent_default_annotated(output_file: Path) -> None:
    """Keep the keyword-only ``field()`` a stdlib dataclass writes for a required child field under --use-annotated.

    Constructor ordering counts that ``field()`` as no assignment (row ``legacy-stdlib-annotated``), as if it went
    into ``Annotated``, which the dataclass template never writes.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dataclass_inheritance_field_ordering.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "dataclasses.dataclass",
            "--target-python-version",
            "3.10",
            "--use-annotated",
        ],
    )


def test_main_openapi_pydantic_dataclass_inheritance_parent_default(output_file: Path) -> None:
    """Keep Pydantic dataclass field ordering aligned with standard dataclasses."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dataclass_inheritance_field_ordering.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.dataclass",
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
        ],
    )


def test_main_openapi_keyword_only_dataclass(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "inheritance.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "dataclasses.dataclass",
            "--keyword-only",
            "--target-python-version",
            "3.10",
        ],
    )


def test_main_openapi_dataclass_with_naive_datetime(capsys: pytest.CaptureFixture, output_file: Path) -> None:
    """Test OpenAPI generation with dataclass using naive datetime."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "inheritance.yaml",
        output_path=output_file,
        input_file_type="openapi",
        expected_exit=Exit.ERROR,
        extra_args=[
            "--output-model-type",
            "dataclasses.dataclass",
            "--output-datetime-class",
            "NaiveDatetime",
        ],
        capsys=capsys,
        expected_stderr_contains=(
            '`--output-datetime-class` only allows "datetime" for `--output-model-type` dataclasses.dataclass'
        ),
    )


def test_main_openapi_keyword_only_msgspec(min_version: str, output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "inheritance.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "msgspec.Struct", "--keyword-only", "--target-python-version", min_version],
    )


def test_main_openapi_keyword_only_msgspec_with_extra_data(min_version: str, output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "inheritance.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
            "--keyword-only",
            "--target-python-version",
            min_version,
            "--extra-template-data",
            str(JSON_SCHEMA_DATA_PATH / "extra_data_msgspec.json"),
        ],
    )


def test_main_generate_openapi_keyword_only_msgspec_with_extra_data(tmp_path: Path) -> None:
    """Test OpenAPI generation with keyword-only msgspec using generate function."""
    extra_data = json.loads((JSON_SCHEMA_DATA_PATH / "extra_data_msgspec.json").read_text())
    output_file: Path = tmp_path / "output.py"
    generate(
        input_=OPEN_API_DATA_PATH / "inheritance.yaml",
        output=output_file,
        input_file_type=InputFileType.OpenAPI,
        output_model_type=DataModelType.MsgspecStruct,
        keyword_only=True,
        target_python_version=PythonVersionMin,
        extra_template_data=defaultdict(dict, extra_data),
        # Following values are defaults in the CLI, but not in the API
        openapi_scopes=[OpenAPIScope.Schemas],
        # Following values are implied by `msgspec.Struct` in the CLI
        use_annotated=True,
        field_constraints=True,
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


@MSGSPEC_LEGACY_BLACK_SKIP
def test_main_openapi_msgspec_use_union_operator(output_file: Path) -> None:
    """Test msgspec Struct generation with union operator (Python 3.10+)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
            "--use-union-operator",
            "--target-python-version",
            "3.10",
        ],
    )


@MSGSPEC_LEGACY_BLACK_SKIP
def test_main_openapi_msgspec_anyof(min_version: str, output_file: Path) -> None:
    """Test msgspec Struct generation with anyOf fields."""
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "anyof.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "msgspec.Struct",
                "--target-python-version",
                min_version,
            ],
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="msgspec_anyof_warnings",
    )


@LEGACY_BLACK_SKIP
def test_main_openapi_msgspec_oneof_with_null(output_file: Path) -> None:
    """Test msgspec Struct generation with oneOf containing null type."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "msgspec_oneof_with_null.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
        ],
    )


@LEGACY_BLACK_SKIP
def test_main_openapi_msgspec_oneof_with_null_union_operator(output_file: Path) -> None:
    """Test msgspec Struct generation with oneOf containing null type using union operator."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "msgspec_oneof_with_null.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
            "--use-union-operator",
        ],
    )


@MSGSPEC_LEGACY_BLACK_SKIP
def test_main_openapi_msgspec_no_use_union_operator(output_file: Path) -> None:
    """Test msgspec Struct generation without union operator (Union[X, Y] syntax)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nullable.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
            "--no-use-union-operator",
            "--target-python-version",
            "3.10",
        ],
    )


@MSGSPEC_LEGACY_BLACK_SKIP
def test_main_openapi_msgspec_oneof_with_null_no_use_union_operator(output_file: Path) -> None:
    """Test msgspec Struct generation with oneOf containing null without union operator."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "msgspec_oneof_with_null.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
            "--no-use-union-operator",
            "--target-python-version",
            "3.10",
        ],
    )


def test_main_openapi_msgspec_inline_const(output_file: Path) -> None:
    """Test msgspec Struct generation with inline const field."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "msgspec_inline_const.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
        ],
    )


def test_main_openapi_referenced_default(output_file: Path) -> None:
    """Test OpenAPI generation with referenced default values."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "referenced_default.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_referenced_default_use_annotated(output_file: Path) -> None:
    """Test OpenAPI generation with referenced default values using --use-annotated."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "referenced_default.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--use-annotated"],
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param((), id="nullable"),
        pytest.param(("--strict-nullable", "--use-standard-collections", "--use-union-operator"), id="strict-nullable"),
    ],
)
def test_main_openapi_annotated_model_defaults(output_file: Path, extra_args: tuple[str, ...]) -> None:
    """Cast the object and array defaults of model fields under --use-annotated, which Pydantic still validates."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "annotated_model_defaults.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel", "--use-annotated", "--target-python-version", "3.10"),
            *("--disable-timestamp", *extra_args),
        ],
    )
    with _generated_model(output_file, "annotated_model_defaults", "Settings") as settings:
        namespace = vars(sys.modules[settings.__module__])
        first, second = settings(), settings()
        folder = namespace["Folder"]()
        with pytest.raises(pydantic.ValidationError) as broken:
            namespace["Broken"]()
        properties = settings.model_json_schema()["properties"]
    assert_output(
        f"{first.model_dump_json(by_alias=True)}\n"
        f"{[type(getattr(first, name)).__name__ for name in type(first).model_fields]}\n"
        f"shared: {first.flags is second.flags or first.outer.inner is second.outer.inner}\n"
        f"{folder!r}\n"
        f"{json.dumps({name: value.get('default') for name, value in properties.items()})}\n"
        f"{broken.value.title}: {[(error['type'], error['loc']) for error in broken.value.errors()]}\n",
        name="payloads",
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param((), id="nullable"),
        pytest.param(
            ("--strict-nullable", "--use-standard-collections", "--use-union-operator", "--set-default-enum-member"),
            id="strict-nullable",
        ),
        pytest.param(("--use-unique-items-as-set",), id="unique-items-as-set"),
    ],
)
def test_main_openapi_annotated_model_container_defaults(output_file: Path, extra_args: tuple[str, ...]) -> None:
    """Cast the defaults of lists, dicts and unions of models, scalar root models and formats under --use-annotated."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "annotated_model_container_defaults.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel", "--use-annotated", "--target-python-version", "3.10"),
            *("--disable-timestamp", *extra_args),
        ],
    )
    with _generated_model(output_file, "annotated_model_container_defaults", "Shelter") as shelter:
        kennel = vars(sys.modules[shelter.__module__])["Kennel"]
        first, second = shelter(), shelter()
        with pytest.raises(pydantic.ValidationError) as broken:
            kennel()
        properties = shelter.model_json_schema()["properties"]
    assert_output(
        f"{first!r}\n"
        f"{first.model_dump_json(by_alias=True)}\n"
        f"shared: {first.pets is second.pets or first.pets[0] is second.pets[0]}\n"
        f"{json.dumps({name: value.get('default') for name, value in properties.items()})}\n"
        f"{broken.value.title}: {[(error['type'], error['loc']) for error in broken.value.errors()]}\n",
        name="payloads",
    )


def test_main_openapi_annotated_model_default_literals(output_file: Path) -> None:
    """Cast a float or boolean default of an integer Literal, and keep the cast clear of a field named ``cast``."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "annotated_model_default_literals.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel", "--use-annotated", "--target-python-version", "3.10"),
            *("--disable-timestamp", "--enum-field-as-literal", "all"),
        ],
    )
    with _generated_model(output_file, "annotated_model_default_literals", "Film") as film:
        first = film()
    assert_output(
        f"{first!r}\n{[type(getattr(first, name)).__name__ for name in type(first).model_fields]}\n",
        name="payloads",
    )


def test_main_openapi_root_model_default_primitive(output_file: Path) -> None:
    """Test RootModel with primitive default value in union type."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "root_model_default_primitive.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.cli_doc(
    options=["--parent-scoped-naming"],
    option_description="""Namespace models by their parent scope to avoid naming conflicts.

The `--parent-scoped-naming` flag prefixes model names with their parent scope
(operation/path/parameter) to prevent name collisions when the same model name
appears in different contexts within an OpenAPI specification.""",
    input_schema="openapi/duplicate_models2.yaml",
    cli_args=[
        "--parent-scoped-naming",
        "--use-operation-id-as-name",
        "--openapi-scopes",
        "paths",
        "schemas",
        "parameters",
    ],
    golden_output="openapi/main_openapi/duplicate_models.py",
)
def test_duplicate_models(output_file: Path) -> None:
    """Namespace models by their parent scope to avoid naming conflicts.

    The `--parent-scoped-naming` flag prefixes model names with their parent scope
    (operation/path/parameter) to prevent name collisions when the same model name
    appears in different contexts within an OpenAPI specification.
    """
    with pytest.warns(DanglingRefWarning, match=r"Unresolved local \$ref"):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "duplicate_models2.yaml",
            output_path=output_file,
            input_file_type=None,
            extra_args=[
                "--use-operation-id-as-name",
                "--openapi-scopes",
                "paths",
                "schemas",
                "parameters",
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--parent-scoped-naming",
            ],
        )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param(["--use-tag-as-union-variant-name", "--naming-strategy", "full-path"], id="full-path"),
        pytest.param(["--use-tag-as-union-variant-name", "--naming-strategy", "parent-prefixed"], id="parent-prefixed"),
        pytest.param(["--use-tag-as-union-variant-name", "--parent-scoped-naming"], id="parent-scoped-naming"),
        pytest.param(
            ["--use-tag-as-union-variant-name", "--naming-strategy", "full-path", "--use-title-as-name"],
            id="use-title-as-name",
        ),
        pytest.param(
            [
                "--use-tag-as-union-variant-name",
                "--naming-strategy",
                "full-path",
                "--model-name-map",
                '{"ItemEditedChangesFieldValue": "FieldValueChange"}',
            ],
            id="model-name-map",
        ),
        pytest.param(
            [
                "--use-tag-as-union-variant-name",
                "--naming-strategy",
                "full-path",
                "--model-name-map",
                '{"ItemEditedChangesFieldValue": "ItemEditedChangesFieldValue"}',
            ],
            id="model-name-map-identity",
        ),
        pytest.param(["--use-tag-as-union-variant-name"], id="numbered"),
        pytest.param(["--naming-strategy", "full-path"], id="without-tags"),
    ],
)
def test_main_openapi_use_tag_as_union_variant_name_parent_prefix(output_file: Path, extra_args: list[str]) -> None:
    """Name the value of a branch named after its key as if the branch were not in its path under prefixed naming.

    The branch keeps its key name; a branch its title names or `--model-name-map` renames, and the branches the option
    leaves numbered, keep prefixing the models in them with their own names.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "use_tag_as_union_variant_name_parent_prefix.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            *extra_args,
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="use_tag_as_union_variant_name_parent_prefix",
        model_name="ItemEdited",
        valid_json='{"field_value": {"own": "o"}, "changes": {"field_value": {"from": "x", "nested": {"a": "y"}}}}',
        invalid_json='{"changes": {"field_value": {"nested": {"a": 1}}}}',
        expected_error_type="string_type",
    )


def test_main_openapi_shadowed_imports(output_file: Path) -> None:
    """Test OpenAPI generation with shadowed imports."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "shadowed_imports.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.parametrize(
    ("input_file", "output_model_type", "extra_args"),
    [
        (
            "field_model_name_collision.yaml",
            "pydantic_v2.BaseModel",
            ["--use-type-alias"],
        ),
        ("field_model_name_collision.yaml", "pydantic_v2.BaseModel", []),
        (
            "field_model_name_collision.yaml",
            "pydantic_v2.dataclass",
            ["--use-type-alias"],
        ),
        (
            "field_property_name_collision.yaml",
            "pydantic_v2.BaseModel",
            ["--use-type-alias"],
        ),
        (
            "field_property_name_collision.yaml",
            "pydantic_v2.dataclass",
            ["--use-type-alias"],
        ),
        (
            "annotated_model_name_collision.yaml",
            "pydantic_v2.BaseModel",
            ["--use-type-alias"],
        ),
        (
            "alias_description_property_names.yaml",
            "pydantic_v2.BaseModel",
            ["--use-type-alias"],
        ),
        (
            "annotated_property_use_annotated.yaml",
            "pydantic_v2.BaseModel",
            ["--use-type-alias", "--use-annotated"],
        ),
        (
            "annotated_property_use_annotated.yaml",
            "pydantic_v2.BaseModel",
            ["--use-type-alias", "--use-annotated", "--target-python-version", "3.12"],
        ),
        ("alias_description_property_names.yaml", "pydantic_v2.BaseModel", []),
        ("literal_property_enum_root_names.yaml", "pydantic_v2.BaseModel", ["--enum-field-as-literal", "all"]),
        ("annotated_property_use_annotated.yaml", "pydantic_v2.BaseModel", ["--use-annotated"]),
    ],
)
def test_main_openapi_field_name_collision_with_alias_constraints(
    output_file: Path, input_file: str, output_model_type: str, extra_args: list[str]
) -> None:
    """Models and properties named like ``Field`` or ``Annotated`` keep template calls bound beside alias imports.

    A root model of the module writes the alias of an import a property hides, in its root field and its base class.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_file,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", output_model_type, "--disable-timestamp", *extra_args],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "output_model_type",
    ["pydantic_v2.BaseModel", "dataclasses.dataclass", "typing.TypedDict", "msgspec.Struct"],
)
def test_main_openapi_builtin_property_beside_root_models(output_file: Path, output_model_type: str) -> None:
    """A root model keeps the builtins that a property of another model hides, as the module binds them beside.

    Only the fields of the model whose property hides ``list`` write the alias, as up to 0.90.0.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "builtin_property_beside_root_model.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", output_model_type, "--disable-timestamp", "--formatters", "builtin"],
        force_exec_validation=True,
    )


def test_main_openapi_shadowed_imports_base_and_fields(output_file: Path) -> None:
    """Test that aliased imports are applied to all fields, not just matching field names."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "shadowed_imports_base_and_fields.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_shadowed_imports_base_and_fields_custom_base(output_file: Path) -> None:
    """Test that aliased imports are applied to custom base classes."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "shadowed_imports_base_and_fields.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--base-class", "mymodule.node.Node"],
    )


def test_main_openapi_extra_fields_forbid(output_file: Path) -> None:
    """Test OpenAPI generation with extra fields forbidden."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "additional_properties.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--extra-fields", "forbid"],
    )


def test_main_openapi_same_name_objects(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "same_name_objects.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_type_alias(output_file: Path) -> None:
    """Test that TypeAliasType is generated for OpenAPI schemas for Python 3.10-3.11."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_alias.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--use-type-alias"],
    )


@pytest.mark.skipif(
    version.parse(black.__version__) < version.parse("23.3.0"),
    reason="Installed black doesn't support the target python version",
)
def test_main_openapi_enum_literal_type_alias_property_ref(output_file: Path) -> None:
    """Ensure property-referenced enum schemas produce named literal aliases."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "enum_literal_type_alias_property_ref.json",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--target-python-version",
            "3.11",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--use-annotated",
            "--use-union-operator",
            "--enum-field-as-literal",
            "all",
            "--use-type-alias",
        ],
    )


@pytest.mark.skipif(
    int(black.__version__.split(".")[0]) < 23,
    reason="Installed black doesn't support the new 'type' statement",
)
def test_main_openapi_type_alias_py312(output_file: Path) -> None:
    """Test that type statement syntax is generated for OpenAPI schemas with Python 3.12+ and Pydantic v2."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_alias.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--use-type-alias",
            "--target-python-version",
            "3.12",
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


@pytest.mark.skipif(
    int(black.__version__.split(".")[0]) < 23,
    reason="Installed black doesn't support the target python version",
)
def test_main_openapi_type_alias_mutual_recursive_py311(output_file: Path) -> None:
    """Test mutual recursive type aliases render with quoted forward refs on Python 3.11."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_alias_mutual_recursive.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--use-type-alias",
            "--target-python-version",
            "3.11",
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


@pytest.mark.skipif(
    int(black.__version__.split(".")[0]) < 23,
    reason="Installed black doesn't support the target python version",
)
def test_main_openapi_type_alias_mutual_recursive_typealiastype_py311(output_file: Path) -> None:
    """Test mutual recursive type aliases render with quoted forward refs for TypeAliasType on Python 3.11.

    msgspec decodes no type alias on a recursion that no Struct breaks, which the generation warns about.
    """
    with pytest.warns(UserWarning, match=r"msgspec cannot decode the type aliases NodeA, NodeB, or a type that uses"):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "type_alias_mutual_recursive.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--use-type-alias",
                "--target-python-version",
                "3.11",
                "--output-model-type",
                "msgspec.Struct",
            ],
        )


@pytest.mark.skipif(
    int(black.__version__.split(".")[0]) < 23,
    reason="Installed black doesn't support the target python version",
)
def test_main_openapi_type_alias_recursive_py311(output_file: Path) -> None:
    """Test recursive type aliases render with quoted self references on Python 3.11."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_alias_recursive.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--use-type-alias",
            "--target-python-version",
            "3.11",
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


@pytest.mark.skipif(
    int(black.__version__.split(".")[0]) < 23,
    reason="Installed black doesn't support the new 'type' statement",
)
def test_main_openapi_type_alias_recursive_py312(output_file: Path) -> None:
    """
    Test that handling of type aliases work as expected for recursive types.

    NOTE: applied to python 3.12--14
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_alias_recursive.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--use-type-alias",
            "--target-python-version",
            "3.12",
            "--use-standard-collections",
            "--use-union-operator",
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


def test_main_openapi_type_alias_recursive(output_file: Path) -> None:
    """Test recursive type aliases with proper forward reference quoting."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_alias_recursive.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--use-type-alias"],
    )


def test_main_openapi_type_alias_recursive_pydantic_v2(output_file: Path) -> None:
    """Test recursive RootModel with forward references in Pydantic v2.

    Without --use-type-alias, recursive schemas generate RootModel classes.
    Forward references in the generic parameter must be quoted to avoid
    NameError at class definition time.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_alias_recursive.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
    )


def test_main_openapi_type_alias_cross_module_collision_a(output_file: Path) -> None:
    """Test TypeAlias generation for module A in cross-module collision scenario."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_alias_cross_module_collision" / "a.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--use-type-alias",
            "--target-python-version",
            "3.10",
        ],
    )


def test_main_openapi_type_alias_cross_module_collision_b(output_file: Path) -> None:
    """Test TypeAlias generation for module B with self-referential forward reference."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_alias_cross_module_collision" / "b.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--use-type-alias",
            "--target-python-version",
            "3.10",
        ],
    )


def test_main_openapi_type_alias_forward_ref_multiple(output_file: Path) -> None:
    """Test TypeAlias with multiple forward references that require quoting."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_alias_forward_ref_multiple.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--use-type-alias",
            "--target-python-version",
            "3.10",
        ],
    )


def test_main_openapi_byte_format(output_file: Path) -> None:
    """Test OpenAPI generation with byte format."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "byte_format.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_type_mappings_byte_to_binary(output_file: Path) -> None:
    """Test mapping OpenAPI byte format to binary preserves base64 encoding."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_mappings_byte_to_binary.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--type-mappings",
            "string+byte=binary",
        ],
    )


def test_main_openapi_unquoted_null(output_file: Path) -> None:
    """Test OpenAPI generation with unquoted null values."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "unquoted_null.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_webhooks(output_file: Path) -> None:
    """Test OpenAPI generation with webhooks scope."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "webhooks.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "schemas", "webhooks"],
    )


def test_main_openapi_item_schema(output_file: Path) -> None:
    """Test OpenAPI 3.2 itemSchema in media type objects."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "item_schema.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--disable-timestamp",
            "--openapi-scopes",
            "schemas",
            "paths",
            "parameters",
            "requestbodies",
        ],
    )


@pytest.mark.parametrize(
    "scopes",
    [
        pytest.param(["schemas", "paths", "requestbodies"], id="paths-and-request-bodies"),
        pytest.param(["api"], id="api"),
    ],
)
def test_main_openapi_item_schema_beside_null_schema(scopes: list[str], output_file: Path) -> None:
    """Read the itemSchema of a media type object whose schema is null, as one with no schema."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "item_schema_null_schema.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--openapi-scopes", *scopes],
    )


def test_main_openapi_item_schema_requires_32(output_file: Path) -> None:
    """Test OpenAPI 3.1 ignores OpenAPI 3.2 itemSchema in media type objects."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "item_schema_31.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--disable-timestamp",
            "--openapi-scopes",
            "schemas",
            "paths",
            "parameters",
            "requestbodies",
        ],
    )


def test_main_openapi_querystring_parameter_requires_32(output_file: Path) -> None:
    """Test OpenAPI 3.1 ignores OpenAPI 3.2 querystring parameters."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "querystring_parameter_31.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--disable-timestamp",
            "--openapi-scopes",
            "schemas",
            "paths",
            "parameters",
        ],
    )


def test_main_openapi_non_operations_and_security(output_file: Path) -> None:
    """Test OpenAPI generation with non-operation fields and security inheritance."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "non_operations_and_security.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "schemas", "paths", "webhooks"],
    )


def test_generate_openapi_keeps_referenced_path_item_original_unchanged(output_file: Path) -> None:
    """Keep cached referenced OpenAPI path items unchanged while inheriting operation metadata."""
    input_path = OPEN_API_DATA_PATH / "referenced_path_item_mutation_guard" / "openapi.yaml"
    path_item_path = OPEN_API_DATA_PATH / "referenced_path_item_mutation_guard" / "path-item.yml"
    cached_path_item = load_data_from_path(path_item_path.resolve(), "utf-8")

    run_generate_file_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type=InputFileType.OpenAPI,
        disable_timestamp=True,
        openapi_scopes=[OpenAPIScope.Schemas, OpenAPIScope.Paths],
        unchanged_inputs={"cached path-item.yml": cached_path_item},
    )


def test_main_openapi_webhooks_with_parameters(output_file: Path) -> None:
    """Test OpenAPI generation with webhook-level and operation-level parameters."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "webhooks_with_parameters.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "schemas", "webhooks", "parameters"],
    )


class _ReservedTargetWriterParser(OpenAPIParser):
    """Adds a property to a target its document reserves: a prepared tree that differs from its source."""

    def _parse_specification(self, specification: dict[str, Any], path_parts: list[str]) -> None:
        super()._parse_specification(specification, path_parts)
        specification["components"]["schemas"]["Parent"]["properties"]["pet"]["properties"] = {
            "written": {"type": "string"}
        }


def test_main_openapi_reserved_target_parsed_from_the_prepared_tree() -> None:
    """A reserved target is parsed from the prepared tree of its document, with the property a parser added to it."""
    parser = _ReservedTargetWriterParser(
        OPEN_API_DATA_PATH / "reference_to_object_properties.yaml", formatters=[Formatter.BUILTIN]
    )
    assert_output(str(parser.parse()))


def test_main_openapi_dynamic_anchor_registered_after_its_reference() -> None:
    """A `$dynamicRef` parsed before the components that declare its anchor resolves through its edge.

    `Holder` is parsed before `First` and `Second` register `$dynamicAnchor: T`, so `#T` resolves as a reference,
    to the last component that declares the anchor; parsed after them it resolves to the first. Two components declare
    the name, which JSON Schema leaves undefined, so the reference warns (#5131).
    """
    with pytest.warns(SchemaResourceRefWarning, match=r"^The anchor 'T' is declared by more than one schema in "):
        output = generate(
            OPEN_API_DATA_PATH / "dynamic_ref_anchor_parse_order.yaml",
            input_file_type=InputFileType.OpenAPI,
            disable_timestamp=True,
            formatters=[Formatter.BUILTIN],
        )
    assert_output(str(output))


@pytest.mark.cli_doc(
    options=["--read-dynamic-anchors-in-document-order"],
    option_description="""Resolve a `$dynamicRef` to the first `$dynamicAnchor` of its name in document order.

A plain-name `$dynamicRef` that its dynamic scope does not bind names a `$dynamicAnchor` of its name in its document.
Without this option that is the first one the parse has met, so the answer depends on the order of the schemas: with
`Holder` written before the components `First` and `Second` that both declare `$dynamicAnchor: T`, `#T` resolves to
`Second`, written after them to `First`. With it the document as loaded decides: the first declaration in document
order. A `$ref` or `$dynamicRef` to a plain name several schemas of a document declare, which JSON Schema leaves
undefined and which warns either way, names the first declaration too, where it names the last without the option.""",
    input_schema="openapi/dynamic_ref_anchor_parse_order.yaml",
    cli_args=["--read-dynamic-anchors-in-document-order"],
    golden_output="main/openapi/main_openapi/read_dynamic_anchors_in_document_order[read].py",
    comparison_output="main/openapi/main_openapi/read_dynamic_anchors_in_document_order[released].py",
)
@pytest.mark.parametrize(
    ("extra_args", "invalid_json", "expected_error_type"),
    [
        pytest.param([], '{"item": {"second": 2}}', "string_type", id="released"),
        pytest.param(
            ["--read-dynamic-anchors-in-document-order"], '{"item": {"first": "one"}}', "int_parsing", id="read"
        ),
    ],
)
def test_main_openapi_read_dynamic_anchors_in_document_order(
    output_file: Path, extra_args: list[str], invalid_json: str, expected_error_type: str
) -> None:
    """Resolve a `$dynamicRef` parsed before the anchors it names to the first in document order (#5131).

    `Holder` is parsed before `First` and `Second`, which both declare `$dynamicAnchor: T`. Without the option `#T`
    resolves through its edge to the last declaration, `Second`, where parsed after them it resolves to `First`; with
    it the document decides, so it is `First` in either order. The duplicated name warns either way.
    """
    with pytest.warns(SchemaResourceRefWarning, match=r"^The anchor 'T' is declared by more than one schema in "):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "dynamic_ref_anchor_parse_order.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                *("--output-model-type", "pydantic_v2.BaseModel"),
                *extra_args,
                *("--formatters", "builtin", "--disable-timestamp"),
            ],
        )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_read_dynamic_anchors_in_document_order",
        model_name="Holder",
        valid_json='{"item": {"first": 1, "second": "a"}}',
        invalid_json=invalid_json,
        expected_error_type=expected_error_type,
    )


@pytest.mark.parametrize(
    ("extra_args", "invalid_json", "expected_error_type"),
    [
        pytest.param([], '{"dynamic": {"second": 2}}', "string_type", id="released"),
        pytest.param(
            ["--read-dynamic-anchors-in-document-order"], '{"dynamic": {"first": "one"}}', "int_parsing", id="read"
        ),
    ],
)
def test_main_openapi_dynamic_ref_to_anchor_and_dynamic_anchor(
    output_file: Path, extra_args: list[str], invalid_json: str, expected_error_type: str
) -> None:
    """Resolve a `$dynamicRef` to a name an `$anchor` and a `$dynamicAnchor` declare as a `$ref` to it.

    `First` declares `$anchor: T` and `Second` `$dynamicAnchor: T`, and nothing binds `T` in the dynamic scope of
    `Holder`. Under the document-order option `#T` names `First`, the first declaration, from the `$dynamicRef` as from
    the `$ref`; without it both name `Second`, as in 0.89.0.
    """
    with pytest.warns(SchemaResourceRefWarning, match=r"^The anchor 'T' is declared by more than one schema in "):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "dynamic_ref_anchor_and_dynamic_anchor.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                *("--output-model-type", "pydantic_v2.BaseModel"),
                *extra_args,
                *("--formatters", "builtin", "--disable-timestamp"),
            ],
        )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_dynamic_ref_to_anchor_and_dynamic_anchor",
        model_name="Holder",
        valid_json='{"dynamic": {"first": 1, "second": "a"}, "static": {"first": 1, "second": "a"}}',
        invalid_json=invalid_json,
        expected_error_type=expected_error_type,
    )


def test_main_openapi_dynamic_anchor_of_held_document_in_document_order(output_file: Path) -> None:
    """Name the first `$dynamicAnchor` of a document as written, also in a document a reference holds as a parameter.

    `parameter.yaml` is a Parameter Object, whose `schema` declares `$dynamicAnchor: T` before its component
    `Component` does. The resources of the document are read with its component schemas first, but under the
    document-order option the unbound `$dynamicRef` of `Holder` names the declaration written first, the `schema`.
    """
    with pytest.warns(SchemaResourceRefWarning, match=r"^The anchor 'T' is declared by more than one schema in "):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "dynamic_anchor_held_document" / "api.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                *("--output-model-type", "pydantic_v2.BaseModel", "--read-dynamic-anchors-in-document-order"),
                *("--openapi-scopes", "schemas", "paths", "parameters"),
                *("--formatters", "builtin", "--disable-timestamp"),
            ],
        )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_dynamic_anchor_of_held_document_in_document_order",
        model_name="Holder",
        valid_json='{"item": {"held": 1}}',
        invalid_json='{"item": {"held": "one"}}',
        expected_error_type="int_parsing",
    )


@pytest.mark.parametrize(
    "extra_args",
    [pytest.param([], id="released"), pytest.param(["--read-dynamic-anchors-in-document-order"], id="read")],
)
def test_main_openapi_dynamic_anchor_declared_once(output_file: Path, extra_args: list[str]) -> None:
    """Resolve an unbound `$dynamicRef` to the one `$dynamicAnchor` of its name, with the document-order option or not.

    Only `First` declares `$dynamicAnchor: T`, and nothing binds `T` in the dynamic scope of `Holder`, so under the
    option the document as loaded names `First`, the anchor the parse meets without the option, too.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dynamic_ref_anchor_declared_once.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel"),
            *extra_args,
            *("--formatters", "builtin", "--disable-timestamp"),
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_dynamic_anchor_declared_once",
        model_name="Holder",
        valid_json='{"item": {"first": 1}}',
        invalid_json='{"item": {"first": "one"}}',
        expected_error_type="int_parsing",
    )


def test_main_openapi_all_of_request_body(output_file: Path) -> None:
    """A request body of the paths scope that is an `allOf` is parsed as the model of its parts."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "all_of_request_body.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "schemas", "paths"],
    )


class _NoOneOfMembersParser(OpenAPIParser):
    """Returns no member types for a `oneOf`: a hook that drops every branch."""

    def parse_one_of(self, _name: str, _obj: Any, _path: list[str]) -> list[Any]:
        return []


def test_main_openapi_one_of_body_without_member_types_beside_properties() -> None:
    """A request body whose `oneOf` gives no member types is parsed as the object its properties describe."""
    parser = _NoOneOfMembersParser(
        OPEN_API_DATA_PATH / "one_of_body_beside_properties.yaml",
        openapi_scopes=[OpenAPIScope.Paths],
        formatters=[Formatter.BUILTIN],
    )
    assert_output(str(parser.parse()))


@pytest.mark.parametrize("scope", ["paths", "api"])
def test_main_openapi_responses_object_extensions_are_no_responses(scope: str, output_file: Path) -> None:
    """Leave the `x-` extensions of a Responses Object out of the responses, in the paths scope and the api scope.

    OpenAPI lets a Responses Object be extended with specification extensions. Up to 0.88.0 both walks read
    `x-note: internal` as a response and refused the document.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "responses_extensions.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "schemas", scope],
    )


@pytest.mark.parametrize("scope", ["paths", "api"])
def test_main_openapi_responses_object_extension_holding_an_object_is_a_response(scope: str, output_file: Path) -> None:
    """Keep reading an `x-` extension of a Responses Object that holds an object as a response (legacy row).

    The paths scope and the api scope have generated the models of its content since their releases, so they still do,
    while `x-note: internal` beside it is skipped.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "responses_object_extension.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "schemas", scope],
    )


def test_main_openapi_paths_header_override_is_case_insensitive() -> None:
    """An operation's header overrides the path item's one that another case spells, as in the `api` scope.

    Header names are case-insensitive (RFC 9110), so `parse_operation` gets the operation's `x-request-id` alone. A
    query parameter is case-sensitive: `trace` and `Trace` stay two parameters. Up to 0.88.0 the paths scope handed
    on `X-Request-Id` beside `x-request-id`.
    """
    seen: list[str] = []

    class _OperationParametersParser(OpenAPIParser):
        """Records the parameters each operation reaches parse_operation with."""

        def parse_operation(self, raw_operation: dict[str, Any], path: list[str], **kwargs: Any) -> None:
            seen.append(f"{path[-1]}: {[(item['name'], item['in']) for item in raw_operation.get('parameters', [])]}")
            super().parse_operation(raw_operation, path, **kwargs)

    _OperationParametersParser(
        OPEN_API_DATA_PATH / "parameter_header_case.yaml",
        openapi_scopes=[OpenAPIScope.Paths],
        formatters=[Formatter.BUILTIN],
    ).parse()
    assert_output("\n".join(seen))


def test_webhooks_ref_with_external_schema(output_file: Path) -> None:
    """Test OpenAPI generation with $ref to external webhook file containing relative schema refs."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "webhooks_ref_with_external_schema" / "openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "schemas", "webhooks"],
    )


def test_main_openapi_external_ref_with_transitive_local_ref(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "external_ref_with_transitive_local_ref" / "openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


def _assert_external_ref_mapping_cli_parse_error(
    capsys: pytest.CaptureFixture[str],
    mapping: str,
    expected_message: str,
) -> None:
    run_main_with_system_exit(
        [
            "--input",
            str(EXTERNAL_REF_MAPPING_DATA_PATH / "api.yaml"),
            "--input-file-type",
            "openapi",
            "--external-ref-mapping",
            mapping,
        ],
        expected_code=2,
        capsys=capsys,
        expected_stderr_contains=expected_message,
    )


def _assert_external_ref_mapping_pyproject_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mapping: str,
    expected_message: str,
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        f"""\
[tool.datamodel-codegen]
external-ref-mapping = ["{mapping}"]
"""
    )
    monkeypatch.chdir(tmp_path)
    run_main_with_args(
        [
            "--input",
            str(EXTERNAL_REF_MAPPING_DATA_PATH / "api.yaml"),
            "--output",
            str(tmp_path / "output.py"),
            "--input-file-type",
            "openapi",
        ],
        expected_exit=Exit.ERROR,
    )
    assert_error_message(capsys, expected_message)


@pytest.mark.cli_doc(
    options=["--external-ref-mapping"],
    option_description="""Map external `$ref` files to Python packages.

Use `--external-ref-mapping FILE_PATH=PYTHON_PACKAGE` to import referenced models from an existing package,
instead of generating duplicate classes from external schema files. An `allOf` of a mapped `$ref` and keywords that
add no field, such as `maxLength` or `description`, is typed by the import too; its other keywords are not kept, as
with a local `$ref`.
""",
    input_schema="openapi/external_ref_mapping/api.yaml",
    cli_args=["--input-file-type", "openapi", "--external-ref-mapping", "common.yaml=mypackage.shared.models"],
    golden_output="main/openapi/external_ref_mapping.py",
)
def test_main_openapi_external_ref_mapping_basic(output_file: Path) -> None:
    """External refs produce imports, not class definitions."""
    run_main_and_assert(
        input_path=EXTERNAL_REF_MAPPING_DATA_PATH / "api.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--external-ref-mapping",
            "common.yaml=mypackage.shared.models",
        ],
    )


def test_main_openapi_external_ref_mapping_nested_relative_ref(output_file: Path) -> None:
    """Mappings work for refs that are relative to nested external files."""
    run_main_and_assert(
        input_path=EXTERNAL_REF_MAPPING_DATA_PATH / "api_nested.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--external-ref-mapping",
            "common.yaml=mypackage.shared.models",
        ],
    )


def test_main_openapi_external_ref_mapping_normalizes_imported_class_name(tmp_path: Path) -> None:
    """Mapped refs normalize schema keys to generated Python class names."""
    output_file = tmp_path / "output.py"
    generate(
        input_=EXTERNAL_REF_MAPPING_DATA_PATH / "api_normalized.yaml",
        input_file_type=InputFileType.OpenAPI,
        output=output_file,
        external_ref_mapping={"common_normalized.yaml": "mypackage.shared.models"},
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


def test_main_openapi_external_ref_mapping_file_uri(tmp_path: Path) -> None:
    """Mappings accept file URI keys and refs."""
    common_uri = (EXTERNAL_REF_MAPPING_DATA_PATH / "common.yaml").resolve().as_uri()
    input_path = tmp_path / "api_file_uri.yaml"
    input_path.write_text(
        (EXTERNAL_REF_MAPPING_DATA_PATH / "api_file_uri_template.yaml")
        .read_text()
        .replace("__COMMON_URI__", common_uri)
    )
    output_file = tmp_path / "output.py"
    generate(
        input_=input_path,
        input_file_type=InputFileType.OpenAPI,
        output=output_file,
        external_ref_mapping={common_uri: "mypackage.shared.models"},
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


def test_main_openapi_external_ref_mapping_absolute_path_ref(tmp_path: Path) -> None:
    """Mappings match absolute-path refs to external schemas."""
    common_path = str((EXTERNAL_REF_MAPPING_DATA_PATH / "common.yaml").resolve())
    input_path = tmp_path / "api_absolute_path.yaml"
    input_path.write_text(
        (EXTERNAL_REF_MAPPING_DATA_PATH / "api_absolute_path_template.yaml")
        .read_text()
        .replace("__COMMON_ABSOLUTE_PATH__", common_path)
    )
    output_file = tmp_path / "output.py"
    generate(
        input_=input_path,
        input_file_type=InputFileType.OpenAPI,
        output=output_file,
        external_ref_mapping={common_path: "mypackage.shared.models"},
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


def test_main_openapi_external_ref_mapping_local_ref_unchanged(tmp_path: Path) -> None:
    """Local refs remain unchanged when external mapping is configured."""
    output_file = tmp_path / "output.py"
    generate(
        input_=EXTERNAL_REF_MAPPING_DATA_PATH / "api_local_ref.yaml",
        input_file_type=InputFileType.OpenAPI,
        output=output_file,
        external_ref_mapping={"common.yaml": "mypackage.shared.models"},
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


def test_main_openapi_external_ref_mapping_ref_without_fragment_errors(tmp_path: Path) -> None:
    """Refs without a fragment remain unsupported and fail clearly."""
    output_file = tmp_path / "output.py"
    with pytest.raises(Exception, match=r"a mapped \$ref needs a fragment that names a schema of that document"):
        generate(
            input_=EXTERNAL_REF_MAPPING_DATA_PATH / "api_no_fragment.yaml",
            input_file_type=InputFileType.OpenAPI,
            output=output_file,
            external_ref_mapping={"common.yaml": "mypackage.shared.models"},
        )


def test_main_openapi_external_ref_mapping_no_duplicate_classes(tmp_path: Path) -> None:
    """When mapping is active, the external file's classes should not be generated."""
    output_file = tmp_path / "output.py"
    generate(
        input_=EXTERNAL_REF_MAPPING_DATA_PATH / "api.yaml",
        input_file_type=InputFileType.OpenAPI,
        output=output_file,
        external_ref_mapping={"common.yaml": "mypackage.shared.models"},
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


def test_main_openapi_external_ref_mapping_without_flag_generates_classes(tmp_path: Path) -> None:
    """Without the flag, external refs generate classes (regression check)."""
    output_file = tmp_path / "output.py"
    generate(
        input_=EXTERNAL_REF_MAPPING_DATA_PATH / "api.yaml",
        input_file_type=InputFileType.OpenAPI,
        output=output_file,
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


def test_main_openapi_external_ref_mapping_invalid_format(capsys: pytest.CaptureFixture[str]) -> None:
    """Invalid format (no equals sign) produces a clear error."""
    _assert_external_ref_mapping_cli_parse_error(capsys, "no-equals-sign", "Invalid --external-ref-mapping format")


@pytest.mark.parametrize("mapping", ["=mypackage.shared.models", "common.yaml="])
def test_main_openapi_external_ref_mapping_invalid_empty_part(
    capsys: pytest.CaptureFixture[str],
    mapping: str,
) -> None:
    """Empty file path or package in mapping produces a clear error."""
    _assert_external_ref_mapping_cli_parse_error(
        capsys,
        mapping,
        "Both FILE_PATH and PYTHON_PACKAGE must be non-empty.",
    )


def test_main_openapi_external_ref_mapping_invalid_format_in_pyproject(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Invalid pyproject external-ref-mapping format returns Exit.ERROR."""
    _assert_external_ref_mapping_pyproject_error(
        tmp_path,
        monkeypatch,
        capsys,
        "no-equals-sign",
        "Invalid --external-ref-mapping format",
    )


@pytest.mark.parametrize("mapping", ["=mypackage.shared.models", "common.yaml="])
def test_main_openapi_external_ref_mapping_invalid_empty_part_in_pyproject(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    mapping: str,
) -> None:
    """Empty file path or package in pyproject mapping returns Exit.ERROR."""
    _assert_external_ref_mapping_pyproject_error(
        tmp_path,
        monkeypatch,
        capsys,
        mapping,
        "Both FILE_PATH and PYTHON_PACKAGE must be non-empty.",
    )


def test_main_openapi_external_ref_mapping_programmatic_api(tmp_path: Path) -> None:
    """Test using GenerateConfig with external_ref_mapping."""
    output_file = tmp_path / "output.py"
    config = GenerateConfig(
        input_file_type=InputFileType.OpenAPI,
        output=output_file,
        external_ref_mapping={"common.yaml": "mypackage.shared.models"},
    )
    generate(
        input_=EXTERNAL_REF_MAPPING_DATA_PATH / "api.yaml",
        config=config,
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


def test_main_openapi_namespace_subns_ref(output_dir: Path) -> None:
    """Test OpenAPI generation with namespaced schema referencing subnamespace.

    Regression test for issue #2366: When a schema with a dot-delimited name
    (e.g., ns.wrapper) references another schema in a subnamespace
    (e.g., ns.subns.item), the generated import should be "from . import subns"
    (same package) instead of "from .. import subns" (parent package).
    """
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "namespace_subns_ref.json",
            output_path=output_dir,
        )


def test_main_openapi_read_only_write_only_default(output_file: Path) -> None:
    """Test readOnly/writeOnly default: base model only."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.cli_doc(
    options=["--read-only-write-only-model-type"],
    option_description="""Generate separate request and response models for readOnly/writeOnly fields.

The `--read-only-write-only-model-type` option controls how models with readOnly or writeOnly
properties are generated. The 'request-response' mode creates separate Request and Response
variants for each schema that contains readOnly or writeOnly fields, allowing proper type
validation for API requests and responses without a shared base model.""",
    input_schema="openapi/read_only_write_only.yaml",
    cli_args=["--output-model-type", "pydantic_v2.BaseModel", "--read-only-write-only-model-type", "request-response"],
    golden_output="openapi/main_openapi/read_only_write_only_request_response.py",
)
def test_main_openapi_read_only_write_only_request_response(output_file: Path) -> None:
    """Generate separate request and response models for readOnly/writeOnly fields.

    The `--read-only-write-only-model-type` option controls how models with readOnly or writeOnly
    properties are generated. The 'request-response' mode creates separate Request and Response
    variants for each schema that contains readOnly or writeOnly fields, allowing proper type
    validation for API requests and responses without a shared base model.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "request-response",
        ],
    )


def test_main_openapi_read_only_write_only_all(output_file: Path) -> None:
    """Test readOnly/writeOnly all: Base + Request + Response models."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
    )


def test_main_openapi_read_only_write_only_allof(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_allof.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
    )


def test_main_openapi_read_only_write_only_allof_request_response(output_file: Path) -> None:
    """Test readOnly/writeOnly with allOf using request-response mode (no base model)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_allof.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "request-response",
        ],
    )


@pytest.mark.parametrize("model_type", ["request-response", "all"])
def test_main_openapi_read_only_write_only_allof_member_declarations(output_file: Path, model_type: str) -> None:
    """Each declaration of a property that two allOf members declare checks the bounds of both (#6276).

    The model ``Members`` writes the first declaration and the request and response models the last, as 0.89.0 does;
    each takes the bounds of the other, also in the variants of ``Child``, which reads ``Members`` before its model is
    built. ``Members`` itself keeps one field of the two declarations, with the warning of 0.89.0.
    """
    with (
        pytest.warns(UserWarning, match="Field name `mid` is duplicated on Members")
        if model_type == "all"
        else contextlib.nullcontext()
    ):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "allof_member_declarations_rw.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--read-only-write-only-model-type",
                model_type,
                "--disable-timestamp",
                "--formatters",
                "builtin",
            ],
        )
    for invalid_json, error_type in (('{"mid": ""}', "string_too_short"), ('{"mid": "abcd"}', "string_too_long")):
        assert_generated_model_json_invalid(
            output_file,
            module_name=f"allof_member_declarations_rw_{model_type.replace('-', '_')}",
            model_name="ChildRequest",
            invalid_json=invalid_json,
            expected_error_type=error_type,
        )


def test_main_openapi_read_only_write_only_extra_items_patterns(
    output_file: Path, recwarn: pytest.WarningsRecorder
) -> None:
    """Warn once about the patterns of a map's values that one regular expression cannot check together.

    The request/response walk of ``Account`` reads the values of ``Passwords`` as the TypedDict extra items type with
    its warnings ignored before ``Passwords`` is parsed; the parse still reports them.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_extra_items_patterns.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "typing.TypedDict",
            "--intersect-allof-keywords",
            "--read-only-write-only-model-type",
            "request-response",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )
    assert_output(
        "".join(f"{warning.message}\n" for warning in recwarn if issubclass(warning.category, UserWarning)),
        name="warnings",
    )


def test_main_openapi_read_only_write_only_collision(output_file: Path) -> None:
    """Test readOnly/writeOnly with name collision (UserRequest already exists)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_collision.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
    )


def test_main_openapi_read_only_write_only_ref(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_ref.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
    )


@pytest.mark.cli_doc(
    options=["--keep-content-parameter-refs"],
    option_description="""Type a parameter whose content media schema is a `$ref` by the model the `$ref` names.

Without this option a parameter with `content` reads its media schema `{"$ref": "#/components/schemas/Page"}` as a
copy of the referenced schema: an object gets a model of the parameter's own (merged back into `Page` only where the
two render alike), and a scalar its inline type with the default and description of the target. Under
`--read-only-write-only-model-type request-response` the copy splits into `Page1Request` and `Page1Response` beside
`PageRequest` and `PageResponse`, and the parameter names `Page1Request`. With the option the parameter names the
referenced model, its Request variant there, as a parameter's `schema: {"$ref": ...}` does.""",
    input_schema="openapi/content_parameter_refs.yaml",
    cli_args=[
        "--openapi-scopes",
        "schemas",
        "paths",
        "parameters",
        "--read-only-write-only-model-type",
        "request-response",
        "--keep-content-parameter-refs",
    ],
    golden_output="main/openapi/main_openapi/keep_content_parameter_refs[request-response-kept].py",
    comparison_output="main/openapi/main_openapi/keep_content_parameter_refs[request-response].py",
)
@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="released"),
        pytest.param(["--keep-content-parameter-refs"], id="kept"),
        pytest.param(["--read-only-write-only-model-type", "request-response"], id="request-response"),
        pytest.param(
            ["--read-only-write-only-model-type", "request-response", "--keep-content-parameter-refs"],
            id="request-response-kept",
        ),
        pytest.param(["--read-only-write-only-model-type", "all", "--keep-content-parameter-refs"], id="all-kept"),
    ],
)
def test_main_openapi_keep_content_parameter_refs(output_file: Path, extra_args: list[str]) -> None:
    """Type a content parameter whose media schema is a `$ref` by the model it names under the option (#6322).

    Without it `page` takes a copy of `Page` with its description, merged into `Page`, and `count` the inline
    `conint(ge=1)` with the default and description of `Count`; under request-response the copy writes `Page1Request`
    and `Page1Response` too. With it `page` names `Page` (`PageRequest` under request-response) and `count` names
    `Count`, as `other`, whose own schema is the `$ref`, does, and no copy is written.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "content_parameter_refs.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel", "--openapi-scopes", "schemas", "paths", "parameters"),
            *extra_args,
            *("--formatters", "builtin", "--disable-timestamp"),
        ],
        force_exec_validation=True,
    )


def test_main_openapi_boolean_parameter_schemas(output_file: Path) -> None:
    """Read a parameter whose schema is `true` or `false` as `Any`, as an empty or boolean media schema is (#7454).

    Query, path, path-item, webhook and referenced parameters take the type; a header parameter and the response
    headers, which get no field, validate too.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "boolean_parameter_schemas.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel"),
            *("--openapi-scopes", "schemas", "paths", "parameters", "webhooks", "--include-path-parameters"),
            *("--formatters", "builtin", "--disable-timestamp"),
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param(["--openapi-scopes", "paths", "parameters"], id="paths-parameters"),
        pytest.param(
            ["--openapi-scopes", "paths", "parameters", "--dedupe-request-response-variants"],
            id="paths-parameters-dedupe",
        ),
        pytest.param(["--openapi-scopes", "schemas", "paths", "parameters"], id="schemas-paths-parameters"),
    ],
)
def test_main_openapi_read_only_write_only_parameters(output_file: Path, extra_args: list[str]) -> None:
    """Name the Request variants of the models that parameter schemas use under ``request-response``.

    A parameter model holds what a request sends, so a parameter whose schema is, holds or nests a model that splits
    into variants takes its Request variant, also through a ``$ref`` to a component parameter and through ``content``
    (#6213); before, the parameter model named the model the split leaves out and generation stopped.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_parameters.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "request-response",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            *extra_args,
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"read_only_write_only_parameters_{'_'.join(extra_args).replace('-', '_')}",
        model_name="NestedGetParametersQuery",
        valid_json=json.dumps({"holder": {"filter": {"q": "x", "secret": "s"}}}),
        invalid_json=json.dumps({"holder": {"filter": {"q": 1}}}),
        expected_error_type="string_type",
        expected_repr="NestedGetParametersQuery(holder=HolderRequest(filter=FilterRequest(q='x', secret='s')))",
    )


@pytest.mark.parametrize(
    ("input_name", "read_write_mode"),
    [
        pytest.param("api.yaml", "request-response", id="request-response"),
        pytest.param("single/api.yaml", "request-response", id="single-document-request-response"),
        pytest.param("api.yaml", "all", id="all"),
        pytest.param("shapes.yaml", "request-response", id="shapes-request-response"),
    ],
)
def test_main_openapi_read_only_write_only_external_directory(
    output_file: Path,
    input_name: str,
    read_write_mode: str,
) -> None:
    """Split read/write variants of schemas that documents in subdirectories define.

    The variants of a schema in ``ext/`` or ``ext/sub/`` follow its references in the document that defines it, as
    those of the same schemas in one document do: under request-response ``api.yaml`` gives the output of
    ``single/api.yaml``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_external_directory" / input_name,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--openapi-scopes",
            "schemas",
            "paths",
            "--read-only-write-only-model-type",
            read_write_mode,
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_read_only_write_only_allof_property_ref_runtime(output_file: Path) -> None:
    """Validate allOf readOnly/writeOnly generation when object properties contain refs."""
    generate(
        input_={
            "openapi": "3.0.0",
            "info": {"title": "Read Only Write Only AllOf Ref Runtime API", "version": "1.0"},
            "paths": {},
            "components": {
                "schemas": {
                    "Base": {
                        "type": "object",
                        "properties": {"base": {"type": "string"}},
                    },
                    "Child": {
                        "type": "object",
                        "properties": {"value": {"type": "string"}},
                    },
                    "Parent": {
                        "type": "object",
                        "allOf": [{"$ref": "#/components/schemas/Base"}],
                        "properties": {
                            "child": {"$ref": "#/components/schemas/Child"},
                            "extra": {"type": "string", "writeOnly": True},
                        },
                    },
                }
            },
        },
        input_file_type=InputFileType.OpenAPI,
        output=output_file,
        output_model_type=DataModelType.PydanticV2BaseModel,
        read_only_write_only_model_type=ReadOnlyWriteOnlyModelType.All,
        disable_timestamp=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="output_read_only_write_only_allof_property_ref_runtime",
        model_name="Parent",
        valid_json='{"base":"b","child":{"value":"x"},"extra":"secret"}',
        invalid_json='{"base":"b","child":{"value":1}}',
        expected_error_type="string_type",
        expected_attribute_path=("child", "value"),
        expected_attribute_value="x",
    )


def test_main_openapi_read_only_write_only_double_collision(output_file: Path) -> None:
    """Test readOnly/writeOnly with double collision (UserRequest and UserRequestModel exist)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_double_collision.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
    )


def test_main_openapi_read_only_write_only_nested_allof(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_nested_allof.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
    )


def test_main_openapi_read_only_write_only_union(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_union.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
    )


def test_main_openapi_read_only_write_only_url_ref(mock_httpx_get: HttpxGetMockFactory, output_file: Path) -> None:
    httpx_get_mock = mock_httpx_get(
        MockHttpxResponse(
            "https://example.com/common.yaml", OPEN_API_DATA_PATH / "read_only_write_only_url_ref_remote.yaml"
        )
    )

    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_url_ref.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
            "--allow-remote-refs",
        ],
    )
    assert_httpx_get_kwargs(httpx_get_mock, expected_url="https://example.com/common.yaml")


def test_main_openapi_read_only_write_only_allof_url_ref(
    mock_httpx_get: HttpxGetMockFactory, output_file: Path
) -> None:
    httpx_get_mock = mock_httpx_get(
        MockHttpxResponse(
            "https://example.com/common.yaml",
            OPEN_API_DATA_PATH / "read_only_write_only_allof_url_ref_remote.yaml",
        )
    )

    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_allof_url_ref.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
            "--allow-remote-refs",
        ],
    )
    assert_httpx_get_kwargs(httpx_get_mock, expected_url="https://example.com/common.yaml")


def test_main_openapi_read_only_write_only_allof_order(output_file: Path) -> None:
    """Test readOnly/writeOnly with allOf where child is listed before parent in schema."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_allof_order.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
    )


def test_main_openapi_read_only_write_only_nested_allof_order(output_file: Path) -> None:
    """Test readOnly/writeOnly with nested allOf where models are listed in reverse order."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_nested_allof_order.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
    )


def test_main_openapi_read_only_write_only_allof_required_only(output_file: Path) -> None:
    """Test readOnly/writeOnly with allOf containing item with only 'required' (no ref, no properties)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_allof_required_only.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="read_only_write_only_allof_required_only",
        model_name="ChildRequest",
        valid_json='{"id":1}',
        invalid_json="{}",
        expected_error_type="missing",
        expected_attribute_path=("id",),
        expected_attribute_value=1,
    )


def test_main_openapi_read_only_write_only_mixed(output_file: Path) -> None:
    """Test request-response mode generates base models for schemas without readOnly/writeOnly."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_mixed.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "request-response",
        ],
    )


def test_main_openapi_read_only_write_only_anyof(output_file: Path) -> None:
    """Test readOnly/writeOnly detection in anyOf and oneOf compositions."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_anyof.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
    )


def test_main_openapi_read_only_write_only_duplicate_allof_ref(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_duplicate_allof_ref.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
    )


def test_main_openapi_read_only_write_only_ref_with_desc(output_file: Path) -> None:
    """Test readOnly/writeOnly on $ref with description (JsonSchemaObject with ref)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_ref_with_desc.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
    )


def test_main_openapi_read_only_write_only_shared_base_ref(output_file: Path) -> None:
    """Test readOnly/writeOnly with diamond inheritance (shared base via multiple paths)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_shared_base_ref.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
    )


def test_main_openapi_read_only_write_only_empty_base(output_file: Path) -> None:
    """Test readOnly/writeOnly with empty base class (no fields)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_empty_base.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="read_only_write_only_empty_base",
        model_name="ChildRequest",
        valid_json='{"base_field":"ok"}',
        invalid_json="{}",
        expected_error_type="missing",
        expected_attribute_path=("base_field",),
        expected_attribute_value="ok",
    )


def test_main_openapi_read_only_write_only_ref_request_response(output_file: Path) -> None:
    """Test readOnly/writeOnly with $ref in request-response mode (issue #2940).

    Every split schema generates both variants, including empty one-sided and recursive models.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_ref_request_response.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "request-response",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="read_only_write_only_ref_request_response_recursive_read",
        model_name="RecursiveOnlyReadOnlyResponse",
        valid_json='{"id":1,"child":{"id":2}}',
        invalid_json='{"id":1,"child":{"id":"bad"}}',
        expected_error_type="int_parsing",
        expected_attribute_path=("child", "id"),
        expected_attribute_value=2,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="read_only_write_only_ref_request_response_recursive_write",
        model_name="RecursiveOnlyWriteOnlyRequest",
        valid_json='{"secret":"one","child":{"secret":"two"}}',
        invalid_json='{"secret":"one","child":{"secret":1}}',
        expected_error_type="string_type",
        expected_attribute_path=("child", "secret"),
        expected_attribute_value="two",
    )


@pytest.mark.parametrize(
    ("output_model_type", "expected_name"),
    [
        *BACKEND_GOLDEN_CASES,
        pytest.param(
            DataModelType.PydanticV2Dataclass.value,
            "pydantic_v2_dataclass",
            id="pydantic-v2-dataclass",
        ),
    ],
)
def test_main_openapi_read_only_write_only_variant_graph(
    output_file: Path,
    output_model_type: str,
    expected_name: str,
) -> None:
    """Resolve request/response variants through every supported reference shape from the schema graph."""
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "read_only_write_only_variant_graph.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--dedupe-request-response-variants",
                *BACKEND_GOLDEN_TARGET_ARGS,
                "--formatters",
                "builtin",
                "--output-model-type",
                output_model_type,
                "--read-only-write-only-model-type",
                "request-response",
                "--openapi-scopes",
                "schemas",
                "--class-name-prefix",
                "Api",
                "--class-name-suffix",
                "Model",
                "--disable-timestamp",
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="_warnings",
    )

    match DataModelType(output_model_type):
        case DataModelType.PydanticV2BaseModel | DataModelType.PydanticV2Dataclass | DataModelType.DataclassesDataclass:
            pass
        case _:
            return

    graph_request = {
        "alias": {},
        "items": [{}],
        "values": {"first": {}},
        "keyedValues": {"alpha": {}},
    }
    graph_response = {
        "alias": {"id": 1},
        "items": [{"id": 2}],
        "values": {"first": {"id": 3}},
        "keyedValues": {"alpha": {"id": 4}},
    }
    runtime_cases = (
        (
            "graph_request",
            "ApiForwardGraphWrapperRequestModel",
            graph_request,
            {field: value for field, value in graph_request.items() if field != "alias"},
            "missing",
            (),
            None,
        ),
        (
            "graph_response",
            "ApiForwardGraphWrapperResponseModel",
            graph_response,
            {**graph_response, "alias": {"id": "bad"}},
            "int_parsing",
            (),
            None,
        ),
        (
            "direct_inline",
            "ApiDirectInlineContainerResponseModel",
            {"child": {"id": 1, "label": "direct"}},
            {"child": {"id": 1, "label": 2}},
            "string_type",
            ("child", "label"),
            "direct",
        ),
        (
            "direct_inline_request",
            "ApiDirectInlineContainerRequestModel",
            {"child": {"label": "direct-request"}},
            {"child": {"label": 2}},
            "string_type",
            ("child", "label"),
            "direct-request",
        ),
        (
            "forward_inline",
            "ApiForwardInlineWrapperResponseModel",
            {"container": {"child": {"id": 2, "label": "forward"}}},
            {"container": {"child": {"id": "bad", "label": "forward"}}},
            "int_parsing",
            ("container", "child", "label"),
            "forward",
        ),
        (
            "forward_inline_request",
            "ApiForwardInlineWrapperRequestModel",
            {"container": {"child": {"label": "forward-request"}}},
            {"container": {"child": {"label": 2}}},
            "string_type",
            ("container", "child", "label"),
            "forward-request",
        ),
        (
            "root_inline_array",
            "ApiForwardRootInlineArrayWrapperResponseModel",
            {"items": [{"id": 3, "label": "array"}]},
            {"items": [{"id": "bad", "label": "array"}]},
            "int_parsing",
            (),
            None,
        ),
        (
            "root_inline_array_request",
            "ApiForwardRootInlineArrayWrapperRequestModel",
            {"items": [{"label": "array-request"}]},
            {"items": [{"label": 2}]},
            "string_type",
            (),
            None,
        ),
        (
            "root_inline_union",
            "ApiForwardRootInlineUnionWrapperResponseModel",
            {"value": {"id": 4, "label": "union"}},
            {"value": {"id": "bad", "label": "union"}},
            "int_parsing",
            (),
            None,
        ),
        (
            "root_inline_union_request",
            "ApiForwardRootInlineUnionWrapperRequestModel",
            {"value": {"label": "union-request"}},
            {"value": {"label": 2}},
            "string_type",
            (),
            None,
        ),
        (
            "positive_scc",
            "ApiPositiveSccWrapperResponseModel",
            {"node": {"name": "a", "b": {"id": 5, "label": "b", "a": {"name": "nested"}}}},
            {"node": {"name": "a", "b": {"id": "bad", "label": "b"}}},
            "int_parsing",
            ("node", "b", "id"),
            5,
        ),
        (
            "positive_scc_request",
            "ApiPositiveSccWrapperRequestModel",
            {"node": {"name": "a", "b": {"label": "request-b", "a": {"name": "nested"}}}},
            {"node": {"name": "a", "b": {"label": 2}}},
            "string_type",
            ("node", "b", "label"),
            "request-b",
        ),
        (
            "negative_scc",
            "ApiNegativeSccWrapperModel",
            {"node": {"name": "a", "b": {"label": "b", "a": {"name": "nested"}}}},
            {"node": {"name": 1}},
            "string_type",
            ("node", "b", "label"),
            "b",
        ),
        (
            "source_name_collision",
            "ApiCollisionWrapperRequestModel",
            {"user": {"name": "Ada"}, "sourceRequest": {"legacy": True}},
            {"user": {"name": 1}, "sourceRequest": {"legacy": True}},
            "string_type",
            ("user", "name"),
            "Ada",
        ),
        (
            "source_name_collision_response",
            "ApiCollisionWrapperResponseModel",
            {"user": {"id": 1, "name": "Ada"}, "sourceRequest": {"legacy": True}},
            {"user": {"id": "bad", "name": "Ada"}, "sourceRequest": {"legacy": True}},
            "int_parsing",
            ("user", "id"),
            1,
        ),
    )
    for (
        module_suffix,
        model_name,
        valid_payload,
        invalid_payload,
        expected_error_type,
        expected_attribute_path,
        expected_attribute_value,
    ) in runtime_cases:
        assert_generated_model_json_validation(
            output_file,
            module_name=f"read_only_write_only_variant_graph_{expected_name}_{module_suffix}",
            model_name=model_name,
            valid_json=json.dumps(valid_payload),
            invalid_json=json.dumps(invalid_payload),
            expected_error_type=expected_error_type,
            expected_attribute_path=expected_attribute_path,
            expected_attribute_value=expected_attribute_value,
        )

    assert_generated_model_json_validation(
        output_file,
        module_name=f"read_only_write_only_variant_graph_{expected_name}_dict_key",
        model_name="ApiForwardDictKeyWrapperResponseModel",
        valid_json='{"values":{}}',
        invalid_json='{"values":[]}',
        expected_error_type="dict_type",
    )
    if DataModelType(output_model_type) is DataModelType.PydanticV2BaseModel:
        assert_generated_model_json_validation(
            output_file,
            module_name="read_only_write_only_variant_graph_forward_dict_key_root",
            model_name="ApiForwardDictKeyMapResponseModel",
            valid_json="{}",
            invalid_json="[]",
            expected_error_type="dict_type",
        )


@pytest.mark.parametrize(
    "output_model_type",
    [
        *(pytest.param(param.values[0], id=param.id, marks=param.marks) for param in BACKEND_GOLDEN_CASES),
        pytest.param(DataModelType.PydanticV2Dataclass.value, id="pydantic-v2-dataclass"),
    ],
)
def test_main_openapi_read_only_write_only_variant_graph_default(output_file: Path, output_model_type: str) -> None:
    """Keep the 0.86.0 variant names when the dedupe option is off.

    The temporary parse behind the 0.86.0 facts takes the name of the inline ``child`` model, so the variants of the
    two inline leaves are numbered ``Child1`` and ``Child2``.

    msgspec output writes the anyOf of ``InlineObjectUnion`` as an untagged union of
    ``ApiInlineObjectUnionRequestModel1`` and ``ApiInlineObjectUnionModel``, which msgspec cannot decode, as no branch
    requires a tag value.
    """
    with warnings.catch_warnings(record=True):
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "read_only_write_only_variant_graph.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                *BACKEND_GOLDEN_TARGET_ARGS,
                "--formatters",
                "builtin",
                "--output-model-type",
                output_model_type,
                "--read-only-write-only-model-type",
                "request-response",
                "--openapi-scopes",
                "schemas",
                "--class-name-prefix",
                "Api",
                "--class-name-suffix",
                "Model",
                "--disable-timestamp",
            ],
            force_exec_validation=True,
        )


def test_main_openapi_read_only_write_only_variant_graph_schema_validators(
    output_file: Path,
) -> None:
    """Apply both JSON Schema conditional branches from the comprehensive fixture."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_variant_graph.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *BACKEND_GOLDEN_TARGET_ARGS,
            "--formatters",
            "builtin",
            "--output-model-type",
            DataModelType.PydanticV2BaseModel.value,
            "--generate-schema-validators",
            "--read-only-write-only-model-type",
            "request-response",
            "--openapi-scopes",
            "paths",
            "--class-name-prefix",
            "Api",
            "--class-name-suffix",
            "Model",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )
    for module_suffix, valid_json, invalid_json, expected_kind in (
        (
            "then",
            '{"payload":{"kind":"metric","metricLeaf":{}}}',
            '{"payload":{"kind":"metric"}}',
            "metric",
        ),
        (
            "else",
            '{"payload":{"kind":"note","noteLeaf":{}}}',
            '{"payload":{"kind":"note"}}',
            "note",
        ),
    ):
        assert_generated_model_json_validation(
            output_file,
            module_name=f"read_only_write_only_variant_graph_validator_{module_suffix}",
            model_name="ApiConditionalForwardWrapperRequestModel",
            valid_json=valid_json,
            invalid_json=invalid_json,
            expected_error_type="value_error",
            expected_attribute_path=("payload", "kind"),
            expected_attribute_value=expected_kind,
        )
    assert_generated_model_json_validation(
        output_file,
        module_name="read_only_write_only_variant_graph_validator_response_ref",
        model_name="ApiConditionalForwardWrapperResponseModel",
        valid_json='{"payload":{"kind":"metric","metricLeaf":{"id":1}}}',
        invalid_json='{"payload":{"kind":"metric"}}',
        expected_error_type="value_error",
        expected_attribute_path=("payload", "metricLeaf", "id"),
        expected_attribute_value=1,
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="read_only_write_only_variant_graph_validator_response_property_count",
        model_name="ApiConditionalForwardWrapperResponseModel",
        invalid_json='{"payload":{"kind":"metric","metricLeaf":{"id":1},"extra":true}}',
        expected_error_type="value_error",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="read_only_write_only_variant_graph_validator_request_property_count",
        model_name="ApiConditionalForwardWrapperRequestModel",
        valid_json='{"payload":{"kind":"metric","metricLeaf":{}}}',
        invalid_json='{"payload":{"kind":"metric","metricLeaf":{},"extra":true}}',
        expected_error_type="value_error",
        expected_attribute_path=("payload", "kind"),
        expected_attribute_value="metric",
    )


def test_main_openapi_dot_notation_inheritance(output_dir: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dot_notation_inheritance.yaml",
        output_path=output_dir,
        input_file_type="openapi",
    )


def test_main_openapi_all_exports_scope_package_cycle(output_dir: Path) -> None:
    """Merge a package whose exports run a submodule that imports a model of the package before it is defined."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dot_notation_inheritance.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--all-exports-scope", "recursive", "--disable-timestamp", "--formatters", "builtin"],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "output_model_type",
    [
        DataModelType.MsgspecStruct.value,
        DataModelType.PydanticV2Dataclass.value,
        DataModelType.DataclassesDataclass.value,
        DataModelType.TypingTypedDict.value,
    ],
)
def test_main_openapi_all_exports_scope_package_cycle_output_model_types(
    output_model_type: str, output_dir: Path
) -> None:
    """Merge the root package, whose exports run ``sub``, which imports a model of the root, in every output (#6194).

    ``sub`` only uses ``RootModel`` of the root package, but with ``--all-exports-scope recursive`` the root
    ``__init__`` module imports ``sub`` before it defines ``RootModel``, so importing either failed.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "circular_imports_acyclic.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--all-exports-scope",
            "recursive",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="module"),
        pytest.param(
            ["--reuse-scope", "tree", "--use-type-alias"],
            id="tree-type-alias",
        ),
    ],
)
def test_main_openapi_dot_notation_collapse_reuse_models(extra_args: list[str], output_dir: Path) -> None:
    """Point users in other dotted modules at the kept model when a duplicate is collapsed within its module."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dot_notation_collapse_reuse_models.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--reuse-model",
            "--collapse-reuse-models",
            "--disable-timestamp",
            *extra_args,
        ],
        runtime_validation_module="holder",
        runtime_validation_model_name="Holder",
        runtime_validation_data={"entry": {"name": "one"}, "local": {"name": "two"}},
    )


def test_main_openapi_collapse_root_models_module_named_field(output_dir: Path) -> None:
    """Drop the import of a collapsed model's module when a field has the module's name."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "collapse_root_models_module_named_field.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--collapse-root-models",
            "--disable-timestamp",
        ],
        runtime_validation_module="core.v1",
        runtime_validation_model_name="Selector",
        runtime_validation_data={"resource": "cpu", "divisor": "1m"},
    )


@pytest.mark.parametrize(
    "formatters",
    [
        pytest.param(["builtin"], id="builtin"),
        pytest.param(["black"], id="black"),
        pytest.param(["black", "isort"], id="black-isort"),
    ],
)
def test_main_openapi_collapse_root_models_ref_cycle_alias(output_file: Path, formatters: list[str]) -> None:
    """Import nothing for the root of a $ref cycle that deduplication dropped and collapse inlined into its holders.

    ``A`` and ``B`` only reference each other, so deduplication keeps no class for the cycle while ``Alias`` and ``H``
    still name it. Collapse then inlines it, so the module imports no model of another module whichever formatter
    runs; the import of the dropped root had no module and was a syntax error that only isort dropped.
    """
    input_path = OPEN_API_DATA_PATH / "collapse_root_models_ref_cycle_alias.yaml"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--collapse-root-models",
            "--disable-timestamp",
            "--formatters",
            *formatters,
        ],
        force_exec_validation=True,
    )
    document = yaml.safe_load(input_path.read_text())
    validator = Draft202012Validator({"$ref": "#/components/schemas/H", "components": document["components"]})
    validator.validate({"ok": "x"})
    with pytest.raises(SchemaValidationError):
        validator.validate({"ok": 1})
    assert_generated_model_json_validation(
        output_file,
        module_name="generated_collapse_root_models_ref_cycle_alias",
        model_name="H",
        valid_json=json.dumps({"ok": "x"}),
        invalid_json=json.dumps({"ok": 1}),
        expected_error_type="string_type",
    )


@pytest.mark.parametrize("output_model_type", ["pydantic_v2.BaseModel", "typing.TypedDict", "dataclasses.dataclass"])
def test_main_openapi_collapse_root_models_parent_wrapper_referenced_twice(
    output_file: Path, output_model_type: str
) -> None:
    """Write the inner model once under the name of a wrapper that two fields reference (#4968).

    Every holder of the wrapper follows the parent decision taken at the first one, so the wrapper does not stay
    beside the renamed model as a model or alias that refers to itself.
    """
    with warnings.catch_warnings(record=True) as recorded_warnings:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=COLLAPSE_NAME_STRATEGY_DATA_PATH / "two_holders.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                output_model_type,
                "--collapse-root-models",
                "--collapse-root-models-name-strategy",
                "parent",
                "--disable-timestamp",
            ],
        )
    assert_warnings_do_not_contain(recorded_warnings, "Cannot apply 'parent' strategy")
    if output_model_type == DataModelType.TypingTypedDict.value and sys.version_info[:2] < (3, 12):
        return
    assert_generated_model_json_validation(
        output_file,
        module_name="two_holders",
        model_name="User",
        valid_json='{"first": {"x": "1"}, "second": {"x": "2"}}',
        invalid_json='{"second": {"x": 2}}',
        expected_error_type="string_type",
    )


@pytest.mark.parametrize("strategy", ["child", "parent"])
@pytest.mark.parametrize(
    ("input_name", "extra_args", "module", "model_name", "data", "invalid_data"),
    [
        pytest.param(
            "other_module.yaml", [], "other", "User", {"w": {"x": "1"}}, {"w": {"x": 1}}, id="holder-in-other-module"
        ),
        pytest.param(
            "derived_split.yaml", [], "b", "User", {"w": {"x": "1"}}, {"w": {"x": 1}}, id="inner-in-other-module"
        ),
        pytest.param(
            "holder_in_init.yaml", [], "", "User", {"w": {"x": "1"}}, {"w": {"x": 1}}, id="holder-in-package-init"
        ),
        pytest.param("import_cycle.yaml", [], "a", "User", {"w": {"x": "1"}}, {"w": {"x": 1}}, id="import-cycle"),
        pytest.param(
            "two_holders_modular.yaml",
            [],
            "other",
            "User",
            {"first": {"x": "1"}},
            {"first": {"x": 1}},
            id="two-modules",
        ),
        pytest.param("same_class_name.yaml", [], "c", "User", {"t": {"x": "1"}}, {"t": {"x": 1}}, id="same-class-name"),
        pytest.param(
            "two_holders_one_module.yaml",
            ["--use-exact-imports"],
            "a",
            "User",
            {"first": {"x": "1"}, "second": {"x": "2"}},
            {"second": {"x": 2}},
            id="two-holders-exact-imports",
        ),
        pytest.param(
            "inherited_in_wrapper_module_first.yaml",
            [],
            "b",
            "Derived",
            {"x": "1", "y": 2},
            {"x": 1},
            id="inherited-in-wrapper-module-first",
        ),
        pytest.param(
            "inherited_in_wrapper_module_last.yaml",
            ["--use-exact-imports"],
            "a",
            "Derived",
            {"x": "1", "y": 2},
            {"x": 1},
            id="inherited-in-wrapper-module-last",
        ),
        pytest.param(
            "inherited_beside_holder.yaml",
            ["--use-exact-imports"],
            "a",
            "Derived",
            {"x": "1", "y": 2},
            {"x": 1},
            id="inherited-beside-holder",
        ),
        pytest.param(
            "reused_inner_in_cycle.yaml",
            ["--reuse-model"],
            "a",
            "User",
            {"w": {"x": "1"}},
            {"w": {"x": 1}},
            id="reused-inner-in-cycle",
        ),
    ],
)
def test_main_openapi_collapse_root_models_name_strategy_modular(
    output_dir: Path,
    input_name: str,
    extra_args: list[str],
    module: str,
    model_name: str,
    data: dict[str, Any],
    invalid_data: dict[str, Any],
    strategy: str,
) -> None:
    """Import the inner model where a collapsed holder's module does not emit it (#4969, #4968).

    The holder imports the inner model as it would for a direct reference, drops its import of the wrapper, and under
    the parent strategy the inner model takes the wrapper's name in its own module and replaces the wrapper, which
    from then on is no member of its module: a model there that inherits from the inner model imports it. The module
    of the inner model is the one whose model list holds it, also when reuse put it there.
    """
    run_main_and_assert(
        input_path=COLLAPSE_NAME_STRATEGY_DATA_PATH / input_name,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--collapse-root-models",
            "--collapse-root-models-name-strategy",
            strategy,
            "--disable-timestamp",
            *extra_args,
        ],
        runtime_validation_module=module,
        runtime_validation_model_name=model_name,
        runtime_validation_data=data,
    )
    with _generated_package_module(output_dir, module) as generated_module:
        _assert_model_json_invalid(
            _model_json_validator(getattr(generated_module, model_name)), json.dumps(invalid_data), "string_type"
        )


@pytest.mark.parametrize(
    ("input_name", "strategy", "extra_args", "module", "model_name", "data", "invalid_data", "warns"),
    [
        pytest.param(
            "renamed_again_in_inner_module.yaml",
            "child",
            [],
            "y",
            "Second",
            {"w": {"x": "1"}},
            {"w": {"x": 1}},
            False,
            id="renamed-again-in-inner-module-child",
        ),
        pytest.param(
            "renamed_again_in_inner_module.yaml",
            "parent",
            [],
            "y",
            "Second",
            {"w": {"x": "1"}},
            {"w": {"x": 1}},
            True,
            id="renamed-again-in-inner-module-parent",
        ),
        pytest.param(
            "renamed_again_in_inner_module.yaml",
            "parent",
            ["--collapse-shared-parent-wrappers"],
            "y",
            "Second",
            {"w": {"x": "1"}},
            {"w": {"x": 1}},
            False,
            id="renamed-again-in-inner-module-parent-shared",
        ),
        pytest.param(
            "two_holders_one_module.yaml",
            "parent",
            ["--use-exact-imports"],
            "a",
            "User",
            {"first": {"x": "1"}, "second": {"x": "2"}},
            {"second": {"x": 2}},
            False,
            id="wrapper-in-other-module",
        ),
        pytest.param(
            "reused_holder.yaml",
            "parent",
            ["--reuse-model"],
            "y",
            "Third",
            {"w": {"x": "1"}},
            {"w": {"x": 1}},
            False,
            id="reused-holder",
        ),
    ],
)
def test_main_openapi_collapse_shared_parent_wrappers_modular(
    output_dir: Path,
    input_name: str,
    strategy: str,
    extra_args: list[str],
    module: str,
    model_name: str,
    data: dict[str, Any],
    invalid_data: dict[str, Any],
    warns: bool,
) -> None:
    """Keep the wrapper for the later holders where a rename in its module gave it a name of its own, as 0.86.0 did.

    The inner model takes the wrapper's name at the wrapper's first holder; a field there named like it makes
    --field-type-collision-strategy rename-type rename the wrapper, so the later holders in other modules keep the
    wrapper under its new name and warn, and a module that imported the inner model under the wrapper's name imports
    it again. With --collapse-shared-parent-wrappers they reference the inner model. A wrapper written in another
    module than its inner model is collapsed in every holder, and a wrapper that no rename gave a name of its own
    leaves the output, also where a duplicate holder that reuse made a subclass still names it.
    """
    with warnings.catch_warnings(record=True) as recorded_warnings:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=COLLAPSE_NAME_STRATEGY_DATA_PATH / input_name,
            output_path=output_dir,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--collapse-root-models",
                "--collapse-root-models-name-strategy",
                strategy,
                "--field-type-collision-strategy",
                "rename-type",
                "--disable-timestamp",
                *extra_args,
            ],
            runtime_validation_module=module,
            runtime_validation_model_name=model_name,
            runtime_validation_data=data,
        )
    (assert_warnings_contain if warns else assert_warnings_do_not_contain)(
        recorded_warnings, "Cannot apply 'parent' strategy"
    )
    with _generated_package_module(output_dir, module) as generated_module:
        _assert_model_json_invalid(
            _model_json_validator(getattr(generated_module, model_name)), json.dumps(invalid_data), "string_type"
        )


@pytest.mark.cli_doc(
    options=["--collapse-shared-parent-wrappers"],
    option_description="""Collapse a parent-strategy wrapper in every model that references it.

Under `--collapse-root-models-name-strategy parent` the inner model takes the name of a wrapper (a root model whose
root is a `$ref`) at the wrapper's first holder. Where `--field-type-collision-strategy rename-type` then renames the
wrapper apart from the inner model in their module, because a field is named like it, the later holders keep the
wrapper and warn, as in 0.86.0. With `--collapse-shared-parent-wrappers` every holder references the inner model, as
the first holder does, and the wrapper leaves the output. The option has no effect without the `parent` strategy.""",
    input_schema="openapi/collapse_root_models_name_strategy/later_holder_renames_wrapper.yaml",
    cli_args=[
        "--collapse-root-models",
        "--collapse-root-models-name-strategy",
        "parent",
        "--field-type-collision-strategy",
        "rename-type",
        "--collapse-shared-parent-wrappers",
    ],
    golden_output="main/openapi/main_openapi/collapse_shared_parent_wrappers[later-holder-renames-wrapper-shared].py",
    comparison_output="main/openapi/main_openapi/collapse_shared_parent_wrappers[later-holder-renames-wrapper].py",
)
@pytest.mark.parametrize(
    ("input_name", "output_model_type", "extra_args", "data", "invalid_data", "warns"),
    [
        pytest.param(
            "later_holder_renames_wrapper.yaml",
            "pydantic_v2.BaseModel",
            [],
            {"first": {"x": "1"}, "Wrapper": {"x": "2"}},
            {"Wrapper": {"x": 2}},
            True,
            id="later-holder-renames-wrapper",
        ),
        pytest.param(
            "later_holder_renames_wrapper.yaml",
            "pydantic_v2.BaseModel",
            ["--collapse-shared-parent-wrappers"],
            {"first": {"x": "1"}, "Wrapper": {"x": "2"}},
            {"Wrapper": {"x": 2}},
            False,
            id="later-holder-renames-wrapper-shared",
        ),
        pytest.param(
            "later_holder_renames_wrapper.yaml",
            "pydantic_v2.dataclass",
            [],
            {"first": {"x": "1"}, "Wrapper": {"x": "2"}},
            {"Wrapper": {"x": 2}},
            True,
            id="later-holder-renames-wrapper-dataclass",
        ),
        pytest.param(
            "later_holder_renames_wrapper.yaml",
            "pydantic_v2.dataclass",
            ["--collapse-shared-parent-wrappers"],
            {"first": {"x": "1"}, "Wrapper": {"x": "2"}},
            {"Wrapper": {"x": 2}},
            False,
            id="later-holder-renames-wrapper-dataclass-shared",
        ),
        pytest.param(
            "first_holder_renames_inner.yaml",
            "pydantic_v2.BaseModel",
            [],
            {"Wrapper": {"x": "1"}, "second": {"x": "2"}},
            {"second": {"x": 2}},
            True,
            id="first-holder-renames-inner",
        ),
        pytest.param(
            "first_holder_renames_inner.yaml",
            "pydantic_v2.BaseModel",
            ["--collapse-shared-parent-wrappers"],
            {"Wrapper": {"x": "1"}, "second": {"x": "2"}},
            {"second": {"x": 2}},
            False,
            id="first-holder-renames-inner-shared",
        ),
        pytest.param(
            "two_holders.yaml",
            "pydantic_v2.BaseModel",
            [],
            {"first": {"x": "1"}, "second": {"x": "2"}},
            {"second": {"x": 2}},
            False,
            id="no-rename",
        ),
        pytest.param(
            "later_holder_overridden.yaml",
            "pydantic_v2.BaseModel",
            ["--type-overrides", '{"Other": "typing.Any"}'],
            {"first": {"x": "1"}},
            {"first": {"x": 1}},
            False,
            id="later-holder-overridden",
        ),
    ],
)
def test_main_openapi_collapse_shared_parent_wrappers(
    output_file: Path,
    input_name: str,
    output_model_type: str,
    extra_args: list[str],
    data: dict[str, Any],
    invalid_data: dict[str, Any],
    warns: bool,
) -> None:
    """Collapse a parent-strategy wrapper in every model that references it.

    Under `--collapse-root-models-name-strategy parent` the inner model takes the name of the wrapper at the wrapper's
    first holder. Where `--field-type-collision-strategy rename-type` then renames the wrapper apart from the inner
    model in their module, because a field is named like it, the later holders keep the wrapper, as in 0.86.0, and
    each of them warns. With `--collapse-shared-parent-wrappers` every holder references the inner model, as the
    first holder does, and the wrapper leaves the output. Without a rename every holder references the inner model
    either way, also where a model-level type override replaces a later holder.
    """
    with warnings.catch_warnings(record=True) as recorded_warnings:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=COLLAPSE_NAME_STRATEGY_DATA_PATH / input_name,
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                output_model_type,
                "--collapse-root-models",
                "--collapse-root-models-name-strategy",
                "parent",
                "--field-type-collision-strategy",
                "rename-type",
                "--disable-timestamp",
                *extra_args,
            ],
        )
    (assert_warnings_contain if warns else assert_warnings_do_not_contain)(
        recorded_warnings, "Cannot apply 'parent' strategy"
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="collapse_shared_parent_wrappers",
        model_name="User",
        valid_json=json.dumps(data),
        invalid_json=json.dumps(invalid_data),
        expected_error_type="string_type",
    )


def test_main_openapi_collapse_root_models_child_reused_inner_in_tree_scope(output_dir: Path) -> None:
    """Import nothing for an inner model that tree-scope reuse replaced in the holder's own module.

    The replacement takes the inner model's path in the module, and no model list holds the replaced model any more,
    so the holder writes the inner model by the name the module emits under that path.
    """
    run_main_and_assert(
        input_path=COLLAPSE_NAME_STRATEGY_DATA_PATH / "reused_inner_in_cycle.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--collapse-root-models",
            "--collapse-root-models-name-strategy",
            "child",
            "--reuse-model",
            "--reuse-scope",
            "tree",
            "--disable-timestamp",
        ],
        runtime_validation_module="a",
        runtime_validation_model_name="User",
        runtime_validation_data={"w": {"x": "1"}},
    )


@pytest.mark.parametrize(("strategy", "direct_schema"), [("child", "direct"), ("parent", "direct_parent")])
def test_main_openapi_collapse_root_models_name_strategy_as_direct_reference(
    tmp_path: Path, strategy: str, direct_schema: str
) -> None:
    """Collapse a wrapper into the output of a schema whose holder references the inner model directly (#4969).

    Under the parent strategy that schema names the inner model after the wrapper in the inner model's own module; a
    model of a module processed earlier that inherits from the inner model imports it by that name.
    """
    args = [
        "--input-file-type",
        "openapi",
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--collapse-root-models",
        "--collapse-root-models-name-strategy",
        strategy,
        "--formatters",
        "builtin",
        "--disable-timestamp",
    ]
    direct_output = tmp_path / "direct"
    run_main_and_assert(
        input_path=COLLAPSE_NAME_STRATEGY_DATA_PATH / direct_schema / "derived_split.yaml",
        output_path=direct_output,
        extra_args=args,
        name="tree",
    )
    run_main_and_assert(
        input_path=COLLAPSE_NAME_STRATEGY_DATA_PATH / "derived_split.yaml",
        output_path=tmp_path / "collapsed",
        extra_args=args,
        name="tree",
    )


@pytest.mark.parametrize(
    "output_model_type",
    [
        pytest.param(DataModelType.PydanticV2BaseModel.value, id="pydantic_v2"),
        pytest.param(DataModelType.DataclassesDataclass.value, id="dataclasses"),
    ],
)
@pytest.mark.parametrize(
    ("input_file", "reuse_args"),
    [
        pytest.param("nullable_map_value_layout.yaml", ["--collapse-reuse-models"], id="layout-collapse"),
        pytest.param(
            "reuse_model_cross_module_users.yaml",
            ["--collapse-reuse-models"],
            id="modules-collapse",
        ),
        pytest.param("reuse_model_cross_module_users.yaml", [], id="modules"),
    ],
)
def test_main_openapi_reuse_model_cross_module_users(
    input_file: str, reuse_args: list[str], output_model_type: str, output_dir: Path
) -> None:
    """Point users in other modules, written before or after, at the kept model when reuse removes a duplicate.

    The hints of the users evaluate in their own modules: ``Rank``, an alias of ``Item: TypeAlias = dict[str, "Node"]``
    in ``_internal``, is written as its value there (#7660).
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_file,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--reuse-model",
            *reuse_args,
            "--target-python-version",
            "3.10",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    users = (("z", "Holder"), ("", "Top")) if input_file == "reuse_model_cross_module_users.yaml" else ()
    for module_path, class_name in users:
        with _generated_package_module(output_dir, module_path) as module:
            get_type_hints(getattr(module, class_name))


_EVENT = {"name": "x", "parent": {"name": "p"}}
_CROSS_MODULE_ALIAS_PAYLOADS: dict[str, dict[str, tuple[tuple[str, dict[str, object]], ...]]] = {
    "cross_module_evaluated_alias": {
        "b": (
            ("HReq", {"f": _EVENT}),
            ("HOpt", {"f": _EVENT}),
            ("HList", {"f": [_EVENT]}),
            ("HDict", {"f": {"k": _EVENT}}),
            ("HUnion", {"f": _EVENT}),
            ("HMixed", {"f": _EVENT}),
            ("HMixed", {"f": "book"}),
            ("HListAlias", {"f": [_EVENT]}),
            ("HNullList", {"f": [_EVENT]}),
            ("HNullList", {"f": None}),
            ("HUnionAlias", {"f": _EVENT}),
            ("HPlain", {"f": {"name": "x"}}),
            ("HDash", {"f-x": _EVENT}),
        ),
        "c": (("HChain", {"f": _EVENT, "g": _EVENT}),),
    },
    "cross_module_evaluated_alias_own_name": {
        "b": (("Holder", {"viaref": _EVENT, "own": {"local": 2}}), ("Direct", {"direct": _EVENT})),
    },
    "cross_module_evaluated_alias_same_import": {"b": (("Holder", {"viaref": _EVENT, "direct": _EVENT}),)},
    "cross_module_evaluated_alias_other_import": {"b": (("Holder", {"viaref": _EVENT, "other": {"local": 2}}),)},
    "cross_module_evaluated_alias_partly_imported": {
        "b": (("Holder", {"viaref": {"name": "x", "pair": {"code": 1}}, "direct": {"name": "y"}}),)
    },
    "cross_module_evaluated_alias_default": {"b": (("Holder", {"many": [_EVENT]}),)},
    "cross_module_evaluated_alias_model_default": {"b": (("Holder", {"nested": _EVENT}),)},
    "cross_module_evaluated_alias_described": {
        "b": (
            ("Holder", {"viaref": _EVENT, "Event": "y"}),
            ("Holder", {"later": _EVENT, "viaref": _EVENT}),
            ("Holder", {"many": [_EVENT], "viaref": _EVENT}),
            ("Holder", {"maybe": _EVENT, "viaref": _EVENT}),
            ("Holder", {"maybe": None, "viaref": _EVENT}),
            ("Holder", {"listed": [_EVENT], "mapped": {"k": _EVENT}, "viaref": _EVENT}),
        ),
        "a": (("Local", {"listed": [_EVENT]}),),
    },
}
"""The holders of each module of the inputs of ``test_main_openapi_cross_module_evaluated_alias``, with a payload."""


@pytest.mark.parametrize(
    ("input_name", "output_model_type", "extra_args"),
    [
        pytest.param("cross_module_evaluated_alias", "dataclasses.dataclass", [], id="dataclasses"),
        pytest.param(
            "cross_module_evaluated_alias",
            "dataclasses.dataclass",
            ["--use-exact-imports"],
            id="dataclasses-exact-imports",
        ),
        pytest.param("cross_module_evaluated_alias", "typing.TypedDict", [], id="typed-dict"),
        pytest.param("cross_module_evaluated_alias", "msgspec.Struct", [], id="msgspec"),
        pytest.param(
            "cross_module_evaluated_alias",
            "pydantic_v2.dataclass",
            ["--target-pydantic-version", "2"],
            id="pydantic_v2-dataclass",
        ),
        pytest.param(
            "cross_module_evaluated_alias",
            "pydantic_v2.dataclass",
            ["--target-pydantic-version", "2", "--use-exact-imports"],
            id="pydantic_v2-dataclass-exact-imports",
        ),
        pytest.param("cross_module_evaluated_alias", "pydantic_v2.BaseModel", [], id="pydantic_v2"),
        pytest.param(
            "cross_module_evaluated_alias",
            "pydantic_v2.BaseModel",
            ["--use-type-alias", "--use-plain-alias-for-recursive-models"],
            id="pydantic_v2-type-alias-plain",
        ),
        pytest.param(
            "cross_module_evaluated_alias",
            "dataclasses.dataclass",
            ["--use-type-alias-type"],
            id="dataclasses-type-alias-type",
            marks=needs("recursive-alias-validator"),
        ),
        pytest.param(
            "cross_module_evaluated_alias",
            "dataclasses.dataclass",
            ["--target-python-version", "3.12"],
            id="dataclasses-py312",
            marks=needs("type-statements", "recursive-alias-validator"),
        ),
        pytest.param("cross_module_evaluated_alias_own_name", "dataclasses.dataclass", [], id="own-name-dataclasses"),
        pytest.param(
            "cross_module_evaluated_alias_own_name",
            "dataclasses.dataclass",
            ["--use-exact-imports"],
            id="own-name-dataclasses-exact-imports",
        ),
        pytest.param("cross_module_evaluated_alias_own_name", "msgspec.Struct", [], id="own-name-msgspec"),
        pytest.param(
            "cross_module_evaluated_alias_own_name",
            "pydantic_v2.dataclass",
            ["--target-pydantic-version", "2"],
            id="own-name-pydantic_v2-dataclass",
        ),
        pytest.param(
            "cross_module_evaluated_alias_same_import",
            "dataclasses.dataclass",
            ["--use-exact-imports"],
            id="same-import-dataclasses-exact-imports",
        ),
        pytest.param(
            "cross_module_evaluated_alias_described",
            "pydantic_v2.dataclass",
            ["--target-pydantic-version", "2"],
            id="described-pydantic_v2-dataclass",
        ),
        pytest.param(
            "cross_module_evaluated_alias_described",
            "pydantic_v2.dataclass",
            ["--target-pydantic-version", "2", "--use-annotated"],
            id="described-pydantic_v2-dataclass-annotated",
        ),
        pytest.param("cross_module_evaluated_alias_described", "msgspec.Struct", [], id="described-msgspec"),
        pytest.param(
            "cross_module_evaluated_alias_described",
            "msgspec.Struct",
            ["--rename-fields-hiding-types-from-type-checkers"],
            id="described-msgspec-checkers",
        ),
        pytest.param("cross_module_evaluated_alias_described", "dataclasses.dataclass", [], id="described-dataclasses"),
        pytest.param("cross_module_evaluated_alias_default", "dataclasses.dataclass", [], id="default-dataclasses"),
        pytest.param(
            "cross_module_evaluated_alias_model_default",
            "pydantic_v2.dataclass",
            ["--target-pydantic-version", "2", "--use-annotated"],
            id="model-default-pydantic_v2-dataclass-annotated",
        ),
        pytest.param(
            "cross_module_evaluated_alias_other_import",
            "dataclasses.dataclass",
            ["--use-exact-imports"],
            id="other-import-dataclasses-exact-imports",
        ),
        pytest.param(
            "cross_module_evaluated_alias_partly_imported",
            "dataclasses.dataclass",
            ["--use-exact-imports"],
            id="partly-imported-dataclasses-exact-imports",
        ),
    ],
)
def test_main_openapi_cross_module_evaluated_alias(
    output_dir: Path, input_name: str, output_model_type: str, extra_args: list[str]
) -> None:
    """Write the value of another module's alias whose value quotes a name, so the hint resolves where it is (#7652).

    ``EventRef: TypeAlias = "Event"`` in ``a`` is the string ``"Event"`` at runtime, which a hint of ``b`` resolved in
    ``b``, where no ``Event`` is, as it did for ``list["Event"]`` and through ``b.BRef`` from ``c`` (#7660). The hints
    write ``a.Event`` and the values of the aliases with the names unquoted, the modules keep the names they imported,
    and every payload decodes to ``a.Event``. A module that imports ``a.Event`` as ``Event`` resolves the string to it,
    as it always did, and keeps the alias; one that binds ``Event`` to another class, its own or an import of another
    module's, writes ``a.Event`` too, under the name its import of ``a.Event`` takes (#7678), as does one that imports
    only one of the names a value quotes (``Union["Event", "Other"]``). An alias with a description,
    ``Annotated["Event", Field(...)]``, is written whole, ``Annotated[a.Event, Field(...)]``, so the field keeps the
    description, also in a class with a field named ``Event``, through a list alias and a nullable alias too, and the
    standard dataclass writes the ``field()`` of a list alias with a default the same way. A Pydantic dataclass under
    ``--use-annotated`` imports the ``Annotated`` such a value writes where its field takes a default (a list, a dict,
    a model's), and a field of the alias's own module keeps the alias. The type statement,
    ``TypeAliasType`` and ``BaseModel`` outputs resolve the name in the alias's module and stay as they were. With
    ``--use-plain-alias-for-recursive-models`` the alias that ``a.Event`` names back is the plain ``EventRef:
    TypeAlias = Event``, written after the class, which the holders of ``b`` and ``c`` build (#7673).
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{input_name}.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--target-python-version",
            "3.10",
            *extra_args,
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )
    lines = []
    for module_path, holders in _CROSS_MODULE_ALIAS_PAYLOADS[input_name].items():
        with _generated_package_module(output_dir, module_path) as module:
            for class_name, payload in holders:
                model = getattr(module, class_name)
                hints = get_type_hints(model)
                hint = hints.get(key := next(iter(payload)), hints.get(key.replace("-", "_")))
                written = f"{hint.__module__.rpartition('.')[2]}.{hint.__name__}" if isinstance(hint, type) else "-"
                try:
                    if output_model_type in {"msgspec.Struct", "typing.TypedDict"}:
                        value = msgspec.json.decode(json.dumps(payload), type=model)
                    else:
                        value = _model_json_validator(model)(json.dumps(payload))
                except (msgspec.ValidationError, pydantic.ValidationError) as error:
                    result = f"rejected {type(error).__name__}"
                else:
                    result = f"accepted {value!r}"
                lines.append(f"{module_path}.{class_name} {written} {json.dumps(payload)}: {result}\n")
    assert_output("".join(lines), name="payloads")


@pytest.mark.parametrize(
    ("input_file", "output_model_type"),
    [
        pytest.param("modular.yaml", DataModelType.PydanticV2BaseModel.value, id="modular-pydantic_v2"),
        pytest.param("modular.yaml", DataModelType.DataclassesDataclass.value, id="modular-dataclasses"),
        pytest.param(
            "reuse_model_cross_module_users.yaml",
            DataModelType.PydanticV2BaseModel.value,
            id="cross-module-users-pydantic_v2",
        ),
        pytest.param(
            "reuse_model_cross_module_users.yaml",
            DataModelType.DataclassesDataclass.value,
            id="cross-module-users-dataclasses",
        ),
    ],
)
def test_main_openapi_reuse_scope_tree_imports(input_file: str, output_model_type: str, output_dir: Path) -> None:
    """Merge the modules whose import of a tree-scope duplicate runs back into them, so every module imports."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_file,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--reuse-model",
            "--reuse-scope",
            "tree",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("output_model_type", "extra_args", "models"),
    [
        pytest.param(
            DataModelType.PydanticV2BaseModel.value,
            [],
            {"a.Rank": ("a", "Rank"), "c.Rank": ("c", "Rank")},
            id="pydantic_v2",
        ),
        pytest.param(
            DataModelType.PydanticV2BaseModel.value,
            ["--module-split-mode", "single"],
            {"a.Item": ("a.item", "Item"), "c.Item": ("c.item", "Item")},
            id="pydantic_v2-single",
        ),
        pytest.param(
            DataModelType.DataclassesDataclass.value,
            [],
            {"a.Rank": ("a", "Rank"), "c.Rank": ("c", "Rank")},
            id="dataclasses",
        ),
        pytest.param(
            DataModelType.MsgspecStruct.value,
            [],
            {"a.Item": ("shared", "Item"), "c.Item": ("shared", "Item_1")},
            id="msgspec",
        ),
    ],
)
def test_main_openapi_reuse_scope_tree_shared_class_names(
    output_model_type: str, extra_args: list[str], models: dict[str, tuple[str, str]], output_dir: Path
) -> None:
    """Name the canonical models of one name in the shared module apart, the one written last keeping it (#6182).

    The string maps of ``a`` and the integer maps of ``c`` each share one canonical, both named ``Item`` (``Rank``
    under ``--module-split-mode single``): ``shared.py`` wrote the class twice, so the users of the first validated the
    second. The first is now ``Item_1``, and every model accepts and rejects the payloads as its schema does.
    """
    input_path = OPEN_API_DATA_PATH / "reuse_scope_tree_shared_class_names.yaml"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--reuse-model",
            "--reuse-scope",
            "tree",
            *extra_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    components = yaml.safe_load(input_path.read_text())["components"]
    verdicts = []
    for schema_name, (module_path, model_name) in models.items():
        validator = Draft202012Validator({"$ref": f"#/components/schemas/{schema_name}", "components": components})
        with _generated_package_module(output_dir, module_path) as module:
            validate = _model_json_validator(getattr(module, model_name))
            for payload in ({"x": 1}, {"x": "s"}):
                try:
                    validate(json.dumps(payload))
                except pydantic.ValidationError:
                    result = "rejects"
                else:
                    result = "accepts"
                schema_result = "accepts" if validator.is_valid(payload) else "rejects"
                verdicts.append(f"{schema_name} {json.dumps(payload)}: schema {schema_result}, model {result}\n")
    assert_output("".join(verdicts))


def test_main_openapi_generic_base_class_package_cycle(output_dir: Path) -> None:
    """Write the generic base class in the package whose models a submodule imports, so that importing it runs none."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "generic_base_class_package_cycle.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--use-generic-base-class",
            "--extra-fields",
            "forbid",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_reuse_model_collapsed_alias_enum(output_dir: Path) -> None:
    """Import the kept enum where reuse removed a duplicate and its alias in another module was collapsed (#6842).

    ``z.Alias`` is replaced by the enum ``c.Color`` under the ``parent`` strategy, which takes its path, and reuse
    removes ``c.Kind``, which ``z.Holder`` named before: ``z.py`` writes ``c.Alias`` and imports ``c``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "reuse_model_collapsed_alias_enum.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--reuse-model",
            "--collapse-root-models",
            "--collapse-root-models-name-strategy",
            "parent",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
        runtime_validation_module="z",
        runtime_validation_model_name="Holder",
        runtime_validation_data={"kind": "red"},
    )


def test_main_openapi_dot_notation_deep_inheritance(output_dir: Path) -> None:
    """Test dot notation with deep inheritance from ancestor packages (issue #2039)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dot_notation_deep_inheritance.yaml",
        output_path=output_dir,
        input_file_type="openapi",
    )


def test_main_openapi_dot_notation_root_package_inheritance(output_dir: Path) -> None:
    """Test dot notation with inheritance from a model declared in the root package.

    The root package is an ancestor of every nested module, so the base class must be
    imported as ``from ... import Animal`` rather than ``from ...Animal import Animal``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dot_notation_root_package_inheritance.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp"],
        force_exec_validation=True,
        runtime_validation_module="v0.mammal.canine",
        runtime_validation_model_name="Puppy",
        runtime_validation_data={"species": "dog", "age_weeks": 8},
    )


def test_main_openapi_exact_imports_ancestor_package(output_dir: Path) -> None:
    """Test --use-exact-imports on fields typed by a model in an ancestor package.

    A model whose module path is a prefix of the current one lives in that package's
    ``__init__.py``, so it must stay ``from .. import Animal``. Turning it into
    ``from ..Animal import Animal`` points at a module that does not exist.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "exact_imports_ancestor_package.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--target-python-version",
            "3.10",
            "--use-exact-imports",
            "--collapse-root-models",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
        runtime_validation_module="v0.mammal.canine",
        runtime_validation_model_name="Puppy",
        runtime_validation_data={
            "animal": {"species": "dog"},
            "parent": {"animal": {"species": "dog"}, "tag": {"label": "pet"}},
            "friend": {"wingspan": 120},
            "tag": {"label": "pet"},
            "tags": [{"label": "friend"}],
        },
    )


def test_main_openapi_strict_types_field_constraints_pydantic_v2(output_file: Path) -> None:
    """Test strict types with field constraints for pydantic v2 (issue #1884)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "strict_types_field_constraints.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--field-constraints",
            "--strict-types",
            "int",
            "float",
            "str",
        ],
    )


def test_main_openapi_strict_types_field_constraints_msgspec(output_file: Path) -> None:
    """Test strict types with field constraints for msgspec (issue #1884)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "strict_types_field_constraints.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "msgspec.Struct",
            "--field-constraints",
            "--strict-types",
            "int",
            "float",
            "str",
        ],
    )


def test_main_openapi_circular_imports_stripe_like(output_dir: Path) -> None:
    """Test that circular imports between root and submodules are resolved with _internal.py."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "circular_imports_stripe_like.yaml",
            output_path=output_dir,
            input_file_type="openapi",
        )


def test_main_openapi_circular_imports_acyclic(output_dir: Path) -> None:
    """Test that acyclic dependencies do not create _internal.py."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "circular_imports_acyclic.yaml",
            output_path=output_dir,
            input_file_type="openapi",
        )


def test_main_openapi_circular_imports_class_conflict(output_dir: Path) -> None:
    """Test that class name conflicts in merged _internal.py are resolved with sequential renaming."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "circular_imports_class_conflict.yaml",
            output_path=output_dir,
            input_file_type="openapi",
        )


def test_main_openapi_circular_imports_class_conflict_suffix_taken(output_dir: Path) -> None:
    """Rename a class merged into _internal.py to a name no other merged class holds.

    Regression test for https://github.com/koxudaxi/datamodel-code-generator/issues/4967
    """
    run_generate_file_and_assert(
        input_path=OPEN_API_DATA_PATH / "circular_imports_class_conflict_suffix_taken.yaml",
        output_path=output_dir,
        input_file_type=InputFileType.OpenAPI,
        output_model_type=DataModelType.PydanticV2BaseModel,
        custom_class_name_generator=lambda name: name,
        disable_timestamp=True,
    )
    assert_generated_model_json_validation(
        output_dir / "_internal.py",
        module_name="circular_imports_class_conflict_suffix_taken_internal",
        model_name="Foo_2",
        valid_json='{"note": {"label": "x"}}',
        invalid_json='{"note": {"label": 1}}',
        expected_error_type="string_type",
        expected_attribute_path=("note", "label"),
        expected_attribute_value="x",
    )


def test_main_openapi_circular_imports_pattern_properties_ref(output_dir: Path) -> None:
    """Define a model merged into _internal.py before the class whose patternProperties rule names it."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "circular_imports_pattern_properties_ref.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--generate-schema-validators",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
        runtime_validation_module="a",
        runtime_validation_model_name="Services",
        runtime_validation_data={"name": "n", "svc_web": {"owner": {"other": {"id": "x"}}}},
    )


def test_main_openapi_circular_imports_with_inheritance(output_dir: Path) -> None:
    """Test that circular imports with base class inheritance are resolved."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "circular_imports_with_inheritance.yaml",
            output_path=output_dir,
            input_file_type="openapi",
        )


def test_main_openapi_circular_imports_small_cycle(output_dir: Path) -> None:
    """Test that small 2-module cycles also create _internal.py."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "circular_imports_small_cycle.yaml",
            output_path=output_dir,
            input_file_type="openapi",
        )


def test_main_openapi_circular_imports_different_prefixes(output_dir: Path) -> None:
    """Test circular imports with different module prefixes (tests LCP computation)."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "circular_imports_different_prefixes.yaml",
            output_path=output_dir,
            input_file_type="openapi",
        )


def test_main_openapi_circular_imports_mixed_prefixes(output_dir: Path) -> None:
    """Test circular imports with mixed common/different prefixes (tests LCP break branch)."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "circular_imports_mixed_prefixes.yaml",
            output_path=output_dir,
            input_file_type="openapi",
        )


def test_warning_empty_schemas_with_paths(tmp_path: Path) -> None:
    """Test warning when components/schemas is empty but paths exist."""
    openapi_file = tmp_path / "openapi.yaml"
    openapi_file.write_text("""
openapi: 3.1.0
info:
  title: Test
  version: '1'
paths:
  /test:
    get:
      responses:
        200:
          description: OK
""")

    with pytest.warns(UserWarning, match=r"No schemas found.*--openapi-scopes paths"), contextlib.suppress(Exception):
        generate(openapi_file)


def test_main_allof_enum_ref(output_file: Path) -> None:
    """Test OpenAPI generation with allOf referencing enum from another schema."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_enum_ref.yaml",
        output_path=output_file,
        input_file_type=None,
    )


def test_main_openapi_allof_single_ref_inline(output_file: Path) -> None:
    """Test that single $ref in allOf inline property does not create wrapper class."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_single_ref_inline.yaml",
        output_path=output_file,
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--enum-field-as-literal",
            "all",
        ],
    )


def test_main_openapi_module_class_name_collision_pydantic_v2(output_dir: Path) -> None:
    """Test Issue #1994: module and class name collision (e.g., A.A schema)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "module_class_name_collision" / "openapi.json",
        output_path=output_dir,
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--openapi-scopes",
            "schemas",
            "--openapi-scopes",
            "paths",
        ],
    )


def test_main_openapi_module_class_name_collision_deep_pydantic_v2(output_dir: Path) -> None:
    """Test Issue #1994: deep module collision (e.g., A.B.B schema)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "module_class_name_collision_deep" / "openapi.json",
        output_path=output_dir,
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--openapi-scopes",
            "schemas",
            "--openapi-scopes",
            "paths",
        ],
    )


def test_main_openapi_module_class_name_collision_exact_imports_pydantic_v2(output_dir: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "module_class_name_collision" / "openapi.json",
        output_path=output_dir,
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--openapi-scopes",
            "schemas",
            "--openapi-scopes",
            "paths",
            "--use-exact-imports",
            "--disable-timestamp",
        ],
    )


def test_main_openapi_module_class_name_collision_deep_exact_imports_pydantic_v2(output_dir: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "module_class_name_collision_deep" / "openapi.json",
        output_path=output_dir,
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--openapi-scopes",
            "schemas",
            "--openapi-scopes",
            "paths",
            "--use-exact-imports",
            "--disable-timestamp",
        ],
    )


def test_main_nested_package_enum_default(output_dir: Path) -> None:
    """Test enum default values use short names in same module with nested package paths."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "nested_package_enum_default.json",
            output_path=output_dir,
            extra_args=[
                "--output-model-type",
                "dataclasses.dataclass",
                "--set-default-enum-member",
            ],
        )


def test_main_openapi_x_enum_names(output_file: Path) -> None:
    """Test OpenAPI generation with x-enumNames extension (NSwag/NJsonSchema style)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_enum_names.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_x_enum_descriptions_null(output_file: Path) -> None:
    """Treat null x-enum-descriptions entries as missing descriptions."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_enum_descriptions_null.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--use-field-description"],
    )


def test_main_enum_builtin_conflict(output_file: Path) -> None:
    """Test enum member names that conflict with str methods get underscore suffix."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "enum_builtin_conflict.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=["--use-subclass-enum"],
        )


@pytest.mark.parametrize(
    ("extra_args"),
    [
        ([]),
        (["--no-use-union-operator"]),
    ],
)
def test_main_builtin_type_field_names(output_file: Path, extra_args: list[str]) -> None:
    """Test field names that conflict with Python builtin types get underscore suffix."""
    with freeze_time(TIMESTAMP):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "builtin_type_field_names.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=["--output-model-type", "pydantic_v2.BaseModel", *extra_args],
        )


@pytest.mark.parametrize(
    ("output_model"),
    [
        ("pydantic_v2.BaseModel"),
        ("dataclasses.dataclass"),
        ("msgspec.Struct"),
    ],
)
def test_main_unique_items_default_set(output_model: str, output_file: Path) -> None:
    """Test --use-unique-items-as-set converts list defaults to set literals."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "unique_items_default_set.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", output_model, "--use-unique-items-as-set"],
    )


def test_main_openapi_null_only_enum(output_file: Path) -> None:
    """Test OpenAPI generation with enum containing only null value."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "null_only_enum.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


@pytest.mark.cli_doc(
    options=["--use-status-code-in-response-name"],
    option_description="""Include HTTP status code in response model names.

The `--use-status-code-in-response-name` flag includes the HTTP status code
in generated response model class names. Instead of generating ambiguous names
like ResourceGetResponse, ResourceGetResponse1, ResourceGetResponse2, it generates
clear names like ResourceGetResponse200, ResourceGetResponse400, ResourceGetResponseDefault.""",
    input_schema="openapi/use_status_code_in_response_name.yaml",
    cli_args=["--use-status-code-in-response-name", "--openapi-scopes", "schemas", "paths"],
    golden_output="openapi/main_openapi/use_status_code_in_response_name.py",
)
def test_main_openapi_use_status_code_in_response_name(output_file: Path) -> None:
    """Include HTTP status code in response model names.

    The `--use-status-code-in-response-name` flag includes the HTTP status code
    in generated response model class names. Instead of generating ambiguous names
    like ResourceGetResponse, ResourceGetResponse1, ResourceGetResponse2, it generates
    clear names like ResourceGetResponse200, ResourceGetResponse400, ResourceGetResponseDefault.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "use_status_code_in_response_name.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--use-status-code-in-response-name", "--openapi-scopes", "schemas", "paths"],
    )


@freeze_time(TIMESTAMP)
def test_main_openapi_request_bodies_scope(output_file: Path) -> None:
    """Test generating models from components/requestBodies using requestbodies scope."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "request_bodies_scope.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "requestbodies", "--output-model-type", "pydantic_v2.BaseModel"],
    )


@freeze_time(TIMESTAMP)
def test_main_openapi_request_bodies_scope_with_ref(output_file: Path) -> None:
    """Test generating models from components/requestBodies with $ref at requestBody level."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "request_bodies_scope_with_ref.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "requestbodies", "--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_x_property_names(output_file: Path) -> None:
    """Test x-propertyNames extension for OpenAPI 3.0 is converted to propertyNames."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_property_names.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_x_property_names_non_dict(output_file: Path) -> None:
    """Test x-propertyNames with non-dict value is ignored."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_property_names_non_dict.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_x_property_names_false(output_file: Path) -> None:
    """Test boolean false x-propertyNames constrains OpenAPI 3.0 maps to empty keys."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_property_names_false.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_query_parameter_without_name(output_file: Path) -> None:
    """A query parameter without a name is left out of the parameter model."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "parameter_without_name.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "paths", "parameters", "--disable-timestamp"],
    )


def test_query_parameters_with_model_config(output_file: Path) -> None:
    """Test that query parameter classes include model_config when config options are used.

    Regression test for https://github.com/koxudaxi/datamodel-code-generator/issues/2491
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "query_parameters_with_config.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--openapi-scopes",
            "schemas",
            "paths",
            "parameters",
            "--use-annotated",
            "--extra-fields",
            "forbid",
            "--allow-population-by-field-name",
        ],
    )


def test_main_openapi_use_default_with_default_values_parameters(output_file: Path) -> None:
    """Test --use-default combined with --default-values on required OpenAPI parameters."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "default_values_parameters.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--use-default",
            "--default-values",
            str(DEFAULT_VALUES_DATA_PATH / "openapi_params_defaults.json"),
            "--openapi-scopes",
            "paths",
            "parameters",
        ],
    )


@pytest.mark.cli_doc(
    options=["--openapi-include-paths"],
    option_description="""Filter OpenAPI paths to include in model generation.

The `--openapi-include-paths` flag allows filtering which paths are processed. It filters the paths of the `paths` and
`api` scopes. A pattern is matched with `*` and `?`, with or without its leading slash, and letter case counts on every
OS.""",
    input_schema="openapi/body_and_parameters.yaml",
    cli_args=["--openapi-scopes", "paths", "schemas", "--openapi-include-paths", "/pets*"],
    golden_output="openapi/main_openapi/include_paths.py",
)
def test_main_openapi_include_paths(output_file: Path) -> None:
    """Filter OpenAPI paths to include in model generation.

    The `--openapi-include-paths` flag allows filtering which paths are processed. It filters the paths of the `paths`
    and `api` scopes. A pattern is matched with `*` and `?`, with or without its leading slash, and letter case counts
    on every OS.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "body_and_parameters.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "paths", "schemas", "--openapi-include-paths", "/pets*"],
    )


def test_main_openapi_include_paths_without_leading_slash(output_file: Path) -> None:
    """Test path pattern matching works without leading slash."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "body_and_parameters.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "paths", "schemas", "--openapi-include-paths", "pets*"],
    )


@pytest.mark.parametrize("pattern", [pytest.param("/PETS*", id="upper-case"), pytest.param("/pets\\*", id="backslash")])
def test_main_openapi_include_paths_match_case_and_slash_on_every_os(output_file: Path, pattern: str) -> None:
    """Match ``--openapi-include-paths`` with letter case and backslashes as written, so no OS selects ``/pets``."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "body_and_parameters.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "paths", "schemas", "--openapi-include-paths", pattern, "--disable-timestamp"],
    )


INCLUDE_SCHEMAS_INPUT = OPEN_API_DATA_PATH / "include_schemas" / "api.yaml"


@pytest.mark.cli_doc(
    options=["--openapi-include-schemas"],
    option_description="""Filter OpenAPI component schemas to include in model generation.

The `--openapi-include-schemas` flag keeps only the component schemas whose names match, with the schemas they
reference and the schemas their `discriminator.mapping` names. A name is the key under `components/schemas`, matched
with `*` and `?`; letter case counts on every OS. An `allOf` subtype that no selected mapping names is not selected:
name it too (`'Animal' 'Dog'`, or `'Pet*'`).

The option filters the `schemas` scope (the default) and the `api` scope; the other scopes still generate the schemas
they reference. `--openapi-scopes schemas paths` adds the schemas of the operations, which `--openapi-include-paths`
filters. The `api` scope walks every parameter, request body, response, header, path item and callback under
`components` whatever the option selects, so the schemas these reference are generated too, and the paths, which
`--openapi-include-paths` filters. With `--openapi-scopes paths` alone the option has no effect, and a warning says
so.""",
    input_schema="openapi/include_schemas/api.yaml",
    cli_args=[
        "--openapi-scopes",
        "schemas",
        "paths",
        "--openapi-include-paths",
        "*/some_path",
        "--openapi-include-schemas",
        "AdditionalSchemaNotInPath",
    ],
    golden_output="openapi/main_openapi/include_schemas.py",
)
def test_main_openapi_include_schemas(output_file: Path) -> None:
    """Filter OpenAPI component schemas to include in model generation.

    The `--openapi-include-schemas` flag keeps only the component schemas whose names match, with the schemas they
    reference and the schemas their `discriminator.mapping` names. A name is the key under `components/schemas`, matched
    with `*` and `?`; letter case counts on every OS. An `allOf` subtype that no selected mapping names is not selected:
    name it too (`'Animal' 'Dog'`, or `'Pet*'`).

    The option filters the `schemas` scope (the default) and the `api` scope; the other scopes still generate the
    schemas they reference. `--openapi-scopes schemas paths` adds the schemas of the operations, which
    `--openapi-include-paths` filters. The `api` scope walks every parameter, request body, response, header, path item
    and callback under `components` whatever the option selects, so the schemas these reference are generated too, and
    the paths, which `--openapi-include-paths` filters. With `--openapi-scopes paths` alone the option has no effect,
    and a warning says so. Beside `--openapi-include-paths` it adds schemas that no selected path uses, such as webhook
    payloads, without generating every component schema. The schemas of a document another file references are all
    generated, as with `--openapi-include-paths`.
    """
    run_main_and_assert(
        input_path=INCLUDE_SCHEMAS_INPUT,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "schemas",
            "paths",
            "--openapi-include-paths",
            "*/some_path",
            "--openapi-include-schemas",
            "AdditionalSchemaNotInPath",
        ],
    )


def test_main_openapi_include_schemas_from_pyproject(output_file: Path, tmp_path: Path) -> None:
    """Read ``openapi-include-schemas`` from pyproject.toml as the command line option."""
    with chdir(tmp_path):
        run_main_and_assert(
            input_path=INCLUDE_SCHEMAS_INPUT,
            output_path=output_file,
            input_file_type="openapi",
            copy_files=[(DATA_PATH / "config" / "pyproject_openapi_include_schemas.toml", tmp_path / "pyproject.toml")],
        )


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["--openapi-include-schemas", "AdditionalSchemaNotInPath"], id="alone"),
        pytest.param(["--openapi-include-schemas", "*NotInPath"], id="glob"),
        pytest.param(["--openapi-include-schemas", "Pet", "Dep*"], id="two-patterns"),
        pytest.param(
            [
                "--openapi-scopes",
                "schemas",
                "paths",
                "--openapi-include-paths",
                "*/some_path",
                "--openapi-include-schemas",
                "additionalschemanotinpath",
            ],
            id="case",
        ),
        pytest.param(
            ["--openapi-scopes", "schemas", "paths", "--openapi-include-schemas", "AdditionalSchemaNotInPath"],
            id="schemas-paths",
        ),
        pytest.param(
            ["--openapi-scopes", "schemas", "api", "--openapi-include-schemas", "AdditionalSchemaNotInPath"],
            id="api-scope",
        ),
        pytest.param(["--openapi-include-schemas", "Animal"], id="discriminator-parent"),
    ],
)
def test_main_openapi_include_schemas_selects(output_file: Path, args: list[str]) -> None:
    """Generate the component schemas ``--openapi-include-schemas`` selects and what they reference, by their keys.

    Under the default scopes only those schemas are generated; beside the paths or api scope the operations' schemas
    too. Letter case counts on every OS, and a discriminator parent brings the subtype its ``mapping`` names.
    """
    run_main_and_assert(
        input_path=INCLUDE_SCHEMAS_INPUT,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*args, "--output-model-type", "pydantic_v2.BaseModel", "--disable-timestamp"],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["--openapi-include-schemas", "Pet"], id="mapping"),
        pytest.param(["--openapi-include-schemas", "Owner"], id="property"),
        pytest.param(["--openapi-scopes", "schemas", "api", "--openapi-include-schemas", "Pet"], id="api-scope"),
        pytest.param(
            [
                "--openapi-scopes",
                "schemas",
                "paths",
                "--openapi-include-paths",
                "/pets",
                "--openapi-include-schemas",
                "Store",
            ],
            id="include-paths",
        ),
    ],
)
def test_main_openapi_include_schemas_selects_discriminator_mapping(output_file: Path, args: list[str]) -> None:
    """Generate the schemas the ``discriminator.mapping`` of a selected schema names, as a reference to it does.

    A mapping value is a reference, a schema name or a schema of another document; the ``allOf`` subtype it does not
    name (``Hamster``) is not selected. A schema reached through a property, an operation or the api scope gets the
    union of its ``allOf`` subtypes, as without the option.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "include_schemas" / "discriminator.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*args, "--output-model-type", "pydantic_v2.BaseModel", "--disable-timestamp"],
        force_exec_validation=True,
    )


def test_main_openapi_include_schemas_selects_with_an_external_document(output_file: Path) -> None:
    """Generate every schema of a document a selected schema references, as ``--openapi-include-paths`` does."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "include_schemas" / "external.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-include-schemas", "Wanted", "--output-model-type", "pydantic_v2.BaseModel"],
        force_exec_validation=True,
    )


def test_main_openapi_include_schemas_selects_nothing(capsys: pytest.CaptureFixture, output_file: Path) -> None:
    """End with "Models not found" when ``--openapi-include-schemas`` selects no schema, as include-paths does."""
    run_main_and_assert(
        input_path=INCLUDE_SCHEMAS_INPUT,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-include-schemas", "NoSuch"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Models not found in the input data",
    )


@pytest.mark.parametrize(
    "scope_args",
    [
        pytest.param(["--openapi-scopes", "schemas", "paths", "parameters"], id="paths"),
        pytest.param(
            ["--openapi-scopes", "schemas", "paths", "parameters", "--openapi-include-paths", "*"],
            id="paths-include-all",
        ),
        pytest.param(["--openapi-scopes", "schemas", "api"], id="api"),
    ],
)
def test_main_openapi_paths_keys_that_are_not_path_items(output_file: Path, scope_args: list[str]) -> None:
    """Skip the ``parameters`` list and an ``x-`` extension that holds no object under ``paths``.

    The ``parameters`` list applies to every path, as with ``--openapi-include-paths`` leaving the key out, and neither
    key is walked as a path item under any scope or ``--openapi-include-paths`` pattern. An ``x-`` key that holds an
    object is still read as a path by the paths scope, not by the API scope.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "paths_non_path_keys.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*scope_args, "--output-model-type", "pydantic_v2.BaseModel", "--disable-timestamp"],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "scope_args",
    [
        pytest.param(["--openapi-scopes", "paths", "parameters"], id="paths"),
        pytest.param(["--openapi-scopes", "paths", "parameters", "--openapi-include-paths", "/pets"], id="include"),
    ],
)
def test_main_openapi_paths_parameters_by_local_reference(output_file: Path, scope_args: list[str]) -> None:
    """Resolve a ``$ref`` in the ``parameters`` of every path inside the document, as the API scope does."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "paths_parameters_local_ref.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*scope_args, "--output-model-type", "pydantic_v2.BaseModel", "--disable-timestamp"],
        force_exec_validation=True,
    )


def test_main_openapi_paths_parameters_object_is_a_path_item(output_file: Path) -> None:
    """Read an object under the ``parameters`` key of ``paths`` as a path item, which declares no parameter of /pets."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "paths_parameters_path_item.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "paths", "parameters", "--disable-timestamp"],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("scope", "other_scope", "pattern"),
    [pytest.param("paths", "schemas", "/pets*", id="paths"), pytest.param("schemas", "paths", "Pet", id="schemas")],
)
def test_main_openapi_include_option_warning_without_its_scope(scope: str, other_scope: str, pattern: str) -> None:
    """Warn when ``--openapi-include-paths`` or ``--openapi-include-schemas`` is used without its scope."""
    import warnings

    from datamodel_code_generator.__main__ import main

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        main([
            "--input",
            str(OPEN_API_DATA_PATH / "body_and_parameters.yaml"),
            "--input-file-type",
            "openapi",
            "--openapi-scopes",
            other_scope,
            f"--openapi-include-{scope}",
            pattern,
        ])
        assert_warnings_contain(w, f"--openapi-include-{scope} has no effect without --openapi-scopes {scope} or api")


def test_main_openapi_deprecated_field(output_file: Path) -> None:
    """Test OpenAPI generation with deprecated field property."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "deprecated_field.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.parametrize("target_pydantic_version", TARGET_PYDANTIC_VERSION_CASES)
def test_main_openapi_deprecated_field_pydantic26(output_file: Path, target_pydantic_version: str | None) -> None:
    """Keep deprecated fields in json_schema_extra before Pydantic 2.7 and use Field(deprecated=) for newer targets."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "deprecated_field.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--target-python-version",
            "3.10",
            *target_pydantic_args(target_pydantic_version),
        ],
        force_exec_validation=True,
        skip_code_validation=not installed_pydantic_runs_target(target_pydantic_version),
    )


def test_main_openapi_recursive_ref_discriminator(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "recursive_ref_discriminator.yaml",
        output_path=output_file,
        input_file_type="openapi",
    )


def test_main_openapi_recursive_ref_discriminator_pydantic_v2(output_file: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "recursive_ref_discriminator.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_recursive_ref_discriminator_request_response(output_file: Path) -> None:
    """Generate the default models under request-response for a recursive discriminated union without flags."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "recursive_ref_discriminator.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "request-response",
            "--dedupe-request-response-variants",
        ],
    )


def test_main_openapi_recursive_ref_discriminator_request_response_default(
    capsys: pytest.CaptureFixture[str], output_file: Path
) -> None:
    """Name --dedupe-request-response-variants when the 0.86.0 read/write facts leave classes that cannot be ordered.

    Without the option, the temporary parse that decides the variants registers models that reference each other,
    as in 0.86.0, which stopped on the same error; the option decides from the schema graph and generates the input.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "recursive_ref_discriminator.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "request-response",
        ],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=(
            " --dedupe-request-response-variants decides the read/write variants from the schema graph and can"
            " generate such schemas."
        ),
        output_should_not_exist=True,
    )


@pytest.mark.parametrize(
    "dedupe_args",
    [pytest.param(["--dedupe-request-response-variants"], id="dedupe"), pytest.param([], id="default")],
)
def test_main_openapi_read_only_write_only_nullable_enum_reference(output_file: Path, dedupe_args: list[str]) -> None:
    """Reference one model of a nullable enum from the request/response variants of the model holding it.

    Without --dedupe-request-response-variants the temporary parse behind the 0.86.0 facts emits a second copy of the
    enum (``T2``), which the variants reference, as in 0.86.0; both copies accept the same values.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_nullable_enum_reference.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *dedupe_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "request-response",
        ],
        force_exec_validation=True,
    )
    for model_name in ("PetRequest", "PetResponse"):
        assert_generated_model_json_validation(
            output_file,
            module_name=f"read_only_write_only_nullable_enum_reference_{model_name}",
            model_name=model_name,
            valid_json='{"tags":[{"t":"m"},{"t":null}]}',
            invalid_json='{"tags":[{"t":"x"}]}',
            expected_error_type="enum",
        )


def test_main_openapi_read_only_write_only_all_reentrant_additional_properties_default(output_file: Path) -> None:
    """Keep the 0.86.0 extra-item type of an inline variant whose parse re-enters the schema that holds it.

    Without --dedupe-request-response-variants the facts of ``Node`` come from a temporary parse, which builds the
    variants of the inline ``child``; their ``additionalProperties`` reach ``Node`` again while its parse is in
    progress. That inner request has no facts, so ``ChildRequest`` keeps ``Node`` as its extra-item type, as in 0.86.0.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_reentrant_additional_properties.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "all",
        ],
        force_exec_validation=True,
    )


@pytest.mark.cli_doc(
    options=["--dedupe-request-response-variants"],
    option_description="""Decide Request/Response variants from the schema graph and build each inline model once.

Under `--read-only-write-only-model-type` (`request-response` or `all`), the generator decides which models split into
Request and Response variants. Without the flag it decides as 0.86.0 did, from a temporary parse of each referenced
schema; that parse takes class names and can emit unreferenced copies, so other classes get higher numbers
(`Child1Request` where `ChildRequest` is free), and a schema whose parse reaches itself again through the models it
builds stops there. A child that inherits from an allOf parent also builds the inline models of the parent's
properties a second time (`Payload1` unused, `Payload2` referenced). Some recursive schemas cannot be generated that
way and the error names this flag.

With the flag the decision reads the raw schemas only: an input without `readOnly` or `writeOnly` gives the models it
gives without `--read-only-write-only-model-type`, and each inline model is written once (`Payload1` referenced).
Both forms validate the same data.""",
    input_schema="openapi/read_only_write_only_allof_parent_inline_models.yaml",
    cli_args=[
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--read-only-write-only-model-type",
        "request-response",
        "--dedupe-request-response-variants",
    ],
    golden_output="main/openapi/main_openapi/read_only_write_only_allof_parent_inline_models[dedupe].py",
    comparison_output="main/openapi/main_openapi/read_only_write_only_allof_parent_inline_models[default].py",
)
@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param(["--dedupe-request-response-variants"], id="dedupe"),
        pytest.param([], id="default"),
    ],
)
def test_main_openapi_read_only_write_only_allof_parent_inline_models(output_file: Path, extra_args: list[str]) -> None:
    """Emit one set of an allOf parent's inline models when its child splits first.

    Up to 0.86.0, and without --dedupe-request-response-variants, the child's flattening builds a second, unreferenced
    copy of the parent's inline models and the parent's own models take the next numbers.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "read_only_write_only_allof_parent_inline_models.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *extra_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "request-response",
        ],
        force_exec_validation=True,
    )
    for model_name in ("ParentRequest", "ParentResponse"):
        assert_generated_model_json_validation(
            output_file,
            module_name=f"read_only_write_only_allof_parent_inline_models_{model_name}",
            model_name=model_name,
            valid_json='{"payload":{"value":{"code":1}}}',
            invalid_json='{"payload":{"value":{"code":"x"}}}',
            expected_error_type="int_parsing",
        )


def test_main_openapi_dynamic_ref(output_file: Path) -> None:
    """Test OpenAPI 3.1 $dynamicRef resolving to a component $dynamicAnchor."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dynamic_ref.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_main_openapi_dynamic_ref_request_response(output_file: Path) -> None:
    """Find the read/write variants of a component through its `$dynamicRef`, resolved in the component's document."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dynamic_ref.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "request-response",
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_dynamic_ref_request_response",
        model_name="Tree",
        valid_json='{"value": "root", "children": [{"value": "leaf"}]}',
        invalid_json='{"children": [{"value": 1}]}',
        expected_error_type="string_type",
    )


def test_main_openapi_dynamic_ref_external_generic(output_file: Path) -> None:
    """Specialize external JSON Schema generics referenced from OpenAPI components."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dynamic_ref_external_generic" / "api.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_dynamic_ref_external_generic",
        model_name="StrList",
        valid_json='["one"]',
        invalid_json="[1]",
        expected_error_type="string_type",
    )


def test_main_openapi_dynamic_ref_component_anchors(output_file: Path) -> None:
    """Specialize external generics for the $dynamicAnchor that each OpenAPI component schema declares."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dynamic_ref_component_anchors" / "api.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_dynamic_ref_component_anchors",
        model_name="IntList",
        valid_json="[1, 2]",
        invalid_json='["one"]',
        expected_error_type="int_parsing",
    )


def test_main_openapi_component_embedded_ids(output_file: Path) -> None:
    """Resolve references to $id resources of component schemas where the document has no target.

    References that the document resolves keep their targets, and warn where JSON Schema resolves them elsewhere.
    """
    with pytest.warns(SchemaResourceRefWarning) as warning_records:
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "component_embedded_ids" / "api.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=["--openapi-scopes", "schemas", "paths", "--output-model-type", "pydantic_v2.BaseModel"],
        )
    assert_warnings_contain(
        warning_records,
        "$ref '#/components/schemas/Tag' in api.yaml is resolved against the document for compatibility",
        "$ref 'shared.json' in api.yaml loads the referenced document for compatibility",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_component_embedded_ids",
        model_name="Other",
        valid_json='{"again": {"item": 1, "size": 2}, "size": 3}',
        invalid_json='{"again": {"item": "one"}}',
        expected_error_type="int_parsing",
    )


def test_main_openapi_component_embedded_ids_inferred_input_type(output_file: Path) -> None:
    """Name the input in the warnings of references resolved for compatibility when its file type is inferred."""
    with pytest.warns(SchemaResourceRefWarning) as warning_records:
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "component_embedded_ids" / "api.yaml",
            output_path=output_file,
            extra_args=["--openapi-scopes", "schemas", "paths", "--output-model-type", "pydantic_v2.BaseModel"],
        )
    assert_warnings_contain(
        warning_records,
        "$ref '#/components/schemas/Tag' in api.yaml is resolved against the document for compatibility",
        "$ref 'shared.json' in api.yaml loads the referenced document for compatibility",
    )


def test_main_openapi_component_embedded_remote_ids(output_file: Path) -> None:
    """Resolve a reference to the absolute $id of a component schema when remote references are not fetched."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "component_embedded_ids" / "remote.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--no-allow-remote-refs", "--output-model-type", "pydantic_v2.BaseModel"],
    )


@pytest.mark.parametrize(
    ("case", "status", "extra_args"),
    [
        ("not-found", 404, []),
        ("allowed-not-found", 404, ["--allow-remote-refs"]),
        ("served", 200, ["--allow-remote-refs"]),
        ("option", None, ["--read-refs-in-their-resources"]),
    ],
    ids=["not-found", "allowed-not-found", "served", "option"],
)
def test_main_openapi_component_embedded_id_absolute_ref(
    case: str, status: int | None, extra_args: list[str], mock_httpx_get: HttpxGetMockFactory, output_file: Path
) -> None:
    """Read the component schema a reference names by its absolute `$id` where the URL serves no document (#7159).

    The document's `Pet` declares `$id: https://example.com/schemas/pet.json`, and `Owner.pet` refers to that URL. The
    URL is still read first, as in 0.100.0 (a served document is used, with the warning that JSON Schema reads the
    component), but where it answers 404 the component is read instead of the run failing. Under
    --read-refs-in-their-resources the URL is never requested.
    """
    url = "https://example.com/schemas/pet.json"
    responses = (
        () if status is None else (MockHttpxResponse(url, JSON_SCHEMA_DATA_PATH / "served_pet" / "pet.json", status),)
    )
    httpx_get_mock = mock_httpx_get(*responses)
    with (
        pytest.warns(SchemaResourceRefWarning, match="loads the referenced document for compatibility")
        if case == "served"
        else contextlib.nullcontext(),
        pytest.warns(FutureWarning, match="Remote \\$ref fetching")
        if case == "not-found"
        else contextlib.nullcontext(),
    ):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "component_embedded_ids" / "remote.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", *extra_args],
        )
    assert_httpx_get_kwargs(httpx_get_mock, call_count=0 if status is None else 1)


@pytest.mark.parametrize("route", ["url", "ref"])
def test_main_openapi_component_embedded_id_own_url_ref(
    route: str, mock_httpx_get: HttpxGetMockFactory, output_file: Path
) -> None:
    """Read a fetched document whose reference names its own URL once, as 0.100.0 does.

    The document at `https://example.com/api.yaml` declares an `$id` on its component `Pet`, and `Owner.pet` refers
    to `Pet` by the document's own URL. Whether loading that URL finds a document is answered by the document being
    read, so the run neither fetches it again nor reads it again while it is prepared, whether the document is the
    input (`url`) or one another document refers to (`ref`).
    """
    api = (
        "openapi: 3.1.0\ninfo: {title: api, version: '1'}\npaths: {}\ncomponents:\n  schemas:\n    Owner:\n"
        "      type: object\n      properties:\n        pet:\n"
        "          $ref: 'https://example.com/api.yaml#/components/schemas/Pet'\n"
        "    Pet:\n      $id: https://example.com/schemas/pet.json\n      type: object\n"
        "      properties:\n        name: {type: string}\n"
    )
    home = (
        "openapi: 3.1.0\ninfo: {title: home, version: '1'}\npaths: {}\ncomponents:\n  schemas:\n    Home:\n"
        "      type: object\n      properties:\n        owner:\n"
        "          $ref: 'https://example.com/api.yaml#/components/schemas/Owner'\n"
    )
    responses = [MockHttpxResponse("https://example.com/api.yaml", api)]
    if route == "ref":
        responses.insert(0, MockHttpxResponse("https://example.com/home.yaml", home))
    httpx_get_mock = mock_httpx_get(*responses)
    with pytest.warns(SchemaResourceRefWarning, match="loads the referenced document for compatibility"):
        run_main_url_and_assert(
            url=f"https://example.com/{'api' if route == 'url' else 'home'}.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--allow-remote-refs",
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--formatters",
                "builtin",
            ],
        )
    assert_httpx_get_kwargs(httpx_get_mock, call_count=len(responses))


def test_main_openapi_component_embedded_urn_id(output_file: Path) -> None:
    """Read the component schema a reference names by its `urn:` `$id`, which names no document to load."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "component_embedded_urn_id.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin"],
    )


@pytest.mark.parametrize(
    ("option", "model_type"),
    [
        ("default", "pydantic_v2.BaseModel"),
        ("option", "pydantic_v2.BaseModel"),
        ("option", "dataclasses.dataclass"),
    ],
    ids=["default", "option", "option-dataclass"],
)
def test_main_openapi_operation_schema_resources(option: str, model_type: str, output_file: Path) -> None:
    """Read a pointer below the `$id` of a schema an operation or webhook holds inline in that schema (#7179).

    A parameter, a response, a request body and a webhook request body each hold a schema with its own `$id` and
    `$defs`; without the option only `components/schemas` are resources, so each `#/$defs/...` names nothing in the
    document and becomes an `Any` model, and under --read-refs-in-their-resources it names the schema's own `$defs`.
    """
    with pytest.warns(DanglingRefWarning) if option == "default" else contextlib.nullcontext():
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "operation_schema_resources.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--openapi-scopes",
                "schemas",
                "paths",
                "parameters",
                "webhooks",
                "--output-model-type",
                model_type,
                "--formatters",
                "builtin",
                *(["--read-refs-in-their-resources"] if option == "option" else []),
            ],
        )


@pytest.mark.parametrize("option", ["default", "option"])
@pytest.mark.parametrize("document", ["external_anchor_component/api.yaml", "self_anchor_ref.yaml"])
def test_main_openapi_anchor_of_component_by_document_url(document: str, option: str, output_file: Path) -> None:
    """Name the component schema an `$anchor` declares through a reference that names its document (#7158).

    `common.yaml#Pet` names the `$anchor` of a component of another document, and in OpenAPI 3.2
    `https://example.com/api/openapi.yaml#owner` names one of the document itself by its `$self`; the released
    search finds neither and writes an `Any` model, and under --read-refs-in-their-resources each names its schema.
    """
    with pytest.warns(DanglingRefWarning) if option == "default" else contextlib.nullcontext():
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / document,
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--formatters",
                "builtin",
                *(["--read-refs-in-their-resources"] if option == "option" else []),
            ],
        )


def test_main_openapi_anchor_refs(output_file: Path) -> None:
    """Resolve plain-name references to the $anchor of component schemas, including within $id resources."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "anchor_refs.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "schemas", "paths", "--output-model-type", "pydantic_v2.BaseModel"],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_anchor_refs",
        model_name="Other",
        valid_json='{"label": "a", "size": 1}',
        invalid_json='{"size": "one"}',
        expected_error_type="int_parsing",
    )


def test_main_openapi_anchor_refs_in_referenced_object_documents(output_file: Path) -> None:
    """Resolve plain-name references to the $anchor of a schema that a document a reference names as an object holds.

    A document named at its root as a Parameter, Request Body, Response or Path Item Object holds that object, so the
    schemas the object holds declare its anchors, one below an `$id` included; up to 0.88.0 generation failed with
    "Unresolved $id reference" (#6036).
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "anchor_object_documents" / "api.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "schemas",
            "paths",
            "parameters",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_anchor_refs_in_referenced_object_documents",
        model_name="NotesPostRequest",
        valid_json='{"title": "a", "subtitle": "b"}',
        invalid_json=json.dumps({"subtitle": "x" * 21}),
        expected_error_type="string_too_long",
    )


def test_main_openapi_anchor_refs_in_path_item_document(output_file: Path) -> None:
    """Resolve a plain-name reference in the Path Item Object a reference names, to the schema that holds the anchor.

    The schema of a parameter in a list declares an `$id`, so the reference to its anchor is rewritten at a position in
    a list (it stopped the run with a TypeError). The Reference Object beside it holds no schema, so the `$id` and
    `$anchor` of its ignored `schema` name no resource and the reference reads the anchor of the parameter above it.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "anchor_object_documents" / "held_by_path_item" / "api.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "schemas",
            "paths",
            "parameters",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_anchor_refs_in_path_item_document",
        model_name="TagsGetParametersQuery",
        valid_json='{"tag": {"label": "ab", "alias": "cd"}}',
        invalid_json=json.dumps({"tag": {"alias": "x" * 6}}),
        expected_error_type="string_too_long",
    )


def test_main_openapi_anchor_refs_in_path_item_document_that_holds_itself(output_file: Path) -> None:
    """Resolve a plain-name reference in a Path Item Object that a callback of its own operation holds again.

    A YAML alias makes the object reach itself through the callback, so the walk of the schemas it holds descends into
    each object once on its path; it ran to the recursion limit and stopped the run.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "anchor_object_documents" / "held_by_cyclic_path_item" / "api.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "schemas",
            "paths",
            "parameters",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_anchor_refs_in_path_item_document_that_holds_itself",
        model_name="EventsGetParametersQuery",
        valid_json='{"event": {"kind": "ab", "again": "cd"}}',
        invalid_json=json.dumps({"event": {"again": "x" * 9}}),
        expected_error_type="string_too_long",
    )


def test_main_openapi_reference_object_siblings(output_file: Path) -> None:
    """Read a parameter, request body or response with `$ref` and other members as the object it references (#6072).

    OpenAPI ignores the other members of a Reference Object, also when they set a `schema`, a `name` or `content`;
    up to 0.88.0 such a parameter was dropped or renamed and such a body or response was read from its own `content`.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "reference_object_siblings" / "api.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "schemas",
            "paths",
            "parameters",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_reference_object_siblings",
        model_name="NotesGetParametersQuery",
        valid_json='{"limit": 100, "page": 1}',
        invalid_json='{"limit": 101}',
        expected_error_type="less_than_equal",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_reference_object_siblings_request",
        model_name="TagsPostRequest",
        valid_json='{"title": "a"}',
        invalid_json=json.dumps({"title": "x" * 21}),
        expected_error_type="string_too_long",
    )


def test_main_openapi_json_pointer_boolean_key(output_file: Path) -> None:
    """A pointer token names no boolean YAML key equal to its integer (`true:`), so the reference stays unresolved."""
    with pytest.warns(DanglingRefWarning, match=r"Unresolved local \$ref"):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "json_pointer_boolean_key.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--formatters",
                "builtin",
                "--disable-timestamp",
            ],
        )


def test_main_openapi_json_pointer_integer_keys(output_file: Path) -> None:
    """Resolve JSON pointers through maps whose unquoted YAML keys (`200:`) load as integers (#6073).

    A token names the integer key it spells when the map has no such string key, with and without an escaped `/` in
    the pointer; up to 0.88.0 both references resolved to `Any` with an unresolved `$ref` warning.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "json_pointer_integer_keys.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", "--disable-timestamp"],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_json_pointer_integer_keys",
        model_name="Created",
        valid_json='{"code": "ab"}',
        invalid_json='{"code": "abc"}',
        expected_error_type="string_too_long",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_json_pointer_integer_keys_ok",
        model_name="Ok",
        valid_json='{"a": 1}',
        invalid_json='{"a": "one"}',
        expected_error_type="int_parsing",
    )


_HELD_AFTER_POINTER = OPEN_API_DATA_PATH / "anchor_object_documents" / "held_after_pointer"
_HELD_AFTER_POINTER_ARGS = [
    "--openapi-scopes",
    "schemas",
    "paths",
    "parameters",
    "--output-model-type",
    "pydantic_v2.BaseModel",
    "--formatters",
    "builtin",
    "--disable-timestamp",
]


@pytest.mark.parametrize(
    ("input_name", "model_name", "valid_json", "invalid_json", "expected_error_type"),
    [
        pytest.param(
            "api.yaml",
            "NotesGetParametersQuery",
            '{"page": {"size": 1, "limit": 2}}',
            '{"page": {"limit": "two"}}',
            "int_parsing",
            id="parameter",
        ),
        pytest.param(
            "request_body_api.yaml",
            "NotesPostRequest",
            '{"title": "a", "subtitle": "b"}',
            json.dumps({"subtitle": "x" * 21}),
            "string_too_long",
            id="request-body",
        ),
    ],
)
def test_main_openapi_anchor_refs_in_object_document_loaded_by_pointer(
    output_file: Path,
    input_name: str,
    model_name: str,
    valid_json: str,
    invalid_json: str,
    expected_error_type: str,
) -> None:
    """Resolve a plain-name reference in an object document that a pointer into it loaded first.

    A component schema takes a member of the document by a JSON pointer, which loads the document before the reference
    that names its root as a Parameter or Request Body Object holds it, so the anchors of the schemas the object holds
    were not indexed and generation failed with "Unresolved $id reference" (#6070). The run parses again with the
    role known when the document loads, as where the reference loads the document.
    """
    run_main_and_assert(
        input_path=_HELD_AFTER_POINTER / input_name,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=_HELD_AFTER_POINTER_ARGS,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"openapi_anchor_refs_loaded_by_pointer_{input_name.removesuffix('.yaml')}",
        model_name=model_name,
        valid_json=valid_json,
        invalid_json=invalid_json,
        expected_error_type=expected_error_type,
    )


@pytest.mark.parametrize(
    ("input_name", "extra_args"),
    [
        pytest.param("two_documents_api.yaml", [], id="two-documents"),
        pytest.param("id_api.yaml", [], id="dangling-fallback"),
        pytest.param("id_api.yaml", ["--strict-refs"], id="strict-refs"),
        pytest.param("collapse_cycle_api.yaml", ["--collapse-root-models"], id="collapse-cycle"),
        pytest.param("dangling_ref_api.yaml", ["--model-name-map", '{"Nope": "Other"}'], id="settle-diagnostics"),
        pytest.param("late_warning_api.yaml", [], id="parse-warning-after-failure"),
    ],
)
def test_main_openapi_object_documents_loaded_by_pointer_parse_again(
    output_file: Path, monkeypatch: pytest.MonkeyPatch, input_name: str, extra_args: list[str]
) -> None:
    """Parse again until no reference holds a document loaded before as a new role, and report each warning once.

    The parameter document stops the first parse, the request body document the second, which knows the parameter's
    role, and the third knows both; the warning of the unknown format, which the first parse gives, and the warning of
    the Decimal default, which only the last one reaches, are each reported once. A run that completes parses once, so
    the pointer below the `$id` of a parameter document keeps its fallback model and its warning, and only the run that
    --strict-refs stops parses again, where the pointer names the schema the `$id` holds. A parse again that stops
    before a cycle of root models it would collapse parses once more with every circular root model kept named, with
    the role known. The diagnostics of the settle step, a pointer that finds no schema and a --model-name-map key
    that names no model, which the first parse never reaches, are reported by the parse again (#6106), as is the
    warning of a parameter's unknown format that L1 reaches only after the parameter document stopped it (#6311). One
    generation is recorded, so the second one of the formatter parity check is left out.
    """
    monkeypatch.delenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", raising=False)
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=_HELD_AFTER_POINTER / input_name,
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[*_HELD_AFTER_POINTER_ARGS, *extra_args],
        )
    assert_output(
        "".join(
            f"{record.category.__name__}: {record.message}\n"
            for record in recorded
            if issubclass(record.category, UserWarning)
        )
    )


def test_main_openapi_anchor_refs_in_object_document_loaded_by_pointer_unresolved(
    output_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Stop with the error of the parse again where a reference names an anchor no schema of the document declares.

    The role the reference recorded indexes the anchors the parameter's schema declares, and the parse again records
    no new role, so the run stops with the error that parse gives.
    """
    run_main_and_assert(
        input_path=_HELD_AFTER_POINTER / "missing_anchor_api.yaml",
        output_path=output_file,
        input_file_type="openapi",
        expected_exit=Exit.ERROR,
        extra_args=_HELD_AFTER_POINTER_ARGS,
        capsys=capsys,
        expected_stderr_contains="Unresolved $id reference '#count' in scope 'missing_anchor_parameter.yaml'.",
    )


@pytest.mark.parametrize(
    "extra_args",
    [pytest.param([], id="released"), pytest.param(["--read-escaped-ref-pointers"], id="read")],
)
def test_main_openapi_read_escaped_ref_pointers(output_file: Path, extra_args: list[str]) -> None:
    """Name the component an escaped pointer spells, parsed before the component, by its name (#4952).

    `Order` references `Line Item`, `tax/rate` and `50%` as `Line%20Item`, `tax~1rate` and `50%25` before they are
    declared. Without the option each reference gets a copy named after the escaped text (`Line20Item`, `Tax1rate`,
    `Field5025`); with it each names the component's model, named after the decoded name.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "escaped_ref_pointers.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel"),
            *extra_args,
            *("--formatters", "builtin", "--disable-timestamp"),
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="openapi_escaped_ref_pointers",
        model_name="Order",
        valid_json='{"line": {"sku": "a"}, "tax": {"rate": 0.2}, "share": {"share": 1}}',
        invalid_json='{"share": {"share": "one"}}',
        expected_error_type="int_parsing",
    )


@pytest.mark.parametrize(
    ("extra_args", "warned", "not_warned"),
    [
        pytest.param(
            [],
            ("--model-name-map: 1 key matched no generated model: '#/components/schemas/Line Item'",),
            (),
            id="released",
        ),
        pytest.param(["--read-escaped-ref-pointers"], (), ("matched no generated model",), id="read"),
    ],
)
def test_main_openapi_api_scope_name_map_spellings(
    output_file: Path, extra_args: list[str], warned: tuple[str, ...], not_warned: tuple[str, ...]
) -> None:
    """Match a `--model-name-map` path key in any spelling in the api scope under --read-escaped-ref-pointers.

    The api scope keys `Line Item` as `#/components/schemas/Line%20Item`. Without the option the key written
    `#/components/schemas/Line Item` matches no model, as in 0.89.0; with it the key names the component in either
    spelling and renames it.
    """
    with warnings.catch_warnings(record=True) as warning_records:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "escaped_ref_pointers.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                *("--output-model-type", "pydantic_v2.BaseModel", "--openapi-scopes", "schemas", "api"),
                *extra_args,
                "--model-name-map",
                '{"#/components/schemas/Line Item": "LineEntry", "#/components/schemas/tax~1rate": "Rate"}',
                *("--formatters", "builtin", "--disable-timestamp"),
            ],
        )
    assert_warnings_contain(warning_records, *warned)
    assert_warnings_do_not_contain(warning_records, *not_warned)


def test_main_openapi_allof_array_ref_no_duplicate_model(output_file: Path) -> None:
    """Test allOf with array property referencing another schema (#2959).

    When allOf merges an array property from parent (with generic items) and child
    (with $ref items), the child's $ref should completely override the parent,
    preventing duplicate model generation like 'Datum' class.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_array_ref_override.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--use-standard-collections",
            "--use-union-operator",
            "--use-schema-description",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_invalid(
        output_file,
        module_name="allof_array_ref_override",
        model_name="PaginatedDataTypeList",
        invalid_json='{"pagination":{"limit":1,"page":1}}',
        expected_error_type="missing",
    )


def test_ref_merge_parameters(output_file: Path) -> None:
    """Test $ref + const merge in OpenAPI parse_all_parameters path."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "ref_merge_parameters.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--use-frozen-field",
            "--use-annotated",
            "--openapi-scopes",
            "paths",
            "schemas",
            "parameters",
        ],
    )


@BLACK_PY314_SKIP
def test_main_reuse_model_with_type_alias(output_file: Path) -> None:
    """Test --reuse-model with --use-type-alias doesn't crash on empty fields.

    Regression test for https://github.com/koxudaxi/datamodel-code-generator/issues/3059
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "reuse_model_with_type_alias.json",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--target-python-version",
            "3.14",
            "--reuse-model",
            "--use-type-alias",
        ],
    )


@pytest.mark.timeout(30)
def test_main_openapi_discriminated_oneof_allof_cycle(output_file: Path) -> None:
    """Discriminated oneOf with variants that allOf the parent (circular graph).

    Covers `sort_data_models` ordering for cyclic base dependencies and discriminator
    handling (mapping + RootModel) on a minimal OpenAPI spec. See the
    [Pull Request](https://github.com/koxudaxi/datamodel-code-generator/pull/3078) for
    more details.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "openapi_discriminated_oneof_allof_cycle.json",
        output_path=output_file,
        input_file_type="openapi",
    )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize(
    ("case", "source", "alias_file", "options", "field_name", "model_name"),
    [
        ("none", "direct", "none", {}, "petType", "Pet"),
        ("global", "direct", "global", {}, "kind", "Pet"),
        ("scoped", "direct", "scoped", {}, "kind", "Pet"),
        (
            "affix",
            "direct",
            "affix",
            {"class_name_prefix": "Pre", "class_name_suffix": "Suffix"},
            "kind",
            "PrePetSuffix",
        ),
        ("snake", "direct", "none", {"snake_case_field": True}, "pet_type", "Pet"),
        ("inherited", "inherited", "inherited", {}, "kind", "Pet"),
        ("missing", "missing", "scoped", {}, "kind", "Pet"),
        ("nullable", "nullable", "scoped", {}, "kind", "Pet"),
        ("collision", "collision", "collision", {}, "kind", "Pet"),
        ("serialization", "direct", "scoped", {"serialization_aliases": {"petType": "wireKind"}}, "kind", "Pet"),
        ("wire_collision", "wire_collision", "wire_collision", {}, "kind", "Pet"),
        ("wire_collision_enum", "wire_collision_enum", "wire_collision", {}, "kind", "Pet"),
        ("wire_collision_const", "wire_collision_const", "wire_collision", {}, "kind", "Pet"),
        ("wire_collision_nullable", "wire_collision_nullable", "wire_collision", {}, "kind", "Pet"),
        (
            "wire_collision_inherited",
            "wire_collision_inherited",
            "wire_collision_inherited",
            {"use_enum_values_in_discriminator": True, "use_subclass_enum": True},
            "kind",
            "Pet",
        ),
        (
            "wire_collision_serialization",
            "wire_collision",
            "wire_collision",
            {"serialization_aliases": {"petType": "wireKind"}},
            "kind",
            "Pet",
        ),
        (
            "wire_collision_global_inherited",
            "wire_collision_inherited",
            "wire_collision_global_inherited",
            {"use_enum_values_in_discriminator": True, "use_subclass_enum": True},
            "kind",
            "Pet",
        ),
        ("wire_collision_global", "wire_collision", "wire_collision_global", {}, "kind", "Pet"),
        ("wire_collision_global_enum", "wire_collision_enum", "wire_collision_global", {}, "kind", "Pet"),
        ("wire_collision_global_const", "wire_collision_const", "wire_collision_global", {}, "kind", "Pet"),
        ("wire_collision_global_missing", "wire_collision_missing", "wire_collision_global", {}, "kind", "Pet"),
        ("wire_collision_global_nullable", "wire_collision_nullable", "wire_collision_global", {}, "kind", "Pet"),
    ],
)
def test_discriminator_final_field_aliases(
    output_file: Path,
    entrypoint: str,
    case: str,
    source: str,
    alias_file: str,
    options: dict[str, Any],
    field_name: str,
    model_name: str,
) -> None:
    """Resolve variant fields without globalizing scoped aliases or changing tag input."""
    fixture_dir = OPEN_API_DATA_PATH / "discriminator_field_aliases"
    aliases_path = fixture_dir / f"{alias_file}_aliases.json"
    if alias_file == "none":
        (aliases_path := output_file.parent / "none_aliases.json").write_text("{}\n", encoding="utf-8")
    if entrypoint == "cli":
        args = ["--aliases", str(aliases_path), "--disable-timestamp"]
        for key, value in options.items():
            args.append(f"--{key.replace('_', '-')}")
            if value is not True:
                args.append(str(fixture_dir / "serialization_aliases.json") if isinstance(value, dict) else str(value))
        run_main_and_assert(
            input_path=fixture_dir / f"{source}.json",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=args,
            force_exec_validation=True,
        )
    else:
        aliases = json.loads(aliases_path.read_text())
        run_generate_file_and_assert(
            input_path=fixture_dir / f"{source}.json",
            output_path=output_file,
            input_file_type=InputFileType.OpenAPI,
            aliases=aliases,
            disable_timestamp=True,
            unchanged_inputs={"aliases": aliases},
            **options,
        )
    payloads = json.loads((DATA_PATH / "payloads" / "discriminator_alias_outputs" / "validation.json").read_text())
    runtime: dict[str, Any] = {}
    wire_name = "wireKind" if "serialization_aliases" in options else "petType"
    for tag, detail, ordinary in [("cat", "meow", "cat_ordinary"), ("dog", "bark", "dog_ordinary")]:
        assert_generated_model_json_validation(
            output_file,
            module_name=f"generated_discriminator_alias_{case}_{tag}",
            model_name=model_name,
            valid_json=json.dumps(payloads["omitted"][tag]),
            invalid_json=json.dumps(payloads["invalid_tag"]),
            expected_error_type="union_tag_invalid",
            expected_attribute_path=("root", field_name),
            expected_attribute_value=tag,
        )
        with _generated_model(output_file, f"generated_discriminator_dump_{case}_{tag}", model_name) as model:
            value = model.model_validate(payloads["omitted"][tag])
            variant = getattr(sys.modules[model.__module__], model_name.replace("Pet", tag.title()))
            runtime[tag] = {
                "selected_variant": type(value.root) is variant,
                "native_identity": model.model_validate(value.root).root is value.root,
                "coerced_detail": getattr(
                    model.model_validate({
                        **payloads["omitted"][tag],
                        detail: payloads["omitted"][tag][detail].encode(),
                    }).root,
                    detail,
                ),
            }
            assert_output(
                json.dumps(value.model_dump(by_alias=True, exclude_none=True), sort_keys=True) + "\n", name=tag
            )
            if case.startswith("wire_collision"):
                native = variant.model_validate(payloads["ordinary"][tag])
                runtime[tag]["ordinary_native_identity"] = model.model_validate(native).root is native
                assert_output(
                    json.dumps(native.model_dump(mode="json", by_alias=True, exclude_none=True), sort_keys=True) + "\n",
                    name=ordinary,
                )
                # Keep tagged dispatch and its existing schema order, including Python-name-first lookup.
                schema = model.model_json_schema()
                schema_keys = ("anyOf",) if source == "wire_collision_nullable" else ("discriminator", "oneOf")
                assert_output(json.dumps({key: schema[key] for key in schema_keys}, indent=2) + "\n", name="schema")
                if source in {"wire_collision", "wire_collision_nullable"}:
                    value = model.model_validate(payloads["matching"][tag])
                    runtime[tag]["matching_selected_variant"] = type(value.root) is variant
                    runtime[tag]["matching_dump_preserved"] = (
                        value.model_dump(by_alias=True, exclude_none=True)
                        == payloads["matching_outputs"][wire_name][tag]
                    )
        if case.startswith("wire_collision"):
            # Pydantic still interprets this wire key as its Python discriminator before trying petType.
            assert_generated_model_json_invalid(
                output_file,
                module_name=f"generated_discriminator_collision_{case}_{tag}",
                model_name=model_name,
                invalid_json=json.dumps(payloads["ordinary"][tag]),
                expected_error_type="union_tag_invalid",
            )
    with _generated_model(
        output_file, f"generated_discriminator_unrelated_{case}", model_name.replace("Pet", "Unrelated")
    ) as model:
        runtime["unrelated_dump_preserved"] = (
            model.model_validate(payloads["unrelated"]).model_dump(by_alias=True)
            == payloads["unrelated_outputs"][wire_name]
        )
    assert_output(json.dumps(runtime, indent=2, sort_keys=True) + "\n", name="runtime")


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_discriminator_different_field_aliases(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
    entrypoint: str,
) -> None:
    """Reject incompatible Python tag names without weakening tagged-union validation."""
    fixture_dir = OPEN_API_DATA_PATH / "discriminator_field_aliases"
    message = (
        "Discriminator 'petType' resolves to different field names 'cat_kind' and 'dog_kind'; "
        "use the same alias for all variants."
    )
    if entrypoint == "cli":
        run_main_with_args(
            [
                "--input",
                str(fixture_dir / "direct.json"),
                "--input-file-type",
                "openapi",
                "--aliases",
                str(fixture_dir / "different_aliases.json"),
                "--output",
                str(output_file),
            ],
            expected_exit=Exit.ERROR,
        )
        assert_error_message(capsys, message)
    else:
        with pytest.raises(Error, match=re.escape(message)):
            generate(
                fixture_dir / "direct.json",
                input_file_type=InputFileType.OpenAPI,
                aliases=json.loads((fixture_dir / "different_aliases.json").read_text()),
                output=output_file,
            )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("tagged_unions", [False, True], ids=["fields", "tagged-unions"])
def test_discriminator_field_aliases_msgspec(output_file: Path, entrypoint: str, tagged_unions: bool) -> None:
    """Keep msgspec's existing wire-field handling independent of Pydantic tag names."""
    fixture_dir = OPEN_API_DATA_PATH / "discriminator_field_aliases"
    aliases_path = fixture_dir / "different_aliases.json"
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        if entrypoint == "cli":
            run_main_and_assert(
                input_path=fixture_dir / "direct.json",
                output_path=output_file,
                input_file_type="openapi",
                extra_args=[
                    "--aliases",
                    str(aliases_path),
                    "--disable-timestamp",
                    "--output-model-type",
                    "msgspec.Struct",
                    *(["--use-msgspec-tagged-unions"] if tagged_unions else []),
                ],
                force_exec_validation=True,
            )
        else:
            run_generate_file_and_assert(
                input_path=fixture_dir / "direct.json",
                output_path=output_file,
                input_file_type=InputFileType.OpenAPI,
                aliases=json.loads(aliases_path.read_text()),
                disable_timestamp=True,
                output_model_type=DataModelType.MsgspecStruct,
                use_msgspec_tagged_unions=tagged_unions,
            )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
    )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("case", ["local", "external", "relative", "url", "scoped", "bare", "empty", "many_ordinary"])
def test_external_discriminator_base(output_file: Path, entrypoint: str, case: str) -> None:
    """Keep discriminator definitions, mappings and tag payloads in their source document."""
    fixture_dir = OPEN_API_DATA_PATH / "external_discriminator_base"
    if entrypoint == "cli":
        args = ["--disable-timestamp"]
        if case in {"bare", "empty"}:
            args.append("--allow-remote-refs")
        if case == "url":
            args.extend(["--http-local-ref-path", str(fixture_dir / "mirror")])
        run_main_and_assert(
            input_path=fixture_dir / f"{case}.json",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=args,
            force_exec_validation=True,
        )
    else:
        options = {"http_local_ref_path": fixture_dir / "mirror"} if case == "url" else {}
        if case in {"bare", "empty"}:
            options["allow_remote_refs"] = True
        run_generate_file_and_assert(
            input_path=fixture_dir / f"{case}.json",
            output_path=output_file,
            input_file_type=InputFileType.OpenAPI,
            disable_timestamp=True,
            **options,
        )
    for tag, inherited_detail, mapped_detail in [("cat", "meow", "purr"), ("dog", "bark", "woof")]:
        inherited = {"kind": tag, inherited_detail: "yes"}
        mapped = {"species": tag, mapped_detail: 7}
        if case == "scoped":
            payload = {"local": inherited, "left": inherited, "right": mapped}
            invalid = {**payload, "right": {"species": "bird"}}
            attribute = "right"
        else:
            payload = {
                "item": {"kind": tag}
                if case == "empty"
                else inherited
                if case in {"local", "external", "many_ordinary"}
                else mapped
            }
            tag_property = "species" if case in {"relative", "url", "bare"} else "kind"
            invalid = {"item": {tag_property: [] if case == "empty" else "bird"}}
            attribute = "item"
        assert_generated_model_json_validation(
            output_file,
            module_name=f"generated_external_discriminator_{case}_{tag}",
            model_name="Wrapper",
            valid_json=json.dumps(payload),
            invalid_json=json.dumps(invalid),
            expected_error_type="string_type" if case == "empty" else "union_tag_invalid",
            expected_attribute_path=(attribute, "species" if case in {"relative", "url", "bare", "scoped"} else "kind"),
            expected_attribute_value=tag,
        )
        with _generated_model(output_file, f"generated_external_discriminator_dump_{case}_{tag}", "Wrapper") as model:
            assert_output(
                json.dumps(model.model_validate(payload).model_dump(by_alias=True, exclude_none=True), sort_keys=True)
                + "\n",
                name=tag,
            )
    if case == "many_ordinary":
        with _generated_model(output_file, "generated_discriminator_ordinary_refs", "Controls") as model:
            payload = {"field0": {"value": "first"}, "field99": {"value": "last"}}
            assert_output(
                json.dumps(model.model_validate(payload).model_dump(exclude_none=True), sort_keys=True) + "\n",
                name="ordinary",
            )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("formatters", [[Formatter.BLACK, Formatter.ISORT], [Formatter.BUILTIN]])
def test_external_discriminator_multiple_inputs(
    output_dir: Path,
    entrypoint: str,
    formatters: list[Formatter],
) -> None:
    """Do not recollect or lose metadata when a referenced document is also an input."""
    fixture_dir = OPEN_API_DATA_PATH / "external_discriminator_base" / "multiple"
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=fixture_dir,
            output_path=output_dir,
            input_file_type="openapi",
            extra_args=["--disable-timestamp", "--formatters", *(formatter.value for formatter in formatters)],
            runtime_validation_module="a",
            runtime_validation_model_name="Wrapper",
            runtime_validation_data={"item": {"kind": "cat", "meow": "yes"}},
        )
    else:
        generate(
            fixture_dir,
            input_file_type=InputFileType.OpenAPI,
            output=output_dir,
            disable_timestamp=True,
            formatters=formatters,
        )
        assert_directory_content(output_dir)
    with _generated_package_module(output_dir, "a") as module:
        for tag, detail in [("cat", "meow"), ("dog", "bark")]:
            payload = {"item": {"kind": tag, detail: "yes"}}
            assert_output(
                json.dumps(module.Wrapper.model_validate(payload).model_dump(exclude_none=True), sort_keys=True) + "\n",
                name=tag,
            )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("case", ["child_first", "parent_first"])
def test_external_discriminator_parent_load_order(output_file: Path, entrypoint: str, case: str) -> None:
    """Keep external child fields when their discriminator parent is loaded later."""
    source = OPEN_API_DATA_PATH / "external_discriminator_base" / f"{case}.json"
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=source,
            output_path=output_file,
            input_file_type="openapi",
            extra_args=["--disable-timestamp"],
        )
    else:
        run_generate_file_and_assert(
            input_path=source,
            output_path=output_file,
            input_file_type=InputFileType.OpenAPI,
            disable_timestamp=True,
        )
    payloads = json.loads((DATA_PATH / "payloads/external_discriminator_pending.json").read_text())
    for model_file in (DATA_PATH / "python/discriminator_pending/native.py", output_file):
        for tag in ("cat", "dog"):
            assert_generated_model_json_validation(
                model_file,
                module_name="discriminator_pending_validation",
                model_name="Wrapper",
                valid_json=json.dumps(payloads[tag]),
                invalid_json=json.dumps(payloads["unknown"]),
                expected_error_type="union_tag_invalid",
            )
            assert_generated_model_json_validation(
                model_file,
                module_name="discriminator_pending_required",
                model_name="Wrapper",
                valid_json=json.dumps(payloads[tag]),
                invalid_json=json.dumps(payloads["missing"]),
                expected_error_type="missing",
            )
            with _generated_model(model_file, "discriminator_pending_dump", "Wrapper") as model:
                assert_output(
                    json.dumps(model.model_validate(payloads[tag]).model_dump(), sort_keys=True) + "\n", name=tag
                )


def test_external_discriminator_base_distributed(output_file: Path) -> None:
    """Give the subtypes of an external discriminated ``$ref`` branch the allOf members beside its union."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "external_discriminator_base" / "distributed.json",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--distribute-allof-over-unions"],
        force_exec_validation=True,
    )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_numeric_union_preserves_nullable_warning(output_file: Path, entrypoint: str) -> None:
    """Keep strict OpenAPI nullable diagnostics when numeric bounds belong to the field."""
    from datamodel_code_generator.enums import VersionMode

    source = OPEN_API_DATA_PATH / "type_union_nullable.json"
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", DeprecationWarning)
        if entrypoint == "cli":
            run_main_and_assert(
                input_path=source,
                output_path=output_file,
                input_file_type="openapi",
                extra_args=[
                    "--disable-timestamp",
                    "--field-constraints",
                    "--schema-version-mode",
                    "strict",
                    "--formatters",
                    "builtin",
                ],
            )
        else:
            run_generate_file_and_assert(
                input_path=source,
                output_path=output_file,
                input_file_type=InputFileType.OpenAPI,
                disable_timestamp=True,
                field_constraints=True,
                schema_version_mode=VersionMode.Strict,
                formatters=[Formatter.BUILTIN],
            )
    assert_warnings_contain(recorded, "nullable keyword is deprecated")


@pytest.mark.parametrize("use_type_alias", [False, True], ids=["api-scope", "use-type-alias"])
@pytest.mark.parametrize(
    ("extra_args"),
    [
        (["--output-model-type", "pydantic_v2.BaseModel"]),
        ["--output-model-type", "pydantic_v2.BaseModel", "--target-python-version", "3.12"],
        (["--output-model-type", "pydantic_v2.BaseModel", "--reuse-model"]),
        ["--output-model-type", "pydantic_v2.BaseModel", "--reuse-model", "--collapse-reuse-models"],
        (["--output-model-type", "pydantic_v2.BaseModel", "--enable-faux-immutability"]),
        (["--output-model-type", "pydantic_v2.BaseModel", "--collapse-root-models"]),
        ["--output-model-type", "pydantic_v2.BaseModel", "--collapse-root-models", "--use-title-as-name"],
        (["--output-model-type", "pydantic_v2.BaseModel", "--use-title-as-name"]),
        (["--output-model-type", "pydantic_v2.BaseModel", "--field-constraints"]),
        ["--output-model-type", "pydantic_v2.BaseModel", "--use-root-model-type-alias"],
        (["--output-model-type", "pydantic_v2.dataclass"]),
        (["--output-model-type", "dataclasses.dataclass"]),
        (["--output-model-type", "typing.TypedDict"]),
        (["--output-model-type", "msgspec.Struct"]),
    ],
)
def test_main_openapi_api_scope_parameter_type_aliases(
    output_file: Path, extra_args: list[str], *, use_type_alias: bool
) -> None:
    """Emit API scope parameter schemas exactly as --use-type-alias emits them."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api_scope_parameter_type_aliases.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "api",
            "--disable-timestamp",
            "--formatters",
            "builtin",
            *(
                extra_args
                if "--target-python-version" in extra_args
                else [*extra_args, "--target-python-version", "3.10"]
            ),
            *(["--use-type-alias"] if use_type_alias else []),
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        [],
        ["--reuse-model", "--reuse-scope", "tree"],
        ["--reuse-model", "--reuse-scope", "tree", "--collapse-reuse-models"],
        ["--collapse-root-models"],
        ["--reuse-model", "--enable-faux-immutability"],
    ],
)
def test_main_openapi_api_scope_parameter_type_aliases_modules(output_dir: Path, extra_args: list[str]) -> None:
    """Keep component root models while parameter schemas and their users follow the type alias form."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api_scope_parameter_type_aliases_mixed.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "api",
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--target-python-version",
            "3.10",
            *extra_args,
        ],
        runtime_validation_module="items",
        runtime_validation_model_name="Item",
        runtime_validation_data={"code": "ab", "alias": "abcd"},
    )


@pytest.mark.parametrize(
    ("extra_args"),
    [
        ([]),
        (["--snake-case-field"]),
        (["--capitalise-enum-members"]),
        (["--class-name-prefix", "Api", "--class-name-suffix", "Model"]),
    ],
)
def test_main_openapi_api_scope_path_names(output_file: Path, extra_args: list[str]) -> None:
    """Name API scope models after the route without the Field prefix its separators used to produce."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api_scope_path_names.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "schemas",
            "api",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--disable-timestamp",
            "--formatters",
            "builtin",
            *extra_args,
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize("schema_version", ["3.0", "3.1"])
def test_main_openapi_api_scope_ref_siblings(output_file: Path, schema_version: str) -> None:
    """Use a reference with only annotation or extension siblings as its model, as a property does."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api_scope_ref_siblings.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "schemas",
            "api",
            "--schema-version",
            schema_version,
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_api_scope_external_boolean_schema(output_file: Path) -> None:
    """Locate a boolean schema of another document's components at its place in that document."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "api_scope_external_boolean_schema" / "openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "schemas",
            "api",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_self_spelled_external_reference(output_file: Path) -> None:
    """Resolve a reference spelled with the `$self` of a loaded document to that document, as the `api` scope does."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "self_spelled_external_ref" / "openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "schemas",
            "paths",
            "parameters",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="generated_self_spelled_external_reference",
        model_name="Pet",
        valid_json='{"page":1}',
        invalid_json='{"page":0}',
        expected_error_type="greater_than_equal",
    )


def test_main_openapi_self_of_json_schema_document_is_not_an_identity(
    output_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Fetch a reference spelled with the `$self` of a loaded JSON Schema document, which only an OpenAPI one names."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "self_of_json_schema_document" / "openapi.yaml",
        output_path=output_file,
        input_file_type="openapi",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        extra_args=["--no-allow-remote-refs"],
        expected_stderr_contains="Fetching remote $ref is disabled: https://schemas.example.com/pets/schema.json",
        output_should_not_exist=True,
    )


def test_main_openapi_api_scope_path_names_custom_class_name_generator(tmp_path: Path) -> None:
    """Hand the custom class name generator the route-derived API scope names."""
    run_generate_file_and_assert(
        input_path=OPEN_API_DATA_PATH / "api_scope_path_names.yaml",
        output_path=tmp_path / "models.py",
        input_file_type=InputFileType.OpenAPI,
        openapi_scopes=[OpenAPIScope.Schemas, OpenAPIScope.Api],
        output_model_type=DataModelType.PydanticV2BaseModel,
        disable_timestamp=True,
        formatters=[Formatter.BUILTIN],
        custom_class_name_generator=lambda name: f"Generated{name}",
    )


API_SCOPE_WITHOUT_MODELS_PATH = OPEN_API_DATA_PATH / "api_scope_without_models.yaml"


@pytest.mark.parametrize(
    ("output_name", "existing_file", "extra_args", "expected_exit"),
    [
        pytest.param("models.py", None, [], Exit.OK, id="file-text"),
        pytest.param("models.py", None, ["--output-format", "json"], Exit.OK, id="file-json"),
        pytest.param("models", None, ["--output-format", "json"], Exit.OK, id="directory-json"),
        pytest.param(None, None, ["--output-format", "json"], Exit.OK, id="stdout-json"),
        pytest.param("models.py", "models.py", ["--output-format", "json"], Exit.OK, id="existing-file-json"),
        pytest.param("models.py", None, ["--check"], Exit.OK, id="check-file-text"),
        pytest.param("models.py", None, ["--check", "--output-format", "json"], Exit.OK, id="check-file-json"),
        pytest.param("models", None, ["--check"], Exit.OK, id="check-directory-text"),
        pytest.param("models.py", "models.py", ["--check"], Exit.DIFF, id="check-existing-file-text"),
        pytest.param(
            "models.py", "models.py", ["--check", "--output-format", "json"], Exit.DIFF, id="check-existing-file-json"
        ),
        pytest.param("models", "models", ["--check"], Exit.DIFF, id="check-existing-directory-text"),
        pytest.param("models", "models/__init__.py", ["--check"], Exit.DIFF, id="check-existing-package-text"),
        pytest.param(
            "models.py",
            None,
            ["--diff-against", str(API_SCOPE_WITHOUT_MODELS_PATH)],
            Exit.OK,
            id="diff-against-file-text",
        ),
        pytest.param(
            "models.py",
            None,
            ["--diff-against", str(API_SCOPE_WITHOUT_MODELS_PATH), "--output-format", "json"],
            Exit.OK,
            id="diff-against-file-json",
        ),
        pytest.param(
            "models",
            None,
            ["--diff-against", str(API_SCOPE_WITHOUT_MODELS_PATH)],
            Exit.OK,
            id="diff-against-directory-text",
        ),
        pytest.param(
            "models.py",
            None,
            ["--diff-against", str(OPEN_API_DATA_PATH / "api_scope_parameter_type_aliases.yaml")],
            Exit.DIFF,
            id="diff-against-removed-text",
        ),
    ],
)
def test_main_openapi_api_scope_without_models(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    output_name: str | None,
    existing_file: str | None,
    extra_args: list[str],
    expected_exit: Exit,
) -> None:
    """Report an API scope run without models alike for text and JSON, files and directories."""
    output_path = tmp_path / (output_name or "models.py")
    checked_path = tmp_path / (existing_file or output_path.name)
    if existing_file:
        checked_path.parent.mkdir(exist_ok=True)
        checked_path.write_text("outdated\n", encoding="utf-8")
    run_main_with_args(
        [
            "--input",
            str(API_SCOPE_WITHOUT_MODELS_PATH),
            "--input-file-type",
            "openapi",
            "--openapi-scopes",
            "api",
            *(["--output", str(output_path)] if output_name else []),
            *extra_args,
        ],
        expected_exit=expected_exit,
    )
    captured = capsys.readouterr()
    assert_output(captured.out.replace(output_path.as_posix(), "<OUTPUT>"), name="stdout")
    assert_output(captured.err, name="stderr")
    assert_output(checked_path.read_text(encoding="utf-8") if checked_path.is_file() else "", name="output")


@pytest.mark.parametrize(
    ("existing_output", "extra_args", "expected_exit"),
    [
        pytest.param(False, ["--output-format", "json"], Exit.OK, id="json"),
        pytest.param(False, ["--check"], Exit.OK, id="check-text"),
        pytest.param(False, ["--check", "--output-format", "json"], Exit.OK, id="check-json"),
        pytest.param(True, ["--check"], Exit.DIFF, id="check-existing-text"),
        pytest.param(True, ["--check", "--output-format", "json"], Exit.DIFF, id="check-existing-json"),
    ],
)
def test_main_openapi_api_scope_without_models_jobs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    *,
    existing_output: bool,
    extra_args: list[str],
    expected_exit: Exit,
) -> None:
    """Report batch jobs without models like the single runs for their file and directory outputs."""
    shutil.copyfile(API_SCOPE_WITHOUT_MODELS_PATH, tmp_path / API_SCOPE_WITHOUT_MODELS_PATH.name)
    shutil.copyfile(DATA_PATH / "config" / "pyproject_api_scope_without_models_jobs.toml", tmp_path / "pyproject.toml")
    if existing_output:
        (tmp_path / "models.py").write_text("outdated\n", encoding="utf-8")
    with chdir(tmp_path):
        run_main_with_args(["--all-jobs", *extra_args], expected_exit=expected_exit)
    captured = capsys.readouterr()
    assert_output(captured.out.replace(tmp_path.resolve().as_posix(), "<ROOT>"), name="stdout")
    assert_output(captured.err, name="stderr")


def test_main_openapi_ignored_content_type_header_refs(output_file: Path) -> None:
    """Ignore ``Content-Type`` response and encoding headers without resolving their ``$ref``.

    Up to 0.86.0 the header was resolved before it was ignored, so a reference that names a missing file or only
    itself failed generation for a header the output never uses.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "ignored_content_type_header_refs.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "schemas", "api", "--formatters", "builtin"],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("input_name", "extra_args"),
    [
        pytest.param("variant.yaml", ["--read-only-write-only-model-type", "all"], id="variant"),
        pytest.param("renamed.yaml", ["--naming-strategy", "primary-first"], id="renamed"),
        pytest.param("dotted.yaml", ["--read-only-write-only-model-type", "request-response"], id="dotted"),
        pytest.param("base_class.yaml", [], id="base_class"),
    ],
)
def test_main_openapi_typed_dict_extra_items_final_name(
    output_file: Path, input_name: str, extra_args: list[str]
) -> None:
    """Name the final class of a referenced model in TypedDict ``extra_items``.

    Up to 0.86.0 ``extra_items`` kept the name the class had when the schema was parsed, so a class renamed later (a
    variant suffix taken, a name collision, a dotted name) was named wrongly or not at all. A base class keeps no
    ``extra_items``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "typed_dict_extra_items_final_name" / input_name,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "typing.TypedDict", "--formatters", "builtin", *extra_args],
        force_exec_validation=True,
    )


@needs("typed-dict-validation")
def test_main_openapi_typed_dict_extra_items_modules(output_dir: Path) -> None:
    """Import the class of another module that TypedDict ``extra_items`` names, as field types import it.

    Up to 0.86.0 ``extra_items`` wrote the bare class name in modular output: a class of another module was undefined
    in ``__init__.py`` and ``a.py``, and ``a.Foo`` named the class of the same name in its own module (``a.Bar``)
    rather than ``b.Bar``. Pydantic reads ``extra_items`` in the namespace it is given, so each adapter is rebuilt in
    the namespace of the class's module.
    """
    input_path = OPEN_API_DATA_PATH / "typed_dict_extra_items_final_name" / "modules.yaml"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--output-model-type", "typing.TypedDict", "--formatters", "builtin", "--disable-timestamp"],
        force_exec_validation=True,
    )
    document = yaml.safe_load(input_path.read_text(encoding="utf-8"))
    payloads = json.loads((DATA_PATH / "payloads" / "typed_dict_extra_items_modules.json").read_text())
    with _generated_package_module(output_dir, "a") as module_a:
        modules = {"": importlib.import_module(output_dir.name), "a": module_a}

        def verdict(name: str, kind: str, payload: object) -> str:
            validator = Draft202012Validator({**document, "$ref": f"#/components/schemas/{name}"})
            if kind == "valid":
                validator.validate(payload)
            else:
                with pytest.raises(SchemaValidationError):
                    validator.validate(payload)
            module_path, _, class_name = name.rpartition(".")
            adapter = pydantic.TypeAdapter(getattr(module := modules[module_path], class_name))
            adapter.rebuild(force=True, _types_namespace=vars(module))
            try:
                adapter.validate_json(json.dumps(payload))
            except pydantic.ValidationError:
                return "rejected"
            return "accepted"

        verdicts = "".join(
            f"{name} {kind} {json.dumps(payload)}: {verdict(name, kind, payload)}\n"
            for name, cases in payloads.items()
            for kind, documents in cases.items()
            for payload in documents
        )
    assert_output(verdicts, name="payloads")


TYPED_DICT_FUNCTIONAL_FORWARD_REFERENCES_PATH = OPEN_API_DATA_PATH / "typed_dict_functional_forward_references"


@pytest.mark.parametrize(
    ("input_name", "extra_args"),
    [
        pytest.param("self_reference", [], id="self-reference"),
        pytest.param("self_reference", ["--disable-future-imports"], id="self-reference-no-future-imports"),
        pytest.param("self_reference", ["--target-python-version", "3.14"], id="self-reference-native-deferred"),
        pytest.param("mutual_references", [], id="mutual-references"),
        pytest.param("inherited_fields", [], id="inherited-fields"),
        pytest.param("type_aliases", ["--use-type-alias"], id="type-alias"),
        pytest.param("type_aliases", ["--use-type-alias-type"], id="type-alias-type"),
        pytest.param(
            "type_aliases",
            ["--use-type-alias-type", "--target-python-version", "3.12"],
            id="type-statement",
        ),
    ],
)
def test_main_openapi_typed_dict_functional_forward_references(
    output_file: Path, input_name: str, extra_args: list[str]
) -> None:
    """Quote the model names that the dict literal of a functional TypedDict refers to before they are defined.

    A TypedDict with a key that is not a Python identifier is written ``Name = TypedDict('Name', {...})``, whose dict
    literal runs when the module is imported, so ``from __future__ import annotations`` and native deferred
    annotations do not defer it. Up to 0.86.0 it named itself, and the models the module defines later, unquoted, and
    importing the module raised ``NameError``. Now they are strings, as without deferred annotations, also for a type
    alias or ``type`` statement defined later. A model defined before stays a name, and a class-form TypedDict stays
    unquoted under deferred annotations.
    """
    run_main_and_assert(
        input_path=TYPED_DICT_FUNCTIONAL_FORWARD_REFERENCES_PATH / f"{input_name}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "typing.TypedDict", "--formatters", "builtin", *extra_args],
        force_exec_validation=True,
    )


@needs("typed-dict-validation")
@pytest.mark.parametrize(
    ("input_name", "extra_args"),
    [
        pytest.param("self_reference", [], id="self_reference"),
        pytest.param("mutual_references", [], id="mutual_references"),
        pytest.param("inherited_fields", [], id="inherited_fields"),
        pytest.param("type_aliases", ["--use-type-alias-type"], id="type_alias_type"),
        pytest.param("type_aliases", ["--use-type-alias-type", "--target-python-version", "3.12"], id="type_statement"),
    ],
)
def test_main_openapi_typed_dict_functional_forward_references_payloads(
    output_file: Path, input_name: str, extra_args: list[str]
) -> None:
    """Decode the payloads that the schema accepts and rejects through the functional TypedDicts that quote names."""
    input_path = TYPED_DICT_FUNCTIONAL_FORWARD_REFERENCES_PATH / f"{input_name}.yaml"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "typing.TypedDict", "--formatters", "builtin", *extra_args],
        skip_code_validation=True,
    )
    document = yaml.safe_load(input_path.read_text(encoding="utf-8"))
    payloads = json.loads((DATA_PATH / "payloads" / "typed_dict_functional_forward_references.json").read_text())
    verdicts = []
    for model_name, cases in payloads[input_name].items():
        validator = Draft202012Validator({**document, "$ref": f"#/components/schemas/{model_name}"})
        with _generated_model(output_file, f"{input_name}_payloads", model_name) as model:
            validate_json = _model_json_validator(model)
            for kind, payload in ((kind, payload) for kind, documents in cases.items() for payload in documents):
                if kind == "valid":
                    validator.validate(payload)
                else:
                    with pytest.raises(SchemaValidationError):
                        validator.validate(payload)
                try:
                    validate_json(json.dumps(payload))
                except pydantic.ValidationError:
                    verdict = "rejected"
                else:
                    verdict = "accepted"
                verdicts.append(f"{model_name} {kind} {json.dumps(payload)}: {verdict}\n")
    assert_output("".join(verdicts), name="payloads")


@pytest.mark.cli_doc(
    options=["--read-nullable-beside-type-list"],
    option_description="""Write the null that `nullable: true` declares beside a `type` list into the root model.

A schema whose `type` list holds an object and another type is generated as a model of its properties and a root
model of the union of the types. Under `--strict-nullable` or `--use-missing-sentinel` its fields write the null their
schema declares, and so does that root model for a `type` list holding `"null"`. Without the option the root model
ignores `nullable: true` and rejects null, as in 0.86.0; with `--read-nullable-beside-type-list` it admits None as the
`type` list holding `"null"` does.""",
    input_schema="openapi/schema_intersection/null_multiple_types_oas30.yaml",
    cli_args=["--use-missing-sentinel", "--read-nullable-beside-type-list"],
    golden_output=(
        "main/schema_intersection_shapes/"
        "schema_intersection_shape_output[null_multiple_types_oas30-pydantic_v2.BaseModel-use-missing-sentinel].py"
    ),
    comparison_output="main/openapi/main_openapi/read_nullable_beside_type_list[without-option].py",
)
@EXPERIMENTAL_MISSING_IMPORT_WARNING
@pytest.mark.parametrize(
    "extra_args",
    [pytest.param(["--read-nullable-beside-type-list"], id="with-option"), pytest.param([], id="without-option")],
)
def test_main_openapi_read_nullable_beside_type_list(output_file: Path, extra_args: list[str]) -> None:
    """Write the null that ``nullable: true`` declares beside a ``type`` list into its root model with the option.

    Without --read-nullable-beside-type-list the root model ``U1`` of ``type: [object, string]`` with ``nullable: true``
    is ``U | str | MISSING`` under --use-missing-sentinel, as in 0.86.0; with it ``U | str | None | MISSING``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "schema_intersection" / "null_multiple_types_oas30.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *extra_args,
            "--use-missing-sentinel",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "output_model",
    [DataModelType.PydanticV2BaseModel.value, DataModelType.TypingTypedDict.value, DataModelType.MsgspecStruct.value],
)
def test_main_openapi_reference_to_component_without_model(output_model: str, output_file: Path) -> None:
    """Type a reference to a component that gets no model by the component's target.

    A component written as a ``$ref`` to a recursive schema with constraint siblings gets no model of its own; up to
    0.86.0 a reference to it failed with "A Parser can not resolve classes". The reference is now typed by the target,
    as such a ``$ref`` is at a field, through such components in turn; a component nothing references still gets no
    model, and one in another document keeps its model.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "ref_siblings_recursive_target" / "schema.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", output_model, "--disable-timestamp", "--formatters", "builtin"],
        force_exec_validation=True,
    )
    if output_model == DataModelType.PydanticV2BaseModel.value:
        assert_generated_model_json_validation(
            output_file,
            module_name="reference_to_component_without_model",
            model_name="Holder",
            valid_json=json.dumps({
                "tree": {"children": [{"children": []}]},
                "grove": {},
                "byName": {"a": {"children": []}},
                "shrub": {"twigs": [{}]},
            }),
            invalid_json=json.dumps({"tree": {"children": [1]}}),
            expected_error_type="model_type",
        )


@pytest.mark.parametrize(
    "output_model",
    [DataModelType.PydanticV2BaseModel.value, DataModelType.TypingTypedDict.value, DataModelType.MsgspecStruct.value],
)
def test_main_openapi_reference_to_component_without_model_mapped(output_model: str, output_file: Path) -> None:
    """Type a reference to a component that gets no model by the import of its target in a mapped document.

    The component is a ``$ref`` with constraint siblings to a schema of a document that ``--external-ref-mapping``
    maps to a package; a reference to it is typed by the import, as such a ``$ref`` is at a field, also as a dict key
    (``propertyNames``) and in TypedDict ``extra_items``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "ref_siblings_recursive_target" / "mapped.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model,
            "--external-ref-mapping",
            "shrubs.yaml=shared.models",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )


@pytest.mark.cli_doc(
    options=["--openapi-as-definitions"],
    option_description="""Give a `$ref` component with sibling keywords to a recursive schema its own model.

A component such as `Tree: {$ref: '#/components/schemas/Node', minProperties: 1}`, where `Node` leads back to `Tree`
or to itself, cannot merge its sibling keywords into `Node`. Without the option it gets no model, as in 0.86.0, and a
reference to it is typed by `Node`; with `--openapi-as-definitions ref-components` it gets the root model
`Tree(RootModel[Node])` that the same schema gets as a `$defs` entry, references to it name `Tree`, and a component
nothing references is generated too. Such a component in another document gets that model with or without the
option.""",
    input_schema="openapi/ref_siblings_recursive_target/schema.yaml",
    cli_args=["--openapi-as-definitions", "ref-components"],
    golden_output="main/openapi/main_openapi/ref_components_as_definitions[with-option].py",
    comparison_output="main/openapi/main_openapi/reference_to_component_without_model[pydantic_v2.BaseModel].py",
)
@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param(["--openapi-as-definitions", "ref-components"], id="with-option"),
        pytest.param([], id="without-option"),
    ],
)
def test_main_openapi_ref_components_as_definitions(output_file: Path, extra_args: list[str]) -> None:
    """Give a component written as a ``$ref`` to a recursive schema with sibling keywords its own model.

    Without --openapi-as-definitions ref-components ``Tree``, ``Grove`` and ``Forest`` get no model, as in 0.86.0, and
    references to them are typed by ``Node``; with it each gets the root model its ``$defs`` entry would get.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "ref_siblings_recursive_target" / "schema.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *extra_args,
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"ref_components_as_definitions_{len(extra_args)}",
        model_name="Holder",
        valid_json=json.dumps({"tree": {"children": [{"children": []}]}, "grove": {}, "byName": {"a": {}}}),
        invalid_json=json.dumps({"trees": [{"children": [1]}]}),
        expected_error_type="model_type",
    )


def test_main_openapi_collapse_root_models_package_init(output_dir: Path) -> None:
    """Import a model that collapse inlines into a package ``__init__`` from the package above, as a reference does.

    ``pkg/__init__.py`` inlines ``other.Root`` and types the dict key ``other.KindKey`` by its root type, which name
    models of the top-level module ``third``; up to 0.88.0 it wrote ``from . import third``, which does not import
    (#5465).
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "collapse_root_models_package_init.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--collapse-root-models", "--disable-timestamp", "--formatters", "builtin"],
    )


def test_main_openapi_generic_base_class_other_packages(output_dir: Path) -> None:
    """Import the generated base class from the module that writes it, as a base class of another module is imported.

    The base class is written to ``c/d.py``; up to 0.88.0 ``a/b.py`` and ``top.py`` wrote ``from .d import
    BaseModel``, which does not import (#5594).
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "generic_base_class_other_packages.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--use-generic-base-class",
            "--extra-fields",
            "forbid",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )


def test_main_openapi_discriminator_typed_mapping_keys(output_file: Path) -> None:
    """Tag a variant with the value of its tag property's type that a mapping key names.

    A mapping key is text, so ``'1'`` and ``'-2'`` of an integer property name ``1`` and ``-2``, ``'true'`` of a boolean
    ``True``, and ``'0'`` and ``'10'`` of a number ``0`` and ``10``; up to 0.88.0 the variants were tagged
    ``Literal['1']``, which rejected every payload the schema accepts (#5091). The keys ``'0.5'`` and ``'2.5e-1'`` name
    floats, which no ``Literal`` holds, so that union is a plain one. ``ByIntegerAgain`` and ``ByBooleanAgain`` read
    the keys as the ``Literal`` values the first unions wrote, so they agree with them on every tag.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_typed_mapping_keys.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--disable-timestamp", "--formatters", "builtin"],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="discriminator_typed_mapping_keys",
        model_name="Holder",
        valid_json=json.dumps({
            "integer": {"code": -2, "extra": "x"},
            "boolean": {"ok": False, "reason": "r"},
            "whole": {"level": 10.0, "boost": 1},
            "fraction": {"share": 0.25, "note": "n"},
            "integerAgain": {"code": 1},
            "booleanAgain": {"ok": True},
        }),
        invalid_json=json.dumps({"integer": {"code": "1"}}),
        expected_error_type="union_tag_invalid",
        expected_repr=(
            "Holder(integer=ByInteger(root=Two(code=-2, extra='x')), "
            "boolean=ByBoolean(root=No(ok=False, reason='r')), "
            "whole=ByWholeNumber(root=High(level=10, boost=1)), "
            "fraction=ByFraction(root=Quarter(share=0.25, note='n')), "
            "integerAgain=ByIntegerAgain(root=One(code=1)), "
            "booleanAgain=ByBooleanAgain(root=Yes(ok=True)))"
        ),
    )


def test_main_openapi_discriminator_typed_mapping_keys_msgspec(output_file: Path) -> None:
    """Tag msgspec Structs with the integers the mapping keys of an integer or a number property name (#5091).

    msgspec takes no bool or float tag, so the unions whose keys name booleans or floats are left untagged, with the
    warning that msgspec cannot decode them; up to 0.88.0 they were tagged ``tag='true'`` and ``tag='0.5'``, which
    decode only the strings.
    """
    with pytest.warns(
        UserWarning, match=r"msgspec cannot decode the union By(Boolean|BooleanAgain|Fraction):"
    ) as records:
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "discriminator_typed_mapping_keys.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "msgspec.Struct",
                "--use-msgspec-tagged-unions",
                "--disable-timestamp",
                "--formatters",
                "builtin",
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(f"{record.message}\n" for record in records if record.category is UserWarning), name="warnings"
    )


MERGED_VARIANT_TAGS_PAYLOAD: dict[str, dict[str, str]] = {
    "byName": {"kind": "cat"},
    "byKey": {"kind": "Dog"},
    "stock": {"kind": "Pig"},
    "herd": {"kind": "cow"},
    "pet": {"kind": "vulpine"},
    "animal": {"kind": "owl"},
}
"""A document whose variants each union selects by the tag another union gives them."""


@pytest.mark.cli_doc(
    options=["--merge-shared-variant-tags"],
    option_description="""Give a variant that discriminated unions tag differently every tag they give it.

A variant that several discriminated unions list has one tag field. Without the option it keeps the tags of the first
union that tags it, so a union that tags it otherwise, by a mapping key or by the schema name, rejects the documents
that select the variant by a tag it does not keep, and a warning says so. With `--merge-shared-variant-tags` its tag
field is a `Literal` of every tag the unions give it, so each union decodes the documents it selects the variant by; a
union then also accepts the tags the other unions give the variant. A tag that the pattern of the tag field rejects is
left out, as the schema rejects the documents it selects the variant by. A variant keeps the first union's tags where a
union listing it, or nesting a union that lists it, would then read one of its tags on another variant, as crossing
mappings do, and msgspec Structs, which take one tag, are unchanged.""",
    input_schema="openapi/discriminator_merged_variant_tags.yaml",
    cli_args=["--merge-shared-variant-tags"],
    golden_output="main/openapi/main_openapi/merge_shared_variant_tags[pydantic_v2-merged].py",
    comparison_output="main/openapi/main_openapi/merge_shared_variant_tags[pydantic_v2].py",
)
@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", [], id="pydantic_v2"),
        pytest.param("pydantic_v2.BaseModel", ["--merge-shared-variant-tags"], id="pydantic_v2-merged"),
        pytest.param("pydantic_v2.dataclass", ["--merge-shared-variant-tags"], id="pydantic_v2_dataclass-merged"),
    ],
)
def test_main_openapi_merge_shared_variant_tags(
    output_file: Path, output_model_type: str, extra_args: list[str]
) -> None:
    """Merge the tags of a variant that discriminated unions tag differently under ``--merge-shared-variant-tags``.

    ``ByName`` tags ``Cat`` by its name and ``ByKey`` by the mapping key ``cat``; ``Herd`` and ``Stock`` do the same in
    the other order, and ``Pet`` and ``Animal`` map ``Fox`` to ``fox`` and ``vulpine``. Without the option each variant
    keeps the first union's tag and the other union rejects every document that selects it (#5361, #4666); with it
    each variant takes every tag, so every union decodes its documents. ``Forward`` and ``Backward`` map ``a`` and ``b``
    the other way round, so merging would give ``Red`` and ``Blue`` both tags: they keep the first union's, with the
    warning. ``Mixed`` lists a string beside ``Cat``, so it is a plain union and gives ``Cat`` no tag.
    """
    with pytest.warns(
        UserWarning, match=r"is a variant of discriminated unions that map 'kind' to different tags"
    ) as records:
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "discriminator_merged_variant_tags.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                output_model_type,
                *extra_args,
                "--disable-timestamp",
                "--formatters",
                "builtin",
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(f"{record.message}\n" for record in records if record.category is UserWarning), name="warnings"
    )
    if extra_args:
        assert_generated_model_json_validation(
            output_file,
            module_name=f"merge_shared_variant_tags_{output_model_type.replace('.', '_')}",
            model_name="Holder",
            valid_json=json.dumps(MERGED_VARIANT_TAGS_PAYLOAD),
            invalid_json=json.dumps({"byName": {"kind": "vulpine"}}),
            expected_error_type="union_tag_invalid",
        )


def test_main_openapi_merge_shared_variant_tags_msgspec(tmp_path: Path) -> None:
    """Leave msgspec Structs as they are under ``--merge-shared-variant-tags``, as a Struct takes one tag."""
    common = ["--output-model-type", "msgspec.Struct", "--disable-timestamp", "--formatters", "builtin"]
    output_file = tmp_path / "output.py"
    with pytest.warns(UserWarning, match=r"is a variant of discriminated unions that map 'kind' to different tags"):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "discriminator_merged_variant_tags.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=common,
            name="model",
        )
    with pytest.warns(UserWarning, match=r"is a variant of discriminated unions that map 'kind' to different tags"):
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "discriminator_merged_variant_tags.yaml",
            output_path=tmp_path / "merged.py",
            input_file_type="openapi",
            extra_args=[*common, "--merge-shared-variant-tags"],
            name="model",
        )


@pytest.mark.parametrize("output_model_type", ["pydantic_v2.BaseModel", "pydantic_v2.dataclass"])
def test_main_openapi_merge_shared_variant_tags_nested(output_file: Path, output_model_type: str) -> None:
    """Keep a union discriminated that nests a union of variants whose tags ``--merge-shared-variant-tags`` merges.

    ``DogOrBird`` tags ``Dog`` and ``Bird`` by their names and ``ByKey`` by the mapping keys, so each takes both tags.
    ``Outer`` lists ``Cat`` beside ``DogOrBird``, and ``inline`` lists ``Cat`` beside an inline choice of ``Dog`` and
    ``Bird``: both read every tag of a nested variant, which stay distinct, so they stay discriminated as without the
    option.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "discriminator_merged_nested_variant_tags.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--merge-shared-variant-tags",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"merge_shared_variant_tags_nested_{output_model_type.replace('.', '_')}",
        model_name="Holder",
        valid_json=json.dumps({
            "outer": {"kind": "dog", "bark": "woof"},
            "byKey": {"kind": "Bird"},
            "inline": {"kind": "bird", "wing": "left"},
        }),
        invalid_json=json.dumps({"outer": {"kind": "fox"}}),
        expected_error_type="union_tag_invalid",
    )


MERGED_NESTED_CLASH_PAYLOAD = {
    "outer": {"kind": "Cat"},
    "byKey": {"kind": "bird"},
    "inline": {"kind": "Dog"},
    "top": {"kind": "Fox"},
    "herd": {"kind": "hen"},
    "pond": {"kind": "Duck"},
    "coast": {"kind": "Seal"},
    "pinniped": {"kind": "seal"},
    "tank": {"kind": "kit"},
    "stream": {"kind": "Trout"},
}
"""A document of each union of ``discriminator_merged_variant_tags_nested_clash.yaml`` that it selects a variant by."""


@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", [], id="pydantic_v2"),
        pytest.param("pydantic_v2.dataclass", [], id="pydantic_v2_dataclass"),
        pytest.param("pydantic_v2.BaseModel", ["--collapse-root-models"], id="pydantic_v2-collapse_root_models"),
    ],
)
def test_main_openapi_merge_shared_variant_tags_nested_clash(
    output_file: Path, output_model_type: str, extra_args: list[str]
) -> None:
    """Read every union that nests a union listing a shared variant where ``--merge-shared-variant-tags`` merges tags.

    ``ByKey`` maps ``Cat`` to ``Dog``, which ``Outer`` and ``inline`` hold through a nested union beside ``Cat``, so
    ``Dog`` keeps ``Dog``, with the warning, and both stay discriminated as without the option (#6233), while ``Bird``
    takes ``Bird`` and ``bird``. ``Herd`` maps ``Fox`` to ``Cow``, which ``Top`` holds two unions down beside ``Fox``,
    and ``Farm`` maps ``Duck`` to ``Pig``, which ``Pond`` lists beside the nested ``Duck``: ``Cow`` and ``Pig`` keep
    one union's tags, and ``Hen`` and ``Goose`` still take both of theirs. ``Coast`` and ``Tank`` have tags only
    through the unions they nest, and give ``Seal`` and ``Trout`` other tags than ``Pinniped`` and ``Stream`` do, so
    ``Seal`` and ``Trout`` take both.
    """
    with pytest.warns(
        UserWarning, match=r"is a variant of discriminated unions that map 'kind' to different tags"
    ) as records:
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / "discriminator_merged_variant_tags_nested_clash.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                *("--output-model-type", output_model_type, "--merge-shared-variant-tags"),
                *extra_args,
                *("--disable-timestamp", "--formatters", "builtin"),
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(f"{record.message}\n" for record in records if record.category is UserWarning), name="warnings"
    )
    module_name = f"merge_shared_variant_tags_nested_clash_{output_model_type.replace('.', '_')}"
    assert_generated_model_json_validation(
        output_file,
        module_name=module_name,
        model_name="Holder",
        valid_json=json.dumps(MERGED_NESTED_CLASH_PAYLOAD),
        invalid_json=json.dumps({"outer": {"kind": "zzz"}}),
        expected_error_type="union_tag_invalid",
    )
    for property_name in ("inline", "top", "pond", "coast", "tank", "stream"):
        assert_generated_model_json_invalid(
            output_file,
            module_name=module_name,
            model_name="Holder",
            invalid_json=json.dumps({property_name: {"kind": "zzz"}}),
            expected_error_type="union_tag_invalid",
        )


MERGED_VARIANT_TAG_LIMIT_PAYLOADS: dict[str, dict[str, list[dict[str, Any]]]] = {
    "discriminator_merged_variant_tag_limits": {
        "byKey": [{"kind": "cat"}, {"kind": "dog"}],
        "byName": [{"kind": "Cat"}, {"kind": "cat"}],
        "outer": [{"kind": "ant"}, {"kind": "bee", "legs": 6}, {"kind": "wasp"}],
        "other": [{"kind": "bee", "legs": 6}, {"kind": "moth"}],
        "forward": [{"kind": "a"}, {"kind": "c"}],
        "backward": [{"kind": "d"}],
        "maybe": [{"kind": "c"}, {"kind": "d"}],
    },
    "discriminator_merged_collapsed_variant_tags": {
        "cats": [{"kind": "cat"}, {"kind": "Cat"}, {"kind": "dog"}],
        "kitties": [{"kind": "kitty"}, {"kind": "Cat"}, {"kind": "dog"}],
    },
}
"""Documents of each union of the inputs, which the generated ``Holder`` decodes into the variant it records."""


@pytest.mark.parametrize(
    ("name", "extra_args"),
    [
        pytest.param("discriminator_merged_variant_tag_limits", [], id="limits"),
        pytest.param("discriminator_merged_variant_tag_limits", ["--field-constraints"], id="limits-field_constraints"),
        pytest.param(
            "discriminator_merged_collapsed_variant_tags",
            ["--reuse-model", "--collapse-reuse-models"],
            id="collapsed_reuse",
        ),
    ],
)
def test_main_openapi_merge_shared_variant_tags_limits(output_file: Path, name: str, extra_args: list[str]) -> None:
    """Merge under ``--merge-shared-variant-tags`` only the tags each union decodes, as its schema reads them.

    ``Cat`` and ``Dog`` take their tags by the mapping of ``ByKey`` and by their names in ``ByName``, which the pattern
    of their tag fields rejects, so they keep the mapped tags, which the field forms write without the pattern and a
    model builds. ``Other`` maps ``bee`` to ``Ant``, which ``Outer`` lists beside the nested ``Bee`` it maps ``bee`` to,
    so ``Ant`` keeps ``ant`` and ``Outer`` stays discriminated. ``Forward`` and ``Backward`` cross ``a`` and ``b`` but
    map ``Green`` to ``c`` and ``d``, so ``Green`` takes both, also where ``maybe`` lists it beside null. Collapsed
    reuse writes ``Kitties`` with ``Cat`` for the equal ``Kitty``, which it maps to ``kitty``, so ``Cat`` takes ``cat``
    and ``kitty`` and no other tag.
    """
    with warnings.catch_warnings(record=True) as records:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=OPEN_API_DATA_PATH / f"{name}.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                *("--output-model-type", "pydantic_v2.BaseModel", "--merge-shared-variant-tags"),
                *extra_args,
                *("--disable-timestamp", "--formatters", "builtin"),
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(sorted({f"{record.message}\n" for record in records if record.category is UserWarning})),
        name="warnings",
    )
    decoded = []
    with _generated_model(output_file, name, "Holder") as holder:
        validate = _model_json_validator(holder)
        for property_name, documents in MERGED_VARIANT_TAG_LIMIT_PAYLOADS[name].items():
            for document in documents:
                try:
                    value = getattr(validate(json.dumps({property_name: document})), property_name)
                except pydantic.ValidationError:
                    result = "rejected"
                else:
                    while (root := getattr(value, "root", None)) is not None:
                        value = root
                    result = type(value).__name__
                decoded.append(f"{property_name} {json.dumps(document)}: {result}\n")
    assert_output("".join(decoded), name="decoded")


@pytest.mark.cli_doc(
    options=["--skip-path-extension-keys"],
    option_description="""Skip the `x-` keys of `paths` in the `paths` scope, as the `api` scope does.

OpenAPI reads a key of the Paths Object that begins with `x-` as a specification extension, not as a path. The
`paths` scope reads such a key that holds an object as a path, so the operations under `x-internal` get models
(`FieldInternalGetResponse`). With `--skip-path-extension-keys` the `paths` scope skips it, as the `api` scope always
does. A key that holds no object is skipped either way.""",
    input_schema="openapi/paths_extension_keys.yaml",
    cli_args=["--openapi-scopes", "schemas", "paths", "parameters", "--skip-path-extension-keys"],
    golden_output="main/openapi/main_openapi/skip_path_extension_keys[pydantic_v2-skipped].py",
    comparison_output="main/openapi/main_openapi/skip_path_extension_keys[pydantic_v2].py",
    related_options=["--openapi-scopes"],
)
@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", [], id="pydantic_v2"),
        pytest.param("pydantic_v2.BaseModel", ["--skip-path-extension-keys"], id="pydantic_v2-skipped"),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--skip-path-extension-keys", "--no-skip-path-extension-keys"],
            id="pydantic_v2-no-skip",
        ),
        pytest.param("msgspec.Struct", ["--skip-path-extension-keys"], id="msgspec-skipped"),
    ],
)
def test_main_openapi_skip_path_extension_keys(
    output_file: Path, output_model_type: str, extra_args: list[str]
) -> None:
    """Skip the extension key ``x-internal`` of paths under the option, as the api scope does (#5746).

    Without the option its operation gets ``FieldInternalGetParametersQuery`` and ``FieldInternalGetResponse``, as in
    0.89.0; ``/pets`` gets its models either way, and ``x-owner``, which holds no object, none.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "paths_extension_keys.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--openapi-scopes",
            "schemas",
            "paths",
            "parameters",
            *extra_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.cli_doc(
    options=["--use-enum-field-as-literal-in-operations"],
    option_description="""Write an operation body or response enum as a Literal root model as a definition's enum is.

`--enum-field-as-literal`, `--enum-field-as-literal-map` and `x-enum-field-as-literal` write the enum of a definition
as a root model of a `Literal` (`C`), but the enum of a request body or response schema written inline in an
operation stays an `Enum` class (`APostRequest`). With `--use-enum-field-as-literal-in-operations` such an enum reads
the three as a definition's enum does, so `APostRequest` and `APostResponse` are root models of a `Literal`, while
`APostResponse1`, whose `x-enum-field-as-literal` is false, stays an `Enum` class.""",
    input_schema="openapi/operation_enums_as_literal.yaml",
    cli_args=[
        *("--openapi-scopes", "schemas", "paths", "--enum-field-as-literal", "all"),
        "--use-enum-field-as-literal-in-operations",
    ],
    golden_output="main/openapi/main_openapi/use_enum_field_as_literal_in_operations[pydantic_v2-literal].py",
    comparison_output="main/openapi/main_openapi/use_enum_field_as_literal_in_operations[pydantic_v2].py",
    related_options=["--enum-field-as-literal", "--enum-field-as-literal-map"],
)
@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", ["--enum-field-as-literal", "all"], id="pydantic_v2"),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--enum-field-as-literal", "all", "--use-enum-field-as-literal-in-operations"],
            id="pydantic_v2-literal",
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            [
                *("--enum-field-as-literal", "all"),
                *("--use-enum-field-as-literal-in-operations", "--no-use-enum-field-as-literal-in-operations"),
            ],
            id="pydantic_v2-no-literal",
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            [
                *("--enum-field-as-literal-map", '{"APostResponse": "literal"}'),
                "--use-enum-field-as-literal-in-operations",
            ],
            id="pydantic_v2-map",
        ),
        pytest.param(
            "msgspec.Struct",
            ["--enum-field-as-literal", "all", "--use-enum-field-as-literal-in-operations"],
            id="msgspec-literal",
        ),
    ],
)
def test_main_openapi_use_enum_field_as_literal_in_operations(
    output_file: Path, output_model_type: str, extra_args: list[str]
) -> None:
    """Write the enum of a body or response as a Literal root model under the option, as a definition's (#5478).

    Without the option ``APostRequest`` and ``APostResponse`` stay Enum classes under ``--enum-field-as-literal all``,
    as in 0.90.0; ``APostResponse1``, whose ``x-enum-field-as-literal`` is false, stays one either way.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "operation_enums_as_literal.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *("--output-model-type", output_model_type, "--openapi-scopes", "schemas", "paths"),
            *extra_args,
            *("--disable-timestamp", "--formatters", "builtin"),
        ],
        force_exec_validation=True,
    )


@pytest.mark.cli_doc(
    options=["--dedupe-numbered-request-response-variants"],
    option_description="""Deduplicate a Request or Response variant of a numbered model like the model.

An inline object that renders as a component gets a numbered name (`Page1`) and merges into the component (`Page`),
but its read/write variants keep names of their own (`Page1Request`, `Page1Response`): under
`--read-only-write-only-model-type request-response` the fields of `HolderRequest` and `HolderResponse` name them, and
under `all` an unused `Page1Request` is written. With `--dedupe-numbered-request-response-variants` such a variant is
deduplicated by the variant name of the name its model was numbered from, so it merges into `PageRequest` or
`PageResponse` where it renders the same.""",
    input_schema="openapi/read_only_numbered_variants.yaml",
    cli_args=["--read-only-write-only-model-type", "request-response", "--dedupe-numbered-request-response-variants"],
    golden_output=(
        "main/openapi/main_openapi/"
        "dedupe_numbered_request_response_variants[request-response-deduped-read_only_numbered_variants].py"
    ),
    comparison_output=(
        "main/openapi/main_openapi/"
        "dedupe_numbered_request_response_variants[request-response-no-dedupe-read_only_numbered_variants].py"
    ),
    related_options=["--read-only-write-only-model-type", "--dedupe-request-response-variants"],
)
@pytest.mark.parametrize("input_name", ["read_only_numbered_variants", "read_only_numbered_variants_by_direction"])
@pytest.mark.parametrize(
    ("output_model_type", "mode", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", "request-response", [], id="request-response"),
        pytest.param(
            "pydantic_v2.BaseModel",
            "request-response",
            ["--dedupe-numbered-request-response-variants"],
            id="request-response-deduped",
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            "request-response",
            ["--dedupe-numbered-request-response-variants", "--no-dedupe-numbered-request-response-variants"],
            id="request-response-no-dedupe",
        ),
        pytest.param("pydantic_v2.BaseModel", "all", [], id="all"),
        pytest.param("pydantic_v2.BaseModel", "all", ["--dedupe-numbered-request-response-variants"], id="all-deduped"),
        pytest.param(
            "pydantic_v2.BaseModel",
            "all",
            ["--dedupe-numbered-request-response-variants", "--reuse-model"],
            id="all-deduped-reuse-model",
        ),
        pytest.param(
            "msgspec.Struct",
            "request-response",
            ["--dedupe-numbered-request-response-variants"],
            id="msgspec-request-response-deduped",
        ),
    ],
)
def test_main_openapi_dedupe_numbered_request_response_variants(
    output_file: Path, input_name: str, output_model_type: str, mode: str, extra_args: list[str]
) -> None:
    """Merge the read/write variants of a numbered inline copy into those of the model it was numbered from (#6370).

    Without the option ``Page1Request`` and ``Page1Response`` stay, as in 0.90.0. In the second input the component
    is the numbered copy (``Holder`` comes first), and only the variants that render the same merge: ``OtherRequest``
    names ``PageRequest``, while ``Page2Response``, whose ``cursor`` is an integer, stays.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{input_name}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            *("--output-model-type", output_model_type, "--read-only-write-only-model-type", mode),
            *extra_args,
            *("--disable-timestamp", "--formatters", "builtin"),
        ],
        force_exec_validation=True,
    )


@pytest.mark.cli_doc(
    options=["--keep-first-character-of-path-keys"],
    option_description="""Strip only a leading slash from a paths key when naming its operation models.

The models of an operation are named after its path, without the leading `/`. A paths key that does not start with
`/`, which OpenAPI does not allow but which is read, loses its first character instead: `pets` gives `EtsGetResponse`.
With `--keep-first-character-of-path-keys` only a leading slash is stripped, as for webhook names and the `api` scope:
`pets` gives `PetsGetResponse`. Keys that start with `/` are named as before.""",
    input_schema="openapi/paths_key_without_leading_slash.yaml",
    cli_args=["--openapi-scopes", "schemas", "paths", "parameters", "--keep-first-character-of-path-keys"],
    golden_output="main/openapi/main_openapi/keep_first_character_of_path_keys[pydantic_v2-kept].py",
    comparison_output="main/openapi/main_openapi/keep_first_character_of_path_keys[pydantic_v2].py",
    related_options=["--openapi-scopes"],
)
@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", [], id="pydantic_v2"),
        pytest.param("pydantic_v2.BaseModel", ["--keep-first-character-of-path-keys"], id="pydantic_v2-kept"),
        pytest.param("typing.TypedDict", ["--keep-first-character-of-path-keys"], id="typed_dict-kept"),
    ],
)
def test_main_openapi_keep_first_character_of_path_keys(
    output_file: Path, output_model_type: str, extra_args: list[str]
) -> None:
    """Name the operation models of a paths key without a leading slash after the whole key (#5539).

    ``pets`` gives ``EtsGetParametersQuery`` and ``EtsGetResponse`` without the option and ``PetsGetParametersQuery``
    and ``PetsGetResponse`` with it; ``/stores`` gives ``StoresGetResponse`` either way.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "paths_key_without_leading_slash.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--openapi-scopes",
            "schemas",
            "paths",
            "parameters",
            *extra_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    if output_model_type == "pydantic_v2.BaseModel" and extra_args:
        assert_generated_model_json_validation(
            output_file,
            module_name="keep_first_character_of_path_keys",
            model_name="PetsGetResponse",
            valid_json=json.dumps({"a": "x"}),
            invalid_json=json.dumps({"a": 1}),
            expected_error_type="string_type",
        )


@pytest.mark.cli_doc(
    options=["--singularize-last-word-of-item-names"],
    option_description="""Name the item model of an array by singularizing only the last word of its name.

The item model of an array property is named by singularizing the property name. Without the option the whole name
is singularized as one word, which goes wrong for some endings: `actions_caches` gives `ActionsCach` and
`payment_status` gives `PaymentStatu`. With `--singularize-last-word-of-item-names` only the last word is
singularized, `ActionsCache`, and a last word without a singular takes the `Item` suffix, `PaymentStatusItem`.""",
    input_schema="openapi/singularize_last_word_of_item_names.yaml",
    cli_args=["--singularize-last-word-of-item-names"],
    golden_output="main/openapi/main_openapi/singularize_last_word_of_item_names[pydantic_v2-last-word].py",
    comparison_output="main/openapi/main_openapi/singularize_last_word_of_item_names[pydantic_v2].py",
    related_options=["--disable-appending-item-suffix"],
)
@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", [], id="pydantic_v2"),
        pytest.param("pydantic_v2.BaseModel", ["--singularize-last-word-of-item-names"], id="pydantic_v2-last-word"),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--singularize-last-word-of-item-names", "--naming-strategy", "full-path"],
            id="pydantic_v2-last-word-full-path",
        ),
        pytest.param("msgspec.Struct", ["--singularize-last-word-of-item-names"], id="msgspec-last-word"),
    ],
)
def test_main_openapi_singularize_last_word_of_item_names(
    output_file: Path, output_model_type: str, extra_args: list[str]
) -> None:
    """Singularize only the last word of an item model's name under ``--singularize-last-word-of-item-names`` (#4824).

    ``actions_caches`` and ``payment_status`` give ``ActionsCach`` and ``PaymentStatu`` without the option and
    ``ActionsCache`` and ``PaymentStatusItem`` with it; ``shipping_addresses`` gives ``ShippingAddress`` either way.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "singularize_last_word_of_item_names.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            *extra_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    if output_model_type == "pydantic_v2.BaseModel" and extra_args == ["--singularize-last-word-of-item-names"]:
        assert_generated_model_json_validation(
            output_file,
            module_name="singularize_last_word_of_item_names",
            model_name="ActionsCacheList",
            valid_json=json.dumps({"actions_caches": [{"id": 1}], "payment_status": [{"s": "x"}]}),
            invalid_json=json.dumps({"actions_caches": [{"id": "x"}]}),
            expected_error_type="int_parsing",
        )


@pytest.mark.cli_doc(
    options=["--keep-singular-words-in-item-names"],
    option_description="""Keep the name of an item model whose name ends in a word with no plural form.

The item model of an array property is named by singularizing the property name. A word with no plural form is
singularized too: `address` gives `Addres` and `equipment`, which has no singular, gives `EquipmentItem`. With
`--keep-singular-words-in-item-names` such a word keeps its name as inflect 7.6.0 does: a word ending in `ss` takes
the `Item` suffix, `AddressItem`, and an uncountable word ending in equipment, luggage, baggage, jewelry, machinery,
cutlery or livestock is its own singular, `Equipment`. An enum item takes the `Enum` suffix the same way
(`AccessEnum`). The option applies to the last word too under `--singularize-last-word-of-item-names`.

Until inflect leaves the dependencies, in the first release on or after 2027-02-12, a run that gives neither form of
the option names item models as the installed inflect does, and warns where those names differ from the built-in
ones; `--no-keep-singular-words-in-item-names` writes the names of the built-in rules now.""",
    input_schema="openapi/keep_singular_words_in_item_names.yaml",
    cli_args=["--keep-singular-words-in-item-names"],
    golden_output="main/openapi/main_openapi/keep_singular_words_in_item_names[keep].py",
    comparison_output="main/openapi/main_openapi/keep_singular_words_in_item_names[no-keep].py",
    related_options=["--singularize-last-word-of-item-names"],
)
@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param(["--keep-singular-words-in-item-names"], id="keep"),
        pytest.param(["--no-keep-singular-words-in-item-names"], id="no-keep"),
        pytest.param(
            ["--keep-singular-words-in-item-names", "--singularize-last-word-of-item-names"], id="keep-last-word"
        ),
        pytest.param(
            ["--no-keep-singular-words-in-item-names", "--singularize-last-word-of-item-names"], id="no-keep-last-word"
        ),
    ],
)
def test_main_openapi_keep_singular_words_in_item_names(output_file: Path, extra_args: list[str]) -> None:
    """Keep the name of a word with no plural form in an item model's name under the option.

    ``address`` and ``home_address`` give ``AddressItem`` and ``HomeAddressItem``, ``equipment`` gives ``Equipment``
    and the enum item of ``access`` ``AccessEnum`` with the option, in whole-name and last-word mode alike; with its
    ``--no-`` form they give ``Addres``, ``HomeAddres``, ``EquipmentItem`` and ``Acces``. ``users`` gives ``User``
    either way.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "keep_singular_words_in_item_names.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            *extra_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    "extra_args",
    [pytest.param([], id="first-read"), pytest.param(["--read-schema-version-per-document"], id="per-document")],
)
def test_main_openapi_read_schema_version_per_document(output_file: Path, extra_args: list[str]) -> None:
    """Check a ``uniqueItems`` beside a ``$ref`` of an OpenAPI 3.1 document with the option (#5699).

    OpenAPI 3.1 reads the keywords beside a ``$ref`` as JSON Schema 2020-12 does; without the option the schema
    validators read the document as draft 7, so ``Holder(tags=['a', 'a'])`` is accepted.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "ref_sibling_unique_items_oas31.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*extra_args, "--generate-schema-validators", "--disable-timestamp", "--formatters", "builtin"],
        force_exec_validation=True,
    )
    if extra_args:
        assert_generated_model_json_validation(
            output_file,
            module_name="read_schema_version_per_document_oas31",
            model_name="Holder",
            valid_json=json.dumps({"tags": ["a", "b"]}),
            invalid_json=json.dumps({"tags": ["a", "a"]}),
            expected_error_type="value_error",
        )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param(["--openapi-scopes", "paths"], id="first-read"),
        pytest.param(["--openapi-scopes", "paths", "--read-schema-version-per-document"], id="per-document"),
        pytest.param(["--openapi-scopes", "api", "--read-schema-version-per-document"], id="per-document-api-scope"),
    ],
)
def test_main_openapi_read_schema_version_per_document_external_item_schema(
    output_file: Path, extra_args: list[str]
) -> None:
    """Read the ``itemSchema`` of a response that an OpenAPI 3.1 document takes from a 3.2 document with the option.

    ``itemSchema`` is an OpenAPI 3.2 keyword; with the option the media type object is read by the version of the
    document that holds it, so ``/pets`` gets a list of ``PetsGetResponseItem``, also in the api scope. Without it the
    3.1 document's version reads it, which has no ``itemSchema``, and the response has no model.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "item_schema_external_32" / "root.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*extra_args, "--disable-timestamp", "--formatters", "builtin"],
        force_exec_validation=True,
    )
    if "--read-schema-version-per-document" in extra_args:
        assert_generated_model_json_validation(
            output_file,
            module_name="read_schema_version_per_document_external_item_schema",
            model_name="PetsGetResponse",
            valid_json=json.dumps([{"name": "x"}]),
            invalid_json=json.dumps([{"name": 1}]),
            expected_error_type="string_type",
        )


@pytest.mark.cli_doc(
    options=["--ignore-ref-siblings-by-schema-version"],
    option_description="""Read a `$ref` as its target alone where the schema version ignores the keywords beside it.

JSON Schema draft 4, 6 and 7, OpenAPI 3.0 and AsyncAPI 2 ignore every keyword beside a `$ref`. Without the option
those keywords overlay the referenced schema: a sibling `format: binary` types the field `bytes`, a sibling
`maxLength` constrains it, and a sibling `uniqueItems` makes it a set under `--use-unique-items-as-set`. With
`--ignore-ref-siblings-by-schema-version` the field is typed by the referenced schema alone, and annotations beside
the `$ref`, such as `description` or `default`, are left out too. Versions that apply the keywords beside a `$ref`
(2019-09 and later, OpenAPI 3.1 and later, AsyncAPI 3) read them as before. The version is the one
`--read-schema-version-per-document` reads, else that of the document being parsed. A schema converted from Avro,
XML Schema or Protocol Buffers, also as an AsyncAPI payload, keeps the keywords its converter writes beside a `$ref`,
such as the default of a field typed by a named type.""",
    input_schema="openapi/ref_siblings_ignored_oas30.yaml",
    cli_args=["--ignore-ref-siblings-by-schema-version"],
    golden_output="main/openapi/main_openapi/ignore_ref_siblings_by_schema_version[ignored].py",
    comparison_output="main/openapi/main_openapi/ignore_ref_siblings_by_schema_version[overlaid].py",
)
@pytest.mark.parametrize(
    "extra_args",
    [pytest.param([], id="overlaid"), pytest.param(["--ignore-ref-siblings-by-schema-version"], id="ignored")],
)
def test_main_openapi_ignore_ref_siblings_by_schema_version(output_file: Path, extra_args: list[str]) -> None:
    """Type a ``$ref`` of an OpenAPI 3.0 document by its target alone with the option (#5845).

    The siblings of a Reference Object are ignored in OpenAPI 3.0; without the option ``format: binary`` types
    ``data`` as ``bytes`` and ``maxLength`` constrains ``note``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "ref_siblings_ignored_oas30.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*extra_args, "--disable-timestamp", "--formatters", "builtin"],
        force_exec_validation=True,
    )
    if extra_args:
        assert_generated_model_json_validation(
            output_file,
            module_name="ignore_ref_siblings_by_schema_version_oas30",
            model_name="Holder",
            valid_json=json.dumps({"data": "text", "note": "longer than three"}),
            invalid_json=json.dumps({"data": 1}),
            expected_error_type="string_type",
        )


def test_main_openapi_ignore_ref_siblings_by_schema_version_applies_them_in_31(tmp_path: Path) -> None:
    """Keep the keywords beside a ``$ref`` of an OpenAPI 3.1 document, which applies them, under the option."""
    common = ["--generate-schema-validators", "--disable-timestamp", "--formatters", "builtin"]
    output_file = tmp_path / "output.py"
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "ref_sibling_unique_items_oas31.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=common,
        name="model",
    )
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "ref_sibling_unique_items_oas31.yaml",
        output_path=tmp_path / "ignored.py",
        input_file_type="openapi",
        extra_args=[*common, "--ignore-ref-siblings-by-schema-version"],
        name="model",
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param(["--intersect-allof-keywords"], id="released"),
        pytest.param(["--intersect-combined-schema-keywords"], id="combined"),
        pytest.param(
            ["--intersect-combined-schema-keywords", "--dedupe-request-response-variants"], id="combined-deduped"
        ),
    ],
)
def test_main_openapi_allof_member_parts_request_response(output_file: Path, extra_args: list[str]) -> None:
    """Split the request and response models by the allOf members as the parse reads them.

    With --intersect-combined-schema-keywords the siblings of an allOf member's ``$ref`` are a part of it in OpenAPI
    3.1 and a member naming a ``$ref`` alias names its target, so ``MResponse`` gets the read-only ``extra`` and
    ``MRequest`` the write-only ``secret`` of the aliased ``Real``, with and without the deduplicated walk.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_member_parts_request_response.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--read-only-write-only-model-type",
            "request-response",
            *extra_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )


@pytest.mark.cli_doc(
    options=["--naming-strategy"],
    option_description="""Give every definition its own name before the other models that ask for it.

Models take their names in the order the parser reaches them, so an inline model or a union branch that asks for the
name of a definition parsed after it takes the name, and the definition is numbered: the inline `package` of `build`
takes `Package` and the definition `package` becomes `Package1`. `primary-first` renames only models of other files.
With `--naming-strategy definitions-first` the first definition of a name (in `/definitions/`, `/$defs/` or
`/components/schemas/` of any document, those of the input before those of the documents it references) takes it,
and the model that held it takes the name the definition would have taken. A model whose name is made from a renamed
model, such as the model of its extra properties or its request and response variants, is renamed with it.""",
    input_schema="openapi/definitions_first.yaml",
    cli_args=["--naming-strategy", "definitions-first"],
    golden_output="main/openapi/main_openapi/naming_strategy_definitions_first[pydantic_v2-definitions-first].py",
    comparison_output="main/openapi/main_openapi/naming_strategy_definitions_first[pydantic_v2].py",
    related_options=["--duplicate-name-suffix", "--read-only-write-only-model-type"],
)
@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", [], id="pydantic_v2"),
        pytest.param("pydantic_v2.BaseModel", ["--naming-strategy", "primary-first"], id="pydantic_v2-primary-first"),
        pytest.param(
            "pydantic_v2.BaseModel", ["--naming-strategy", "definitions-first"], id="pydantic_v2-definitions-first"
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--naming-strategy", "definitions-first", "--use-annotated"],
            id="pydantic_v2-definitions-first-annotated",
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--naming-strategy", "definitions-first", "--read-only-write-only-model-type", "request-response"],
            id="pydantic_v2-definitions-first-request-response",
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            [
                *("--naming-strategy", "definitions-first", "--read-only-write-only-model-type", "request-response"),
                *("--aliases", '{"Package.name": "label"}'),
            ],
            id="pydantic_v2-definitions-first-request-response-aliases",
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--naming-strategy", "definitions-first", "--use-title-as-name"],
            id="pydantic_v2-definitions-first-titles",
        ),
        pytest.param("typing.TypedDict", ["--naming-strategy", "definitions-first"], id="typed_dict-definitions-first"),
        pytest.param(
            "dataclasses.dataclass", ["--naming-strategy", "definitions-first"], id="dataclass-definitions-first"
        ),
    ],
)
def test_main_openapi_naming_strategy_definitions_first(
    output_file: Path, output_model_type: str, extra_args: list[str]
) -> None:
    """Give the component ``package`` its own name before the inline ``package`` of ``build`` (#4825).

    Without the option and under ``primary-first`` the inline model, parsed first, takes ``Package`` and the component
    is ``Package1``; under ``definitions-first`` the component takes ``Package`` and the inline model ``Package1``, and
    the models of their extra properties and their request and response variants follow them. Under
    ``--use-annotated`` the constrained string branch of ``charge`` gives way to the component ``charge``
    (``Charge1``, ``Charge``) instead of the component taking ``ChargeModel``. Under ``--use-title-as-name`` the
    model of the extra properties of the inline ``package`` takes its title, ``PackageExtra``, and keeps it. An alias
    keyed by ``Package`` names the field of the component, whose request and response variants alone are written.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "definitions_first.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            *extra_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    if extra_args == ["--naming-strategy", "definitions-first"] and output_model_type == "pydantic_v2.BaseModel":
        assert_generated_model_json_validation(
            output_file,
            module_name="naming_strategy_definitions_first",
            model_name="Holder",
            valid_json=json.dumps({"pkg": {"name": "x", "box": {"weight": 1}}}),
            invalid_json=json.dumps({"pkg": {"name": 1}}),
            expected_error_type="string_type",
        )


@pytest.mark.cli_doc(
    options=["--naming-strategy"],
    option_description="""Prefix every nested model with the final name of the model it is built for, once.

`full-path` prefixes a nested model with the name of the closest model registered above it when the model is named,
so a model of an `allOf` property finds none (`Issue1`), a branch of a union without a name of its own takes the
union's name and is prefixed with it again (`StreamEventStreamEvent`), and a definition parsed after the root model
takes the root's name (`ModelCustomer`). With `--naming-strategy enclosing-model` a model built for another model
takes that model's final name and its own part once: the property key (`IssueClosedIssue`), the tag of a union branch
(`PetCat`), or the position of a branch without a name of its own (`StreamEvent1`); a definition, a document root and
an operation model keep their own names (`Customer`). `--parent-scoped-naming` adds no second prefix.""",
    input_schema="openapi/enclosing_model.yaml",
    cli_args=["--naming-strategy", "enclosing-model"],
    golden_output="main/openapi/main_openapi/naming_strategy_enclosing_model[pydantic_v2-enclosing-model].py",
    comparison_output="main/openapi/main_openapi/naming_strategy_enclosing_model[pydantic_v2-full-path].py",
    related_options=["--parent-scoped-naming", "--use-tag-as-union-variant-name"],
)
@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", ["--naming-strategy", "full-path"], id="pydantic_v2-full-path"),
        pytest.param(
            "pydantic_v2.BaseModel", ["--naming-strategy", "enclosing-model"], id="pydantic_v2-enclosing-model"
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--naming-strategy", "enclosing-model", "--parent-scoped-naming"],
            id="pydantic_v2-enclosing-model-parent-scoped",
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--naming-strategy", "full-path", "--use-tag-as-union-variant-name"],
            id="pydantic_v2-full-path-tags",
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--naming-strategy", "enclosing-model", "--use-tag-as-union-variant-name"],
            id="pydantic_v2-enclosing-model-tags",
        ),
        pytest.param(
            "msgspec.Struct",
            ["--naming-strategy", "enclosing-model", "--use-msgspec-tagged-unions"],
            id="msgspec-enclosing-model",
            marks=pytest.mark.filterwarnings("ignore:msgspec cannot decode the union StreamEvent:UserWarning"),
        ),
        pytest.param("typing.TypedDict", ["--naming-strategy", "enclosing-model"], id="typed_dict-enclosing-model"),
        pytest.param("dataclasses.dataclass", ["--naming-strategy", "enclosing-model"], id="dataclass-enclosing-model"),
    ],
)
def test_main_openapi_naming_strategy_enclosing_model(
    output_file: Path, output_model_type: str, extra_args: list[str]
) -> None:
    """Prefix every nested model with the final name of the model it is built for, once (#4845, #4826, #5666).

    Under ``full-path`` the models of the ``allOf`` properties ``issue`` find no parent (``Issue1``, ``Issue2``), the
    branches of ``StreamEvent`` are ``StreamEventStreamEvent`` and ``StreamEventStreamEvent1``, and the tagged
    branches of ``Pet`` are ``PetPetCat`` and ``PetPetDog``; under ``enclosing-model`` they are ``IssueClosedIssue``
    and ``IssueOpenedIssue``, ``StreamEvent1`` and ``StreamEvent2``, ``PetCat`` and ``PetDog``. ``Order`` >
    ``other`` > ``item`` gives ``OrderOtherItem`` with or without ``--parent-scoped-naming``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "enclosing_model.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            *extra_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    if extra_args == ["--naming-strategy", "enclosing-model"] and output_model_type == "pydantic_v2.BaseModel":
        assert_generated_model_json_validation(
            output_file,
            module_name="naming_strategy_enclosing_model",
            model_name="IssueClosed",
            valid_json=json.dumps({"issue": {"id": 1, "state": "closed"}, "label": {"name": "bug"}}),
            invalid_json=json.dumps({"issue": {"id": "x"}}),
            expected_error_type="int_parsing",
        )


@pytest.mark.cli_doc(
    options=["--name-allof-union-members-after-branches"],
    option_description="""Name the classes an allOf gives the branches of a oneOf or anyOf it holds after the branches.

An allOf that holds a oneOf or anyOf gives each branch a class that combines it with the other parts of the allOf.
These classes are numbered after the holder, `Event1` to `Event5` for two branches, and `--infer-union-variant-names`
names the branch-only bases after their tags, not the classes of the union. With
`--name-allof-union-members-after-branches` each class of the union takes the holder's name and the branch's tag
(under `--infer-union-variant-names` or `--use-tag-as-union-variant-name`), the class of a `$ref` branch, or its
position (`EventCreated`, `NoticeOpened`, `Event1`), a branch-only base takes the class's name and `Base`
(`EventCreatedBase`), and the part the branches share takes the holder's name and `Base` (`EventBase`).""",
    input_schema="openapi/allof_union_members.yaml",
    cli_args=["--name-allof-union-members-after-branches", "--infer-union-variant-names"],
    golden_output="main/openapi/main_openapi/name_allof_union_members_after_branches[pydantic_v2-members-infer].py",
    comparison_output="main/openapi/main_openapi/name_allof_union_members_after_branches[pydantic_v2-infer].py",
    related_options=["--infer-union-variant-names", "--use-tag-as-union-variant-name", "--naming-strategy"],
)
@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", [], id="pydantic_v2"),
        pytest.param("pydantic_v2.BaseModel", ["--infer-union-variant-names"], id="pydantic_v2-infer"),
        pytest.param("pydantic_v2.BaseModel", ["--name-allof-union-members-after-branches"], id="pydantic_v2-members"),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--name-allof-union-members-after-branches", "--infer-union-variant-names"],
            id="pydantic_v2-members-infer",
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            [
                "--name-allof-union-members-after-branches",
                "--infer-union-variant-names",
                "--naming-strategy",
                "enclosing-model",
            ],
            id="pydantic_v2-members-enclosing-model",
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            [
                "--name-allof-union-members-after-branches",
                "--infer-union-variant-names",
                "--naming-strategy",
                "full-path",
            ],
            id="pydantic_v2-members-full-path",
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            [
                "--name-allof-union-members-after-branches",
                "--infer-union-variant-names",
                "--naming-strategy",
                "definitions-first",
            ],
            id="pydantic_v2-members-definitions-first",
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            [
                "--name-allof-union-members-after-branches",
                "--infer-union-variant-names",
                "--class-name-suffix",
                "Model",
            ],
            id="pydantic_v2-members-suffix",
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            [
                "--name-allof-union-members-after-branches",
                "--infer-union-variant-names",
                "--class-name-suffix",
                "Model",
                "--model-name-map",
                '{"Notice": "ExternalModel"}',
            ],
            id="pydantic_v2-members-suffix-mapped",
        ),
        pytest.param(
            "msgspec.Struct",
            ["--name-allof-union-members-after-branches", "--infer-union-variant-names"],
            id="msgspec-members-infer",
            marks=pytest.mark.filterwarnings("ignore:msgspec cannot decode the union:UserWarning"),
        ),
        pytest.param(
            "typing.TypedDict",
            ["--name-allof-union-members-after-branches", "--infer-union-variant-names"],
            id="typed_dict-members-infer",
        ),
        pytest.param(
            "dataclasses.dataclass",
            ["--name-allof-union-members-after-branches", "--infer-union-variant-names"],
            id="dataclass-members-infer",
        ),
    ],
)
def test_main_openapi_name_allof_union_members_after_branches(
    output_file: Path, output_model_type: str, extra_args: list[str]
) -> None:
    """Name the union members of an allOf after their branches (#4847).

    Without the option the members of ``Event`` are ``Event4`` and ``Event5``, its branch-only bases ``Event1`` and
    ``Event2`` (``EventCreated`` and ``EventDeleted`` under ``--infer-union-variant-names``) and its shared part
    ``Event3``; with it the members are ``Event1`` and ``Event2`` (``EventCreated`` and ``EventDeleted``), the bases
    ``Event1Base`` and ``Event2Base`` and the shared part ``EventBase``. The members of ``Notice``, whose branches are
    ``$ref`` targets, are ``NoticeOpened`` and ``NoticeClosed``. A ``--class-name-suffix`` ends each of these names
    once, as it ends the others: ``EventCreatedModel``, ``EventBaseModel``, ``NoticeOpenedModel``. A name that
    ``--model-name-map`` gives takes no suffix, so the names made of it keep it whole: ``ExternalModelOpenedModel``,
    as under ``--naming-strategy enclosing-model``.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "allof_union_members.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            *extra_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
    )
    if extra_args == ["--name-allof-union-members-after-branches", "--infer-union-variant-names"] and (
        output_model_type == "pydantic_v2.BaseModel"
    ):
        assert_generated_model_json_validation(
            output_file,
            module_name="name_allof_union_members_after_branches",
            model_name="Event",
            valid_json=json.dumps({"id": "1", "type": "created", "name": "x"}),
            invalid_json=json.dumps({"type": "created"}),
            expected_error_type="missing",
        )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="members"),
        pytest.param(["--model-name-map", '{"Pair11": "Special"}'], id="mapped-member"),
    ],
)
def test_main_openapi_name_allof_union_members_after_branches_nested(
    tmp_path: Path, output_file: Path, extra_args: list[str]
) -> None:
    """Name each allOf part after the final name of the part it is named after, and count every member's branches.

    The first branch of ``Event`` is an allOf that holds a oneOf, the branch-only base of ``Event1``, so it is
    ``Event1Base``, and its members, their bases and its shared part are named after that name (``Event1Base1``,
    ``Event1Base1Base``, ``Event1BaseBase``), as under ``--naming-strategy enclosing-model``. Under
    ``--distribute-allof-over-unions`` each member of ``Pair`` combines a branch of each of its two oneOfs, so every
    branch is combined twice and none is the base of one member, also where ``--model-name-map`` names a member. The
    branch of ``Event`` that holds a oneOf warns that its variant checks none of its properties.
    """

    def branches(*names: str) -> dict[str, Any]:
        return {
            "oneOf": [
                {"type": "object", "required": [name], "properties": {name: {"type": "string"}}} for name in names
            ]
        }

    envelope = {"type": "object", "required": ["id"], "properties": {"id": {"type": "string"}}}
    input_file = tmp_path / "allof_union_members_nested.json"
    input_file.write_text(
        json.dumps({
            "openapi": "3.1.0",
            "info": {"title": "allOf union members nested", "version": "1"},
            "paths": {},
            "components": {
                "schemas": {
                    "Event": {
                        "allOf": [
                            envelope,
                            {
                                "oneOf": [
                                    {
                                        "allOf": [
                                            {"type": "object", "properties": {"kind": {"type": "string"}}},
                                            branches("p", "q"),
                                        ]
                                    },
                                    *branches("b")["oneOf"],
                                ]
                            },
                        ]
                    },
                    "Pair": {"allOf": [envelope, branches("a", "b"), branches("c", "d")]},
                }
            },
        }),
        encoding="utf-8",
    )
    with (
        pytest.warns(UserWarning, match="--distribute-allof-over-object-branches gives it one variant per model"),
        contextlib.nullcontext() if extra_args else pytest.warns(NamingHintWarning),
    ):
        run_main_and_assert(
            input_path=input_file,
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--name-allof-union-members-after-branches",
                "--distribute-allof-over-unions",
                *extra_args,
                "--disable-timestamp",
                "--formatters",
                "builtin",
            ],
            force_exec_validation=True,
        )


def test_name_allof_union_members_after_branches_beside_a_resolver_that_names_models() -> None:
    """A model resolver class that overrides how models are named keeps its names under the allOf naming rule.

    The parser warns once that the option's names are not given, and the members of the allOf of ``Event`` keep the
    names they are numbered under, as in 0.89.0.
    """
    from datamodel_code_generator.reference import ModelResolver

    class NamingResolver(ModelResolver):
        def default_class_name_generator(self, name: str) -> str:
            return super().default_class_name_generator(name)

    class NamingParser(OpenAPIParser):
        _model_resolver_factory = staticmethod(NamingResolver)

    with warnings.catch_warnings(record=True) as records:
        warnings.simplefilter("always", UserWarning)
        output = NamingParser(
            OPEN_API_DATA_PATH / "allof_union_members.yaml",
            name_allof_union_members_after_branches=True,
            formatters=[Formatter.BUILTIN],
        ).parse()
    assert_output("".join(f"{record.message}\n" for record in records if record.category is UserWarning) + str(output))


@pytest.mark.parametrize(
    ("pattern", "target_pydantic_version"),
    [
        ("^.{1,2097152}", None),
        ("^.{1,2097152}", "2.12"),
        ("^.{1,2097152}", "2.14"),
        ("^.{1,64}", None),
        ("^(?=.).{1,2097152}", None),
    ],
    ids=["refused", "refused-target-2.12", "refused-target-2.14", "accepted", "lookaround"],
)
def test_main_openapi_binary_request_body_pattern_warning(
    pattern: str, target_pydantic_version: str | None, tmp_path: Path, output_file: Path
) -> None:
    """Warn where Pydantic 2.14 refuses the pattern of a binary request body at import, keeping the output (#6673).

    An unset or older target keeps the default engine for a ``bytes`` pattern; Rust refuses one that repeats ``.``
    two million times. Target 2.14 and a lookaround select ``python-re``, and Rust compiles a short repetition.
    """
    input_file = tmp_path / "binary_body.yaml"
    input_file.write_text(
        yaml.safe_dump({
            "openapi": "3.0.3",
            "info": {"title": "t", "version": "1"},
            "paths": {
                "/predict": {
                    "post": {
                        "operationId": "predict",
                        "requestBody": {
                            "content": {
                                "application/octet-stream": {
                                    "schema": {
                                        "type": "string",
                                        "format": "binary",
                                        "maxLength": 2097152,
                                        "pattern": pattern,
                                    }
                                }
                            }
                        },
                        "responses": {"200": {"description": "ok"}},
                    }
                }
            },
        }),
        encoding="utf-8",
    )
    refused = pattern == "^.{1,2097152}" and target_pydantic_version != "2.14"
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=input_file,
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--openapi-scopes",
                "schemas",
                "api",
                "--use-annotated",
                "--formatters",
                "builtin",
                *target_pydantic_args(target_pydantic_version),
            ],
            force_exec_validation=True,
            skip_code_validation=refused or not installed_pydantic_runs_target(target_pydantic_version),
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="warnings",
    )


def test_main_openapi_discriminator_beside_a_variant_that_admits_any_value(tmp_path: Path, output_file: Path) -> None:
    """Drop the discriminator of a ``oneOf`` that holds an empty schema: that variant admits any value."""
    input_path = tmp_path / "any_variant.yaml"
    input_path.write_text(
        """\
openapi: "3.0.3"
info: {title: T, version: "1"}
paths: {}
components:
  schemas:
    A:
      type: object
      properties:
        kind: {type: string}
    Holder:
      type: object
      properties:
        item:
          oneOf:
            - $ref: '#/components/schemas/A'
            - {}
          discriminator:
            propertyName: kind
""",
        encoding="utf-8",
    )

    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--formatters", "builtin"],
    )


def test_main_openapi_path_level_parameters_that_are_not_objects(
    tmp_path: Path, output_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Report path-level parameters that are not objects as a validation error, not an attribute error."""
    input_path = tmp_path / "bad_parameters.yaml"
    input_path.write_text(
        """\
openapi: "3.0.3"
info: {title: T, version: "1"}
paths:
  /pets:
    parameters:
      - foo
      - null
    get:
      parameters:
        - {name: limit, in: query, schema: {type: integer}}
      responses:
        "200": {description: ok}
""",
        encoding="utf-8",
    )

    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "schemas", "paths", "parameters", "--disable-timestamp"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="[type=model_type, input_value='foo', input_type=str]",
    )


@pytest.mark.parametrize(
    "directories",
    [
        pytest.param(("orders", "users"), id="two"),
        pytest.param(("billing", "orders", "users"), id="three"),
        pytest.param(("v1/orders", "v1/users", "v2/orders", "v2/users"), id="nested"),
    ],
)
def test_directory_input_same_named_files_order(
    tmp_path: Path, directories: tuple[str, ...], directory_listing: Callable[..., AbstractContextManager[None]]
) -> None:
    """Files of one name in different subdirectories get the same numbered class names whatever the listing order."""
    specs = tmp_path / "specs"
    for directory in directories:
        (specs / directory).mkdir(parents=True)
        (specs / directory / "openapi.yaml").write_text(
            yaml.safe_dump({
                "openapi": "3.0.3",
                "info": {"title": directory.replace("/", "_").title(), "version": "1.0.0"},
                "paths": {},
                "components": {
                    "schemas": {
                        "Order": {
                            "type": "object",
                            "properties": {"status": {"type": "object", "properties": {"code": {"type": "integer"}}}},
                        },
                        "Status": {"type": "string", "enum": ["open", "closed"]},
                    }
                },
            }),
            encoding="utf-8",
        )
    for reverse in (False, True):
        with directory_listing(reverse=reverse):
            run_main_and_assert(
                input_path=specs,
                output_path=tmp_path / f"model-{reverse}",
                input_file_type="openapi",
                extra_args=["--disable-timestamp", "--formatters", "builtin"],
                name="model",
            )


@pytest.mark.parametrize("in_place", [pytest.param(False, id="separate-output"), pytest.param(True, id="in-place")])
def test_directory_input_type_is_detected_from_the_top_level_file(
    tmp_path: Path,
    in_place: bool,
    directory_listing: Callable[..., AbstractContextManager[None]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A top-level file decides the detected input type before any file below it, whatever its name sorts as."""
    specs = tmp_path / "specs"
    (specs / "components").mkdir(parents=True)
    (specs / "openapi.yaml").write_text(
        yaml.safe_dump({
            "openapi": "3.0.3",
            "info": {"title": "Top", "version": "1.0.0"},
            "paths": {},
            "components": {"schemas": {"Order": {"type": "object", "properties": {"id": {"type": "integer"}}}}},
        }),
        encoding="utf-8",
    )
    (specs / "components" / "common.json").write_text(
        json.dumps({
            "$schema": "http://json-schema.org/draft-07/schema#",
            "title": "Common",
            "type": "object",
            "properties": {"name": {"type": "string"}},
        }),
        encoding="utf-8",
    )
    for reverse in (False, True):
        with directory_listing(reverse=reverse):
            run_main_and_assert(
                input_path=specs,
                output_path=specs if in_place else tmp_path / f"model-{reverse}",
                input_file_type=None,
                extra_args=["--disable-timestamp", "--formatters", "builtin"],
                capsys=capsys,
                expected_stderr=inferred_message.format("openapi") + "\n",
                name="model",
            )


@pytest.mark.parametrize("in_place", [pytest.param(False, id="separate-output"), pytest.param(True, id="in-place")])
def test_directory_input_type_of_top_level_files_does_not_depend_on_the_listing(
    tmp_path: Path,
    in_place: bool,
    directory_listing: Callable[..., AbstractContextManager[None]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Of top-level files of different types the first by name decides the input type in either listing order."""
    specs = tmp_path / "specs"
    specs.mkdir()
    (specs / "a_schema.json").write_text(
        json.dumps({
            "$schema": "http://json-schema.org/draft-07/schema#",
            "title": "Schema",
            "type": "object",
            "properties": {"name": {"type": "string"}},
        }),
        encoding="utf-8",
    )
    (specs / "b_openapi.yaml").write_text(
        yaml.safe_dump({
            "openapi": "3.0.3",
            "info": {"title": "Api", "version": "1.0.0"},
            "paths": {},
            "components": {"schemas": {"Order": {"type": "object", "properties": {"id": {"type": "integer"}}}}},
        }),
        encoding="utf-8",
    )
    for reverse in (False, True):
        with directory_listing(reverse=reverse):
            run_main_and_assert(
                input_path=specs,
                output_path=specs if in_place else tmp_path / f"model-{reverse}",
                input_file_type=None,
                extra_args=["--disable-timestamp", "--formatters", "builtin"],
                capsys=capsys,
                expected_stderr=inferred_message.format("jsonschema") + "\n",
                name="model",
            )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="default"),
        pytest.param(["--extra-fields", "allow"], id="extra-fields-allow"),
        pytest.param(["--strict-nullable"], id="strict-nullable"),
        pytest.param(["--collapse-root-models"], id="collapse-root-models"),
        pytest.param(["--strict-nullable", "--collapse-root-models"], id="strict-nullable-collapse"),
        pytest.param(["--preset", "standard-py314-20261127"], id="preset"),
        pytest.param(["--read-only-write-only-model-type", "request-response"], id="request-response"),
        pytest.param(["--naming-strategy", "full-path"], id="full-path"),
        pytest.param(["--naming-strategy", "parent-prefixed"], id="parent-prefixed"),
        pytest.param(["--naming-strategy", "primary-first"], id="primary-first"),
        pytest.param(["--naming-strategy", "definitions-first"], id="definitions-first"),
        pytest.param(["--strict-nullable", "--output-model-type", "dataclasses.dataclass"], id="dataclass"),
        pytest.param(["--output-model-type", "msgspec.Struct"], id="msgspec"),
    ],
)
def test_x_python_type_object_component(extra_args: list[str], output_file: Path) -> None:
    """Write the object schemas of a document that hold nothing and name an x-python-type as roots of it (#7581).

    A component and an inline request or response body are one rule, under the names each naming strategy gives
    them. A ``nullable`` one admits None in every null mode, and a component that keeps keys
    (``additionalProperties: true``, ``--extra-fields allow``) stays an empty model.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_python_type_object_root.json",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "schemas", "paths", *extra_args],
    )


@pytest.mark.allow_direct_assert("the generated model's values are the payload facts under test")
def test_x_python_type_object_component_holds_its_value(output_file: Path) -> None:
    """Hold an instance of the class, or None where the schema is nullable, in a fieldless object root (#7581)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_python_type_object_root.json",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--openapi-scopes", "schemas", "paths"],
    )
    logger = logging.getLogger("x_python_type_object_component")
    with _generated_model(output_file, "_generated_x_python_type_object_component", "Basket") as basket:
        parsed = basket.model_validate({"thing": logger, "nullable": None, "requiredNullable": logger})
        assert parsed.model_dump(exclude_unset=True) == {"thing": logger, "nullable": None, "requiredNullable": logger}
        with pytest.raises(pydantic.ValidationError):
            basket.model_validate({"thing": {}, "requiredNullable": None})


@pytest.mark.allow_direct_assert("the generated model's parsed values are the payload facts under test")
@pytest.mark.parametrize(
    "output_model",
    [
        "pydantic_v2.BaseModel",
        "dataclasses.dataclass",
        "typing.TypedDict",
        "msgspec.Struct",
        "pydantic_v2.dataclass",
    ],
)
def test_x_python_type_names_definition(output_model: str, output_file: Path) -> None:
    """Name the model of a component that an x-python-type names as a ``$ref`` to it does (#7866).

    ``Stock: dict[str, Product]``, declared before ``Product``, is written after it, so the type aliases no longer raise
    NameError at import, and the component keyed ``supplier`` is written as its class ``Supplier`` in
    ``dict[str, supplier] | None``, so pydantic and msgspec resolve it at first use.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_python_type_names_definition.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", output_model, "--formatters", "builtin", "--disable-timestamp"],
        force_exec_validation=True,
    )
    payload = {"stock": {"p": {"code": "c"}}, "suppliers": {"s": {"name": "n"}}}
    with _generated_model(output_file, "_generated_names_definition_openapi", "Warehouse") as model:
        if output_model == "pydantic_v2.BaseModel":
            assert model.model_validate(payload).model_dump(exclude_none=True) == payload
        elif output_model == "msgspec.Struct":
            assert msgspec.to_builtins(msgspec.convert(payload, model)) == payload


@pytest.mark.allow_direct_assert("the generated model's parsed values are the payload facts under test")
@pytest.mark.parametrize(
    "output_model",
    [
        "pydantic_v2.BaseModel",
        "dataclasses.dataclass",
        "typing.TypedDict",
        "msgspec.Struct",
        "pydantic_v2.dataclass",
    ],
)
def test_x_python_type_names_definition_paths_scope(output_model: str, output_file: Path) -> None:
    """Parse a component that only an x-python-type of a path names, as a ``$ref`` to it is parsed (#7866).

    Under ``--openapi-scopes paths`` the components are parsed only where something names them. The response field
    ``suppliers: dict[str, supplier] | None`` names ``supplier`` while the paths are parsed; the response
    ``dict[str, Product]`` names ``Product`` only when its class without fields becomes a root, after them. Both are
    written, before the types that name them.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_python_type_names_definition.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--openapi-scopes",
            "paths",
            "--output-model-type",
            output_model,
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )
    for model_name, payload in (
        ("StockGetResponse", {"p": {"code": "c"}}),
        ("SuppliersGetResponse", {"suppliers": {"s": {"name": "n"}}}),
    ):
        with _generated_model(output_file, f"_generated_names_definition_paths_{model_name}", model_name) as model:
            if output_model == "pydantic_v2.BaseModel":
                assert model.model_validate(payload).model_dump(exclude_none=True) == payload
            elif output_model == "msgspec.Struct":
                assert msgspec.to_builtins(msgspec.convert(payload, model)) == payload


@pytest.mark.allow_direct_assert("the generated modules' classes and values are the payload facts under test")
def test_x_python_type_object_class_holders_modular(output_dir: Path) -> None:
    """Allow arbitrary types in a module's model holding an x-python-type class of another module (#7624).

    ``api.Holder`` holds ``core.LoggerBase`` through ``$ref`` siblings of OpenAPI 3.1: ``minProperties`` parses a
    merged copy, typed ``Logger``, and so does an array item, which a type alias ``Item`` holds; ``description``
    keeps the reference. The holder allows arbitrary types, ``core`` and ``api.Other`` are written as before.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_python_type_object_class_holders_modular.json",
        output_path=output_dir,
        input_file_type="openapi",
    )
    logger = logging.getLogger("x_python_type_object_class_holders_modular")
    payload = {"b": logger, "described": logger, "inline": logger, "items": [logger]}
    with _generated_package_module(output_dir, "api") as api_module:
        parsed = api_module.Other.model_validate({"h": payload})
        assert (parsed.h.b, parsed.h.described.root, parsed.h.inline, parsed.h.items) == (
            logger,
            logger,
            logger,
            [logger],
        )
        with pytest.raises(pydantic.ValidationError):
            api_module.Holder.model_validate({"b": {}})


@pytest.mark.allow_direct_assert("the generated modules' classes and values are the payload facts under test")
@pytest.mark.parametrize("output_model_type", ["pydantic_v2.BaseModel", "pydantic_v2.dataclass"])
def test_x_python_import_class_holders(output_model_type: str, output_file: Path) -> None:
    """Allow arbitrary types in a model holding a class an x-python-import names (#7871).

    The class is named by text, as by an object ``x-python-type`` (#7624): a field, a required field, an array item, a
    map value, a union member, a ``$ref`` with a sibling, a one-member allOf, a nullable anyOf and an object-typed
    component, a qualname (``Marked``) and the base a subclass inherits the field from make their model allow arbitrary
    types, so the module imports and holds a logger. A typing class (``typing.Any``) and a standard class the generator
    writes itself (``datetime``) need no key.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_python_import_class_holders.json",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", output_model_type],
    )
    logger = logging.getLogger("x_python_import_class_holders")
    marker = inspect.Parameter.empty()
    payload = {
        "field": logger,
        "required": logger,
        "items": [logger],
        "map": {"k": logger},
        "union": logger,
        "described": logger,
        "allOfOne": logger,
        "nullable": logger,
        "typed": logger,
    }
    with _generated_model(output_file, "_generated_x_python_import_class_holders", "Job") as job:
        module = sys.modules["_generated_x_python_import_class_holders"]
        parsed = pydantic.TypeAdapter(job).validate_python(payload)
        assert {name: getattr(parsed, name) for name in payload} == payload
        with pytest.raises(pydantic.ValidationError):
            pydantic.TypeAdapter(job).validate_python({"required": {}})
        assert pydantic.TypeAdapter(module.Child).validate_python({"log": logger, "name": "a"}).log is logger
        assert pydantic.TypeAdapter(module.Marked).validate_python({"marker": marker}).marker is marker
        stamped = pydantic.TypeAdapter(module.Stamped).validate_python({"at": "2026-01-02T03:04:05Z"})
        assert stamped.at.isoformat() == "2026-01-02T03:04:05+00:00"


@pytest.mark.allow_direct_assert("the generated modules' classes and values are the payload facts under test")
@pytest.mark.parametrize("output_model_type", ["pydantic_v2.BaseModel", "pydantic_v2.dataclass"])
def test_type_overrides_class_holders(output_model_type: str, output_file: Path) -> None:
    """Allow arbitrary types in a model holding a class a type override or a string's x-python-type names (#8251).

    ``Logged`` holds the class an x-python-type on a string names, ``Sink`` the class a ``--type-overrides`` path
    names and ``Sinks`` a list of it, written as an annotation: each class is named by text, so its model allows
    arbitrary types and holds a logger. ``Plain``, overridden by ``typing.Any``, needs no key.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_overrides_class_holders.json",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--type-overrides",
            '{"Sink.sink": "logging.Logger", "Sinks.sinks": "list[logging.Logger]", "Plain.value": "typing.Any"}',
        ],
    )
    logger = logging.getLogger("type_overrides_class_holders")
    with _generated_model(output_file, "_generated_type_overrides_class_holders", "Logged") as logged:
        module = sys.modules["_generated_type_overrides_class_holders"]
        assert pydantic.TypeAdapter(logged).validate_python({"log": logger}).log is logger
        assert pydantic.TypeAdapter(module.Sink).validate_python({"sink": logger}).sink is logger
        assert pydantic.TypeAdapter(module.Sinks).validate_python({"sinks": [logger]}).sinks == [logger]
        with pytest.raises(pydantic.ValidationError):
            pydantic.TypeAdapter(module.Sink).validate_python({"sink": "a"})


@pytest.mark.allow_direct_assert("the generated modules' classes and values are the payload facts under test")
@pytest.mark.parametrize("output_model_type", ["pydantic_v2.BaseModel", "pydantic_v2.dataclass"])
def test_type_overrides_model_class_holders(output_model_type: str, output_file: Path) -> None:
    """Allow arbitrary types in the holders of a model a type override replaces with a class (#8256).

    ``Log`` is replaced by a class path, ``Handlers`` by an annotation naming a class and ``StatusCode`` by an enum
    the generator does not know: a field, a required field, an array item, a map value, a union member, a nullable
    allOf, an allOf with a description, a field of an inline model and a map key make their model allow arbitrary
    types, as a field override does (#8251), so the module imports and holds the classes.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_overrides_model_class_holders.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--type-overrides",
            '{"Log": "logging.Logger", "Handlers": "list[logging.Handler]", "StatusCode": "http.HTTPStatus"}',
        ],
    )
    logger = logging.getLogger("type_overrides_model_class_holders")
    handler = logging.NullHandler()
    payload = {
        "log": logger,
        "required": logger,
        "items": [logger],
        "map": {"k": logger},
        "union": logger,
        "nullable": logger,
        "described": logger,
    }
    with _generated_model(output_file, "_generated_type_overrides_model_class_holders", "Job") as job:
        module = sys.modules["_generated_type_overrides_model_class_holders"]
        parsed = pydantic.TypeAdapter(job).validate_python({**payload, "step": {"log": logger}})
        assert {name: getattr(parsed, name) for name in payload} == payload
        assert parsed.step.log is logger
        with pytest.raises(pydantic.ValidationError):
            pydantic.TypeAdapter(job).validate_python({"required": "a"})
        assert pydantic.TypeAdapter(module.Handled).validate_python({"handlers": [handler]}).handlers == [handler]
        statuses = pydantic.TypeAdapter(module.Statuses).validate_python({"messages": {HTTPStatus.OK: "ok"}})
        assert statuses.messages == {HTTPStatus.OK: "ok"}


@pytest.mark.allow_direct_assert("the naming record of a parsed model is internal state with no generated output")
def test_x_python_type_object_component_keeps_its_naming_record() -> None:
    """Keep on a fieldless class written as a root the naming record of the frame its class was built in (#7581).

    ``definitions-first`` reads where each model was built; the root of a component or an inline body is built at the
    end of the parse, where no frame is open, so it keeps the record ``parse_object`` wrote for the class.
    """
    parser = OpenAPIParser(
        OPEN_API_DATA_PATH / "x_python_type_object_root.json",
        openapi_scopes=[OpenAPIScope.Schemas, OpenAPIScope.Paths],
        naming_strategy=NamingStrategy.DefinitionsFirst,
        formatters=[Formatter.BUILTIN],
    )
    parser.parse()
    assert {
        model.class_name: model.reference.__dict__["_build_record"].frames[0].model is model.reference
        for model in parser.results
    } == {
        "Thing": True,
        "Open": True,
        "Nullable": True,
        "NullableDefault": True,
        "Basket": True,
        "ThingsPostRequest": True,
        "ThingsPostResponse": True,
        "ThingsGetResponse": True,
    }


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="default"),
        pytest.param(["--output-model-type", "msgspec.Struct", "--use-msgspec-tagged-unions"], id="msgspec-tagged"),
        pytest.param(["--output-model-type", "dataclasses.dataclass"], id="dataclass"),
    ],
)
def test_x_python_type_object_component_discriminator_variant(extra_args: list[str], output_file: Path) -> None:
    """Keep a fieldless python-type class that a discriminated union names, as a member or by its mapping (#7581).

    The union tags each variant with the property of the discriminator, so ``Cat`` and ``Bird`` stay the classes main
    writes.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_python_type_object_root_discriminator.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=extra_args,
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="default"),
        pytest.param(["--strict-nullable"], id="strict-nullable"),
        pytest.param(["--openapi-scopes", "schemas", "paths"], id="scopes-paths"),
        pytest.param(["--collapse-root-models"], id="collapse-root-models"),
        pytest.param(["--preset", "standard-py314-20261127"], id="preset"),
        pytest.param(["--output-model-type", "msgspec.Struct"], id="msgspec"),
        pytest.param(["--strict-nullable", "--output-model-type", "dataclasses.dataclass"], id="dataclass"),
    ],
)
def test_x_python_type_object_component_allof(extra_args: list[str], output_file: Path) -> None:
    """Write an allOf component that holds one object x-python-type, or one base that does, as a root (#7618).

    ``LoggerInline``, ``LoggerWrapped``, the nullable wrapper ``LoggerNullable`` and an inline request body over
    ``LoggerBase`` were empty classes. Each is a root now, a wrapper as a root of its base, which takes the null of a
    nullable base under ``--strict-nullable`` as an allOf of a ``$ref`` to a nullable value does
    (``NullableBaseWrapped(RootModel[NullableBase | None])``).
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_python_type_object_root_allof.json",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=extra_args,
    )


@pytest.mark.allow_direct_assert("the generated model's values are the payload facts under test")
def test_x_python_type_object_component_allof_holds_its_value(output_file: Path) -> None:
    """Hold an instance of the class in the allOf roots of the components (#7618)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_python_type_object_root_allof.json",
        output_path=output_file,
        input_file_type="openapi",
    )
    logger = logging.getLogger("x_python_type_object_component_allof")
    handler = logging.Handler()
    payload = {"inline": logger, "wrapped": logger, "nullable": logger, "handler": handler}
    with _generated_model(output_file, "_generated_x_python_type_object_component_allof", "Holder") as holder:
        assert holder.model_validate(payload).model_dump(exclude_none=True) == payload
        for invalid in ({"wrapped": {}, "handler": handler}, {"wrapped": logger, "handler": logger}):
            with pytest.raises(pydantic.ValidationError):
                holder.model_validate(invalid)


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="default"),
        pytest.param(["--output-model-type", "msgspec.Struct", "--use-msgspec-tagged-unions"], id="msgspec-tagged"),
    ],
)
def test_x_python_type_object_component_allof_discriminator_variant(extra_args: list[str], output_file: Path) -> None:
    """Keep an allOf variant of a discriminated union over a python-type class, and that class (#7618).

    ``CatLogger`` wraps ``LoggerBase`` and the union tags it, so both stay the classes main writes.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "x_python_type_object_root_allof_discriminator.json",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=extra_args,
    )


@pytest.mark.parametrize(
    "options",
    [
        pytest.param((), id="default"),
        pytest.param(("--strict-nullable",), id="strict"),
        pytest.param(("--strict-nullable", "--no-use-union-operator"), id="strict_union"),
        pytest.param(("--strict-nullable", "--output-model-type", "msgspec.Struct"), id="strict_msgspec"),
    ],
)
def test_main_openapi_bool_before_float_nullable_nested(options: tuple[str, ...], output_file: Path) -> None:
    """Write the bool of a nullable member before the float of its union, leaving the None the member held (#7657).

    The bool moves out of the nested ``nullable`` anyOf, which keeps its own None under ``--strict-nullable``; a
    nullable bool member leaves a None where it was when nothing else in the union admits null. A ``$ref`` to a root
    model of a nullable union is no bool member and stays.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "bool_before_float_nullable_nested.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--order-bool-before-float-union-members",
            *options,
            "--target-python-version",
            "3.11",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )


def test_main_openapi_nested_object_default_runtime_imports(output_file: Path) -> None:
    """Import the module of an object default two objects deep with a date-time at the bottom (#8084)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "nested_object_default_runtime_imports.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--strict-types",
            "datetime",
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )
