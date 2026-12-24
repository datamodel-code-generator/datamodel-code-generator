"""Check the item counts that contains and its limits give under --generate-schema-validators (#7052, #8437, #8441)."""

from __future__ import annotations

import json
import sys
from datetime import date
from typing import TYPE_CHECKING, NamedTuple

import pytest
from jsonschema.validators import validator_for

from datamodel_code_generator.model.base import TEMPLATE_DIR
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
)

if TYPE_CHECKING:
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


UNIONS_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains_unions.json"
ISSUE_8441_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains_issue_8441.json"
UNION_FILES_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_contains_unions_files"
SUM = {"left": 1, "right": {"left": 2, "right": 3}}
UNION_DOCUMENTS = tuple(
    {name: value}
    for name, values in {
        "mainContacts": ([{"mail": 1, "phone": 1}, {"mail": 1}], [{"mail": 1}, {"phone": 1}], [{}, {}]),
        "active": ([{"id": 1}, {"id": 2, "retired": True}, {}], [{"id": 1}, {"retired": False}], [{"id": 1}, 1]),
        "codes": ([], ["y", 9], ["y", 10], ["x"]),
        "others": (["x", 1, 1.0, "y"], ["x", 1, True, "y"], [None, "y"]),
        "kinds": ([{"kind": "a"}, {"kind": "c"}], [{"kind": "a"}, {"kind": "box"}], [{}, {"kind": "c"}]),
        "flags": ([True, 1], [True, 2], [2, 1, "x"]),
        "prices": ([{"a": 1, "b": None}, {"a": "1"}, {}], [{"a": 1}, {"b": None}]),
        "sums": ([SUM], [SUM, {"left": 1}], [SUM, 1], [{"left": SUM, "right": "x"}]),
        "labels": (["x"], ["z"], [], "z"),
        "parts": (["y", "x"], ["x"], [1]),
        "dates": (["x", "x"], [1, 2]),
        "mixed": (["x"], ["z"]),
    }.items()
    for value in values
)


@pytest.mark.parametrize("option", OPTIONS)
def test_schema_validator_contains_unions(
    output_file: Path, recwarn: pytest.WarningsRecorder, option: tuple[str, ...]
) -> None:
    """Count the items an anyOf, oneOf or not accepts, one property per shape, each item once (#8441).

    The members are value and object matchers, a recursive ``$ref`` (``sums``) or unions again, below any keyword the
    matcher reads. ``dates`` has a member it does not read and ``mixed`` stands in a union that has another array
    branch: neither is checked, and the warning names both. It also names the second branch of ``parts``, whose rule
    is the one of the first branch.
    """
    run_main_case(
        output_file,
        UNIONS_PATH,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, *option],
    )
    with _generated_model(output_file, UNIONS_PATH.stem, "Probe") as model:
        assert_output(_verdicts(UNIONS_PATH, model, UNION_DOCUMENTS), name="payloads")
    _assert_warnings(recwarn)


@pytest.mark.parametrize(
    "option",
    [
        ("--use-title-as-name",),
        ("--snake-case-field", "--allow-population-by-field-name"),
        ("--no-alias",),
        ("--use-serialization-alias",),
        ("--external-ref-mapping", "other.json=other.models"),
        ("--custom-template-dir",),
    ],
    ids=["issue", "population_by_field_name", "no_alias", "serialization_alias", "mapped_file", "custom_helper"],
)
def test_schema_validator_contains_issue_8441(
    output_file: Path, tmp_path: Path, recwarn: pytest.WarningsRecorder, option: tuple[str, ...]
) -> None:
    """Count an item that both alternatives match once and items of different alternatives each (#8441).

    The keys are those of the input, so ``other``, which no class declares, counts. With an option that lets a class
    take other names than the schema's, with a helper template of the user and where a base can be a class of another
    run, the rule is not checked, as before, and the warning names it.
    """
    if option == ("--custom-template-dir",):
        helper = "pydantic_v2/schema_runtime_validation_helpers.jinja2"
        (tmp_path / "pydantic_v2").mkdir()
        (tmp_path / helper).write_text((TEMPLATE_DIR / helper).read_text(encoding="utf-8"), encoding="utf-8")
        option = (*option, str(tmp_path))
    run_main_case(
        output_file,
        ISSUE_8441_PATH,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--generate-schema-validators", *option],
    )
    with _generated_model(output_file, ISSUE_8441_PATH.stem, "Probe") as model:
        assert_output(
            _verdicts(
                ISSUE_8441_PATH,
                model,
                (
                    {"choice": [{"kind": "a", "note": "x"}, {"kind": "a", "note": "y"}]},
                    {"choice": [{"kind": "a", "other": True}]},
                    {"choice": [{"kind": "a", "other": True}, {"kind": "b"}]},
                    {"choice": [{"kind": "a"}, {"other": True}]},
                    {"choice": [{"other": 1}, {"other": 2}]},
                    {"choice": []},
                ),
            ),
            name="payloads",
        )
    _assert_warnings(recwarn)


