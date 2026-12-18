"""Tests for XML Schema code generation."""

from __future__ import annotations

import codecs
import json
import warnings
from contextlib import nullcontext
from datetime import datetime, timezone
from functools import partial
from typing import TYPE_CHECKING

import msgspec
import pytest
import yaml
from lxml import etree
from pydantic import PydanticUserError, ValidationError

from datamodel_code_generator import DataModelType, InputFileType, generate
from datamodel_code_generator.__main__ import Exit
from datamodel_code_generator.format import Formatter, PythonVersion
from datamodel_code_generator.parser import xmlschema as xmlschema_parser
from datamodel_code_generator.parser.xmlschema import (
    _clear_xml_schema_data_cache,
    _load_xml_schema_data_from_path,
    _read_xml_text,
    convert_xml_schema_data,
)
from tests.conftest import assert_output
from tests.main.conftest import (
    BACKEND_GOLDEN_CASES,
    BACKEND_GOLDEN_TARGET_ARGS,
    DATA_PATH,
    XML_SCHEMA_DATA_PATH,
    _generated_model,
    _model_json_validator,
    assert_generated_model_json_validation,
    assert_path_cache_evicts_lru_entries,
    run_generate_file_and_assert,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from pathlib import Path


_XML_TEXT_INITIAL = '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">caf\u00e9</xs:schema>\n'
_XML_TEXT_UPDATED = '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">jalape\u00f1o</xs:schema>\n'


def test_main_xmlschema_purchase_order(output_file: Path) -> None:
    """Generate models from an XML Schema document."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "purchase_order.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_convert_xml_schema_data_preserves_yaml_safe_non_finite_defaults() -> None:
    """Keep public XML Schema conversion results serializable by PyYAML."""
    converted = convert_xml_schema_data((XML_SCHEMA_DATA_PATH / "non_finite_enum.xsd").read_text(encoding="utf-8"))

    assert_output(
        yaml.safe_dump(converted["definitions"]["NonFinite"]["enum"], sort_keys=False),
    )


def test_main_xmlschema_with_parsed_source_cache(output_file: Path) -> None:
    """Generate XML Schema models with process-local parsed source cache enabled."""
    _clear_xml_schema_data_cache()
    run_generate_file_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "purchase_order.xsd",
        output_path=output_file,
        input_file_type=InputFileType.XMLSchema,
    )


@pytest.mark.parametrize(
    ("byte_order_mark", "xml_encoding"),
    [
        (codecs.BOM_UTF8, "utf-8"),
        (codecs.BOM_UTF32_LE, "utf-32-le"),
        (codecs.BOM_UTF32_BE, "utf-32-be"),
        (codecs.BOM_UTF16_LE, "utf-16-le"),
        (codecs.BOM_UTF16_BE, "utf-16-be"),
    ],
)
def test_read_xml_text_detects_byte_order_mark(tmp_path: Path, byte_order_mark: bytes, xml_encoding: str) -> None:
    """Decode XML source according to its byte order mark."""
    schema_path = tmp_path / "schema.xsd"
    schema_path.write_bytes(byte_order_mark + _XML_TEXT_INITIAL.encode(xml_encoding))

    assert_output(_read_xml_text(schema_path, "ascii"))


def test_read_xml_text_reads_updated_source(tmp_path: Path) -> None:
    """Read the current XML source content without retaining stale text."""
    schema_path = tmp_path / "schema.xsd"
    schema_path.write_bytes(_XML_TEXT_INITIAL.encode("latin-1"))
    assert_output(_read_xml_text(schema_path, "latin-1"), name="initial")

    schema_path.write_bytes(_XML_TEXT_UPDATED.encode("latin-1"))
    assert_output(_read_xml_text(schema_path, "latin-1"), name="updated")


def test_load_xml_schema_data_from_path_evicts_lru_entries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Evict old converted XML Schema cache entries after the configured limit."""
    monkeypatch.setattr(xmlschema_parser, "_XML_SCHEMA_DATA_CACHE_MAX_SIZE", 1)
    _clear_xml_schema_data_cache()
    first_path = tmp_path / "first.xsd"
    second_path = tmp_path / "second.xsd"
    first_path.write_text((XML_SCHEMA_DATA_PATH / "single_root_item.xsd").read_text(encoding="utf-8"), encoding="utf-8")
    second_path.write_text((XML_SCHEMA_DATA_PATH / "inline_root.xsd").read_text(encoding="utf-8"), encoding="utf-8")

    kwargs = {
        "base_path": tmp_path,
        "encoding": "utf-8",
        "xmlschema_version": None,
        "schema_version_mode": None,
        "use_xmlschema_datetime_default": False,
        "source_safe_non_finite": True,
        "input_files": None,
    }

    def load_schema_data(path: Path, encoding: str) -> object:  # noqa: ARG001
        return _load_xml_schema_data_from_path(path, **kwargs)

    assert_path_cache_evicts_lru_entries(load_schema_data, first_path, second_path)


def test_main_xmlschema_purchase_order_from_normalized_external_path(tmp_path: Path, output_file: Path) -> None:
    """Generate XML Schema models when the external input path needs normalization."""
    redirect_dir = tmp_path / "redirect"
    redirect_dir.mkdir()
    run_main_and_assert(
        input_path=redirect_dir / ".." / "purchase_order.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        copy_files=[
            (XML_SCHEMA_DATA_PATH / "purchase_order.xsd", tmp_path / "purchase_order.xsd"),
            (XML_SCHEMA_DATA_PATH / "common.xsd", tmp_path / "common.xsd"),
        ],
    )


def test_main_xmlschema_directory_input_ignores_its_own_output(tmp_path: Path) -> None:
    """Generate twice from an XML Schema directory that holds the output, which the second run does not read."""
    input_path = tmp_path / "schemas"
    input_path.mkdir()
    for name in ("purchase_order.xsd", "common.xsd"):
        (input_path / name).write_bytes((XML_SCHEMA_DATA_PATH / name).read_bytes())
    for _ in range(2):
        run_main_and_assert(
            input_path=input_path,
            output_path=input_path / "generated",
            input_file_type="xmlschema",
            extra_args=["--disable-timestamp", "--formatters", "builtin"],
            name="tree",
        )


def test_main_xmlschema_infer_input_file_type(output_file: Path) -> None:
    """Infer XML Schema input and generate a model."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "single_root_item.xsd",
        output_path=output_file,
    )


def test_main_xmlschema_supported_constructs(output_file: Path) -> None:
    """Generate models for supported XML Schema constructs."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "constructs_matrix.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_edge_cases(output_file: Path) -> None:
    """Generate models for XML Schema edge cases."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "edge_cases.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


@pytest.mark.parametrize("extra_args", [["--use-single-value-enum-as-const"], []], ids=["option", "without-option"])
def test_main_xmlschema_single_value_enum_as_const_keeps_converted(extra_args: list[str], output_file: Path) -> None:
    """Keep the fixed values of nillable elements as written, as XML Schema is converted rather than read as JSON."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "single_value_enum_as_const.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", *extra_args],
    )


