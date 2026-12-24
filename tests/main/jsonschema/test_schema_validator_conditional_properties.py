"""Check the properties that then and else describe under --generate-schema-validators (#8440)."""

from __future__ import annotations

import json
import sys
import warnings
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import mkdtemp
from typing import TYPE_CHECKING
from uuid import UUID

import pytest

from datamodel_code_generator.model.base import TEMPLATE_DIR
from tests.capabilities import needs
from tests.conftest import assert_output
from tests.main.conftest import (
    BUILTIN_NO_TS_ARGS,
    JSON_SCHEMA_DATA_PATH,
    PYDANTIC_V2_ARGS,
    _accepts,
    _generated_model,
    _generated_package_module,
    _verdicts,
    run_main_case,
    run_main_with_args,
)

if TYPE_CHECKING:
    from collections.abc import Generator

    from pydantic import BaseModel

SHAPES_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_conditional_properties.json"
DRAFT_2020 = "https://json-schema.org/draft/2020-12/schema"
OPTION = "--generate-schema-validators"
ITEM = {"kind": "a", "note": "x"}
BOX = {"size": 2, "label": "x"}
SHAPE_DOCUMENTS = tuple(
    {name: value}
    for name, values in {
        "issue": (
            {"fixed": True, "duration": 42},
            {"fixed": False, "duration": {"kind": 1}},
            {"fixed": True, "duration": ITEM},
            {"fixed": True},
            {"duration": 42},
        ),
        "values": (
            {"user-kind": "code", "value": "abc"},
            {"user-kind": "code", "value": "abcd"},
            {"user-kind": "code", "value": "A"},
            {"user-kind": "code", "value": 1},
            {"user-kind": "count", "value": 1},
            {"user-kind": "count", "value": "1"},
            {"user-kind": "count"},
            {"user-kind": "box", "value": BOX},
            {"user-kind": "box", "value": {"size": 0}},
            {"user-kind": "box", "value": {"label": "x"}},
            {"user-kind": "box", "value": {**BOX, "other": 1}},
            {"value": "abc"},
        ),
        "unions": (
            {"strict": True, "target": ITEM},
            {"strict": True, "target": "one"},
            {"strict": True, "target": "all"},
            {"strict": True, "target": 1},
            {"strict": False, "target": "one"},
            {"target": 1},
        ),
        "forbidden": ({"open": False}, {"open": False, "hours": 1}, {"open": True, "hours": 1}, {"hours": 1}),
        "open": (
            {"unit": "kg", "amount": 1},
            {"unit": "kg", "amount": "1"},
            {"amount": "1"},
            {"unit": "g", "amount": "1"},
            {"unit": "g"},
            {},
        ),
        "several": (
            {"level": 1, "size": 3},
            {"level": 1, "size": "3"},
            {"level": 2, "size": 3},
            {"level": 2, "size": 5},
            {"size": "3"},
        ),
        "extended": (
            {"fixed": True, "duration": 42, "note": "x"},
            {"duration": 42, "note": "x"},
            {"duration": 42, "note": 1},
            {"fixed": True, "note": 1},
        ),
        "ruled": ({"mode": "item", "entry": 3}, {"mode": "item", "entry": ITEM}, {"mode": "x", "entry": 3}),
        "split": (
            {"left": 1, "mode": "text", "entry": 1},
            {"right": 1, "mode": "text", "entry": 1},
            {"right": 1, "mode": "text", "entry": "x"},
            {"left": 1, "entry": 1},
        ),
        "bounded": ({"mode": "many", "count": 5}, {"mode": "many", "count": 4}, {"count": 4}),
        "partly": (
            {"mode": "list", "tags": "x"},
            {"mode": "list", "tags": ["x"]},
            {"mode": "x", "tags": ["x"]},
            {"mode": "x", "tags": "x"},
        ),
        "unread": ({"tags": ["a", "b"], "size": "x"}, {"tags": ["a"], "size": "x"}),
    }.items()
    for value in values
)


