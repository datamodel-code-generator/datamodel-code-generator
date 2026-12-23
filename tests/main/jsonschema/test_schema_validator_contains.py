"""Check the item counts that contains and its limits give under --generate-schema-validators (#7052, #8437)."""

from __future__ import annotations

import json
import sys
from datetime import date
from typing import TYPE_CHECKING

import pydantic
import pytest
from jsonschema.validators import validator_for

from tests.conftest import assert_output
from tests.main.conftest import (
    BUILTIN_NO_TS_ARGS,
    JSON_SCHEMA_DATA_PATH,
    PYDANTIC_V2_ARGS,
    _generated_model,
    run_main_case,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

INPUT_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains.json"
DOCUMENTS = (
    {"keys": ["k1", "a"]},
    {"keys": ["k1", "k2"]},
    {"keys": ["a"]},
    {"ints": [1, "2"]},
    {"ints": [1, 2]},
    {"ints": [1.0, 2]},
    {"ints": [True, 1]},
    {"ints": ["1"]},
    {"ints": [1.5, 2]},
    {"nums": [10, 10.5]},
    {"nums": [10, 10.25]},
    {"nums": [19.5, 20, 11]},
    {"nums": [10, 11, 12, 13]},
    {"counts": [3, 4.5, -3, 33]},
    {"counts": [3.0, 6]},
    {"counts": [True, 0, 3]},
    {"flags": [True]},
    {"flags": [1.0]},
    {"flags": [True, 1]},
    {"shapes": [{"a": [1, False]}, {"a": [True, False]}]},
    {"shapes": [{"a": [1.0, False]}, {"a": [1, False]}]},
    {"letters": []},
    {"letters": ["bb", "a"]},
    {"letters": ["a", "a"]},
    {"nullable": [1, None]},
    {"nullable": [True, None]},
    {"nullable": [1, "x"]},
    {"containers": [{}, 1]},
    {"containers": [{}, [1]]},
    {"grid": [[5], [1, 6]]},
    {"grid": [[5], [1]]},
    {"byName": {"a": [0], "b": [1, 0]}},
    {"byName": {"a": [0, 0]}},
    {"mixed": ["a", "b", 1]},
    {"mixed": ["a", 1]},
    {"mixed": ["a", "b", 1, 2]},
    {"rows": [["p"], ["t"], ["x", "t"]]},
    {"rows": [["x"]]},
    {"rows": [["p"], ["t", "t"]]},
    {"tags": ["#a", "b"]},
    {"tags": ["#a", "#b", "#c"]},
    {"tags": ["b"]},
    {"tagLists": [["#a"], ["#b", "#c", "#d"]]},
    {"either": ["x"]},
    {"either": ["y"]},
    {"either": "s"},
    {"records": [{"kind": 1}, {"kind": 2}]},
    {"emails": ["a@b.c"]},
    {"anything": [1, 2]},
    {"nothing": [1, 2]},
    {"optional": ["a"]},
)
ROOT_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains_root.json"
DRAFT4_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains_draft4.json"
DRAFT7_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains_draft7.json"
INEXACT_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains_inexact.json"
OBJECT_REF_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains_object_ref.json"
OBJECT_DRAFT7_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains_object_draft7.json"
OBJECT_BY_NAME_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains_object_by_name.json"
OBJECT_RESOURCE_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains_object_resource.json"
INSTANCES_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains_instances.json"
OBJECTS_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains_objects.json"
ISSUE_8437_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains_issue_8437.json"
ONE_MEMBER_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_one_member_sites.json"
ONE_MEMBER_INLINE_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_one_member_inline.json"
ONE_MEMBER_DRAFT7_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_one_member_sites_draft7.json"
ONE_MEMBER_ARGS = ("--generate-schema-validators", "--read-one-member-combinators-as-their-member")
OBJECT_DOCUMENTS = (
    {"inline": [{"kind": "target"}, {"kind": "target"}]},
    {"inline": [{"kind": "target"}, {"kind": "other"}, {}]},
    {"allOfMember": [{"kind": "target"}, {"kind": "target"}]},
    {"allOfMember": [{"kind": "target"}, {"kind": "other"}]},
    {"requiredOnly": [1, {"b": 1}]},
    {"requiredOnly": [1, "x"]},
    {"requiredOnly": [{"a": 1}, {"a": 2}]},
    {"nested": [{"meta": {"level": 5}}]},
    {"nested": [{"meta": {"level": 1}}, {"meta": {}}, {"meta": 1}]},
    {"closed": [{"kind": "a"}]},
    {"closed": [{"kind": "a", "x": 1}]},
    {"additional": [{"kind": "a", "n": 1}, {"n": 2}]},
    {"additional": [{"kind": "a", "n": "x"}, {"n": 2}]},
    {"sized": [{"a": 1, "b": 2}]},
    {"sized": [{"a": 1}, {"a": 1, "b": 2, "c": 3, "d": 4}]},
    {"forbidden": [{"open": 1}]},
    {"forbidden": [{"secret": 1}]},
    {"forbiddenRef": [{"open": 1}, {}]},
    {"forbiddenRef": [{"secret": 1}]},
    {"forbiddenRef": [{"hidden": 1}]},
    {"disabledRef": [{}]},
    {"tree": [{"value": 1, "child": {"value": 2}}, {"value": 3}]},
    {"tree": [{"value": 1, "child": {"value": "x"}}, {"value": 3}]},
    {"refSiblings": [{"kind": "target"}]},
    {"refSiblings": [{"kind": "target", "note": 1}]},
    {"composed": [{"a": "x"}, {"a": "y"}]},
    {"composed": [{"a": "x"}, {"a": 1}, {"b": "y"}]},
    {"flags": [{"on": True, "level": 1}]},
    {"flags": [{"on": 1}, {"on": True, "level": True}]},
    {"byKind": {"a": [{"value": 1}, {"kind": "other"}], "b": [{"value": 2, "child": {"value": 3}}]}},
    {"byKind": {"a": [{"value": 1}, {"value": 2}]}},
    {"unsupported": [{"kind": "a"}]},
    {"unsupported": [{"kind": "a"}, {"kind": "b"}]},
    {"unsupportedRef": [{"k": "a"}]},
    {"unsupportedRef": [{"k": "a"}, {"k": "a"}]},
)


OPTIONS = [
    ("--generate-schema-validators",),
    ("--generate-schema-validators", "--strict-types", "str", "bytes", "int", "float", "bool"),
    ("--schema-validator-type", "pydantic-v2"),
    ("--generate-schema-validators", "--collapse-root-models"),
    ("--generate-schema-validators", "--ignore-enum-constraints"),
]


@pytest.mark.parametrize("option", OPTIONS)
def test_schema_validator_contains(output_file: Path, option: tuple[str, ...]) -> None:
    """Count the items the contains schema accepts as JSON Schema reads it, whatever the generated item type takes.

    A boolean is no number, ``1.0`` is an integer and a string keyword applies to strings only. A contains with a
    keyword the matcher does not read, a pattern Python rejects, or an enum ``--ignore-enum-constraints`` drops gets
    no count, so it accepts what the schema rejects but never rejects what the schema accepts.
    """
    run_main_case(
        output_file,
        INPUT_PATH,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, *option],
    )
    with _generated_model(output_file, INPUT_PATH.stem, "Probe") as model:
        assert_output(_verdicts(INPUT_PATH, model, DOCUMENTS), name="payloads")


