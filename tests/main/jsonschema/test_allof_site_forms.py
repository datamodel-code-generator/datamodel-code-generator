"""Read an allOf by its schema wherever it is written, opt-in."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import msgspec
import pydantic
import pytest
from jsonschema.validators import validator_for
from referencing import Registry

from tests.capabilities import needs
from tests.conftest import assert_output, assert_warnings_contain, capture_warnings
from tests.main.conftest import JSON_SCHEMA_DATA_PATH, OPEN_API_DATA_PATH, _generated_model, run_main_case

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from datamodel_code_generator.format import InputFileTypeLiteral

DATA = JSON_SCHEMA_DATA_PATH / "allof_site_forms"
API_DATA = OPEN_API_DATA_PATH / "allof_site_forms"
ROOT_REF_SELF = JSON_SCHEMA_DATA_PATH / "root_ref_self_with_keywords.json"
OPTION = "--read-allof-sites-by-their-schema"
OPTION_SETS = {"released": (), "by-schema": (OPTION,)}
COMMON_ARGS = ("--formatters", "builtin", "--disable-timestamp")
ARG_SETS = {
    "default": ("--output-model-type", "pydantic_v2.BaseModel"),
    "preset": ("--preset", "standard-py314-20261217", "--target-python-version", "3.14"),
    "msgspec": ("--output-model-type", "msgspec.Struct"),
}
PAIRS: dict[str, tuple[Path, str, InputFileTypeLiteral]] = {
    "values": (DATA, "values.json", "jsonschema"),
    "references": (DATA, "references.json", "jsonschema"),
    "keys": (DATA, "keys.json", "jsonschema"),
    "held": (DATA, "held.json", "jsonschema"),
    "api": (API_DATA, "api.yaml", "openapi"),
}
PAIR_ARGS = {"api": ("--strict-nullable", "--keep-null-of-nullable-items")}
PAIR_WARNINGS = {("held", "msgspec"): ("msgspec cannot decode the type alias Json",)}
PAYLOADS = (
    '{"size": "small"}',
    '{"size": "large"}',
    '{"reply": 3}',
    '{"reply": []}',
    '{"sku_named": "ABC"}',
    '{"sku_named": "abc"}',
    '{"sku": "ABC"}',
    '{"sku": "ABCDEFGHI"}',
    '{"skus": ["ABC"]}',
    '{"skus": ["abc"]}',
    '{"stock": {"a": 99}}',
    '{"stock": {"a": 100}}',
    '{"sku_or_number": 3}',
    '{"sku_or_number": "abc"}',
    '{"shipped": "2026-12-22"}',
    '{"stop": "red"}',
    '{"stop": "green"}',
    '{"light": {"color": "red"}}',
    '{"light": {"color": null}}',
)
RULE_PAYLOADS = (
    '{"route": {"kind": "y", "b": "1"}}',
    '{"route": {"kind": "x", "a": "1"}}',
    '{"route": {"kind": "x"}}',
    '{"marks": ["x", "y", "y"]}',
    '{"marks": ["y", "y"]}',
)
PART_VALUES: dict[str, tuple[object, ...]] = {
    "true_or_one": (True, 1, 0, 2),
    "flag_of_both": ({"mode": "auto"}, {"mode": True}, {"mode": 1}, {}),
    "default_of_each": (True, 1, "a"),
    "plate": ("AB", "ABC", "ABCD", "BA", "ab"),
    "counts_or_text": ("a", {"a": 1}, {"a": 1, "b": 2}),
    "counts_beside_union": ("a", {"a": 1}, {"a": 1, "b": 2}, {"a": "b", "c": "d"}, None),
    "of_a_chain": ({"code": "ab"}, {"code": "a"}, {"code": "abcd"}, {"code": 12}),
    "union_with_names": ({"x": 1}, {}, {"y": 1}, "a", True, 3),
    "narrowed": ("red", "blue", "pink"),
    "narrowed_names": (1, 2, 3),
    "pattern_values": ("ab", "cd"),
    "const_of_values": ("red", "green"),
    "through_alias": ("blue", "red"),
    "null_enum": (["red"], [None]),
    "null_listed_in_all": (["a"], [None], ["b"]),
    "null_or_level": ([3], [None], ["low"]),
    "text_or_values": ("a", "red", 3),
    "number_or_values": (1, 7, "a"),
    "null_added": ("red", "blue"),
    "null_of_all": ("ab", "a", None),
    "null_of_one": (["ab"], [None]),
    "null_or_two": ("ab", "abc", None),
    "counts_null_or_text": ("abc", "abcd", {"a": 1, "b": 2}, {"a": 1}, None),
    "values_or_number": ("a", "c", 3, 9),
    "counts": ({"a": 1, "b": 2}, {"a": 1}),
    "counts_or_null": ({"a": 1, "b": 2}, {"a": 1}, None),
    "items_meet": ([3], [2]),
    "items_none": ([], [1]),
    "items_any": ([1], []),
    "unlike_positions": (["a", 1],),
    "pattern_values_meet": ({"a": 3}, {"a": 4}),
    "pattern_values_unlike": ({"a": 3},),
    "tree": ([], [[]], [[[]]]),
    "item_position": (["red"], ["blue"]),
    "map_position": ({"k": "ab"}, {"k": "abc"}),
    "ref_beside": ("ab", "abc"),
    "union_beside": ("ab", "abc", 3, 2),
    "with_false_member": (1, 0, "a"),
    "point": ({"x": 1}, {}),
    "other_type": ("ab", "abc", 5),
    "listed_of_other_type": ("red", "none"),
    "home": ({"x": 1, "z": 2}, {"z": 2}),
    "named": ("red", 3, "pink"),
    "open_and_map": ([{"a": "b"}], [{"a": 1}], [42]),
    "null_listed": ([{"a": "b"}], [{"a": {"b": 1}}], [None]),
    "twice_nullable": ("ab", "a"),
    "no_value_left": ([3], [4], ["a"]),
    "text_or_texts": ("abc", "abcd", ["abcd"]),
    "tree_or_text": ([[]], "abc", "abcd"),
    "declared_twice": ({"code": "ab"}, {"code": "a"}, {"code": 1}),
    "anything_or_counts": ([1], [{"a": 1, "b": 2}]),
    "no_common_item": ([], ["a"], [{"a": 1}]),
    "object_or_texts": (["a"], [], [1], {"get": "a"}, {"get": 1}, {"put": "a"}),
    "same_pattern": ({"a": {"x": 1}}, {"a": 1}),
    "no_common_entry": ({}, {"a": "b"}, {"a": 1}),
    "null_of_a_base": ([{"zip": 1}], [{"zip": "a"}], [None]),
    "null_beside_a_base": ([{"zip": 1}], [{"zip": "a"}], [None]),
    "no_null_beside_a_base": ([{"zip": 1}], [{"zip": "a"}], [None]),
    "of_two_bases": ({"code": "ab"}, {"code": "a"}, {}),
    "choice": ("red", 3, "pink"),
    "runner": ("a", ["a", "b"], ["a"], 1),
    "text_or_object": ("a", {"a": 1}, 1),
    "point_or_none": ({"x": 1, "q": "a"}, {"q": "a"}),
    "entry": ("a", ["a"], [1], 1),
    "null_marked": (None, "ab", "abc"),
    "titled_values": ("s", "l", "Small"),
    "rows_with_more": ([{"id": 1, "note": "a"}], [{"id": 1, "note": 2}], [{"note": "a"}]),
}
"""Values of each property of ``parts.json``, some that its schema admits and some that it refuses."""
CHILD_VALUES: dict[str, tuple[object, ...]] = {
    "created": (
        {"payload": {"id": "a"}, "history": [{"id": "a"}]},
        {"payload": {"id": 1}},
        {"payload": {"reason": "a"}},
        {"history": [{"reason": "a"}]},
        {"origin": {"id": "a"}, "origins": [{"id": "a"}]},
        {"origin": {"reason": "a"}},
        {"origins": [{"reason": "a"}]},
    ),
    "cat_owner": ({"pet": {"kind": "cat"}}, {"pet": {"kind": "dog"}}),
    "paid": (
        {"note": "a", "state": "paid", "tags": ["a"], "parts": {"a": {"id": "b"}}},
        {"state": "paid"},
        {"note": None},
        {"note": "a", "state": "open"},
        {"note": "a", "tags": []},
        {"note": "a", "parts": {"a": {}}},
        {"note": "a", "codes": {"c": "a"}, "place": None},
        {"note": "a", "codes": {"c": 1}},
        {"note": "a", "place": {"city": "a", "note": "b"}},
        {"note": "a", "place": {"note": "b"}},
        {"note": "a", "payment": {"kind": "cash", "coins": 3}},
        {"note": "a", "payment": {"kind": "card", "digits": 3}},
        {"note": "a", "body": ["abc", ["a"]]},
        {"note": "a", "body": "abc"},
        {"note": "a", "body": [3]},
        {"note": "a", "source": {"path": "a", "image": "b"}},
        {"note": "a", "source": {"path": 3, "builder": "b"}},
        {"note": "a", "change": {"id": "a", "by": "b"}},
        {"note": "a", "change": {"reason": "a", "by": "b"}},
        {"note": "a", "change": {"id": "a"}},
        {"note": "a", "answer": {"text": "a", "author": "b"}},
        {"note": "a", "answer": {"text": "a"}},
        {"note": "a", "answer": "a"},
        {"note": "a", "remarks": ["b"]},
        {"note": "a", "remarks": [None]},
        {"note": "a", "remarks": [""]},
        {"note": "a", "scale": 1.5, "rate": 0.5},
        {"note": "a", "scale": 2.5},
    ),
    "stamped": ({"at": 3, "state": "open"}, {"at": 10}, {"at": -1}, {"state": "open"}),
    "tls": (True, {"cert": "a"}, 3),
}
"""Values of each property of ``children.json``, whose definitions declare properties of their parents again."""

DECLARED_VALUES: dict[str, tuple[object, ...]] = {
    "shop": (
        {"at": {"city": "a", "lat": 1.5}, "code": "ab"},
        {"at": {"city": "a"}},
        {"at": {"city": 1, "lat": 1.5}},
        {"code": "abc"},
    ),
    "puppy": (
        {"name": "ab", "weight": 3, "owner": "a", "tags": ["a", None], "limits": {"a": 1}},
        {"name": "abc"},
        {"name": 3},
        {"weight": 1.5},
        {"weight": -1},
        {"owner": 3},
        {"tags": [""]},
        {"limits": {"a": 1, "b": 2}},
        {"limits": {"a": "b"}},
        {"extra": {"toy": "a", "other": 1}},
        {"born": "2026-12-23"},
    ),
    "flags": ({"a": 1, "b": 2}, {"a": 1, "b": 2, "c": 3}, True, "a"),
    "labels": ([{"a": "b"}, 3], [{}], ["a"]),
    "limits": (None, {"a": 1}, {"a": 1, "b": 2}, {"a": "b"}),
    "alike": (
        {"first": {"kind": "a", "size": 1}, "all": [{"kind": "a"}]},
        {"first": {"kind": "b"}},
        {"all": [{"kind": "b"}]},
    ),
}
"""Values of each property of ``declared.json``, whose definitions declare a property more than once."""

REQUIRED_VALUES: dict[str, tuple[object, ...]] = {
    "beside": ({"x": 1}, {}, {"label": "a"}, "a", 1),
    "as_part": ({"x": 1, "label": "a"}, {"x": 1}, {"label": "a"}, "a"),
    "through_place": ({"x": 1}, {}, "a", 1),
    "listed": ([{"x": 1}, "a"], [{}], [1]),
    "tree": ({"leaf": "a"}, {"leaf": "a", "below": {}}, {}, 1, "a"),
    "trees": ({"leaf": "a"}, {"leaf": "a", "below": {}}, {}, 1, "a"),
    "tree_or_text": ({"leaf": "a"}, {"leaf": "a", "below": {}}, {}, 1, "a"),
    "sized": ({"x": 1}, "ab", "a"),
    "undeclared": ({"by": "a"}, {"note": "a", "by": 1}, {"note": "a"}, {}, 1, "a"),
    "counted": ({"by": 1}, {"tag": "a", "by": 1, "z": 2}, {"by": "a"}, {"tag": "a"}, {}, True, "a"),
    "nested": ({"x": 1}, {}, "a", True, [1]),
    "choice": ({"note": 1, "x": 1}, {"note": "a", "label": "b"}, {"x": 1}),
    "shape_or_number": (
        {"kind": "circle", "radius": 1.5},
        {"kind": "square", "radius": 1.5},
        {"kind": "circle"},
        1,
        "a",
    ),
    "link": ({"url": "a", "accessed": 1}, {"url": "a"}, {"accessed": 1}),
    "marked": ({"at": {"x": 1}, "in": {"x": 1}}, {"at": {}}, {"in": {}}, {"at": "a", "in": "a"}, {"at": 1}),
}
"""Values of each property of ``required.json``, whose sites require names of the union that they name."""

TAGGED_VALUES: dict[str, tuple[object, ...]] = {
    "shape": ({"kind": "circle", "radius": 1.5}, {"kind": "square", "radius": 1.5}, {"kind": "circle"}, {"radius": 1}),
    "any_shape": ({"kind": "circle"}, {"radius": 1}),
    "drawn": ({"kind": "square", "radius": 2}, {"kind": "square"}),
    "shapes": ([{"kind": "circle"}, {"kind": "square"}], [{"radius": 1}]),
    "beside": ({"kind": "square", "radius": 2}, {"kind": "square"}),
    "drawings": ([{"kind": "circle", "radius": 1.5}], [{"kind": "circle"}], [{"radius": 1}]),
    "drawings_beside": ([{"kind": "square", "radius": 2}], [{"kind": "square", "radius": 1.5}], [{"kind": "square"}]),
    "by_name": ({"a": {"kind": "circle", "radius": 1.5}}, {"a": {"kind": "circle"}}),
}
"""Values of each property of ``tagged.json``, whose sites require names of a union with a ``discriminator``."""
TAG_VALUES: dict[str, tuple[object, ...]] = {
    "pet": ({"kind": "cat", "age": 1}, {"kind": "wolf", "age": 1}, {"kind": "lion"}, {"kind": "Cat", "age": 1}),
    "pets": ([{"kind": "lion", "age": 1}, {"kind": "dog", "age": 1}], [{"kind": "dog"}]),
    "vehicle": ({"kind": "van", "age": 1}, {"kind": "bike", "age": 1}, {"kind": "van"}, {"kind": "Car", "age": 1}),
    "plant": ({"kind": "elm", "age": 1}, {"kind": "rose", "age": 1}, {"kind": "elm"}, {"kind": "Tree", "age": 1}),
    "bird": ({"kind": "tawny", "age": 1}, {"kind": "gold", "age": 1}, {"kind": "gold"}, {"kind": "Owl", "age": 1}),
    "versioned": ({"version": 2, "age": 1}, {"version": 3, "age": 1}, {"version": 3}, {"version": "1", "age": 1}),
}
"""Values of each property of ``tag_values.json``, whose unions have tags that are an ``enum`` of several values."""
INHERITED_TAG_VALUES: dict[str, tuple[object, ...]] = {
    "change": ({"kind": "created", "by": "a"}, {"kind": "updated", "field": "a"}, {"kind": "updated"}),
    "events": (
        [{"kind": "deleted", "reason": "a"}, {"kind": "created", "by": "a"}],
        [{"kind": "Deleted", "reason": "a"}],
    ),
}
"""Values of each property of ``inherited_tags.json``, whose classes inherit one ``enum`` of all their tags."""
REUSED_TAG_VALUES: dict[str, tuple[object, ...]] = {
    "payment": ({"type": "card", "label": "a", "number": "1"}, {"type": "card", "number": "1"}),
    "refund": ({"type": "bank", "label": "a", "iban": "1"}, {"type": "bank", "label": "a"}, {"type": "cash"}),
    "installments": ([{"type": "card", "label": "a", "number": "1"}, {"type": "bank", "label": "a", "iban": "1"}],),
    "sender": ({"name": "a"}, {}),
    "receiver": ({"name": "a"}, {}),
}
"""Values of each property of ``reused_tags.json``: three sites that name more of one union, and two equal objects."""
_RUN_BY_PYTHON_314 = needs("native-deferred-annotations")
"""The preset writes for Python 3.14, and the test runs its output."""
TAGGED_ARG_SETS = {
    **ARG_SETS,
    "collapse": (*ARG_SETS["default"], "--collapse-root-models"),
    "members": (*ARG_SETS["default"], "--use-enum-values-in-discriminator"),
    "reuse": (*ARG_SETS["default"], "--reuse-model"),
    "reuse-preset": (*ARG_SETS["preset"], "--reuse-model"),
}


@pytest.mark.cli_doc(
    options=[OPTION],
    option_description="""Read an allOf by its schema, not by its position (experimental).