@pytest.mark.parametrize(
    "option",
    [(), ("--allow-population-by-field-name",)],
    ids=["default", "population_by_field_name"],
)
def test_schema_validator_conditional_properties(
    output_file: Path, recwarn: pytest.WarningsRecorder, option: tuple[str, ...]
) -> None:
    """Refuse a property that the selected then or else refuses, one class per shape (#8440).

    ``bounded`` only has bounds and the type the property has, which another check reads. The matcher reads neither the
    ``items`` of ``partly`` nor the ``minItems`` of ``unread``: the warning names the branch and the condition. Under
    ``--allow-population-by-field-name`` it also names each one with names inside a value or a name the class spells
    otherwise.
    """
    run_main_case(output_file, SHAPES_PATH, "jsonschema", [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, OPTION, *option])
    with _generated_model(output_file, SHAPES_PATH.stem, "Probe") as model:
        assert_output(_verdicts(SHAPES_PATH, model, SHAPE_DOCUMENTS), name="payloads")
    _assert_warnings(recwarn)


def _write(path: Path, schema: dict[str, object]) -> Path:
    path.write_text(json.dumps({"$schema": DRAFT_2020, "title": "Probe", **schema}), encoding="utf-8")
    return path


def _when(name: str, value: object, then: object) -> dict[str, object]:
    return {
        "if": {"properties": {name: {"const": value}}, "required": [name]},
        "then": {"properties": {"entry": then}},
    }


@contextmanager
def _validated(
    source: Path, recwarn: pytest.WarningsRecorder, *option: str
) -> Generator[tuple[type[BaseModel], str], None, None]:
    """Yield the class ``Probe`` generated from ``source`` with its validators, and what the warning names.

    Each output has a folder of its own: Python would run the compiled code of an earlier one of the same size.
    """
    output = Path(mkdtemp(dir=source.parent)) / "model.py"
    recwarn.clear()
    warnings.simplefilter("always")
    run_main_with_args([
        *("--input", str(source), "--output", str(output), "--input-file-type", "jsonschema"),
        *(*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, OPTION, *option),
    ])
    named = "".join(str(item.message).split("refuse: ")[1] for item in recwarn if "refuse: " in str(item.message))
    with _generated_model(output, source.stem, "Probe") as model:
        yield model, named


NAMED = {
    "type": "object",
    "properties": {"user-kind": {"type": "string"}, "entry": {"type": ["integer", "string"]}},
    **_when("user-kind", "text", {"type": "string"}),
}


def test_schema_validator_conditional_properties_left_unread(tmp_path: Path, recwarn: pytest.WarningsRecorder) -> None:
    """Name the then that no class checks: where a class takes other names or types, or stands on another helper.

    Those are the options that change the names or write a class, its type or the helper elsewhere, a variant for
    requests, and draft-06, which has no if. The first run has none of them and checks the then.
    """
    helper = "pydantic_v2/schema_runtime_validation_helpers.jinja2"
    (tmp_path / "templates/pydantic_v2").mkdir(parents=True)
    (tmp_path / "templates" / helper).write_text((TEMPLATE_DIR / helper).read_text(encoding="utf-8"), encoding="utf-8")
    current = _write(tmp_path / "current.json", NAMED)
    draft6 = _write(tmp_path / "draft6.json", {**NAMED, "$schema": "http://json-schema.org/draft-06/schema#"})
    lines = []
    for source, *option in (
        (current,),
        (current, "--no-alias"),
        (current, "--alias-generator", "to_camel"),
        (current, "--use-serialization-alias"),
        (current, "--allow-population-by-field-name"),
        (current, "--aliases", '{"entry": ["entry", "item"]}'),
        (current, "--external-ref-mapping", "other.json=other.models"),
        (current, "--type-overrides", '{"Other": "builtins.dict"}'),
        (current, "--read-only-write-only-model-type", "all"),
        (current, "--custom-template-dir", str(tmp_path / "templates")),
        (draft6,),
    ):
        with _validated(source, recwarn, *option) as (model, named):
            verdicts = [_accepts(model.model_validate, {"user-kind": "text", "entry": entry}) for entry in (1, "x")]
        lines.append(f"{source.stem} {' '.join(option[:1])}: {'/'.join(verdicts)} {named}\n")
    assert_output("".join(lines), name="runs")