def test_main_xmlschema_fixed_decimal(output_file: Path) -> None:
    """Generate Decimal defaults for fixed XML Schema decimal values."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "fixed_decimal.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_special_float_defaults(output_file: Path) -> None:
    """Generate non-finite float defaults from XML Schema lexical values."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "special_float_defaults.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_custom_template_non_finite_raw(output_file: Path) -> None:
    """Keep XML non-finite defaults valid in legacy raw custom templates."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "special_float_defaults.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=["--custom-template-dir", str(DATA_PATH / "templates_non_finite_raw")],
        force_exec_validation=True,
    )


def test_main_xmlschema_custom_template_non_finite_raw_list(output_file: Path) -> None:
    """Keep nested XML non-finite defaults valid in raw custom templates."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "non_finite_list_default.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=["--custom-template-dir", str(DATA_PATH / "templates_non_finite_raw")],
        force_exec_validation=True,
    )


def test_main_xmlschema_non_finite_enum(output_file: Path) -> None:
    """Keep non-finite enum member names and values valid."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "non_finite_enum.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        force_exec_validation=True,
        importable_module_name="generated_xml_non_finite_enum",
        importable_module_attribute="NonFinite",
    )


def test_main_xmlschema_non_finite_inline_enum_default(output_file: Path) -> None:
    """Resolve a NaN default to its non-finite inline enum member."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "non_finite_inline_enum_default.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=["--set-default-enum-member"],
        force_exec_validation=True,
        importable_module_name="generated_xml_non_finite_inline_enum_default",
        importable_module_attribute="Model",
    )


def test_main_xmlschema_special_float_bounds(output_file: Path) -> None:
    """Generate non-finite float bounds from XML Schema lexical values."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "special_float_bounds.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_union_defaults(output_file: Path) -> None:
    """Generate typed defaults for XML Schema union values."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "union_defaults.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_boolean_whitespace_defaults(output_file: Path) -> None:
    """Generate boolean defaults after XML Schema whitespace normalization."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "boolean_whitespace_defaults.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_generate_xmlschema_nillable_boolean_api(output_file: Path) -> None:
    """Generate XSD nillable lexical values through the public Python API."""
    run_generate_file_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "nillable_boolean.xsd",
        output_path=output_file,
        input_file_type=InputFileType.XMLSchema,
    )


def test_main_xmlschema_nillable_boolean(output_file: Path) -> None:
    """Treat XML Schema nillable true and 1 lexical values equivalently."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "nillable_boolean.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="generated_xmlschema_nillable_boolean",
        model_name="Root",
        valid_json='{"nillableTrue":null,"nillableOne":null,"nillableFalse":"false","nillableZero":"zero","unspecified":"value"}',
        invalid_json='{"nillableTrue":null,"nillableOne":null,"nillableFalse":"false","nillableZero":null,"unspecified":"value"}',
        expected_error_type="string_type",
        expected_attribute_path=("nillableOne",),
        expected_attribute_value=None,
    )


@pytest.mark.parametrize("name", ["boolean_attribute_spellings", "boolean_attribute_whitespace"])
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_main_xmlschema_boolean_attribute_spellings(output_file: Path, name: str, entrypoint: str) -> None:
    """Read every xs:boolean attribute of the converter through one reader (#7719).

    ``abstract`` (of a substitution head and of a root element), ``mixed`` (of a complex type and of complex
    content) and ``nillable`` take ``1`` and ``0`` as ``true`` and ``false`` do, and the whitespace of the lexical
    value is collapsed (XML Schema Part 2, ``boolean`` has ``whiteSpace`` ``collapse``). ``boolean_attribute_spellings``
    is a schema a validating XSD library loads; the whitespace spellings of ``boolean_attribute_whitespace`` are
    valid by the specification, but libxml2 rejects them, so that schema has no native check.
    """
    source = XML_SCHEMA_DATA_PATH / f"{name}.xsd"
    if entrypoint == "cli":
        run_main_and_assert(input_path=source, output_path=output_file, input_file_type="xmlschema")
    else:
        run_generate_file_and_assert(
            input_path=source, output_path=output_file, input_file_type=InputFileType.XMLSchema
        )
    if name == "boolean_attribute_spellings":
        etree.XMLSchema(etree.parse(str(source)))


def test_main_xmlschema_temporal_defaults(output_file: Path) -> None:
    """Generate typed defaults for XML Schema temporal lexical values."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "temporal_defaults.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_temporal_default_import_alias(output_file: Path) -> None:
    """Keep temporal default expressions bound when a generated field reserves the import alias."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "temporal_default_import_alias.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=[
            "--generate-schema-validators",
            "--output-model-type",
            "pydantic_v2.BaseModel",
        ],
        force_exec_validation=True,
        importable_module_name="generated_xml_temporal_default_import_alias",
        importable_module_attribute="Root",
    )


def test_main_xmlschema_temporal_default_moves_to_parentheses_when_its_head_overflows(output_file: Path) -> None:
    """Put a temporal default in parentheses when the line up to the bracket of its call is over the line length.

    The call used to be split at its own bracket, which left a head of 95 columns.
    """
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "temporal_default_long_names.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=["--formatters", "builtin", "--disable-timestamp", "--target-python-version", "3.11"],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="generated_xml_temporal_default_long_names",
        model_name="Root",
        valid_json="{}",
        invalid_json='{"aVeryLongEventTimestampFieldName":"x"}',
        expected_error_type="datetime_from_date_parsing",
        expected_attribute_path=("aVeryLongEventTimestampFieldName",),
        expected_attribute_value=datetime(2026, 6, 4, 12, 34, 56, tzinfo=timezone.utc),
    )


@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param("dataclasses.dataclass", [], id="dataclass"),
        pytest.param("msgspec.Struct", [], id="msgspec"),
        pytest.param("pydantic_v2.BaseModel", [], id="pydantic"),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--type-overrides", '{"Stop.day": "builtins.str", "Stop.opens": "str | None"}'],
            id="pydantic-str-overrides",
        ),
        pytest.param("pydantic_v2.BaseModel", ["--type-mappings", "string+date=string"], id="pydantic-date-mapping"),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--type-mappings", "string+date=string", "--strict-types", "str"],
            id="pydantic-strict-date-mapping",
        ),
    ],
)
def test_main_xmlschema_converted_defaults_take_the_type_of_their_field(
    output_file: Path, output_model_type: str, extra_args: list[str]
) -> None:
    """Write a date, time, dateTime or dayTimeDuration default in the type its field is written as (#7809).

    A field written as ``str`` (dataclass and msgspec output, a ``str`` type override, a type mapping to ``string``,
    also as ``StrictStr`` under ``--strict-types str``), also as a member of a union without the logical type or as the
    items of a list, takes the default's text; a field
    with a member of the logical type keeps the object (``time | str``). A member that is a type alias reads as the
    type it holds (msgspec ``str | DayCount``). An absent field reads the default, a field the payload sets reads the
    payload.
    """
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "temporal_default_types.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=[
            *BACKEND_GOLDEN_TARGET_ARGS,
            "--formatters",
            "builtin",
            "--output-model-type",
            output_model_type,
            *extra_args,
        ],
        force_exec_validation=True,
    )
    with _generated_model(output_file, "generated_xmlschema_temporal_default_types", "Stop") as model:
        read = (
            partial(msgspec.json.decode, type=model)
            if output_model_type == "msgspec.Struct"
            else _model_json_validator(model)
        )
        parsed = [read(payload) for payload in ("{}", '{"day": "2022-02-01", "days": ["2022-02-01"]}')]
    assert_output("".join(f"{value!r}\n" for value in parsed))


