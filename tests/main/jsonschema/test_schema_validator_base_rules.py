"""Check the schema validator rules of every base of a class under --generate-schema-validators."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError
from referencing import Registry, Resource

from tests.capabilities import needs
from tests.conftest import assert_output
from tests.main.conftest import (
    BUILTIN_NO_TS_ARGS,
    JSON_SCHEMA_DATA_PATH,
    PYDANTIC_V2_ARGS,
    _generated_model,
    _generated_package_module,
    _verdicts,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from pathlib import Path

INPUT_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_base_rules"
TABLES_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_base_tables"
DOCUMENTS = (
    {"buyer": {"channel": "mail", "e-mail": "a@b", "method": "card", "card": "1"}},
    {"buyer": {"channel": "mail"}},
    {"buyer": {"method": "card"}},
    {"buyer": {"channel": "mail", "e_mail": "a@b"}},
    {"supplier": {"kind": "firm", "vat-id": "1"}},
    {"supplier": {"kind": "person", "tax-id": "1"}},
    {"supplier": {"kind": "firm"}},
    {"supplier": {"kind": "person"}},
    {"supplier": {"kind": "firm", "vat_id": "1"}},
    {"depot": {"doors": ["a", "b"], "sent-lines": ["a"], "received-lines": ["a"], "grade": 1}},
    {"depot": {"doors": ["a", "a"]}},
    {"depot": {"sent-lines": ["a", "a"]}},
    {"depot": {"received-lines": ["a", "a"]}},
    {"depot": {"received_lines": ["a", "a"]}},
    {"depot": {"grade": True}},
    {"route": {"street": "a", "arrival": "a", "road": "toll", "toll-tag": "1"}},
    {"route": {"street": "a", "po-box": "1"}},
    {"route": {"arrival": "a", "skipped": "a"}},
    {"route": {"road": "toll"}},
    {"shipment": {"street": "a", "weight": 1}},
    {"shipment": {"street": "a", "po-box": "1", "weight": 1}},
    {"shipment": {"weight": 1, "volume": 1}},
    {"parcel": {"width": 1, "depth": 1}},
    {"parcel": {"depth": 1}},
    {"parcel": {"width": 1, "height": 1, "depth": 1, "more": 1}},
    {"labels": {"title": "a", "language": "en", "x-a": "a", "n-a": 1}},
    {"labels": {"x-a": 1}},
    {"labels": {"n-a": "a"}},
)
HOTEL_DOCUMENTS = (
    {"booking": {"x-a": 1}},
    {"booking": {"x-a": "a"}},
    {"booking": {"phone": "1", "fax": "2"}},
    {"booking": {"street": "1", "box": "2"}},
    {"booking": {"phone": "1", "box": "2"}},
    {"suite": {"bath": "a", "keys": ["a", "b"]}},
    {"suite": {"bath": "a", "keys": ["a", "a"]}},
    {"minibar": {"codes": ["a"], "x-a": 1}},
    {"minibar": {"codes": ["a", "a"]}},
    {"minibar": {"x-a": "a"}},
    {"menu": {"day_list": ["a", "a"]}},
    {"menu": {"day-list": ["a", "a"]}},
    {"card": {"day_list": ["a", "a"]}},
    {"stay": {"nights": 2, "beds": 2, "meals": ["lunch"], "stars": 2, "extras": ["spa"]}},
    {"stay": {"nights": True}},
    {"stay": {"meals": ["dinner"]}},
    {"stay": {"nights": 2, "beds": 1}},
    {"stay": {"stars": True}},
    {"stay": {"extras": ["gym"]}},
    {"letter": {"stamp-list": ["a"]}},
    {"letter": {"stamp-list": ["a", "a"]}},
)
VISIT_DOCUMENTS = (
    {"host": {"phones": ["a"], "streets": ["a"], "card": "1"}},
    {"host": {"phones": ["a", "a"]}},
    {"host": {"streets": ["a", "a"]}},
    {"host": {"card": "1", "code": "2"}},
)


@pytest.mark.parametrize(
    "option",
    [
        (),
        ("--allow-population-by-field-name",),
        pytest.param(("--preset", "standard-py314-20261222"), marks=needs("native-deferred-annotations")),
    ],
    ids=["default", "population_by_field_name", "preset"],
)
def test_schema_validator_base_rules(output_dir: Path, option: tuple[str, ...]) -> None:
    """A class checks the rules of all its bases, not only those of the first base that has a table of the kind.

    The bases are two with a rule each (``buyer``), two that share a base (``depot``), those of another file
    (``route``, ``shipment``) and one whose own base is the ``$ref`` beside its keywords (``parcel``, ``labels``). A
    rule names a property by the names the class takes for it, also where only the class declares the property
    (``e-mail`` of ``buyer``, ``vat-id`` of ``supplier``, which is parsed before its base).
    """
    run_main_and_assert(
        input_path=INPUT_PATH,
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=[*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--generate-schema-validators", *option],
    )
    assert_output(_answers(output_dir, INPUT_PATH, "order", DOCUMENTS), name="payloads")


@pytest.mark.parametrize(
    ("name", "documents", "option"),
    [
        ("hotel", HOTEL_DOCUMENTS, ()),
        ("hotel", HOTEL_DOCUMENTS, ("--allow-population-by-field-name",)),
        ("visit", VISIT_DOCUMENTS, ()),
    ],
    ids=["hotel", "hotel_by_field_name", "visit"],
)
def test_schema_validator_base_rules_keep_tables(
    output_dir: Path, name: str, documents: tuple[object, ...], option: tuple[str, ...]
) -> None:
    """A class that checks the rules of all its bases checks every rule it checked before.

    It writes a table without a helper of its own module, which would hide the patternProperties of a base in another
    file (``booking``) or make a class of two such classes that Python refuses (``host``). The count behind the
    ``$ref`` of a base leaves the class its bases (``suite``), the class of a base with a ``$ref`` beside its keywords
    reads the constants and ``contains`` of both (``stay``), and a property that takes the field name of a property
    of a base does not take its rule (``menu``, parsed before the base; ``card``, parsed after it, reads the table of
    the base, which lists that field name). A class parsed before its base (``letter``) gets the same table
    from every Python that runs the generator.
    """
    run_main_and_assert(
        input_path=TABLES_PATH / name,
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=[*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--generate-schema-validators", *option],
    )
    assert_output(_answers(output_dir, TABLES_PATH / name, name, documents), name="payloads")


def test_schema_validator_base_rules_next_to_an_outside_base(output_dir: Path) -> None:
    """The bases of a class stay as they are where one is from another package, which may have tables of its own.

    ``Host`` has ``Badge`` behind the helper of its module. A table that ``Resident`` joins would hide a table of
    ``Badge``, or give that helper the validator that does.
    """
    run_main_and_assert(
        input_path=TABLES_PATH / "visit",
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=[
            *PYDANTIC_V2_ARGS,
            *BUILTIN_NO_TS_ARGS,
            "--generate-schema-validators",
            "--base-class-map",
            json.dumps({"Club": "mycompany.agency.Badge"}),
        ],
    )


def test_schema_validator_base_rules_of_a_mapped_file(output_file: Path) -> None:
    """A class with a base that --external-ref-mapping imports keeps its tables: it does not know those of that base."""
    run_main_and_assert(
        input_path=INPUT_PATH / "order.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *PYDANTIC_V2_ARGS,
            *BUILTIN_NO_TS_ARGS,
            "--generate-schema-validators",
            "--external-ref-mapping",
            f"{INPUT_PATH / 'party.json'}=mycompany.party",
        ],
    )


def test_schema_validator_base_rules_of_two_unions(output_file: Path) -> None:
    """A class of two unions in one allOf reads the rules of a base that the document holds a second time."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "all_of_any_of_base_class_ref.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--generate-schema-validators"],
    )