@pytest.mark.parametrize("option", [(), ("--read-schema-version-per-document",)], ids=["default", "per_document"])
def test_schema_validator_conditional_properties_beside_a_reference(
    output_file: Path, tmp_path: Path, recwarn: pytest.WarningsRecorder, option: tuple[str, ...]
) -> None:
    """Leave a then or an if unread where the run drops the keywords beside a ``$ref`` in it (OpenAPI 3.1).

    With the option they apply, so both are checked. ``other`` has the same reference alone and is always checked.
    """
    sized = {"$ref": "#/components/schemas/Size", "required": ["unit"]}

    def pack(when: object, then: object) -> dict[str, object]:
        properties = {"kind": {"type": "string"}, "size": {}, "other": {}}
        return {"type": "object", "properties": properties, "if": when, "then": {"properties": then}}

    kind = {"properties": {"kind": {"const": "a"}}, "required": ["kind"]}
    schemas = {
        "Size": {"type": "object", "properties": {"unit": {"type": "string"}}},
        "Branch": pack(kind, {"size": {"not": sized}}),
        "Condition": pack({"properties": {"size": sized}, "required": ["size"]}, {"other": {"type": "string"}}),
        "Other": pack(kind, {"other": {"$ref": "#/components/schemas/Size"}}),
        "Probe": {
            "type": "object",
            "properties": {
                name.lower(): {"$ref": f"#/components/schemas/{name}"} for name in ("Branch", "Condition", "Other")
            },
        },
    }
    input_path = tmp_path / "beside_a_reference.json"
    api = {"openapi": "3.1.0", "info": {"title": "Probe", "version": "1"}, "paths": {}}
    input_path.write_text(json.dumps({**api, "components": {"schemas": schemas}}), encoding="utf-8")
    run_main_case(output_file, input_path, "openapi", [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, OPTION, *option])
    with _generated_model(output_file, input_path.stem, "Probe") as model:
        assert_output(
            "".join(
                f"{document}: {_accepts(model.model_validate, document)}\n"
                for document in (
                    {"branch": {"kind": "a", "size": {}}},
                    {"branch": {"kind": "a", "size": {"unit": "kg"}}},
                    {"condition": {"size": {}, "other": 1}},
                    {"condition": {"size": {"unit": "kg"}, "other": 1}},
                    {"condition": {"size": {"unit": "kg"}, "other": "x"}},
                    {"other": {"kind": "a", "other": 1}},
                    {"other": {"kind": "a", "other": {}}},
                )
            ),
            name="payloads",
        )
    _assert_warnings(recwarn)