@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", [*BACKEND_GOLDEN_TARGET_ARGS], id="pydantic"),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--preset", "standard-py312-20261216", "--target-python-version", "3.12"],
            id="pydantic-preset",
        ),
        pytest.param("dataclasses.dataclass", [*BACKEND_GOLDEN_TARGET_ARGS], id="dataclass"),
    ],
)
def test_main_xmlschema_named_simple_type_defaults_take_their_type(
    output_file: Path, output_model_type: str, extra_args: list[str]
) -> None:
    """Read the default or fixed value of an element by the named simple type it uses (#8191, #8253).

    A named restriction of ``xs:date``, ``xs:int`` or ``xs:boolean`` and a named ``xs:list`` give their default the
    value of that type, as a builtin or inline type does; a fixed value of a named ``xs:int`` is the number and one of a
    named ``xs:decimal`` a ``Decimal``. A union value, named or inline, is read as its first member whose type and
    facets accept it: the "1" of ``Unbounded | int`` is not the enumeration's word and is 1, the "7" of ``DayOrCount``
    and ``DateOrInt`` is no date, the "5" of ``FlagOrCount`` no boolean, the "7" of ``LettersOrInt`` does not match the
    pattern, the "123" of ``ShortOrInt`` is too long for the string and the "7" of ``NestedBound`` is none of the words
    of its nested union: each is the number. The "20" of ``SmallOrText`` is above the maximum and stays the string, as
    the "7" of ``CodeOrCount`` stays the string of its ``xs:string`` member, also through the nested union
    ``NestedCode``. The items of a list of unions, a list member of a union ("unbounded" is no list of numbers) and a
    fixed value are read the same way. The text stayed as written: a date default under the presets held a ``str``, and
    the list default could not build the model without a preset. The presets drop the pattern of the date and say so.
    """
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=XML_SCHEMA_DATA_PATH / "named_simple_type_defaults.xsd",
            output_path=output_file,
            input_file_type="xmlschema",
            extra_args=["--formatters", "builtin", "--output-model-type", output_model_type, *extra_args],
            force_exec_validation=True,
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="warnings",
    )
    with _generated_model(output_file, "generated_xmlschema_named_simple_type_defaults", "Stop") as model:
        read = _model_json_validator(model)
        parsed = [
            read(payload) for payload in ("{}", '{"restricted": "2022-02-01", "count": 7, "either": "2022-02-01"}')
        ]
    assert_output("".join(f"{value!r}\n" for value in parsed), name="values")


def test_main_xmlschema_typed_dict_imports_nothing_for_the_defaults_it_drops(output_file: Path) -> None:
    """Import nothing for the temporal defaults of a TypedDict, which writes no default (#7840).

    A field whose type keeps the logical class (``datetime``, ``timedelta``) holds the expression that builds its
    default, and the module imported ``datetime as datetime_module`` for it although no line used it.
    """
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "temporal_default_types.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=[
            *BACKEND_GOLDEN_TARGET_ARGS,
            "--formatters",
            "builtin",
            "--output-model-type",
            "typing.TypedDict",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("output_model_type", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", [*BACKEND_GOLDEN_TARGET_ARGS, "--field-constraints"], id="pydantic"),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--preset", "standard-py312-20261017", "--target-python-version", "3.12"],
            id="pydantic-preset",
        ),
        pytest.param(
            "dataclasses.dataclass",
            ["--preset", "standard-py312-20261017", "--target-python-version", "3.12"],
            id="dataclass-preset",
        ),
        pytest.param(
            "msgspec.Struct",
            ["--preset", "standard-py312-20261017", "--target-python-version", "3.12"],
            id="msgspec-preset",
        ),
        pytest.param("typing.TypedDict", [*BACKEND_GOLDEN_TARGET_ARGS], id="typed-dict"),
    ],
)
def test_main_xmlschema_union_member_root_keeps_the_converted_default(
    output_file: Path, output_model_type: str, extra_args: list[str]
) -> None:
    """Give the root model of a union member the date default of its element, not a dump of it (#7925).

    The member of an inline ``xs:union`` of ``xs:date`` and a restricted ``xs:int`` becomes a root model that takes the
    element's default (under ``--field-constraints`` and the presets before 20261027), also as list items and in a named
    complex type. A type alias member (dataclass, msgspec) and a TypedDict write no default and import nothing for it.
    """
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "union_member_root_default.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=["--formatters", "builtin", "--output-model-type", output_model_type, *extra_args],
        force_exec_validation=True,
    )


def test_main_xmlschema_single_root_same_name(output_file: Path) -> None:
    """Inline a single root type when no other definition references it."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "single_root_item.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_inline_root(output_file: Path) -> None:
    """Generate a titled model for a single inline root element."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "inline_root.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_recursive_root(output_file: Path) -> None:
    """Keep recursive root definitions addressable."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "recursive_node.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_import_resolves_by_namespace(output_file: Path) -> None:
    """Resolve imported components by namespace without selecting imported roots."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "import_namespace.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_imported_namespace_name_collisions(output_file: Path) -> None:
    """Keep imported definitions distinct when local names collide."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "namespace_collisions.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_no_namespace_name_collision(output_file: Path) -> None:
    """Name no-namespace definitions distinctly when imported names collide."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "no_namespace_collision.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_namespace_fallback(output_file: Path) -> None:
    """Resolve unprefixed target-namespace names and referenced definitions."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "namespace_fallback.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_advanced_constructs(output_file: Path) -> None:
    """Generate models for abstract substitution groups and mixed content."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "advanced_constructs.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


@pytest.mark.parametrize(("output_model_type", "expected_name"), BACKEND_GOLDEN_CASES)
def test_main_xmlschema_output_model_types(
    output_file: Path,
    output_model_type: str,
    expected_name: str,
) -> None:
    """Generate representative XML Schema models across supported output backends."""
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=XML_SCHEMA_DATA_PATH / "advanced_constructs.xsd",
            output_path=output_file,
            input_file_type="xmlschema",
            extra_args=[*BACKEND_GOLDEN_TARGET_ARGS, "--output-model-type", output_model_type],
            force_exec_validation=True,
            importable_module_name=f"generated_xmlschema_{expected_name}",
            importable_module_attribute="Zoo",
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
    )


def test_main_xmlschema_multiple_substitution_groups(output_file: Path) -> None:
    """Generate models for elements affiliated with multiple substitution groups."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "multiple_substitution_groups.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_include_local_elements(output_file: Path) -> None:
    """Treat included global elements as local root candidates."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "include_local_elements.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_type_element_symbol_spaces(output_file: Path) -> None:
    """Keep same-name type definitions and element declarations distinct."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "type_element_symbol_spaces.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_type_alias_with_field_description_py312(output_file: Path) -> None:
    """Render a PEP 695 alias and field description through structured generation."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "type_alias_with_field_description.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=[
            "--use-type-alias",
            "--target-python-version",
            "3.12",
            "--use-field-description",
            "--formatters",
            "builtin",
        ],
    )


def test_main_xmlschema_model_groups_and_wildcards(output_file: Path) -> None:
    """Generate models for repeating model groups, defaults, fixed values, and wildcards."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "model_groups_and_wildcards.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_spec_constructs(output_file: Path) -> None:
    """Generate models for additional XML Schema 1.0 declaration and particle constructs."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "spec_constructs.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_list_defaults(output_file: Path) -> None:
    """Generate list-typed defaults from XML Schema list lexical values."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "list_defaults.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_utf16_input(tmp_path: Path, output_file: Path) -> None:
    """Generate models from XML Schema files that rely on XML encoding detection."""
    input_path = tmp_path / "utf16_schema.xsd"
    input_path.write_text(
        """<?xml version="1.0" encoding="UTF-16"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="utf16Item">
    <xs:complexType>
      <xs:sequence>
        <xs:element name="value" type="xs:string"/>
      </xs:sequence>
    </xs:complexType>
  </xs:element>
