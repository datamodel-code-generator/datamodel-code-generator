"""Fold base element declarations redeclared in XML Schema extensions (#7912)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import msgspec
import pytest
from lxml import etree
from pydantic import ValidationError

from tests.conftest import assert_output
from tests.main.conftest import (
    PYDANTIC_V2_ARGS,
    XML_SCHEMA_DATA_PATH,
    _generated_model,
    _model_json_validator,
    run_main_case,
)

if TYPE_CHECKING:
    from pathlib import Path

EXTENSION_DATA_PATH = XML_SCHEMA_DATA_PATH / "extension_repeated_elements"

_PAYLOAD_CASES: list[tuple[str, str | None, list[dict[str, object]], list[dict[str, object]]]] = [
    (
        "sequence",
        "<root><item>a</item><other>o</other><item>b</item></root>",
        [{"item": ["a", "b"], "other": "o"}],
        [{"item": ["a"], "other": "o"}, {"item": ["a", "b", "c"], "other": "o"}],
    ),
    (
        "base_unbounded",
        "<Root><item>a</item><item>b</item><sep>s</sep><item>c</item></Root>",
        [{"item": ["a", "b"], "sep": "s"}, {"item": ["a", "b", "c"], "sep": "s"}],
        [{"item": ["a"], "sep": "s"}, {"item": [], "sep": "s"}],
    ),
    (
        "both_optional",
        "<Root><item>a</item><sep>s</sep><item>b</item></Root>",
        [{"sep": "s"}, {"item": ["a"], "sep": "s"}, {"item": ["a", "b"], "sep": "s"}],
        [{"item": ["a", "b", "c"], "sep": "s"}],
    ),
    (
        "multi_level",
        '<Root id="1" note="n" tag="t">text<item>a</item><mid>m</mid><item>b</item></Root>',
        [
            {"item": ["a", "b"], "mid": "m", "id": "1", "note": "n", "tag": "t", "value": "text", "extra": 1},
            {"item": ["a", "b"], "mid": "m", "id": "1"},
        ],
        [
            {"item": ["a"], "mid": "m", "id": "1"},
            {"item": ["a", "b"], "mid": "m"},
        ],
    ),
    (
        "base_choice",
        "<Root><alt>x</alt><item>b</item></Root>",
        [{"alt": "x", "item": ["b"]}, {"item": ["a", "b"]}],
        [{"alt": "x"}, {"item": ["a", "b", "c"]}],
    ),
    (
        "after_restriction",
        "<Root><item>a</item><item>b</item></Root>",
        [{"item": ["a", "b"]}],
        [{"item": ["a"]}, {"item": ["a", "b", "c"]}],
    ),
    (
        "different_types",
        "<Root><item>a</item><item>2</item></Root>",
        [{"item": ["a", 2]}],
        [{"item": ["a"]}, {"item": ["a", 2, "c"]}],
    ),
    (
        "group_and_ref",
        '<Root xmlns="urn:ext"><item>a</item><item>b</item></Root>',
        [{"item": ["a", "b"]}],
        [{"item": ["a"]}, {"item": ["a", "b", "c"]}],
    ),
    (
        "redefine",
        "<Root><item>a</item><other>o</other><item>b</item></Root>",
        [{"item": ["a", "b"], "other": "o"}],
        [{"item": ["a"], "other": "o"}, {"item": ["a", "b", "c"], "other": "o"}],
    ),
    (
        "open_content",
        None,
        [{"item": ["a", "b"], "extra": "ok"}],
        [{"item": ["a"]}, {"item": ["a", "b", "c"]}],
    ),
    (
        "non_overlapping",
        "<Root><item>a</item><other>o</other></Root>",
        [{"item": "a", "other": "o"}],
        [{"item": ["a", "b"], "other": "o"}],
    ),
    (
        "different_namespace",
        '<ns:Root xmlns:ns="urn:ext"><ns:item>a</ns:item><item>b</item></ns:Root>',
        [{"item": "a"}],
        [{"item": ["a", "b"]}],
    ),
    (
        "prohibited_attribute",
        '<Root kept="ok"><item>a</item><item>b</item></Root>',
        [{"item": ["a", "b"], "kept": "ok"}, {"item": ["a", "b"]}],
        [{"item": ["a"]}, {"item": ["a", "b", "c"]}],
    ),
    (
        "base_attribute_collision",
        '<Root kept="ok"><item>a</item><item>b</item></Root>',
        [{"item": ["a", "b"], "kept": "ok"}, {"item": ["a", "b"]}],
        [{"item": ["a"]}, {"item": ["a", "b", "c"]}],
    ),
]


@pytest.mark.parametrize(
    ("fixture", "valid_xml", "valid_payloads", "invalid_payloads"),
    _PAYLOAD_CASES,
    ids=[case[0] for case in _PAYLOAD_CASES],
)
def test_extension_repeated_elements_pydantic(
    output_file: Path,
    fixture: str,
    valid_xml: str | None,
    valid_payloads: list[dict[str, object]],
    invalid_payloads: list[dict[str, object]],
) -> None:
    source = EXTENSION_DATA_PATH / f"{fixture}.xsd"
    if valid_xml is not None:
        etree.XMLSchema(etree.parse(str(source))).assertValid(etree.fromstring(valid_xml))
    run_main_case(
        output_file,
        source,
        "xmlschema",
        [*PYDANTIC_V2_ARGS, "--field-constraints", "--disable-timestamp"],
        force_exec_validation=True,
    )
    with _generated_model(output_file, f"generated_ext_repeated_{fixture}", "Root") as model:
        validate = _model_json_validator(model)
        accepted = [validate(json.dumps(payload)).model_dump(mode="json") for payload in valid_payloads]
        for payload in invalid_payloads:
            with pytest.raises(ValidationError):
                validate(json.dumps(payload))
    assert_output(json.dumps(accepted, indent=2) + "\n", name="payload")


@pytest.mark.parametrize("fixture", ["sequence", "multi_level", "base_choice", "non_overlapping"])
def test_extension_repeated_elements_msgspec(output_file: Path, fixture: str) -> None:
    source = EXTENSION_DATA_PATH / f"{fixture}.xsd"
    run_main_case(
        output_file,
        source,
        "xmlschema",
        ["--output-model-type", "msgspec.Struct", "--field-constraints", "--disable-timestamp"],
        force_exec_validation=True,
    )
    _, _, valid_payloads, invalid_payloads = next(case for case in _PAYLOAD_CASES if case[0] == fixture)
    with _generated_model(output_file, f"generated_ext_repeated_msgspec_{fixture}", "Root") as model:
        decoder = msgspec.json.Decoder(type=model)
        accepted = [msgspec.to_builtins(decoder.decode(json.dumps(payload).encode())) for payload in valid_payloads]
        for payload in invalid_payloads:
            with pytest.raises(msgspec.ValidationError):
                decoder.decode(json.dumps(payload).encode())
    assert_output(json.dumps(accepted, indent=2) + "\n", name="payload")


def test_extension_repeated_elements_edge_cases(output_file: Path) -> None:
    run_main_case(
        output_file,
        EXTENSION_DATA_PATH / "edge_cases.xsd",
        "xmlschema",
        [*PYDANTIC_V2_ARGS, "--field-constraints", "--disable-timestamp"],
        force_exec_validation=True,
    )