@pytest.mark.parametrize(
    "option",
    [
        (),
        ("--schema-validator-check-instances",),
        pytest.param(
            ("--use-missing-sentinel", "--target-pydantic-version", "2.14"), marks=needs("public-missing-sentinel")
        ),
    ],
    ids=["none", "check_instances", "missing_sentinel"],
)
def test_schema_validator_conditional_properties_of_python_values(
    output_file: Path, tmp_path: Path, option: tuple[str, ...]
) -> None:
    """Accept what a caller passes for a value the schema accepts, and the dump or the assignment of it.

    An unset field is None in a dump and MISSING in an assignment under ``--use-missing-sentinel``; ``label``, which
    can be null, is set to None beside the unset ``entry``. An enum member counts as its value, and a date, a Decimal
    and a model instance are no JSON values, which may match, but for an instance that
    ``--schema-validator-check-instances`` reads.
    """
    input_path = _write(
        tmp_path / "python_values.json",
        {
            "type": "object",
            "$defs": {"Item": {"type": "object", "properties": {"note": {"type": "string"}}}},
            "properties": {
                "kind": {"title": "Kind", "enum": ["text", "item", "day", "count"]},
                "entry": {"anyOf": [{"$ref": "#/$defs/Item"}, {"type": ["number", "string"]}]},
                "label": {"type": ["string", "null"]},
                "day": {"type": "string", "format": "date"},
            },
            "allOf": [
                {**_when("kind", "text", {"type": "string"})},
                {
                    "if": {"properties": {"kind": {"const": "text"}}, "required": ["kind"]},
                    "then": {"required": ["label"], "maxProperties": 3, "properties": {"day": {"minLength": 3}}},
                },
                {
                    "if": {"required": ["entry"]},
                    "then": {"properties": {"label": {"type": "string"}}},
                },
                {**_when("kind", "item", {"$ref": "#/$defs/Item"})},
                {**_when("kind", "count", {"type": "number", "minimum": 3})},
            ],
        },
    )
    run_main_case(
        output_file,
        input_path,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, OPTION, *option],
    )
    verdicts = ""
    with _generated_model(output_file, input_path.stem, "Probe") as model:
        module = sys.modules[model.__module__]

        class Assigned(model, validate_assignment=True):
            """A subclass of the user that validates assignments."""

        text = module.Kind.text
        for name, values in {
            "label": {"kind": text, "label": None},
            "no label": {"kind": text},
            "string": {"kind": text, "label": "x", "entry": "y"},
            "number": {"kind": text, "label": "x", "entry": 1},
            "date": {"kind": text, "label": None, "day": date(2026, 12, 25)},
            "Decimal": {"kind": "count", "entry": Decimal(4)},
            "low number": {"kind": "count", "entry": 2},
            "instance": {"kind": "item", "entry": module.Item(note="x")},
            "dict": {"kind": "item", "entry": {"note": "x"}},
            "integer": {"kind": "item", "entry": 1},
            "instance as text": {"kind": text, "label": "x", "entry": module.Item(note="x")},
            "unset": {},
        }.items():
            verdicts += f"{name}: {_accepts(Assigned, **values)}"
            if verdicts.endswith("accepted"):
                made = Assigned(**values)
                for dump in (made.model_dump(by_alias=True), made.model_dump(mode="json", by_alias=True)):
                    verdicts += f", dump {_accepts(model.model_validate, dump)}"
                verdicts += f", day {_accepts(setattr, made, 'day', date(2026, 12, 24))}"
                verdicts += f", number {_accepts(setattr, made, 'entry', 7)}"
            verdicts += "\n"
    assert_output(verdicts, name="payloads")


def test_schema_validator_conditional_properties_assigned_by_field_name(output_file: Path, tmp_path: Path) -> None:
    """Leave an input with the field name of an aliased property unread, as an assignment passes one."""
    input_path = _write(tmp_path / "assigned.json", NAMED)
    run_main_case(output_file, input_path, "jsonschema", [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, OPTION])
    with _generated_model(output_file, input_path.stem, "Probe") as model:

        class Assigned(model, validate_assignment=True):
            """A subclass of the user that validates assignments."""

        made = Assigned.model_validate({"user-kind": "text", "entry": "x"})
        assert_output(
            f"{_verdicts(input_path, Assigned, ({'user-kind': 'text', 'entry': 1}, {'user_kind': 'text', 'entry': 1}))}"
            f"entry: {_accepts(setattr, made, 'entry', 'y')}, user_kind: {_accepts(setattr, made, 'user_kind', 'z')}\n",
            name="payloads",
        )