</xs:schema>
""",
        encoding="utf-16",
    )

    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_unicode_ncname_alias(tmp_path: Path, output_file: Path) -> None:
    """Generate aliases for XML NCName values that are not valid Python identifiers."""
    input_path = tmp_path / "unicode_ncname_schema.xsd"
    input_path.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="root">
    <xs:complexType>
      <xs:attribute name="ำ62" type="xs:integer"/>
    </xs:complexType>
  </xs:element>
</xs:schema>
""",
        encoding="utf-8",
    )

    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_unsupported_xsd_pattern_importable(tmp_path: Path, output_file: Path) -> None:
    """Skip XSD regex facets that Python/Pydantic cannot compile at import time."""
    input_path = tmp_path / "unsupported_xsd_pattern.xsd"
    input_path.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:simpleType name="NameToken">
    <xs:restriction base="xs:string">
      <xs:pattern value="\\i\\c*"/>
    </xs:restriction>
  </xs:simpleType>
  <xs:simpleType name="BrokenPattern">
    <xs:restriction base="xs:string">
      <xs:pattern value="("/>
    </xs:restriction>
  </xs:simpleType>
  <xs:element name="root" type="NameToken"/>
  <xs:element name="broken" type="BrokenPattern"/>
</xs:schema>
""",
        encoding="utf-8",
    )

    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_self_extension_without_redefine_importable(tmp_path: Path, output_file: Path) -> None:
    """Emit the local content for a self-extension when no redefined base exists."""
    input_path = tmp_path / "self_extension_without_redefine.xsd"
    input_path.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:complexType name="Node">
    <xs:complexContent>
      <xs:extension base="Node">
        <xs:sequence>
          <xs:element name="child" type="xs:string"/>
        </xs:sequence>
      </xs:extension>
    </xs:complexContent>
  </xs:complexType>
  <xs:element name="root" type="Node"/>
</xs:schema>
""",
        encoding="utf-8",
    )

    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_redefine_self_references_importable(tmp_path: Path, output_file: Path) -> None:
    """Resolve self-references inside xs:redefine against the original definition."""
    (tmp_path / "base.xsd").write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" targetNamespace="urn:redefine" xmlns="urn:redefine">
  <xs:group name="group">
    <xs:sequence>
      <xs:element name="base" type="xs:string"/>
    </xs:sequence>
  </xs:group>
  <xs:attributeGroup name="attrs">
    <xs:attribute name="baseAttr" type="xs:string"/>
  </xs:attributeGroup>
  <xs:complexType name="Container">
    <xs:group ref="group"/>
    <xs:attributeGroup ref="attrs"/>
  </xs:complexType>
  <xs:element name="root" type="Container"/>
</xs:schema>
""",
        encoding="utf-8",
    )
    input_path = tmp_path / "redefine_self_reference.xsd"
    input_path.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" targetNamespace="urn:redefine" xmlns="urn:redefine">
  <xs:redefine schemaLocation="base.xsd">
    <xs:group name="group">
      <xs:sequence>
        <xs:element name="before" type="xs:string"/>
        <xs:group ref="group"/>
        <xs:element name="after" type="xs:string"/>
      </xs:sequence>
    </xs:group>
    <xs:attributeGroup name="attrs">
      <xs:attributeGroup ref="attrs"/>
      <xs:attribute name="addedAttr" type="xs:string"/>
    </xs:attributeGroup>
    <xs:attributeGroup name="newAttrs">
      <xs:attribute name="newAttr" type="xs:string"/>
    </xs:attributeGroup>
    <xs:complexType name="Container">
      <xs:complexContent>
        <xs:extension base="Container">
          <xs:sequence>
            <xs:element name="tail" type="xs:string"/>
          </xs:sequence>
        </xs:extension>
      </xs:complexContent>
    </xs:complexType>
  </xs:redefine>
</xs:schema>
""",
        encoding="utf-8",
    )

    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_schema_composition(output_file: Path) -> None:
    """Generate models from include, redefine, override, and chameleon schemas."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "schema_composition.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_xsd11_constructs(output_file: Path) -> None:
    """Generate models from XML Schema 1.1 open content and alternatives."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "xsd11_constructs.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_versioning_auto(output_file: Path) -> None:
    """Apply XSD 1.1 conditional inclusion when auto-detection sees versioning attributes."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "versioning.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_versioning_xsd10(output_file: Path) -> None:
    """Apply XSD 1.0 conditional inclusion when requested through --schema-version."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "versioning.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=["--schema-version", "1.0"],
    )


def test_main_xmlschema_versioning_auto_from_include(output_file: Path) -> None:
    """Detect XSD 1.1 versioning attributes from included schemas in auto mode."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "versioning_include.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_versioning_include_xsd10(output_file: Path) -> None:
    """Keep included XSD versioning conditional on an explicit XSD 1.0 processor version."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "versioning_include.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=["--schema-version", "1.0"],
    )


def test_main_xmlschema_default_open_content_applies_to_empty(output_file: Path) -> None:
    """Apply defaultOpenContent to empty complex content only when requested."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "default_open_content_applies_to_empty.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_default_open_content_applies_to_empty_whitespace(output_file: Path) -> None:
    """Read the whitespace of an xs:boolean appliesToEmpty value as the specification collapses it (#7719)."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "default_open_content_applies_to_empty_whitespace.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_datatypes_and_mixed_content(output_file: Path) -> None:
    """Generate models from XSD built-in datatypes and complexContent mixed content."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "datatypes_and_mixed_content.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_builtin_datatypes_matrix(output_file: Path) -> None:
    """Generate models for the W3C XML Schema built-in datatype set."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "builtin_datatypes_matrix.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_datetime_classes_default(output_file: Path) -> None:
    """Use XML Schema datetime defaults when no datetime class option is set."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "datetime_classes.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
    )


def test_main_xmlschema_datetime_classes_naive(output_file: Path) -> None:
    """Respect an explicit NaiveDatetime class for XML Schema date-time types."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "datetime_classes.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=["--output-datetime-class", "NaiveDatetime"],
    )


def test_main_xmlschema_datetime_classes_aware(output_file: Path) -> None:
    """Respect an explicit AwareDatetime class for XML Schema date-time types."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "datetime_classes.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=["--output-datetime-class", "AwareDatetime"],
    )


def test_main_xmlschema_blocks_relative_schema_location_outside_base_path(
    capsys: pytest.CaptureFixture[str],
    output_file: Path,
) -> None:
    """Reject XML Schema includes that resolve outside the input base path."""
    project_dir = output_file.parent / "project"
    secret_dir = output_file.parent / "secret"
    project_dir.mkdir()
    secret_dir.mkdir()
    (secret_dir / "leak.xsd").write_text(
        """<?xml version="1.0"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:simpleType name="Leaked"><xs:restriction base="xs:string"/></xs:simpleType>
</xs:schema>
""",
        encoding="utf-8",
    )
    input_file = project_dir / "attack.xsd"
    input_file.write_text(
        """<?xml version="1.0"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:include schemaLocation="../secret/leak.xsd"/>
  <xs:element name="Root" type="Leaked"/>
