"""Anchor single XML Schema xs:pattern facets at both ends (#7884)."""

from __future__ import annotations

import json
import warnings
from typing import TYPE_CHECKING

import msgspec
import pytest
from lxml import etree
from pydantic import ValidationError

from tests.conftest import assert_output
from tests.main.conftest import (
    BUILTIN_NO_TS_ARGS,
    PYDANTIC_V2_ARGS,
    _generated_model,
    _model_json_validator,
    run_main_case,
)

if TYPE_CHECKING:
    from pathlib import Path

_SINGLE_PATTERN_XSD = """\
<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:simpleType name="Code">
    <xs:restriction base="xs:string">
      <xs:pattern value="[A-Z]{3}"/>
    </xs:restriction>
  </xs:simpleType>
  <xs:simpleType name="SameCode">
    <xs:restriction base="Code">
      <xs:pattern value="[A-Z]{3}"/>
    </xs:restriction>
  </xs:simpleType>
  <xs:simpleType name="Alt">
    <xs:restriction base="xs:string">
      <xs:pattern value="[A-Z]{2}|[0-9]{3}"/>
    </xs:restriction>
  </xs:simpleType>
  <xs:simpleType name="EmptyOnly">
    <xs:restriction base="xs:string">
      <xs:pattern value=""/>
    </xs:restriction>
  </xs:simpleType>
  <xs:simpleType name="Price">
    <xs:restriction base="xs:string">
      <xs:pattern value="$[0-9]+"/>
    </xs:restriction>
  </xs:simpleType>
  <xs:simpleType name="DollarOnly">
    <xs:restriction base="xs:string">
      <xs:pattern value="$"/>
    </xs:restriction>
  </xs:simpleType>
  <xs:simpleType name="CaretPrefix">
    <xs:restriction base="xs:string">
      <xs:pattern value="^abc"/>
    </xs:restriction>
  </xs:simpleType>
  <xs:simpleType name="NonDigits">
    <xs:restriction base="xs:string">
      <xs:pattern value="[^0-9]+"/>
    </xs:restriction>
  </xs:simpleType>
  <xs:simpleType name="SlashDollar">
    <xs:restriction base="xs:string">
      <xs:pattern value="\\\\$"/>
    </xs:restriction>
  </xs:simpleType>
  <xs:element name="Root">
    <xs:complexType>
      <xs:sequence>
        <xs:element name="code" type="Code"/>
        <xs:element name="same_code" type="SameCode"/>
        <xs:element name="alt" type="Alt"/>
        <xs:element name="empty_only" type="EmptyOnly"/>
        <xs:element name="price" type="Price"/>
        <xs:element name="dollar_only" type="DollarOnly"/>
        <xs:element name="caret_prefix" type="CaretPrefix"/>
        <xs:element name="non_digits" type="NonDigits"/>
        <xs:element name="slash_dollar" type="SlashDollar"/>
      </xs:sequence>
    </xs:complexType>
  </xs:element>
</xs:schema>
"""

_GLOBAL_FLAG_XSD = """\
<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:simpleType name="Flagged">
    <xs:restriction base="xs:string">
      <xs:pattern value="(?i)[a-z]{3}"/>
    </xs:restriction>
  </xs:simpleType>
  <xs:element name="Root">
    <xs:complexType>
      <xs:sequence>
        <xs:element name="flagged" type="Flagged"/>
      </xs:sequence>
    </xs:complexType>
  </xs:element>
</xs:schema>
"""

_COMBINED_FACETS_XSD = """\
<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:simpleType name="Either">
    <xs:restriction base="xs:string">
      <xs:pattern value="^abc"/>
      <xs:pattern value="[0-9]$"/>
    </xs:restriction>
  </xs:simpleType>
  <xs:simpleType name="Narrow">
    <xs:restriction base="Either">
      <xs:pattern value="^a.*"/>
    </xs:restriction>
  </xs:simpleType>
  <xs:element name="Root">
    <xs:complexType>
      <xs:sequence>
        <xs:element name="either" type="Either"/>
        <xs:element name="narrow" type="Narrow"/>
      </xs:sequence>
    </xs:complexType>
  </xs:element>
</xs:schema>
"""

_BASE_VALID: dict[str, str] = {
    "code": "ABC",
    "same_code": "XYZ",
    "alt": "AB",
    "empty_only": "",
    "price": "$123",
    "dollar_only": "$",
    "caret_prefix": "^abc",
    "non_digits": "abc",
    "slash_dollar": r"\$",
}

_VALID_PAYLOADS: list[dict[str, str]] = [
    _BASE_VALID,
    {**_BASE_VALID, "alt": "123"},
]

_INVALID_PAYLOADS: list[dict[str, str]] = [
    {**_BASE_VALID, "code": "ABCD"},
    {**_BASE_VALID, "code": "xABC"},
    {**_BASE_VALID, "code": "xxABCyy"},
    {**_BASE_VALID, "same_code": "XYZ1"},
    {**_BASE_VALID, "alt": "AB123"},
    {**_BASE_VALID, "alt": "ABC"},
    {**_BASE_VALID, "alt": "1234"},
    {**_BASE_VALID, "empty_only": "a"},
    {**_BASE_VALID, "price": "123"},
    {**_BASE_VALID, "dollar_only": ""},
    {**_BASE_VALID, "caret_prefix": "abc"},
    {**_BASE_VALID, "non_digits": "123"},
    {**_BASE_VALID, "slash_dollar": "$"},
]