@pytest.mark.parametrize(
    ("input_path", "documents", "option"),
    [
        (ROOT_PATH, ([], ["other"], ["target"], ["target", "target"]), ()),
        (DRAFT4_PATH, ([], ["target", "target"]), ()),
        (DRAFT7_PATH, ([], ["other"], ["target"], ["target", "target"]), ()),
        (
            INEXACT_PATH,
            (
                {"steps": [0.5, 1.0]},
                {"steps": [0.5, 0.3]},
                {"even": [2, 4]},
                {"even": [2, 3]},
            ),
            (),
        ),
        (
            OBJECT_REF_PATH,
            (
                [],
                [{"kind": "other"}, {"kind": "other"}],
                [{"kind": "target"}, {"kind": "other"}],
                [{"kind": "target"}, {"kind": "target"}],
                [{}, {}],
                [{"kind": "target", "x": 1}, {"kind": "target"}],
                [{"kind": "target"}],
                [{"kind": 1}, {"kind": True}],
            ),
            (),
        ),
        (
            OBJECT_DRAFT7_PATH,
            ([], [{"kind": "other"}], [{"kind": "target"}], [{"kind": "target", "note": 1}, {"kind": "target"}]),
            (),
        ),
        (
            OBJECT_BY_NAME_PATH,
            ([{"class": "x"}], [{"class": "x"}, {"class": "x"}]),
            ("--allow-population-by-field-name",),
        ),
        (OBJECT_RESOURCE_PATH, ([{"kind": "a"}, {"kind": "b"}], [{"kind": "a"}, {"kind": "a"}]), ()),
    ],
    ids=["root", "draft4", "draft7", "inexact", "object_ref", "object_draft7", "object_by_name", "object_resource"],
)
def test_schema_validator_contains_rule_scope(
    output_file: Path, input_path: Path, documents: tuple[object, ...], option: tuple[str, ...]
) -> None:
    """Count the items of a root array (#7052) where the matcher is exact for the dialect and the draft's keywords.

    A draft-04 contains, where const is not defined, gets no count; a draft-07 contains needs one match, ignores
    ``minContains`` and ``maxContains`` and reads a ``$ref`` without the keywords beside it; a ``multipleOf`` that is
    no integer gets none. An object matcher reached through a local ``$ref`` counts the tagged objects (#7692), and
    one that reads property names gets no count under ``--allow-population-by-field-name``, where an item may be keyed
    by field names; nor does one whose ``$ref`` stands in a subschema with its own ``$id``, which names that resource.
    """
    run_main_case(
        output_file,
        input_path,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--generate-schema-validators", *option],
    )
    with _generated_model(output_file, input_path.stem, "Probe") as model:
        assert_output(_verdicts(input_path, model, documents))