The type of an allOf otherwise depends on where it stands. The allOf that adds a `maxLength` to a described string
keeps the description at a named schema and loses it at a property; an array item or a map value gets a wrapper class;
a named allOf of `enum` or `const` members is a model without fields, which rejects every value; a `format` beside the
allOf of a property is dropped. With this option a named schema, a property, an array item, a map value and a union
member read the same allOf the same way:

- An allOf of values is one value, typed as the same keywords written without allOf: the constraints of its members
  are intersected, `enum` and `const` are narrowed to the values that every member, bound and pattern admits, and the
  description and examples of the members are kept where the allOf writes none. It takes null where the schema does: a
  `nullable` beside an allOf of enums makes the enum nullable, a `type` list with null beside a `$ref` that refuses null
  does not.
- An allOf that adds nothing to one of its `$ref` members is that reference. Annotations, keywords that are not known
  here (`markdownDescription`), and the `type`, values and bounds the target has, add nothing. `--collapse-root-models`,
  which the presets turn on, writes such a target in place, as for a plain `$ref`.
- A `nullable` beside such an allOf or in a member makes it nullable, also as an item or a required property without
  `--strict-nullable`. It is then `Score | None`, as an `anyOf` of the `$ref` and null is, and `--collapse-root-models`
  does not write the value of `Score` in place.