ROLES = {
    "type": "array",
    "items": {"type": "string"},
    "contains": {"anyOf": [{"const": "owner"}, {"const": "admin"}]},
}


@pytest.mark.parametrize(
    "option",
    [(), ("--allow-population-by-field-name", "--collapse-root-models")],
    ids=["default", "collapse_by_field_name"],
)
def test_schema_validator_contains_unions_of_shared_lists(
    output_file: Path, tmp_path: Path, recwarn: pytest.WarningsRecorder, option: tuple[str, ...]
) -> None:
    """Check a definition in each place that checks one with a const, and name it for the places that do not (#8441).

    ``limited`` and, collapsed, ``either`` write the list in place of the class of ``Shared``. ``tagNames`` and the
    ``memberRoles`` that the class of ``team`` inherits are checked by all their names, also under one that the schema
    does not declare, and are not named.
    """
    input_path = tmp_path / "shared_lists.json"
    input_path.write_text(
        json.dumps({
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Probe",
            "type": "object",
            "properties": {
                "tagNames": ROLES,
                "userRoles": {"$ref": "#/$defs/Shared"},
                "limited": {"$ref": "#/$defs/Shared", "minItems": 1},
                "either": {"anyOf": [{"$ref": "#/$defs/Shared"}, {"type": "array", "items": {"type": "integer"}}]},
                "team": {"allOf": [{"$ref": "#/$defs/Team"}, {"properties": {"lead": {"type": "string"}}}]},
            },
            "$defs": {"Shared": ROLES, "Team": {"type": "object", "properties": {"memberRoles": ROLES}}},
        }),
        encoding="utf-8",
    )
    run_main_case(
        output_file,
        input_path,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--generate-schema-validators", "--snake-case-field", *option],
    )
    lists = (
        *({name: ["guest"]} for name in ("tagNames", "tag_names", "userRoles", "user_roles", "limited", "either")),
        *({"team": {name: ["guest"]}} for name in ("memberRoles", "member_roles")),
        {"tagNames": ["admin"], "userRoles": ["owner", "guest"], "team": {"memberRoles": ["owner"]}},
    )
    with _generated_model(output_file, input_path.stem, "Probe") as model:
        assert_output(_verdicts(input_path, model, lists), name="payloads")
    _assert_warnings(recwarn)


@pytest.mark.parametrize(
    "option",
    [(), ("--use-type-alias",), ("--type-overrides", '{"Same": "builtins.dict"}')],
    ids=["default", "type_alias", "type_override"],
)
def test_schema_validator_contains_unions_of_two_parts(
    output_file: Path, tmp_path: Path, recwarn: pytest.WarningsRecorder, option: tuple[str, ...]
) -> None:
    """Check the unions of both parts of an allOf that write one array, and name those that stay unread (#8441).

    ``same`` has one union twice and ``other`` two. The key ``x_y`` of ``keyed`` is found by two patterns, whose value
    stays a list that both read. A merge joins the positions of ``row``, so its union is not checked, as before, and
    the warning names it, as it names the definition ``Shared``, which is no class as a type alias, and every union
    where an override can replace the class that checks it, such as that of ``same``.
    """

    def parts(name: str, *arrays: dict[str, object]) -> dict[str, object]:
        return {"allOf": [{"type": "object", "properties": {name: array}} for array in arrays]}

    other = {**ROLES, "contains": {"anyOf": [{"const": "guest"}, {"const": "root"}]}}
    row = {"type": "array", "prefixItems": [ROLES]}
    input_path = tmp_path / "two_parts.json"
    input_path.write_text(
        json.dumps({
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Probe",
            "type": "object",
            "properties": {
                "same": parts("roles", ROLES, ROLES),
                "other": parts("roles", ROLES, other),
                "row": parts("roles", row, row),
                "keyed": {"type": "object", "patternProperties": {"^x_": ROLES, "_y$": other}},
                "shared": {"$ref": "#/$defs/Shared"},
            },
            "$defs": {"Shared": ROLES},
        }),
        encoding="utf-8",
    )
    run_main_case(
        output_file,
        input_path,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--generate-schema-validators", *option],
    )
    lists = (["owner"], ["guest"], ["owner", "guest"], ["x"])
    documents = (
        *({name: {"roles": roles}} for name in ("same", "other") for roles in lists),
        *({"row": {"roles": [roles]}} for roles in lists),
        *({"keyed": {name: roles}} for name in ("x_a", "a_y", "x_y") for roles in lists),
        *({"shared": roles} for roles in lists),
    )
    with _generated_model(output_file, input_path.stem, "Probe") as model:
        assert_output(_verdicts(input_path, model, documents), name="payloads")
    _assert_warnings(recwarn)