def test_schema_validator_conditional_properties_of_map_keys(tmp_path: Path, recwarn: pytest.WarningsRecorder) -> None:
    """Read a key that is an enum member as its value, and take one that is no string for any name.

    A map has such keys once it is validated: in its dump and in a call with it. The last verdict is that of a map
    without the required name, given with the keys of the class: unknown for a date, a UUID or an integer.
    """
    keys = {
        "size": ({"$ref": "#/$defs/Size"}, "s", "m"),
        "literal": ({"enum": ["s", "m"]}, "s", "m"),
        "day": ({"$ref": "#/$defs/Day"}, "2026-12-24", "2026-12-25"),
        "id": ({"$ref": "#/$defs/Id"}, str(UUID(int=1)), str(UUID(int=2))),
        "number": (None, "1", "2"),
    }
    maps = {
        name: {"type": "object", "propertyNames": key, "additionalProperties": {"type": "integer"}} if key else {}
        for name, (key, *_) in keys.items()
    }
    limit = {name: {"required": [first], "properties": {first: {"minimum": 3}}} for name, (_, first, _) in keys.items()}
    schema = {
        "type": "object",
        "$defs": {
            "Size": {"type": "string", "enum": ["s", "m"]},
            "Day": {"type": "string", "format": "date"},
            "Id": {"type": "string", "format": "uuid"},
        },
        "properties": {
            "kind": {"type": "string"},
            **maps,
            "nested": {"type": "object", "additionalProperties": maps["size"]},
        },
        "allOf": [
            *({**_when("kind", name, {}), "then": {"properties": {name: rule}}} for name, rule in limit.items()),
            {
                **_when("kind", "nested", {}),
                "then": {"properties": {"nested": {"additionalProperties": limit["size"]}}},
            },
        ],
    }
    lines = []
    for option in ((), ("--use-subclass-enum",), ("--enum-field-as-literal", "all")):
        with _validated(_write(tmp_path / "map_keys.json", schema), recwarn, *option) as (model, named):
            typed = {"number": int, "day": date.fromisoformat, "id": UUID}
            for name, first, second in (*((name, *names) for name, (_, *names) in keys.items()), ("nested", "s", "m")):
                valid, low, other = (
                    {"kind": name, name: {"x": value} if name == "nested" else value}
                    for value in ({first: 3}, {first: 2}, {second: 3})
                )
                made = model.model_validate(valid)
                held = getattr(model.model_validate({**other, "kind": "x"}), name)
                as_keys = {typed[name](key): item for key, item in held.items()} if name == "number" else held
                verdicts = (
                    *(_accepts(model.model_validate, document) for document in (valid, low, other)),
                    _accepts(model.model_validate, made.model_dump()),
                    _accepts(model, kind=name, **{name: getattr(made, name)}),
                    _accepts(model, kind=name, **{name: as_keys}),
                )
                lines.append(f"{' '.join(option[:1])} {name}: {' '.join(verdicts)} {named}\n")
    assert_output("".join(lines), name="runs")


def test_schema_validator_conditional_properties_of_date_keys_in_the_if(
    tmp_path: Path, recwarn: pytest.WarningsRecorder
) -> None:
    """Accept the values of a valid instance where the ``if`` reads the names of a map whose keys became dates."""
    day = {"$ref": "#/definitions/Day"}
    schema = {
        "type": "object",
        "definitions": {"Day": {"type": "string", "format": "date"}},
        "properties": {
            "days": {"type": "object", "propertyNames": day, "additionalProperties": {"type": "integer"}},
            "value": {},
        },
        "if": {"properties": {"days": {"required": ["2026-12-24"]}}},
        "then": {"properties": {"value": {"type": "integer"}}},
    }
    with _validated(_write(tmp_path / "date_keys.json", schema), recwarn) as (model, _):
        made = model.model_validate({"days": {"2026-12-25": 1}, "value": "x"})
        verdicts = {
            "then": _accepts(model.model_validate, {"days": {"2026-12-24": 1}, "value": "x"}),
            "dump": _accepts(model.model_validate, made.model_dump()),
            "call": _accepts(model, days=made.days, value="x"),
        }
    assert_output("".join(f"{name}: {verdict}\n" for name, verdict in verdicts.items()), name="runs")