def test_schema_validator_contains_exclusive_maximum(output_file: Path, tmp_path: Path) -> None:
    """Count the items below an ``exclusiveMaximum``, which the bound itself is not."""
    input_path = tmp_path / "exclusive_maximum.json"
    input_path.write_text(
        json.dumps({
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Probe",
            "type": "array",
            "contains": {"exclusiveMaximum": 10},
            "maxContains": 1,
        }),
        encoding="utf-8",
    )
    run_main_case(
        output_file,
        input_path,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--generate-schema-validators"],
    )
    with _generated_model(output_file, input_path.stem, "Probe") as model:
        assert_output(_verdicts(input_path, model, ([9.5, 10], [1, 9], [10])), name="payloads")


@pytest.mark.parametrize("option", OPTIONS)
def test_schema_validator_contains_objects(output_file: Path, option: tuple[str, ...]) -> None:
    """Count the items an object matcher accepts, one property per shape, as JSON Schema counts them (#7692).

    ``required``, ``properties``, ``additionalProperties``, ``minProperties``, ``maxProperties``, ``allOf`` and a
    local ``$ref``, also a recursive one and one with keywords beside it, are read in nested subschemas too; an object
    keyword passes a value that is no object. A ``$ref`` to a boolean schema, also through another ``$ref``, matches
    as the boolean written in place: ``false`` matches no value, also as the contains schema itself. A contains with
    a keyword the matcher does not read anywhere inside, or a nested enum ``--ignore-enum-constraints`` drops, gets no
    count.
    """
    run_main_case(
        output_file,
        OBJECTS_PATH,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, *option],
    )
    with _generated_model(output_file, OBJECTS_PATH.stem, "Probe") as model:
        assert_output(_verdicts(OBJECTS_PATH, model, OBJECT_DOCUMENTS), name="payloads")


def test_schema_validator_contains_all_of_members(output_file: Path) -> None:
    """Count the items for every allOf member that holds only contains and its limits (#7852, #8437).

    --read-one-member-combinators-as-their-member types such an array as if the members were not there; the limit of
    each stays a rule, as it does without the option.
    """
    run_main_case(
        output_file,
        ISSUE_8437_PATH,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--use-title-as-name", *ONE_MEMBER_ARGS],
    )
    with _generated_model(output_file, ISSUE_8437_PATH.stem, "Catalog") as model:
        assert_output(
            _verdicts(
                ISSUE_8437_PATH,
                model,
                (
                    {"entries": [{"kind": "a", "value": "x"}]},
                    {"entries": [{"kind": "a", "value": "x"}, {"kind": "b"}, {"kind": "c"}]},
                    {"entries": [{"kind": "a", "value": "x"}, {"kind": "a", "value": "y"}]},
                    {"entries": [{"kind": "a", "value": "x"}, {"kind": "a", "value": "x"}]},
                    {"entries": []},
                ),
            ),
            name="payloads",
        )