- The keywords beside an `anyOf`, a `oneOf` or a `$ref` are parts too. Those beside a union are met with each of its
  members, as `--intersect-combined-schema-keywords` reads them, and the names that are required beside it with each of
  its classes; a union without keywords beside it stays as it is.
- An allOf that needs a model is still a model, and one of a single `$ref` to an object is a subclass at a named schema
  and the referenced class elsewhere. An allOf also keeps its type where no value satisfies every member, an `enum` or
  `const` lists arrays or objects, or it adds a bound to a `$ref` to an array of objects or enums written in place.
- In msgspec.Struct output a union member whose type repeats that of another member keeps its form, as msgspec decodes
  one enum, array or map of a union.
- A keyword of a value that no type checks is named in a warning: `not`, `if`, `contains`, the `required` of a map, and
  the second of two patterns or formats that do not combine. Not named is a rule of one member that the properties of
  another member break: `additionalProperties: false` or `propertyNames`.

A wrapper class that only held such a value is no longer written, and its description goes with it where an array item,
a map value or a union member has no place for one. A referenced enum that the allOf narrows becomes an enum of its own,
and a named `$ref` to a union is no longer distributed over the branches of the union. A length beside a `format` whose
type takes no length is dropped, as it is without allOf.

The option turns on `--keep-allof-member-annotations`, `--intersect-allof-keywords`,
`--use-site-models-for-constrained-refs`, `--distribute-allof-over-unions`, `--intersect-merged-allof-members`,
`--read-allof-parents-as-their-models` and `--read-one-member-combinators-as-their-member`, also where one of them is
turned off. Without it the output is unchanged, as in 0.115.0.