</xs:schema>
""",
        encoding="utf-8",
    )

    run_main_and_assert(
        input_path=input_file,
        output_path=output_file,
        input_file_type="xmlschema",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Blocked unsafe XML Schema schemaLocation",
        output_should_not_exist=True,
    )


def test_main_xmlschema_blocks_absolute_schema_location_outside_base_path(
    capsys: pytest.CaptureFixture[str],
    output_file: Path,
) -> None:
    """Reject absolute XML Schema includes outside the input base path."""
    project_dir = output_file.parent / "project"
    secret_dir = output_file.parent / "secret"
    project_dir.mkdir()
    secret_dir.mkdir()
    secret_schema = secret_dir / "leak.xsd"
    secret_schema.write_text(
        """<?xml version="1.0"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:simpleType name="Leaked"><xs:restriction base="xs:string"/></xs:simpleType>
</xs:schema>
""",
        encoding="utf-8",
    )
    input_file = project_dir / "attack.xsd"
    input_file.write_text(
        f"""<?xml version="1.0"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:include schemaLocation="{secret_schema}"/>
  <xs:element name="Root" type="Leaked"/>
</xs:schema>
""",
        encoding="utf-8",
    )

    run_main_and_assert(
        input_path=input_file,
        output_path=output_file,
        input_file_type="xmlschema",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Blocked unsafe XML Schema schemaLocation",
        output_should_not_exist=True,
    )


def test_main_xmlschema_parse_error(capsys: pytest.CaptureFixture[str], output_file: Path) -> None:
    """Report invalid XML Schema syntax through the CLI."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "invalid_xml.xml",
        output_path=output_file,
        input_file_type="xmlschema",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Invalid XML Schema document",
        output_should_not_exist=True,
    )


def test_main_xmlschema_wrong_root_error(capsys: pytest.CaptureFixture[str], output_file: Path) -> None:
    """Report non-schema XML roots through explicit XML Schema parsing."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "invalid_root.xml",
        output_path=output_file,
        input_file_type="xmlschema",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="XML Schema root element must be xs:schema",
        output_should_not_exist=True,
    )


def test_main_xmlschema_auto_broken_xml_error(capsys: pytest.CaptureFixture[str], output_file: Path) -> None:
    """Exercise XML Schema auto-detection for malformed XML input."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "invalid_xml.xml",
        output_path=output_file,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Can't infer input file type",
        output_should_not_exist=True,
    )


def test_main_xmlschema_auto_wrong_root_error(capsys: pytest.CaptureFixture[str], output_file: Path) -> None:
    """Exercise XML Schema auto-detection for non-schema XML input."""
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "invalid_root.xml",
        output_path=output_file,
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Can't infer input file type",
        output_should_not_exist=True,
    )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("fixture", ["pattern_alternatives", "pattern_alternatives_simple", "pattern_controls"])
@pytest.mark.parametrize(
    ("backend", "suffix", "field_constraints"),
    [
        ("pydantic_v2.BaseModel", "pydantic", True),
        ("pydantic_v2.BaseModel", "pydantic_constrained", False),
        ("pydantic_v2.dataclass", "pydantic_dataclass", True),
        ("msgspec.Struct", "msgspec", True),
    ],
)
def test_xmlschema_pattern_alternatives(
    output_file: Path, entrypoint: str, fixture: str, backend: str, suffix: str, *, field_constraints: bool
) -> None:
    """Match the XSD oracle for sibling alternatives and intersect inherited constraints."""
    input_path = XML_SCHEMA_DATA_PATH / f"{fixture}.xsd"
    # Keep the deep regex fixture on its selected formatter; the compact fixture checks default parity.
    explicit_builtin = fixture == "pattern_alternatives"
    if entrypoint == "cli":
        extra_args = ["--output-model-type", backend, "--target-python-version", "3.10", "--disable-timestamp"]
        if field_constraints:
            extra_args.append("--field-constraints")
        if explicit_builtin:
            extra_args.extend(["--formatters", "builtin"])
        run_main_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type="xmlschema",
            extra_args=extra_args,
        )
    else:
        run_generate_file_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type=InputFileType.XMLSchema,
            output_model_type=DataModelType(backend),
            target_python_version=PythonVersion.PY_310,
            field_constraints=field_constraints,
            use_annotated=backend == "msgspec.Struct",
            disable_timestamp=True,
            **({"formatters": [Formatter.BUILTIN]} if explicit_builtin else {}),
        )
    if fixture == "pattern_controls":
        return
    cases = json.loads((XML_SCHEMA_DATA_PATH / f"{fixture}.cases.json").read_text())
    results = []
    with _generated_model(output_file, f"generated_{fixture}_{suffix}_{entrypoint}", "Root") as model:
        validate = (
            msgspec.json.Decoder(type=model).decode if backend == "msgspec.Struct" else _model_json_validator(model)
        )
        for field, values in cases["values"].items():
            for value in values:
                try:
                    validate(json.dumps(cases["base"] | {field: value}))
                except (ValidationError, msgspec.ValidationError):
                    valid = False
                else:
                    valid = True
                results.append({"field": field, "value": value, "valid": valid})
    assert_output(json.dumps(results, indent=2) + "\n")
    if backend != "msgspec.Struct":
        assert_generated_model_json_validation(
            output_file,
            module_name=f"generated_{fixture}_{suffix}_{entrypoint}_alias",
            model_name="Token",
            valid_json=json.dumps(cases["alias"]["valid"]),
            invalid_json=json.dumps(cases["alias"]["invalid"]),
            expected_error_type="string_pattern_mismatch",
        )


@pytest.mark.parametrize(
    "extra_args",
    [
        [],
        ["--field-constraints"],
    ],
)
def test_xmlschema_compiled_pattern_alias_without_regex_engine(output_file: Path, extra_args: list[str]) -> None:
    """Leave ``regex_engine`` off the models that use a type alias whose XSD pattern is already compiled.

    Targets before Pydantic 2.8 keep JSON Schema patterns as strings in type aliases, so their users select the
    engine. Combined XSD patterns are compiled for every target, ``2`` included, so they need Pydantic 2.8, from which
    they validate without a config. ``--field-constraints`` keeps the compiled pattern in ``Field()``.
    """
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=XML_SCHEMA_DATA_PATH / "pattern_alternatives_simple.xsd",
            output_path=output_file,
            input_file_type="xmlschema",
            extra_args=[
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--use-type-alias",
                "--target-pydantic-version",
                "2",
                "--target-python-version",
                "3.10",
                "--disable-timestamp",
                *extra_args,
            ],
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="warnings",
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="generated_pattern_alternatives_simple_type_alias",
        model_name="Root",
        valid_json=json.dumps({"value": "ABC"}),
        invalid_json=json.dumps({"value": "ABC\n"}),
        expected_error_type="string_pattern_mismatch",
    )