KIND_A = {"kind": "a"}
KIND_B = {"kind": "b"}
ONE_MEMBER_DOCUMENTS = tuple(
    {name: value}
    for name, values in {
        "one": ([], [KIND_A, KIND_B], [KIND_A, KIND_A]),
        "own": ([KIND_A, KIND_B], [KIND_A, KIND_A], [KIND_B, KIND_B]),
        "listed": ([], [KIND_A, KIND_B], [KIND_A, KIND_A], [KIND_B, KIND_B]),
        "limited": ([KIND_A, KIND_B], [KIND_A, KIND_A], [KIND_B, KIND_B]),
        "quota": ({"a": 1}, {"b": 1, "c": 1}, {"a": 1, "b": 1}, {"a": 1, "c": 1}, {}),
        "steps": ({}, {"c": 1}, {"a": 1, "b": 1, "c": 1}, {"a": 1, "c": 1}, {"b": 1}),
        "wrapped": ({"b": 1, "c": 1}, {"a": 1, "b": 1}, {"a": 1, "c": 1}),
        "flags": ([True, 1], [True], [1]),
        "inline": ({"b": 1, "c": 1}, {"a": 1, "b": 1}, {"a": 1, "c": 1}),
    }.items()
    for value in values
)


@pytest.mark.parametrize(
    "option",
    [
        ("--read-one-member-combinators-as-their-member",),
        ("--read-allof-sites-by-their-schema",),
        ("--read-one-member-combinators-as-their-member", "--use-type-alias"),
        ("--read-one-member-combinators-as-their-member", "--use-root-model-type-alias"),
        ("--read-one-member-combinators-as-their-member", "--collapse-root-models"),
    ],
    ids=["one_member", "by_schema", "type_alias", "root_model_type_alias", "collapse"],
)
def test_schema_validator_one_member_sites(output_file: Path, option: tuple[str, ...]) -> None:
    """Keep the rules of the members that a site read as one schema leaves out of its type (#8437).

    The members hold contains with its limits, not, or if/then beside a type of the site itself, of a member or of a
    ``$ref``; an array, a map and an object model each check them, beside the site's own rule of the same keyword
    (``own``, ``quota``, ``flags``: a const of ``true`` and one of ``1`` are two rules). They change no type: a
    definition written as a type alias checks them only where a rule of its own makes it a class, and a map or a list
    that --collapse-root-models may write in place of its name checks contains alone.
    """
    run_main_case(
        output_file,
        ONE_MEMBER_PATH,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--generate-schema-validators", *option],
    )
    with _generated_model(output_file, ONE_MEMBER_PATH.stem, "Bundle") as model:
        assert_output(_verdicts(ONE_MEMBER_PATH, model, ONE_MEMBER_DOCUMENTS), name="payloads")


ONE_MEMBER_INLINE_VALUES = {
    "rows": ([["a", "b"], ["b", "b"]], [["a", "a"]], [[]]),
    "rowsByName": ({"x": ["a", "b"]}, {"x": ["a", "a"]}),
    "rowsByPattern": ({"r": ["a", "b"]}, {"r": ["a", "a"]}),
    "counts": ([{"a": 1}], [{"a": 1}, {"b": 1}], [{}]),
    "countsByName": ({"x": {"a": 1, "c": 1}}, {"x": {"a": 1}}),
    "countsByPattern": ({"c": {"a": 1}}, {"c": {"b": 1}}),
    "table": ({"x": {"a": 1}}, {"x": {"b": 1}}),
    "noA": ({"b": 1}, {"a": 1}),
    "noB": ({"a": 1}, {"b": 1}),
}
"""Values of the properties of the schema, a valid one first."""


@pytest.mark.parametrize(
    "option",
    [
        (),
        ("--use-type-alias",),
        ("--use-root-model-type-alias",),
        ("--collapse-root-models",),
        ("--reuse-model", "--collapse-reuse-models"),
    ],
    ids=["one_member", "type_alias", "root_model_type_alias", "collapse", "reuse"],
)
def test_schema_validator_one_member_inline(output_file: Path, option: tuple[str, ...]) -> None:
    """Check the rules an inline item, map value or pattern value leaves out by the class that holds it (#8437).

    Its value stays the list or dict it is typed as, however its own type is written. A map definition that holds such
    values (``table``) checks them unless it is itself an alias or may be collapsed. Under --reuse-model two models
    with different rules (``noA`` and ``noB``) are not one class.
    """
    run_main_case(
        output_file,
        ONE_MEMBER_INLINE_PATH,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, *ONE_MEMBER_ARGS, *option],
    )
    with _generated_model(output_file, ONE_MEMBER_INLINE_PATH.stem, "Sheet") as model:
        documents = tuple({name: value} for name, values in ONE_MEMBER_INLINE_VALUES.items() for value in values)
        assert_output(_verdicts(ONE_MEMBER_INLINE_PATH, model, documents), name="payloads")
        assert_output(
            "".join(
                f"{name}: {getattr(model.model_validate({name: valid}), name)!r}\n"
                for name, (valid, *_) in ONE_MEMBER_INLINE_VALUES.items()
            ),
            name="values",
        )