def test_schema_validator_contains_unions_of_extending_members(output_file: Path, tmp_path: Path) -> None:
    """Accept an item whose schema has a oneOf of members that extend that schema, which no answer can end.

    The item may match there, so only one that fails beside the oneOf is sure not to.
    """

    def extend(kind: str) -> dict[str, object]:
        return {"allOf": [{"$ref": "#/$defs/Pet"}, {"required": ["kind"], "properties": {"kind": {"const": kind}}}]}

    input_path = tmp_path / "extending_members.json"
    input_path.write_text(
        json.dumps({
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Probe",
            "type": "object",
            "properties": {"pets": {"type": "array", "contains": {"$ref": "#/$defs/Pet"}, "maxContains": 1}},
            "$defs": {
                "Pet": {
                    "type": "object",
                    "properties": {"kind": {"type": "string"}},
                    "oneOf": [{"$ref": "#/$defs/Cat"}, {"$ref": "#/$defs/Dog"}],
                },
                "Cat": extend("cat"),
                "Dog": extend("dog"),
            },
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
        assert_output(
            "".join(
                f"{pets}: {_accepts(model.model_validate, {'pets': pets})}\n"
                for pets in ([{"kind": "cat"}], [{"kind": "cat"}, {"kind": "dog"}], [{"kind": 1}], [1])
            ),
            name="payloads",
        )


@pytest.mark.parametrize("tag", ["first", "last"])
def test_schema_validator_contains_unions_of_recursive_operators(output_file: Path, tmp_path: Path, tag: str) -> None:
    """Read each part of an expression once, though every operator of the union asks for both of its sides.

    Reading a side per operator takes four times as long for each level, which never ends at this depth.
    """
    side = {"$ref": "#/$defs/Expression"}
    literal = {"required": ["op", "value"], "properties": {"op": {"const": "literal"}, "value": {"type": "number"}}}
    operators = [
        {"required": ["op", "left", "right"], "properties": dict(sides if tag == "first" else reversed(sides))}
        for name in ("add", "sub", "mul", "div")
        for sides in [[("op", {"const": name}), ("left", side), ("right", side)]]
    ]
    input_path = tmp_path / "operators.json"
    input_path.write_text(
        json.dumps({
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Probe",
            "type": "object",
            "properties": {"parts": {"type": "array", "contains": side}},
            "$defs": {"Expression": {"oneOf": [{"type": "object", **member} for member in (literal, *operators)]}},
        }),
        encoding="utf-8",
    )
    run_main_case(
        output_file,
        input_path,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--generate-schema-validators"],
    )
    verdicts = ""
    with _generated_model(output_file, input_path.stem, "Probe") as model:
        for leaf in ({"op": "literal", "value": 1}, {"op": "literal"}, {"op": "root", "value": 1}):
            expression = leaf
            for level in range(30):
                name = ("add", "sub", "mul", "div")[level % 4]
                expression = {"op": name, "left": expression, "right": {"op": "literal", "value": 2}}
            verdicts += f"30 operators over {leaf}: {_accepts(model.model_validate, {'parts': [expression]})}\n"
    assert_output(verdicts, name="payloads")


class _Point(NamedTuple):
    x: int
    y: int


def test_schema_validator_contains_unions_of_python_values(output_file: Path) -> None:
    """Reject a list only for items that surely match or surely do not, whatever the class of a value in them.

    A ``date`` may be any JSON value: a union is sure where its other members decide it, and the ``not`` of a value
    that is not known is not known. A named tuple, whose constructor takes no list of items, is read as an array.
    """
    run_main_case(
        output_file,
        UNIONS_PATH,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--generate-schema-validators"],
    )
    day = date(2026, 1, 2)
    with _generated_model(output_file, UNIONS_PATH.stem, "Probe") as model:
        assert_output(
            "".join(
                f"{document!r}: {_accepts(model.model_validate, document)}\n"
                for document in (
                    {"codes": [day]},
                    {"others": [day, day]},
                    {"others": [day, "y", "z"]},
                    {"kinds": [{"kind": day}, {"kind": day}]},
                    {"active": [{"id": day}, {"id": _Point(1, 2)}]},
                    {"active": [{"at": _Point(1, 2)}, {"retired": day}]},
                    {"others": [_Point(1, 2), _Point(3, 4)]},
                )
            ),
            name="payloads",
        )


@pytest.mark.parametrize("option", [(), ("--read-schema-version-per-document",)], ids=["default", "per_document"])
def test_schema_validator_contains_unions_beside_a_reference(
    output_file: Path, tmp_path: Path, recwarn: pytest.WarningsRecorder, option: tuple[str, ...]
) -> None:
    """Leave a union unread where the keywords beside a ``$ref`` in it apply, but the run reads them as if they did not.

    OpenAPI 3.1 applies them, and without the option the reader drops them: ``adults`` would count each pet, so that
    its ``not`` refuses allowed lists. A description beside the ``$ref`` of ``pets`` drops nothing.
    """
    pet = {"$ref": "#/components/schemas/Pet"}
    shelter = {
        "type": "object",
        "properties": {
            "adults": {"type": "array", "contains": {"not": {**pet, "required": ["age"]}}},
            "pets": {"type": "array", "contains": {"anyOf": [{**pet, "description": "A pet."}, {"const": 1}]}},
        },
    }
    schemas = {
        "Pet": {"type": "object", "required": ["kind"], "properties": {"kind": {"type": "string"}}},
        "Shelter": shelter,
    }
    input_path = tmp_path / "shelter.json"
    input_path.write_text(
        json.dumps({
            "openapi": "3.1.0",
            "info": {"title": "Shelter", "version": "1"},
            "paths": {},
            "components": {"schemas": schemas},
        }),
        encoding="utf-8",
    )
    run_main_case(
        output_file,
        input_path,
        "openapi",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--generate-schema-validators", *option],
    )
    with _generated_model(output_file, input_path.stem, "Shelter") as model:
        assert_output(
            "".join(
                f"{document}: {_accepts(model.model_validate, document)}\n"
                for document in (
                    {"adults": [{"kind": "cat"}]},
                    {"adults": [{"kind": "cat", "age": 1}]},
                    {"pets": [{"kind": "cat"}]},
                    {"pets": [2]},
                )
            ),
            name="payloads",
        )
    _assert_warnings(recwarn)


def test_schema_validator_contains_unions_across_modules(output_dir: Path) -> None:
    """Check a union of a class whose base in another module reads none with the validators of that module.

    ``Crate`` extends a class of ``shelf.py``, whose validators read unions for it, though ``shelf.py`` has none.
    """
    run_main_case(
        output_dir,
        UNION_FILES_PATH,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--generate-schema-validators"],
    )
    with _generated_package_module(output_dir, "crate") as module:
        assert_output(
            "".join(
                f"{document}: {_accepts(module.Crate.model_validate, document)}\n"
                for document in (
                    {"marks": ["x", "z"], "tags": ["x", "z"]},
                    {"marks": ["z", "z"]},
                    {"marks": ["x", "y"]},
                    {"tags": ["x", "x"]},
                )
            ),
            name="payloads",
        )


def _assert_warnings(recwarn: pytest.WarningsRecorder) -> None:
    assert_output(
        "".join(f"{warning.message}\n" for warning in recwarn if issubclass(warning.category, UserWarning)),
        name="warnings",
    )