@pytest.mark.parametrize(
    "listed",
    [{"enum": ["owner", "admin"]}, {"anyOf": [{"const": "owner"}, {"const": "admin"}]}],
    ids=["enum", "union"],
)
def test_schema_validator_base_rules_beside_a_custom_base(
    output_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, listed: dict[str, object]
) -> None:
    """A class with a custom base that has a table of a kind reads the rows of its other bases in it.

    ``Member`` writes the rule of the list of ``Team``, and its base the rule of the branch too, which the table of
    ``Member`` hides. A table of a kind it does not have could hide one of the custom base, so it gets none.
    """
    (tmp_path / "club_desk.py").write_text(
        "from pydantic import BaseModel\n\n\nclass Desk(BaseModel):\n    pass\n", encoding="utf-8"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    first = {"kind": {"const": "a"}, "roles": {"type": "array", "contains": {"const": "guest"}}}
    team = {
        "type": "object",
        "properties": {"roles": {"type": "array", "contains": listed}},
        "oneOf": [
            {"title": "First", "properties": first, "required": ["kind"]},
            {"title": "Second", "properties": {"kind": {"const": "b"}}, "required": ["kind"]},
        ],
    }
    member = {
        "allOf": [{"$ref": "#/$defs/Team"}, {"type": "object", "properties": {"note": {"type": "string"}}}],
        "customBasePath": "club_desk.Desk",
    }
    input_path = tmp_path / "custom_base.json"
    input_path.write_text(
        json.dumps({
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Probe",
            "type": "object",
            "properties": {"member": {"$ref": "#/$defs/Member"}},
            "$defs": {"Team": team, "Member": member},
        }),
        encoding="utf-8",
    )
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--generate-schema-validators"],
    )
    documents = tuple(
        {"member": {"kind": kind, "roles": roles}}
        for kind in ("a", "b")
        for roles in (["owner"], ["guest"], ["owner", "guest"], [])
    )
    with _generated_model(output_file, input_path.stem, "Probe") as model:
        assert_output(_verdicts(input_path, model, documents), name="payloads")


def _answers(output_dir: Path, input_path: Path, name: str, documents: tuple[object, ...]) -> str:
    """Return what the schema and the model of ``name`` say of each document."""
    schemas = {path.name: json.loads(path.read_text(encoding="utf-8")) for path in input_path.iterdir()}
    registry = Registry().with_resources((file, Resource.from_contents(schema)) for file, schema in schemas.items())
    validator = Draft202012Validator(schemas[f"{name}.json"], registry=registry)
    with _generated_package_module(output_dir, name) as module:
        return "".join(
            f"{json.dumps(document)} ({'valid' if validator.is_valid(document) else 'invalid'}): "
            f"{_verdict(getattr(module, name.title()), document)}\n"
            for document in documents
        )


def _verdict(model: type[object], document: object) -> str:
    try:
        model.model_validate(document)
    except ValidationError as error:
        return f"rejected ({error.errors()[0]['msg']})"
    return "accepted"