def test_schema_validator_one_member_sites_draft7(output_file: Path) -> None:
    """Check the rules left beside a draft-07 ``$ref``, which reads no keyword beside itself.

    They are those of the other members and the one written beside the allOf (``own``).
    """
    run_main_case(
        output_file, ONE_MEMBER_DRAFT7_PATH, "jsonschema", [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, *ONE_MEMBER_ARGS]
    )
    with _generated_model(output_file, ONE_MEMBER_DRAFT7_PATH.stem, "Bundle") as model:
        assert_output(
            _verdicts(
                ONE_MEMBER_DRAFT7_PATH,
                model,
                (
                    {"listed": [KIND_A]},
                    {"listed": [KIND_B]},
                    {"listed": []},
                    {"own": [KIND_A, KIND_B]},
                    {"own": [KIND_A]},
                    {"own": [KIND_B]},
                    {"entry": KIND_A},
                    {"entry": {"kind": "a", "value": "x"}},
                ),
            ),
            name="payloads",
        )


def test_schema_validator_contains_instances(output_file: Path) -> None:
    """Never reject a list of model instances for a contains its JSON value satisfies (#7693).

    An item that is no JSON value, such as a model instance, may match: it counts toward ``maxContains`` only where
    it certainly matches and toward ``minContains`` wherever it may, so the instances pass where their dicts do.
    """
    run_main_case(
        output_file,
        INSTANCES_PATH,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--use-title-as-name", "--generate-schema-validators"],
    )
    with _generated_model(output_file, INSTANCES_PATH.stem, "Probe") as model:
        target = sys.modules[model.__module__].Target
        schema = json.loads(INSTANCES_PATH.read_text(encoding="utf-8"))
        validator = validator_for(schema)(schema)
        day = date(2026, 12, 1)
        assert_output(
            "".join(
                f"{name} {items!r} ({'valid' if validator.is_valid(document) else 'invalid'}): "
                f"{_accepts(model.model_validate, {name: items})}\n"
                for name, items, stand_in in (
                    ("objects", [target(kind="a")], [{"kind": "a"}]),
                    ("objects", [], []),
                    ("tagged", [target(kind="a")], [{"kind": "a"}]),
                    ("tagged", [target(kind="a"), target(kind="a")], [{"kind": "a"}, {"kind": "a"}]),
                    ("containers", [{"date": day}, {}], [{"date": day.isoformat()}, {}]),
                    ("containers", [{"date": day}, 1], [{"date": day.isoformat()}, 1]),
                    ("flagged", [{"on": day}], [{"on": day.isoformat()}]),
                    ("flagged", [{"on": day}, {"on": True}], [{"on": day.isoformat()}, {"on": True}]),
                    ("flagged", [{"on": True}, {"on": True}], [{"on": True}, {"on": True}]),
                    ("flagged", [{"on": day}, {"on": False}], [{"on": day.isoformat()}, {"on": False}]),
                    ("paired", [{"pair": (1,)}], [{"pair": [1]}]),
                    ("paired", [{"pair": [1]}], [{"pair": [1]}]),
                    ("paired", [{"pair": [2]}], [{"pair": [2]}]),
                )
                for document in ({name: stand_in},)
            ),
            name="instances",
        )


def _verdicts(input_path: Path, model: type[pydantic.BaseModel], documents: tuple[object, ...]) -> str:
    """Return the schema's verdict and the generated model's in Python and in JSON for each document."""
    schema = json.loads(input_path.read_text(encoding="utf-8"))
    validator = validator_for(schema)(schema)

    return "".join(
        f"{json.dumps(document)} ({'valid' if validator.is_valid(document) else 'invalid'}): "
        f"{_accepts(model.model_validate, document)}/"
        f"{_accepts(model.model_validate_json, json.dumps(document))}\n"
        for document in documents
    )


def _accepts(validate: Callable[..., object], value: object) -> str:
    try:
        validate(value)
    except pydantic.ValidationError:
        return "rejected"
    return "accepted"