def test_schema_validator_conditional_properties_keep_contains(
    tmp_path: Path, recwarn: pytest.WarningsRecorder
) -> None:
    """Count the items of a ``contains`` as in a class without a condition, also those with keys that are no strings."""
    rows = {"type": "array", "contains": {"required": ["size"]}}
    schema = {"type": "object", "properties": {"kind": {"type": "string"}, "rows": rows}}
    lines = []
    for condition in ({}, {"if": {"required": ["rows"]}, "then": {"properties": {"kind": {"minLength": 2}}}}):
        with _validated(_write(tmp_path / "rows.json", {**schema, **condition}), recwarn) as (model, _):
            verdicts = (
                _accepts(model.model_validate, {"rows": [row]}) for row in ({1: 2}, {1: 2, "size": 3}, {"size": None})
            )
            lines.append(f"{sorted(condition)}: {' '.join(verdicts)}\n")
    assert_output("".join(lines), name="runs")


def test_schema_validator_conditional_properties_with_names_inside_a_property(
    tmp_path: Path, recwarn: pytest.WarningsRecorder
) -> None:
    """Leave a name inside a property unread under ``--allow-population-by-field-name``, whatever the class names.

    ``Status`` is a field of ``Probe`` without another name, and an alias in ``Parcel``. Both conditions read it by the
    same ``$ref``: the first in the input of ``Probe``, which is checked, the second in ``Parcel``. The third has the
    name in the value of an ``enum``.
    """
    has_status = {"$ref": "#/$defs/HasStatus"}
    schema = {
        "type": "object",
        "$defs": {
            "HasStatus": {"required": ["Status"]},
            "Parcel": {"type": "object", "properties": {"Status": {"enum": ["sent", "open"]}, "Slot": {}}},
        },
        "properties": {"Kind": {"type": "string"}, "Status": {"type": "string"}, "Parcel": {"$ref": "#/$defs/Parcel"}},
        "allOf": [
            {"if": has_status, "then": {"properties": {"Kind": {"minLength": 2}}}},
            {**_when("Kind", "home", {}), "then": {"properties": {"Parcel": {"anyOf": [has_status, False]}}}},
            {**_when("Kind", "work", {}), "then": {"properties": {"Parcel": {"enum": [{"Status": "sent"}]}}}},
        ],
    }
    lines = []
    for option in ((), ("--allow-population-by-field-name",)):
        with _validated(_write(tmp_path / "inside.json", schema), recwarn, *option) as (model, named):
            made = [model.model_validate({"Kind": kind, "Parcel": {"Status": "sent"}}) for kind in ("home", "work")]
            for document in (
                {"Status": "x", "Kind": "h"},
                {"Status": "x", "Kind": "home"},
                {"Kind": "home", "Parcel": {"Status": "sent"}},
                {"Kind": "home", "Parcel": {"Slot": 1}},
                {"Kind": "work", "Parcel": {"Status": "open"}},
                *(instance.model_dump(mode="json", exclude_unset=True) for instance in made),
            ):
                verdict = _accepts(model.model_validate, document)
                lines.append(f"{' '.join(option)} {json.dumps(document)}: {verdict} {named}\n")
    assert_output("".join(lines), name="runs")