@pytest.mark.parametrize(
    ("name", "backend", "extra_args"),
    [
        (
            "inherited",
            "pydantic_v2.BaseModel",
            [
                "--field-constraints",
                "--base-class",
                "tests.data.python.pattern_intersection_base.PythonRegexIntermediate",
                "--reuse-model",
            ],
        ),
        ("constrained", "pydantic_v2.dataclass", []),
        ("collapsed", "pydantic_v2.BaseModel", ["--field-constraints", "--collapse-root-models"]),
        (
            "collapsed_dataclass",
            "pydantic_v2.dataclass",
            ["--field-constraints", "--collapse-root-models", "--target-pydantic-version", "2.14"],
        ),
        (
            "custom_alias",
            "pydantic_v2.BaseModel",
            [
                "--field-constraints",
                "--use-root-model-type-alias",
                "--use-annotated",
                "--custom-template-dir",
                str(DATA_PATH / "templates" / "root_alias_constraints"),
            ],
        ),
    ],
)
@pytest.mark.filterwarnings("ignore:Possible set symmetric difference:FutureWarning")
def test_xmlschema_compiled_patterns(output_file: Path, name: str, backend: str, extra_args: list[str]) -> None:
    """Keep Python pattern semantics across import aliases, inheritance and root model transformations.

    An ``anyURI`` takes no pattern, so ``Field()`` arguments leave its pattern out with a warning.
    """
    with (
        pytest.warns(UserWarning, match=r"Pydantic does not take pattern on AnyUrl; Parent\.uri ")
        if "--field-constraints" in extra_args
        else nullcontext()
    ):
        run_main_and_assert(
            input_path=XML_SCHEMA_DATA_PATH / "pattern_runtime.xsd",
            output_path=output_file,
            input_file_type="xmlschema",
            extra_args=[
                "--output-model-type",
                backend,
                "--disable-timestamp",
                "--target-python-version",
                "3.10",
                "--formatters",
                "builtin",
                *extra_args,
            ],
        )
    cases = json.loads((XML_SCHEMA_DATA_PATH / "pattern_runtime.cases.json").read_text(encoding="utf-8"))
    for case in cases["cases"]:
        assert_generated_model_json_validation(
            output_file,
            module_name=f"generated_pattern_runtime_{name}",
            model_name="Root",
            valid_json=json.dumps(cases["base"] | case["valid"]),
            invalid_json=json.dumps(cases["base"] | case["invalid"]),
            expected_error_type="string_pattern_mismatch",
        )


XSD_PROPERTY_COLLISIONS = (
    "mixed_element",
    "mixed_attribute",
    "element_attribute",
    "namespaced_elements",
    "namespaced_attributes",
    "local_forms",
    "simple_content_collision",
    "simple_content_value",
    "default_namespace_distinct",
    "default_namespace_attributes",
)
XSD_PROPERTY_CONTROLS = (
    "ordinary",
    "repeated_refs",
    "group_reuse",
    "choice_reuse",
    "choice_ref_local",
    "inherited_override",
    "nested_scope",
    "simple_content",
    "global_elements",
    "global_local_reuse",
    "chameleon_reuse",
    "default_namespace_reuse",
    "default_namespace_alias_reuse",
    "empty_namespace_reuse",
)
XSD_PROPERTY_SHARED_INSTANCES = {
    "empty_namespace_reuse.xml": "group_reuse.xml",
    "simple_content_collision.xml": "namespaced_attributes.xml",
    "simple_content_collision.invalid.xml": "namespaced_attributes.invalid.xml",
}
XSD_PROPERTY_BACKENDS = (
    DataModelType.PydanticV2BaseModel,
    DataModelType.PydanticV2Dataclass,
    DataModelType.DataclassesDataclass,
    DataModelType.TypingTypedDict,
    DataModelType.MsgspecStruct,
)


@pytest.mark.parametrize("name", [*XSD_PROPERTY_COLLISIONS, *XSD_PROPERTY_CONTROLS])
def test_native_xsd_property_names(name: str) -> None:
    """Confirm collision and reuse fixtures are legal XSD with valid XML instances."""
    source = XML_SCHEMA_DATA_PATH / "field_name_collisions" / name
    valid, invalid = (
        source.with_name(XSD_PROPERTY_SHARED_INSTANCES.get(instance, instance))
        for instance in (f"{name}.xml", f"{name}.invalid.xml")
    )
    schema = etree.XMLSchema(etree.parse(str(source.with_suffix(".xsd"))))
    schema.assertValid(etree.parse(str(valid)))
    with pytest.raises(etree.DocumentInvalid):
        schema.assertValid(etree.parse(str(invalid)))


@pytest.mark.parametrize("name", [*XSD_PROPERTY_CONTROLS, "element_attribute", "unused"])
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_xsd_property_reuse(name: str, entrypoint: str, output_file: Path) -> None:
    """Hold every value of an element name declared more than once in one field, and keep scope and ordinary fields.

    Declarations a document holds together (a repeated ``ref``, a group used twice, a ``ref`` beside a local
    declaration) are one list field with the bounds they add up to (#7717); alternatives in a ``choice`` stay one
    single-value field, also when their schemas differ, and an attribute of the same name still takes the field.
    """
    source = XML_SCHEMA_DATA_PATH / "field_name_collisions" / f"{name}.xsd"
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=source,
            output_path=output_file,
            input_file_type="xmlschema",
            extra_args=["--disable-timestamp"],
        )
    else:
        run_generate_file_and_assert(
            input_path=source,
            output_path=output_file,
            input_file_type=InputFileType.XMLSchema,
            disable_timestamp=True,
        )

    if name != "unused":
        return
    schema = etree.XMLSchema(etree.parse(str(source)))
    schema.assertValid(etree.parse(str(source.with_name("ordinary.xml"))))
    with pytest.raises(etree.DocumentInvalid):
        schema.assertValid(etree.parse(str(source.with_name("ordinary.invalid.xml"))))
    payloads = DATA_PATH / "payloads/xsd_field_name_collisions"
    assert_generated_model_json_validation(
        output_file,
        module_name=f"unused_xsd_property_{entrypoint}",
        model_name="Root",
        valid_json=(payloads / "ordinary.json").read_text(),
        invalid_json=(payloads / "ordinary_invalid.json").read_text(),
        expected_error_type="int_parsing",
        expected_attribute_path=("item",),
        expected_attribute_value=1,
    )