@pytest.mark.parametrize(
    ("label", "extra_args"),
    [
        ("default", []),
        ("untrusted", ["--untrusted-input"]),
        ("target_pydantic_2", ["--target-pydantic-version", "2"]),
    ],
    ids=["default", "untrusted", "target_pydantic_2"],
)
def test_single_pattern_anchor_pydantic(
    tmp_path: Path,
    output_file: Path,
    label: str,
    extra_args: list[str],
) -> None:
    source = tmp_path / "single_pattern.xsd"
    source.write_text(_SINGLE_PATTERN_XSD, encoding="utf-8")
    etree.XMLSchema(etree.parse(str(source))).assertValid(
        etree.fromstring(
            "<Root><code>ABC</code><same_code>XYZ</same_code><alt>123</alt><empty_only/>"
            "<price>$123</price><dollar_only>$</dollar_only><caret_prefix>^abc</caret_prefix>"
            "<non_digits>abc</non_digits><slash_dollar>\\$</slash_dollar></Root>"
        )
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        run_main_case(
            output_file,
            source,
            "xmlschema",
            [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, *extra_args],
            force_exec_validation=True,
        )
    assert_output(
        "".join(f"{w.category.__name__}: {w.message}\n" for w in caught),
        name="warnings",
    )
    with _generated_model(output_file, f"generated_xsd_single_pattern_{label}", "Root") as model:
        validate = _model_json_validator(model)
        accepted = [validate(json.dumps(payload)).model_dump(mode="json") for payload in _VALID_PAYLOADS]
        for payload in [*_INVALID_PAYLOADS, {**_BASE_VALID, "code": "ABC\n"}]:
            with pytest.raises(ValidationError):
                validate(json.dumps(payload))
    assert_output(json.dumps(accepted, indent=2) + "\n", name="payload")


def test_single_pattern_anchor_msgspec(tmp_path: Path, output_file: Path) -> None:
    source = tmp_path / "single_pattern.xsd"
    source.write_text(_SINGLE_PATTERN_XSD, encoding="utf-8")
    run_main_case(
        output_file,
        source,
        "xmlschema",
        ["--output-model-type", "msgspec.Struct", "--disable-timestamp"],
        force_exec_validation=True,
    )
    with _generated_model(output_file, "generated_xsd_single_pattern_msgspec", "Root") as model:
        decoder = msgspec.json.Decoder(type=model)
        accepted = [msgspec.to_builtins(decoder.decode(json.dumps(payload).encode())) for payload in _VALID_PAYLOADS]
        for payload in _INVALID_PAYLOADS:
            with pytest.raises(msgspec.ValidationError):
                decoder.decode(json.dumps(payload).encode())
    assert_output(json.dumps(accepted, indent=2) + "\n", name="payload")


@pytest.mark.parametrize(
    "backend",
    ["pydantic_v2.BaseModel", "msgspec.Struct"],
    ids=["pydantic", "msgspec"],
)
def test_single_pattern_skips_leading_inline_global_flags(tmp_path: Path, output_file: Path, backend: str) -> None:
    r"""Skip non-XSD leading inline flags that would fail to compile inside ``\A(?:...)$``."""
    source = tmp_path / "global_flag.xsd"
    source.write_text(_GLOBAL_FLAG_XSD, encoding="utf-8")
    run_main_case(
        output_file,
        source,
        "xmlschema",
        ["--output-model-type", backend, "--disable-timestamp"],
        force_exec_validation=True,
    )
    with _generated_model(output_file, f"generated_xsd_global_flag_{backend.partition('.')[0]}", "Root") as model:
        if backend == "msgspec.Struct":
            decoded = msgspec.json.Decoder(type=model).decode(b'{"flagged": "AbC"}')
            assert_output(json.dumps(msgspec.to_builtins(decoded)) + "\n", name="payload")
        else:
            validated = _model_json_validator(model)('{"flagged": "AbC"}').model_dump(mode="json")
            assert_output(json.dumps(validated) + "\n", name="payload")


def test_combined_facets_read_anchors_as_literals(tmp_path: Path, output_file: Path) -> None:
    """Read ``^`` and ``$`` as literals in the distinct facets of a restriction and of the one it restricts too."""
    source = tmp_path / "combined_facets.xsd"
    source.write_text(_COMBINED_FACETS_XSD, encoding="utf-8")
    schema = etree.XMLSchema(etree.parse(str(source)))
    run_main_case(
        output_file, source, "xmlschema", [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS], force_exec_validation=True
    )
    verdicts = ""
    with _generated_model(output_file, "generated_xsd_combined_facets", "Root") as model:
        validate = _model_json_validator(model)
        for either, narrow in (("^abc", "^abc"), ("1$", "^abc"), ("abc", "^abc"), ("1", "^abc"), ("^abc", "1$")):
            document = etree.fromstring(f"<Root><either>{either}</either><narrow>{narrow}</narrow></Root>")
            try:
                validate(json.dumps({"either": either, "narrow": narrow}))
            except ValidationError:
                verdict = False
            else:
                verdict = True
            verdicts += f"{either} {narrow}: schema {schema.validate(document)}, model {verdict}\n"
    assert_output(verdicts, name="verdicts")