This option is experimental: how it reads an allOf is still being completed, so its output may change in later releases.
No preset sets it.""",
    input_schema="jsonschema/allof_site_forms/positions.json",
    cli_args=["--output-model-type", "pydantic_v2.BaseModel", OPTION],
    golden_output="main/jsonschema/allof_site_forms/allof_site_forms[default-by-schema].py",
    comparison_output="main/jsonschema/allof_site_forms/allof_site_forms[default-released].py",
)
@pytest.mark.parametrize("option_set", OPTION_SETS)
@pytest.mark.parametrize("arg_set", ARG_SETS)
def test_allof_site_forms(output_file: Path, arg_set: str, option_set: str) -> None:
    """Type an allOf the same way at a named schema, a property, an item, a map value and a union member (#7825).

    ``Sku`` is the same value allOf at every position: without the option only the named schema has the description,
    and in default options each position writes a wrapper class of its own. ``Size``, the named allOf of enum members of
    #7825, is a model without fields without the option and the enum of the value both members admit with it.
    ``Reply``, a named ``$ref`` to a union, is that reference with its description; ``shipped`` is the date its member
    says and ``stop`` narrows ``Color`` to its const. The wrapper of the items of ``sent`` goes with
    its description.
    """
    run_main_case(
        output_file,
        DATA / "positions.json",
        "jsonschema",
        [*ARG_SETS[arg_set], *COMMON_ARGS, *OPTION_SETS[option_set]],
    )


def test_allof_site_payloads(tmp_path: Path) -> None:
    """Accept with the option what the schema admits at every position, and nothing else (#7825).

    Without the option ``Size`` is a model without fields that rejects ``small``, ``stop`` accepts ``green``, and the
    required ``Light.color`` accepts null, which its ``type`` lists and ``Color`` refuses.
    """
    schema = json.loads((DATA / "positions.json").read_text(encoding="utf-8"))
    validator = validator_for(schema)(schema)
    verdicts = {payload: [f"schema {_word(validator.is_valid(json.loads(payload)))}"] for payload in PAYLOADS}
    for name, options in (("released", ()), ("by-schema", (OPTION,))):
        output_path = tmp_path / f"{name}.py"
        run_main_case(
            output_path,
            DATA / "positions.json",
            "jsonschema",
            [*ARG_SETS["default"], *COMMON_ARGS, *options],
            name=name,
        )
        with _generated_model(output_path, f"allof_site_forms_{name.replace('-', '_')}", "Order") as model:
            for payload, words in verdicts.items():
                words.append(f"{name} {_word(_accepts(model.model_validate_json, payload))}")
    assert_output("".join(f"{payload}: {', '.join(words)}\n" for payload, words in verdicts.items()), name="verdicts")


def test_allof_member_rule_is_not_mixed_with_the_rule_beside_it(tmp_path: Path) -> None:
    """Read the ``if`` and ``contains`` beside an allOf without the ``else`` and ``minContains`` of its one member.

    The keywords of one rule say something only together. Where both schemas write the rule, each is kept whole and
    checked on its own, so no value that the schema admits is refused (#8379) and none it refuses is admitted (#8437).
    """
    schema = json.loads((DATA / "rules.json").read_text(encoding="utf-8"))
    validator = validator_for(schema)(schema)
    output_path = tmp_path / "rules.py"
    run_main_case(
        output_path,
        DATA / "rules.json",
        "jsonschema",
        [*ARG_SETS["default"], *COMMON_ARGS, "--generate-schema-validators", OPTION],
        name="model",
    )
    with _generated_model(output_path, "allof_site_rules", "Rules") as model:
        words = [
            f"{payload}: schema {_word(validator.is_valid(json.loads(payload)))}, "
            f"model {_word(_accepts(model.model_validate_json, payload))}\n"
            for payload in RULE_PAYLOADS
        ]
    assert_output("".join(words), name="verdicts")


def _accepts(read: Callable[[str], object], payload: str) -> bool:
    try:
        read(payload)
    except (pydantic.ValidationError, msgspec.ValidationError):
        return False
    return True


def _word(accepted: bool) -> str:
    return "accepts" if accepted else "rejects"


@pytest.mark.parametrize(
    ("pair", "arg_set"),
    [
        ("values", "default"),
        ("values", "preset"),
        ("references", "default"),
        ("references", "preset"),
        ("references", "msgspec"),
        ("keys", "default"),
        ("keys", "preset"),
        ("held", "default"),
        ("held", "preset"),
        ("held", "msgspec"),
        ("api", "default"),
        ("api", "preset"),
    ],
)
def test_allof_site_is_the_schema_written_without_allof(tmp_path: Path, pair: str, arg_set: str) -> None:
    """Type each form at each position as the same schema written without allOf.

    ``allof/`` and ``plain/`` hold the same forms, each at a named schema, a property, an array item, a map value
    and a union member, so the two runs are one output (``model``). ``values`` has value members: a string with a
    pattern and lengths, a bounded integer with a default, a format in one member, enums narrowed to two values and
    to one (the ``title`` beside ``Grade`` is the case of #7825 where the const was lost), a number or null, a
    deprecated const and a ``type`` list with null: beside lengths (``Memo``), beside enums that list null
    (``Mood``) and that do not (``Tie``), and beside a ``$ref`` that takes no null (``Tone``, ``Surname``).
    ``Finish`` and ``Rank`` refuse the null of the ``type`` in one member where the property is required, as their
    ``enum`` does not list it, and ``Urgency`` keeps the names of the values left of an ``enum`` with
    ``x-enum-varnames``. ``Mode`` and ``Step`` have the ``const`` of their one member beside an annotation (#8379).
    ``references`` has one ``$ref`` to an enum, a union and a string beside a description, the same enum narrowed by
    a one-value ``enum`` and by a ``const``, with and without a ``$comment`` or an ``x-`` key on the allOf, a
    ``$ref`` beside ``deprecated`` or ``examples`` in the one member of a described allOf (``Alias``), and a
    ``$ref`` to a string and to base64 text beside a length. From ``Shade`` on, what stands beside the ``$ref`` adds
    nothing to it (its ``type``, its values in another order, a ``format`` or length every value has), so it stays
    the reference. ``Codes`` has the item length that a member writes beside its ``$ref`` to an array, ``Phrase``
    the ``minItems`` beside an allOf of such a ``$ref``, and ``Trim`` an ``enum`` without the null of the string it
    narrows. ``keys`` writes such forms as ``propertyNames``. ``held`` has a ``$ref`` to a JSON type that holds itself
    beside a description; msgspec cannot decode the type alias of such a type, with or without an allOf. ``api`` has
    the OpenAPI 3.0 forms: a ``$ref`` beside ``nullable`` on the allOf and in a member, with and without the ``type``,
    a ``format`` beside an allOf of a ``$ref`` and a length (#8366), and such an allOf beside ``nullable: false``,
    which refuses null where the property is optional (``Pin``). The two options of ``PAIR_ARGS`` read the
    ``nullable`` of an item written without allOf, which a site needs no option for.
    """
    data, file_name, input_file_type = PAIRS[pair]
    for form in ("allof", "plain"):
        with capture_warnings() as caught:
            run_main_case(
                tmp_path / f"{form}.py",
                data / form / file_name,
                input_file_type,
                [*ARG_SETS[arg_set], *PAIR_ARGS.get(pair, ()), *COMMON_ARGS, OPTION],
                name="model",
            )
        assert_warnings_contain(caught, *PAIR_WARNINGS.get((pair, arg_set), ()))


@pytest.mark.parametrize("arg_set", ["default", "msgspec"])
def test_null_of_a_site_counts_where_a_value_is_required(output_file: Path, arg_set: str) -> None:
    """Admit the null beside an allOf and of one member at a required property, an item and a union member (#8372).

    ``place`` and ``place_or_scores`` require a field of the class of a union, beside which their null stands.
    """
    run_main_case(output_file, API_DATA / "nulls.yaml", "openapi", [*ARG_SETS[arg_set], *COMMON_ARGS, OPTION])


@pytest.mark.parametrize("option_set", OPTION_SETS)
@pytest.mark.parametrize("arg_set", ["default", "preset"])
def test_allof_property_keeps_its_annotations_and_format(output_file: Path, arg_set: str, option_set: str) -> None:
    """Keep the description and example of a member and the format beside the allOf at a property (#8361, #8366).

    ``Item.sequence_id`` has the description and example that the named ``SequenceId`` of the same allOf has.
    ``User.contact`` is the email address that ``plain`` is without allOf. ``nickname``, a ``$ref`` to a string beside
    ``nullable`` only, keeps its released type, and ``rating`` is a number from 0 to 10 or null. ``Stock.size``, an
    allOf of enums beside ``nullable``, takes null where it is required and as an item, and ``tags``, a nullable
    ``$ref`` to an array, has the item class of ``TagList``.
    """
    run_main_case(
        output_file,
        API_DATA / "properties.yaml",
        "openapi",
        [*ARG_SETS[arg_set], *COMMON_ARGS, *OPTION_SETS[option_set]],
    )


@pytest.mark.parametrize("arg_set", ["request-response", "all"])
def test_allof_site_read_only_write_only(tmp_path: Path, arg_set: str) -> None:
    """Split request and response models by the marks of an allOf, as by those of the schema written without allOf.

    The marks are written on the allOf (``serial``, ``accent``), by a member that writes nothing else (``secret``,
    ``paint``) and by one that also writes a length (``id``), of an allOf of values and of a ``$ref``; ``label`` has
    none.
    """
    for form in ("allof", "plain"):
        run_main_case(
            tmp_path / f"{form}.py",
            API_DATA / form / "read_write.yaml",
            "openapi",
            [*ARG_SETS["default"], *COMMON_ARGS, "--read-only-write-only-model-type", arg_set, OPTION],
            name="model",
        )


@pytest.mark.parametrize(
    "option",
    [pytest.param("--keep-allof-member-annotations", id="by-position"), pytest.param(OPTION, id="by-schema")],
)
def test_allof_sites_of_unusual_parts(tmp_path: Path, option: str) -> None:
    """Read the sites whose parts are more than one value with one type.

    ``Owner`` and ``Member`` name models, ``Cost`` its own type, and no text is as short and as long as ``Never`` asks:
    both readings leave these as they are written. By its schema a site keeps the reference that says all of it
    (``Tags``, ``Note``, ``Hue``), the first of two formats (``Moment``), the values of a union that the ``enum`` beside
    it lists (``Either``) and the values left of a narrowed one without the names written for others (``Level``).
    ``Pair`` is the array its schema is without the allOf, and the models of ``note_beside_union`` take the fields of
    the definitions that its members name, one through an alias. ``lines`` is a list of at most three items, whose own
    parts are more combinations than a union may list.
    """
    with capture_warnings() as caught:
        run_main_case(
            tmp_path / "model.py",
            DATA / "kept.json",
            "jsonschema",
            [*ARG_SETS["preset"], *COMMON_ARGS, option],
            name="model",
        )
    assert_warnings_contain(caught, "#/properties/never: no value satisfies every part of this schema")


@pytest.mark.allow_direct_assert("The payload verdicts of the output are compared with the ones of the validator.")
@pytest.mark.parametrize(
    ("file_name", "values", "arg_set", "output_model_type"),
    [
        pytest.param(
            "parts.json", PART_VALUES, "preset", "pydantic_v2.BaseModel", marks=_RUN_BY_PYTHON_314, id="pydantic"
        ),
        pytest.param("parts.json", PART_VALUES, "preset", "msgspec.Struct", marks=_RUN_BY_PYTHON_314, id="msgspec"),
        pytest.param("children.json", CHILD_VALUES, "default", "pydantic_v2.BaseModel", id="children-default"),
        pytest.param(
            "children.json",
            CHILD_VALUES,
            "preset",
            "pydantic_v2.BaseModel",
            marks=_RUN_BY_PYTHON_314,
            id="children-preset",
        ),
        pytest.param("declared.json", DECLARED_VALUES, "default", "pydantic_v2.BaseModel", id="declared-default"),
        pytest.param(
            "declared.json",
            DECLARED_VALUES,
            "preset",
            "pydantic_v2.BaseModel",
            marks=_RUN_BY_PYTHON_314,
            id="declared-preset",
        ),
        pytest.param(
            "declared.json",
            DECLARED_VALUES,
            "preset",
            "msgspec.Struct",
            marks=_RUN_BY_PYTHON_314,
            id="declared-msgspec",
        ),
        pytest.param("required.json", REQUIRED_VALUES, "default", "pydantic_v2.BaseModel", id="required-default"),
        pytest.param(
            "required.json",
            REQUIRED_VALUES,
            "preset",
            "pydantic_v2.BaseModel",
            marks=_RUN_BY_PYTHON_314,
            id="required-preset",
        ),
        pytest.param("tagged.json", TAGGED_VALUES, "default", "pydantic_v2.BaseModel", id="tagged-default"),
        pytest.param(
            "tagged.json",
            TAGGED_VALUES,
            "preset",
            "pydantic_v2.BaseModel",
            marks=_RUN_BY_PYTHON_314,
            id="tagged-preset",
        ),
        pytest.param("tagged.json", TAGGED_VALUES, "collapse", "pydantic_v2.BaseModel", id="tagged-collapse"),
        pytest.param("tag_values.json", TAG_VALUES, "default", "pydantic_v2.BaseModel", id="tag-values-default"),
        pytest.param(
            "tag_values.json",
            TAG_VALUES,
            "preset",
            "pydantic_v2.BaseModel",
            marks=_RUN_BY_PYTHON_314,
            id="tag-values-preset",
        ),
        pytest.param("tag_values.json", TAG_VALUES, "collapse", "pydantic_v2.BaseModel", id="tag-values-collapse"),
        pytest.param("tag_values.json", TAG_VALUES, "members", "pydantic_v2.BaseModel", id="tag-values-members"),
        pytest.param(
            "inherited_tags.json", INHERITED_TAG_VALUES, "default", "pydantic_v2.BaseModel", id="inherited-tags-default"
        ),
        pytest.param(
            "inherited_tags.json",
            INHERITED_TAG_VALUES,
            "collapse",
            "pydantic_v2.BaseModel",
            id="inherited-tags-collapse",
        ),
        pytest.param("reused_tags.json", REUSED_TAG_VALUES, "reuse", "pydantic_v2.BaseModel", id="reused-tags-default"),
        pytest.param(
            "reused_tags.json",
            REUSED_TAG_VALUES,
            "reuse-preset",
            "pydantic_v2.BaseModel",
            marks=_RUN_BY_PYTHON_314,
            id="reused-tags-preset",
        ),
        pytest.param("tagged.json", TAGGED_VALUES, "default", "msgspec.Struct", id="tagged-msgspec"),
        pytest.param(
            "tagged.json",
            TAGGED_VALUES,
            "preset",
            "msgspec.Struct",
            marks=_RUN_BY_PYTHON_314,
            id="tagged-msgspec-preset",
        ),
    ],
)
def test_site_admits_what_its_parts_admit(
    tmp_path: Path, file_name: str, values: dict[str, tuple[object, ...]], arg_set: str, output_model_type: str
) -> None:
    """Accept the values that every part of a site admits, and no other.

    The parts are allOf members, a ``$ref``, a union and the keywords beside them, over enums, constants, bounds,
    patterns, null, items, maps with counts, an array that holds itself and models. ``Home`` is a subclass of ``Place``
    through two more definitions, and ``Named`` the union it refers to. ``true_or_one`` tries no ``false``: msgspec has
    no literal of a boolean, so it reads a ``bool`` there. The subclasses of ``children.json`` narrow a
    union, a tagged union, an enum, an array, a map and a null of their parents, and require more of them. In
    ``declared.json`` two parts of one definition (#7818) and three generations (#8128) declare one property, and a map
    with property counts is the member of a union (#7346). The names that ``required.json`` requires beside a
    union are those of its classes, also of a union that it holds (``nested``) or that holds itself (``tree``) and
    where a subclass requires them (``marked``), and its other members stay. No part of ``link`` declares ``accessed``.
    The classes of a union with a ``discriminator`` keep their tags in ``tagged.json``. In ``tag_values.json`` each tag
    is an ``enum`` of several values: of the class, by a ``$ref``, of an allOf member of the class and in an allOf of
    the property, all without a ``mapping``, and integers that a ``mapping`` names (``versioned``). The classes of
    ``inherited_tags.json`` inherit one ``enum`` of all the tags, of which each ``mapping`` names two: the third class
    of ``events`` keeps the tag that is left. msgspec tags a Struct with one value, so it decodes no such union. With
    ``--reuse-model`` the classes of the second and third site of ``reused_tags.json`` are empty subclasses of the
    first ones, and take the tag of the same ``mapping``.
    """
    schema = json.loads((DATA / file_name).read_text(encoding="utf-8"))
    validator = validator_for(schema)(schema)
    output_path = tmp_path / "parts.py"
    run_main_case(
        output_path,
        DATA / file_name,
        "jsonschema",
        [*TAGGED_ARG_SETS[arg_set], *COMMON_ARGS, "--output-model-type", output_model_type, OPTION],
        name="model",
    )
    with _generated_model(output_path, "allof_site_parts", schema["title"]) as model:
        read = (
            msgspec.json.Decoder(model).decode if output_model_type == "msgspec.Struct" else model.model_validate_json
        )
        wrong = [
            payload
            for name, tried in values.items()
            for payload in (json.dumps({name: value}) for value in tried)
            if _accepts(read, payload) != validator.is_valid(json.loads(payload))
        ]
    assert not wrong


@pytest.mark.parametrize("arg_set", ["default", "preset", "collapse"])
@pytest.mark.parametrize("output_model_type", ["dataclasses.dataclass", "typing.TypedDict"])
def test_tagged_union_with_required_names_is_written_everywhere(
    output_file: Path, output_model_type: str, arg_set: str
) -> None:
    """Write the classes of a tagged union with the names that a property, item, map value or definition requires.

    A root model of such a union is written in place with ``--collapse-root-models``, which reads its tag again.
    """
    run_main_case(
        output_file,
        DATA / "tagged.json",
        "jsonschema",
        [*TAGGED_ARG_SETS[arg_set], *COMMON_ARGS, "--output-model-type", output_model_type, OPTION],
    )


def test_sites_that_keep_their_form(tmp_path: Path) -> None:
    """Leave a site that does not read as one plain schema as the options before this one read it.

    Draft 7 reads no keyword beside a ``$ref``, eight unions of two make more combinations than a union may list, a
    ``$ref`` that ``--external-ref-mapping`` maps names a class of another package, and the items of ``nested_rows``
    hold themselves. ``Source`` is an object without fields that requires one of two names, and no class can require
    them. The items of ``ClosedRows`` have no other names than their own, so they do not take the ``note`` of
    ``closed_rows``.
    """
    for run, option in (("by-position", "--keep-allof-member-annotations"), ("by-schema", OPTION)):
        run_main_case(
            tmp_path / f"{run}.py",
            DATA / "kept_forms.json",
            "jsonschema",
            [*ARG_SETS["default"], *COMMON_ARGS, "--external-ref-mapping", "shared.json=shared.models", option],
            name="model",
            skip_code_validation=True,
        )


@pytest.mark.parametrize(
    ("path", "arg_set", "reported"),
    [
        pytest.param(DATA / "definitions.json", "default", (), id="pattern-default"),
        pytest.param(
            DATA / "definitions.json", "msgspec", ("cannot decode the type alias FilledOpen",), id="pattern-msgspec"
        ),
        pytest.param(DATA / "turns.json", "default", (), id="turns-default"),
        pytest.param(ROOT_REF_SELF, "default", (), id="root-default"),
        pytest.param(ROOT_REF_SELF, "msgspec", (), id="root-msgspec"),
    ],
)
def test_sites_of_definitions_that_hold_themselves(
    output_file: Path, path: Path, arg_set: str, reported: tuple[str, ...]
) -> None:
    """Read no further than the first turn of a definition that holds itself.

    ``Open`` holds itself at a pattern, a document that is a ``$ref`` to itself keeps its other keywords, and a site of
    ``Row`` and ``Column``, which hold each other, keeps its form.
    """
    with capture_warnings() as caught:
        run_main_case(output_file, path, "jsonschema", [*ARG_SETS[arg_set], *COMMON_ARGS, OPTION])
    assert_warnings_contain(caught, *reported)


def test_allof_site_names_what_no_type_checks(tmp_path: Path) -> None:
    """Name every keyword of a site that its type does not check, and no other site.

    Of two patterns that no expression joins the first one is checked, also where two ``$ref``s write them (#7878); the
    one beside a ``$ref`` and the one of a subclass stay instead of the one they narrow. No type checks that a map has
    a key.
    """
    with capture_warnings() as caught:
        run_main_case(
            tmp_path / "model.py",
            DATA / "unchecked.json",
            "jsonschema",
            [*ARG_SETS["preset"], *COMMON_ARGS, OPTION],
            name="model",
        )
    named = [str(warning.message).split("unchecked.json#", 1)[-1] for warning in caught]
    assert_output("".join(f"{line}\n" for line in sorted({*named})), name="warnings")


@pytest.mark.parametrize("output_model_type", ["dataclasses.dataclass", "typing.TypedDict", "msgspec.Struct"])
def test_allof_bound_beside_an_array_adds_no_item_class(tmp_path: Path, output_model_type: str) -> None:
    """Keep the item class of a ``$ref`` to an array beside a bound.

    ``Team`` adds a ``maxItems`` to ``People``, an array of inline objects, and ``Palette`` a ``uniqueItems`` to
    ``Colors``, one of enums. A dataclass and a TypedDict do not check them, and msgspec writes the bound beside the
    referenced array. Typing either as a value of its own would write the item class again at every position, so the
    option leaves them to their position, as the options it implies do (``model``).
    """
    for run, option in (("implied", "--keep-allof-member-annotations"), ("by-schema", OPTION)):
        run_main_case(
            tmp_path / f"{run}.py",
            DATA / "bounds.json",
            "jsonschema",
            [*ARG_SETS["preset"], *COMMON_ARGS, "--output-model-type", output_model_type, option],
            name="model",
        )


@pytest.mark.allow_direct_assert("The payload verdicts of the output are compared with the ones of the validator.")
def test_references_of_two_documents_are_told_apart(tmp_path: Path) -> None:
    """Read ``#/$defs/Item`` as the definition of the document that names it.

    The arrays ``texts.json`` and ``numbers.json`` write the same words, and so do the classes of the two boxes, but
    the ``Item`` of one is a string and that of the other an integer. ``either`` admits both arrays, and ``both`` is a
    class of the two boxes, as any allOf of two classes (``model``).
    """
    folder = DATA / "documents"
    contents = {path.name: json.loads(path.read_text(encoding="utf-8")) for path in folder.iterdir()}
    schema = contents["schema.json"]
    registry = Registry().with_contents(contents.items())
    validator = validator_for(schema)(schema, registry=registry)
    run_main_case(
        tmp_path / "shelf.py",
        folder / "schema.json",
        "jsonschema",
        [*ARG_SETS["default"], *COMMON_ARGS, OPTION],
        name="model",
    )
    values = [{"either": either} for either in (["a"], [1], ["a", 1], ["a", "b", "c"], [])]
    with _generated_model(tmp_path / "shelf.py", "allof_site_documents", "Shelf") as model:
        wrong = [
            value
            for value in values
            if _accepts(model.model_validate_json, json.dumps(value)) != validator.is_valid(value)
        ]
    assert not wrong


@pytest.mark.parametrize("merge_mode", ["all", "constraints"])
def test_override_takes_the_annotations_its_merge_mode_inherits(output_file: Path, merge_mode: str) -> None:
    """Leave the ``default`` and the ``examples`` of a parent to it under ``--allof-merge-mode constraints``."""
    run_main_case(
        output_file,
        DATA / "overrides.json",
        "jsonschema",
        [*ARG_SETS["default"], *COMMON_ARGS, OPTION, "--allof-merge-mode", merge_mode],
    )


@pytest.mark.parametrize("arg_set", ["default", "msgspec"])
def test_unknown_keyword_beside_a_reference_is_an_annotation(tmp_path: Path, arg_set: str) -> None:
    """Keep the name of a ``$ref`` beside a keyword that the parser does not know.

    Editors and other tools write such keywords (``markdownDescription``, ``tsType``, ``$dynamic``). They say nothing
    about the value, so the option types ``Task`` as the options it implies do (``model``).
    """
    for run, option in (("implied", "--keep-allof-member-annotations"), ("by-schema", OPTION)):
        run_main_case(
            tmp_path / f"{run}.py",
            DATA / "unknown_keys.json",
            "jsonschema",
            [*ARG_SETS[arg_set], *COMMON_ARGS, option],
            name="model",
        )


def _nested_unions(depth: int) -> dict[str, object]:
    """Return two unions per level, each of both unions of the level below, over an array of the top one."""
    below = {
        f"{side}{level}": {"anyOf": [{"$ref": f"#/$defs/{other}{level - 1}"} for other in ("Left", "Right")]}
        for level in range(1, depth)
        for side in ("Left", "Right")
    }
    items = {"type": "array", "items": {"$ref": f"#/$defs/Left{depth - 1}"}}
    top = {"allOf": [{"$ref": f"#/$defs/Left{depth - 1}"}], "description": "A value."}
    return {"properties": {"top": top}, "$defs": {"Left0": items, "Right0": {"type": "integer"}, **below}}


def _expressions(classes: int) -> dict[str, object]:
    """Return a union of node classes, each of which holds the union four times beside a description."""
    child = {"allOf": [{"$ref": "#/$defs/Expression"}], "description": "A child."}
    nodes = {
        f"Node{number}": {
            "type": "object",
            "properties": {"kind": {"const": f"node{number}"}, **dict.fromkeys(("a", "b", "c", "d"), child)},
            "required": ["kind"],
        }
        for number in range(classes)
    }
    union = {"anyOf": [{"$ref": f"#/$defs/{name}"} for name in nodes]}
    return {"properties": {"body": {"$ref": "#/$defs/Expression"}}, "$defs": {"Expression": union, **nodes}}


@pytest.mark.timeout(60)
@pytest.mark.parametrize(
    "schema", [pytest.param(_nested_unions(40), id="nested-unions"), pytest.param(_expressions(30), id="expressions")]
)
def test_definition_that_holds_itself_is_read_once(tmp_path: Path, schema: dict[str, object]) -> None:
    """Read each definition once, however many references lead to it.

    A union of two unions at each of 40 levels has 2 ** 40 ways down to the array that holds the first one.
    """
    source = tmp_path / "schema.json"
    dialect = "https://json-schema.org/draft/2020-12/schema"
    source.write_text(json.dumps({"$schema": dialect, "title": "Root", "type": "object", **schema}), encoding="utf-8")
    run_main_case(tmp_path / "model.py", source, "jsonschema", [*ARG_SETS["default"], *COMMON_ARGS, OPTION])