def test_schema_validator_conditional_properties_across_modules(
    output_dir: Path, tmp_path: Path, recwarn: pytest.WarningsRecorder
) -> None:
    """Check the conditions of a class and of its base in another file by the validators of either module.

    ``shelf.json`` has a ``contains`` only, so its validators learn the condition of ``Crate``; ``Rack`` has no rule
    of its own and takes that of ``Crate``.
    """
    inputs = tmp_path / "files"
    inputs.mkdir()
    tags = {"type": "array", "items": {"type": "string"}, "contains": {"const": "x"}}
    entry = {"kind": {"type": "string"}, "entry": {"type": ["integer", "string"]}}
    _write(inputs / "shelf.json", {"title": "Shelf", "type": "object", "properties": {"tags": tags}})
    _write(
        inputs / "crate.json",
        {
            "title": "Crate",
            "$defs": {"Text": {"type": "string", "maxLength": 3}},
            "allOf": [{"$ref": "shelf.json"}],
            "type": "object",
            "properties": entry,
            **_when("kind", "text", {"$ref": "#/$defs/Text"}),
        },
    )
    _write(
        inputs / "rack.json",
        {
            "title": "Rack",
            "allOf": [{"$ref": "crate.json"}],
            "type": "object",
            "properties": {"rows": {"type": "integer"}},
        },
    )
    run_main_case(output_dir, inputs, "jsonschema", [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, OPTION])
    documents = (
        {"kind": "text", "entry": "abc"},
        {"kind": "text", "entry": "abcd"},
        {"kind": "text", "entry": 1},
        {"kind": "x", "entry": 1},
        {"tags": ["y"]},
        {"tags": ["x"]},
    )
    verdicts = ""
    for name in ("Crate", "Rack"):
        with _generated_package_module(output_dir, name.lower()) as module:
            verdicts += "".join(
                f"{name} {document}: {_accepts(getattr(module, name).model_validate, document)}\n"
                for document in documents
            )
    assert_output(verdicts, name="payloads")
    _assert_warnings(recwarn)


def test_schema_validator_conditional_properties_of_two_parts(
    output_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, recwarn: pytest.WarningsRecorder
) -> None:
    """Check the condition of each part of a property that an allOf writes twice, and those beside a custom base.

    A merge joins the two ``if`` of ``both``, so each is read in its part. ``Member`` has a custom base and writes the
    condition of ``Team`` beside its own, which hides that of its base.
    """
    (tmp_path / "club_desk.py").write_text(
        "from pydantic import BaseModel\n\n\nclass Desk(BaseModel):\n    pass\n", encoding="utf-8"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    properties = {"kind": {"type": "string"}, "entry": {"type": ["integer", "string"]}}
    parts = [
        {"type": "object", "properties": properties, **_when("kind", kind, then)}
        for kind, then in (("text", {"type": "string"}), ("count", {"type": "integer"}))
    ]
    member = {
        "allOf": [{"$ref": "#/$defs/Team"}],
        "type": "object",
        "properties": {"note": {"type": "string"}},
        "customBasePath": "club_desk.Desk",
        **_when("note", "text", {"type": "string"}),
    }
    input_path = _write(
        tmp_path / "two_parts.json",
        {
            "type": "object",
            "properties": {"member": {"$ref": "#/$defs/Member"}},
            "allOf": [{"properties": {"both": part}} for part in parts],
            "$defs": {"Team": parts[0], "Member": member},
        },
    )
    run_main_case(output_file, input_path, "jsonschema", [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, OPTION])
    documents = (
        *({"both": {"kind": kind, "entry": entry}} for kind in ("text", "count", "x") for entry in (1, "x")),
        *({"member": {name: "text", "entry": entry}} for name in ("kind", "note") for entry in (1, "x")),
    )
    with _generated_model(output_file, input_path.stem, "Probe") as model:
        assert_output(_verdicts(input_path, model, documents), name="payloads")
    _assert_warnings(recwarn)


def _assert_warnings(recwarn: pytest.WarningsRecorder) -> None:
    assert_output(
        "".join(f"{warning.message}\n" for warning in recwarn if issubclass(warning.category, UserWarning)),
        name="warnings",
    )