@pytest.mark.parametrize("backend", XSD_PROPERTY_BACKENDS)
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_xsd_ordinary_fields_runtime(backend: DataModelType, entrypoint: str, output_file: Path) -> None:
    """Keep field order and usable generated types across all supported backends."""
    source = XML_SCHEMA_DATA_PATH / "field_name_collisions/ordinary.xsd"
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=source,
            output_path=output_file,
            input_file_type="xmlschema",
            extra_args=["--disable-timestamp", "--output-model-type", backend.value],
        )
    else:
        run_generate_file_and_assert(
            input_path=source,
            output_path=output_file,
            input_file_type=InputFileType.XMLSchema,
            output_model_type=backend,
            disable_timestamp=True,
        )
    payloads = DATA_PATH / "payloads/xsd_field_name_collisions"
    valid_json = (payloads / "ordinary.json").read_text(encoding="utf-8")
    invalid_json = (payloads / "ordinary_invalid.json").read_text(encoding="utf-8")
    with _generated_model(output_file, f"b65_{backend.name}_{entrypoint}", "Root") as model:
        fields = list(model.__annotations__)
        if backend == DataModelType.TypingTypedDict:
            with _generated_model(
                DATA_PATH / "python/xsd_field_name_collisions/native_typeddict.py", "native_xsd_typeddict", "NativeRoot"
            ) as native_model:
                try:
                    _model_json_validator(native_model)
                except PydanticUserError as native_error:
                    assert_output(f"{native_error.code}: {native_error.message}\n", name="typeddict_error")
                    with pytest.raises(PydanticUserError) as generated_error:
                        _model_json_validator(model)
                    assert_output(
                        f"{generated_error.value.code}: {generated_error.value.message}\n", name="typeddict_error"
                    )
                    assert_output(
                        json.dumps({"fields": fields, "item": model(**json.loads(valid_json))["item"]}, indent=2)
                        + "\n",
                        name="typeddict_item",
                    )
                    return
        if backend == DataModelType.MsgspecStruct:
            value = msgspec.json.decode(valid_json, type=model)
            item = value.item
            with pytest.raises(msgspec.ValidationError):
                msgspec.json.decode(invalid_json, type=model)
        else:
            validate = _model_json_validator(model)
            value = validate(valid_json)
            item = value["item"] if isinstance(value, dict) else value.item
            with pytest.raises(ValidationError):
                validate(invalid_json)

    assert_output(
        json.dumps({"fields": fields, "item": item}, indent=2) + "\n",
    )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize(
    ("schema_group", "case"),
    [
        (schema_group, case)
        for schema_group in ("occurrence_bounds", "simple_content_inheritance")
        for case in json.loads((DATA_PATH / f"payloads/xmlschema_{schema_group}/cases.json").read_text())
    ],
    ids=lambda value: value["name"] if isinstance(value, dict) else value,
)
def test_xmlschema_composed_content(output_file: Path, entrypoint: str, schema_group: str, case: dict) -> None:
    """Preserve occurrence limits and inherited scalar content through real generation."""
    name = case["name"]
    source = XML_SCHEMA_DATA_PATH / schema_group / f"{name}.xsd"
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=source,
            output_path=output_file,
            input_file_type="xmlschema",
            extra_args=[
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--field-constraints",
                "--use-field-description",
                "--disable-timestamp",
            ],
            force_exec_validation=True,
        )
    else:
        run_generate_file_and_assert(
            input_path=source,
            output_path=output_file,
            input_file_type=InputFileType.XMLSchema,
            output_model_type=DataModelType.PydanticV2BaseModel,
            field_constraints=True,
            use_field_description=True,
            disable_timestamp=True,
        )
    with _generated_model(output_file, f"generated_{schema_group}_{name}", "Root") as model:
        results = []
        for sample in case["samples"]:
            if sample["valid"]:
                value = model.model_validate(sample["data"])
                if schema_group == "simple_content_inheritance":
                    results.append(value.model_dump(mode="json"))
            else:
                with pytest.raises(ValidationError):
                    model.model_validate(sample["data"])
        if schema_group == "simple_content_inheritance":
            assert_output(
                json.dumps(results, indent=2) + "\n",
            )


@pytest.mark.parametrize("name", ["root", "rebound_prefix"])
def test_main_xmlschema_attribute_ref_type_scope(output_file: Path, name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Resolve the type of a referenced attribute in the scope of the declaration that names it (#7718).

    ``root`` refers to attributes of another schema document, where the referrer binds ``tns`` to its own namespace;
    ``rebound_prefix`` rebinds ``t`` on the complex type that holds the references. The default of ``wait`` is no
    lexical duration, so no validating XSD library loads these schemas. ``cost`` is a ``Cost`` and ``wait`` a ``Wait``
    where the type name is read in the scope of the declared attribute, as it is where the referrer binds no prefix
    of that name.
    """
    monkeypatch.delenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", raising=False)
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=XML_SCHEMA_DATA_PATH / "attribute_ref_scope" / f"{name}.xsd",
            output_path=output_file,
            input_file_type="xmlschema",
            extra_args=["--disable-timestamp", "--target-python-version", "3.10"],
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="warnings",
    )
    with _generated_model(output_file, f"generated_attribute_ref_scope_{name}", "Root") as model:
        assert_output(
            json.dumps({"cost": model.model_validate({"cost": "5"}).model_dump(mode="json")["cost"]}) + "\n",
            name="payload",
        )
        with pytest.raises(ValidationError):
            model.model_validate({"cost": "never"})


DEFAULT_NAMESPACE_XML = (
    '<root xmlns="urn:a" xmlns:a="urn:a" xmlns:b="urn:b" a:version="1" grade="5" at="2"><code>3</code><level>4</level>'
    "<codes>1 2</codes><either>5</either><address><street>s</street><zip>6</zip><country>c</country></address>"
    '<amount unit="u">7</amount><count>8</count><circle><r>9</r></circle><b:note>text</b:note>'
    '<flag xmlns="">true</flag></root>'
)
DEFAULT_NAMESPACE_PAYLOAD = {
    "version": "1",
    "grade": "5",
    "at": "2",
    "code": "3",
    "level": "4",
    "codes": ["1", "2"],
    "either": "5",
    "address": {"street": "s", "zip": "6", "country": "c"},
    "amount": {"value": "7", "unit": "u"},
    "count": "8",
    "shape": {"r": "9"},
    "note": "text",
    "flag": "true",
}
DEFAULT_NAMESPACE_INVALID_VALUES = {
    "version": "x",
    "grade": "12",
    "at": "x",
    "code": "x",
    "level": "12",
    "codes": ["x"],
    "either": "x",
    "address": {"street": "s", "zip": "x", "country": "c"},
    "amount": {"value": "x", "unit": "u"},
    "count": "x",
    "shape": {"r": "x"},
}


@pytest.mark.parametrize("spelling", ["prefixed", "unprefixed"])
def test_main_xmlschema_unprefixed_names_in_default_namespace(output_file: Path, spelling: str) -> None:
    """Read a name without a prefix in the default namespace declared where it is written (#7913).

    ``unprefixed`` declares ``xmlns="urn:a"`` and writes every QName attribute without a prefix (``ref``, ``type``,
    ``base``, ``itemType``, ``memberTypes``, ``substitutionGroup``, on elements, attributes, groups and attribute
    groups), one ``ref`` under ``xmlns="urn:b"`` and one under ``xmlns=""``; ``prefixed`` writes the same names with
    ``a:`` and ``b:``. The imported urn:b declares the same local names, so both spellings write the same models only
    where a name without a prefix is read in the default namespace. The valid document's values are kept and each
    value the schema refuses is rejected.
    """
    source = XML_SCHEMA_DATA_PATH / "default_namespace" / spelling / "main.xsd"
    run_main_and_assert(
        input_path=source,
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=["--disable-timestamp"],
    )
    etree.XMLSchema(etree.parse(str(source))).assertValid(etree.fromstring(DEFAULT_NAMESPACE_XML))
    with _generated_model(output_file, f"generated_default_namespace_{spelling}", "Root") as model:
        assert_output(
            json.dumps(model.model_validate(DEFAULT_NAMESPACE_PAYLOAD).model_dump(mode="json"), indent=2) + "\n",
            name="payload",
        )
        for field, value in DEFAULT_NAMESPACE_INVALID_VALUES.items():
            with pytest.raises(ValidationError):
                model.model_validate({**DEFAULT_NAMESPACE_PAYLOAD, field: value})


def test_main_xmlschema_xsd_namespace_as_default_namespace(output_file: Path) -> None:
    """Read built-in type names without a prefix where the XML Schema namespace is the default namespace.

    ``type``, a simple content extension's ``base``, ``itemType`` and ``memberTypes`` name built-in types.
    """
    source = XML_SCHEMA_DATA_PATH / "default_namespace" / "xsd_namespace_default.xsd"
    etree.XMLSchema(etree.parse(str(source)))
    run_main_and_assert(
        input_path=source,
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=["--disable-timestamp"],
    )


CHAMELEON_ADDRESS_XML = (
    '<root xmlns="urn:a"><customer><address><street>s</street><zip>{}</zip></address></customer></root>'
)
CHAMELEON_TWO_NAMESPACES_XML = (
    '<root xmlns="urn:a"><customer><name>n</name><address><street>s</street><zip>1</zip></address></customer>'
    '<other><name xmlns="urn:c">m</name><address xmlns="urn:c"><street>t</street><zip>{}</zip></address></other></root>'
)
CHAMELEON_HOLDER_XML = (
    '<a:root xmlns:a="urn:a"><a:customer><a:name>n</a:name></a:customer><a:holder><width>1</width><height>2</height>'
    "<depth>3</depth><weight>4</weight><length>5</length><radius>6</radius><count>7</count><level>{}</level>"
    "</a:holder></a:root>"
)
CHAMELEON_HOLDER = {
    "width": "1",
    "height": "2",
    "depth": "3",
    "weight": "4",
    "length": "5",
    "radius": "6",
    "count": "7",
    "level": "8",
}


@pytest.mark.parametrize(
    ("name", "valid_xml", "invalid_xml", "valid", "invalid"),
    [
        pytest.param(
            name,
            CHAMELEON_ADDRESS_XML.format(valid_zip),
            CHAMELEON_ADDRESS_XML.format(invalid_zip),
            {"customer": {"address": {"street": "s", "zip": valid_zip}}},
            {"customer": {"address": {"street": "s", "zip": invalid_zip}}},
            id=name,
        )
        for name, valid_zip, invalid_zip in (
            ("issue", "1", "x"),
            ("prefixed", "1", "x"),
            ("no_namespace_import", "12345", "123456"),
        )
    ]
    + [
        pytest.param(
            "two_namespaces",
            CHAMELEON_TWO_NAMESPACES_XML.format("2"),
            CHAMELEON_TWO_NAMESPACES_XML.format("x"),
            {
                "customer": {"name": "n", "address": {"street": "s", "zip": "1"}},
                "other": {"name": "m", "address": {"street": "t", "zip": "2"}},
            },
            {
                "customer": {"name": "n", "address": {"street": "s", "zip": "1"}},
                "other": {"name": "m", "address": {"street": "t", "zip": "x"}},
            },
            id="two_namespaces",
        ),
        pytest.param(
            "substitution",
            '<root xmlns="urn:a"><drawing><circle>3</circle></drawing></root>',
            '<root xmlns="urn:a"><drawing><circle>1.5</circle></drawing></root>',
            {"drawing": {"shape": "3"}},
            {"drawing": {"shape": "1.5"}},
            id="substitution",
        ),
        pytest.param(
            "id_reuse",
            CHAMELEON_HOLDER_XML.format("8"),
            CHAMELEON_HOLDER_XML.format("100"),
            {"customer": {"name": "n"}, "holder": CHAMELEON_HOLDER},
            {"customer": {"name": "n"}, "holder": {**CHAMELEON_HOLDER, "level": "100"}},
            id="id_reuse",
        ),
    ],
)
def test_main_xmlschema_chameleon_include_unprefixed_names(
    output_file: Path, name: str, valid_xml: str, invalid_xml: str, valid: dict[str, object], invalid: dict[str, object]
) -> None:
    """Read a name in no namespace in a schema document included without a targetNamespace in the includer's (#7929).

    ``issue`` includes such a document into urn:a and imports urn:b, which declares the same type name; ``prefixed``
    is the same schema with the included document in urn:a writing ``a:`` names, and writes the same models.
    ``two_namespaces`` includes one document into urn:a and urn:c, and each copy reads its own namespace's type.
    ``no_namespace_import`` imports a schema without a namespace that declares the same type names, read through a
    nested include. ``substitution`` declares a substitution group in the included document. ``id_reuse`` includes a
    document with top-level annotations before a schema without a namespace whose names are in no namespace.
    """
    source = XML_SCHEMA_DATA_PATH / "chameleon_names" / name / "main.xsd"
    run_main_and_assert(
        input_path=source,
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=["--disable-timestamp"],
    )
    schema = etree.XMLSchema(etree.parse(str(source)))
    schema.assertValid(etree.fromstring(valid_xml))
    with pytest.raises(etree.DocumentInvalid):
        schema.assertValid(etree.fromstring(invalid_xml))
    with _generated_model(output_file, f"generated_chameleon_names_{name}", "Root") as model:
        assert_output(json.dumps(model.model_validate(valid).model_dump(mode="json"), indent=2) + "\n", name="payload")
        with pytest.raises(ValidationError):
            model.model_validate(invalid)


def test_main_xmlschema_warn_invalid_duration_defaults(output_file: Path) -> None:
    """Warn about a duration default that is no lexical value of its type and keep it as written (#5536).

    The type is read through restrictions of named and inline simple types; strings, lists, simple content, an
    untyped attribute and a restriction of itself are not read as durations.
    """
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=XML_SCHEMA_DATA_PATH / "invalid_duration_defaults.xsd",
            output_path=output_file,
            input_file_type="xmlschema",
            extra_args=["--disable-timestamp", "--target-python-version", "3.10"],
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="warnings",
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="default"),
        pytest.param(["--ignore-ref-siblings-by-schema-version"], id="ignore-ref-siblings"),
        pytest.param(
            ["--ignore-ref-siblings-by-schema-version", "--read-schema-version-per-document"], id="per-document"
        ),
    ],
)
def test_main_xmlschema_named_type_element_defaults(output_file: Path, extra_args: list[str]) -> None:
    """Keep the default and documentation of an element of a named type under the option (#6394).

    The converter writes them beside the ``$ref`` to the named type, as parts of the element, so
    --ignore-ref-siblings-by-schema-version, which ignores the keywords beside a draft 7 ``$ref``, keeps them.
    """
    run_main_and_assert(
        input_path=XML_SCHEMA_DATA_PATH / "named_type_element_defaults.xsd",
        output_path=output_file,
        input_file_type="xmlschema",
        extra_args=[*extra_args, "--target-python-version", "3.10", "--disable-timestamp", "--formatters", "builtin"],
        force_exec_validation=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="xmlschema_named_type_element_defaults",
        model_name="Paint",
        valid_json="{}",
        invalid_json='{"color": "green"}',
        expected_error_type="enum",
        expected_attribute_path=("color",),
        expected_attribute_value="blue",
    )


@pytest.mark.allow_direct_assert(
    "generate() returns a list input's modules as a dict, whose helper needs the expected path AGENTS.md forbids"
)
def test_generate_xmlschema_from_a_list_of_files(tmp_path: Path) -> None:
    """Generate one module per XML Schema file given in a list of paths."""
    schema = (
        '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
        '<xs:element name="{name}"><xs:complexType><xs:sequence>'
        '<xs:element name="{field}" type="xs:string"/>'
        "</xs:sequence></xs:complexType></xs:element></xs:schema>"
    )
    paths = [tmp_path / "pet.xsd", tmp_path / "owner.xsd"]
    paths[0].write_text(schema.format(name="Pet", field="nickname"), encoding="utf-8")
    paths[1].write_text(schema.format(name="Owner", field="surname"), encoding="utf-8")
    module = """\
# generated by datamodel-codegen:
#   filename:  {name}.xsd

from __future__ import annotations

from pydantic import BaseModel


class {model}(BaseModel):
    {field}: str"""

    result = generate(
        paths, input_file_type=InputFileType.XMLSchema, disable_timestamp=True, formatters=[Formatter.BUILTIN]
    )

    assert result == {
        ("__init__.py",): "# generated by datamodel-codegen:\n#   filename:  <dict>",
        ("pet.py",): module.format(name="pet", model="Pet", field="nickname"),
        ("owner.py",): module.format(name="owner", model="Owner", field="surname"),
    }
