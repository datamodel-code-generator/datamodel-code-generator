"""Read an allOf by its schema wherever it is written, opt-in."""

from __future__ import annotations

import json
from contextlib import nullcontext
from functools import partial
from itertools import chain, starmap
from typing import TYPE_CHECKING

import pydantic
import pytest
from jsonschema.validators import validator_for

from tests.conftest import assert_output
from tests.main.conftest import JSON_SCHEMA_DATA_PATH, OPEN_API_DATA_PATH, _generated_model, run_main_case

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping
    from pathlib import Path

    from datamodel_code_generator.format import InputFileTypeLiteral

DATA = JSON_SCHEMA_DATA_PATH / "allof_site_forms"
API_DATA = OPEN_API_DATA_PATH / "allof_site_forms"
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
    "conditions": (DATA, "conditions.json", "jsonschema"),
    "letters": (DATA, "letters.json", "jsonschema"),
    "api": (API_DATA, "api.yaml", "openapi"),
}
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
ADDED_KEYWORDS: dict[str, dict[str, tuple[object, object]]] = {
    "conditions": {
        "labels": (["main", "a"], ["main", "a", "b", "c"]),
        "topics": (["main", "a"], ["main", "a", "b", "c"]),
        "themes": (["main", "a"], ["main", "a", "b", "c"]),
        "ranks": (["a", "b"], ["a"]),
        "user": ("anna", "annabel"),
        "zone": ("Main", "Mainland"),
        "handle": ("abc", "ab"),
    },
    "unions": {
        "address": ("abc", "ab"),
        "limit": (10, 9),
        "extent": ("long", "longer"),
        "remark": ("long", "longer"),
        "word": ("abc", 7),
        "contact": ("abc", []),
    },
    "references": {
        "owner": ({"name": "a"}, "ab"),
        "keeper": ({"name": "a", "level": 1}, "ab"),
    },
    "maps": {
        "marked": ({"a": "x"}, {}),
        "short": ({"a": "x"}, {"a": "x", "b": "y"}),
        "keyed": ({"ab": "x"}, {"b": "x"}),
        "coded": ({"a": "abc"}, {"a": "abcd"}),
        "listed": ({"a": "x"}, {"a": 1}),
        "widened": ({"a": "abc"}, {"a": None}),
    },
    "objects": {
        "limits": ({"cpu": 1}, {"cpu": "x"}),
        "quota": ({"cpu": 1}, {"cpu": "x"}),
        "options": ({"cpu": 1}, {}),
        "totals": ({"cpu": 1}, {}),
        "matched": ({"cpu": 1}, {"cpu": "x"}),
        "stored": ({"cpu": 1}, {}),
    },
    "counts": {
        "tagged": ({"a": "x"}, {}),
        "ranged": ({"a": "x"}, {}),
        "bounded": ({"a": "x"}, {}),
        "filled": ({"a": "x"}, {}),
    },
}
BESIDE = ("unions", "maps", "objects")
"""The rules whose allOf sites stand in ``beside/``."""
RULE_PAYLOADS = (
    '{"route": {"kind": "y", "b": "1"}}',
    '{"route": {"kind": "x", "a": "1"}}',
    '{"route": {"kind": "x"}}',
    '{"marks": ["x", "y", "y"]}',
    '{"marks": ["y", "y"]}',
)
NULLABLE_FORMS: dict[str, object] = {
    "count": 1,
    "word": "ab",
    "shade": "red",
    "size": "small",
    "reply": "ab",
    "tags": ["a"],
    "labels": {"a": "b"},
    "notes": {"a": "b"},
    "owner": {"name": "a"},
    "title": "ab",
    "extension": 1,
    "code": "ab",
    "handle": "ab",
    "roster": ["a"],
    "button": 1,
}
TYPED_NULL_FORMS: dict[str, object] = {
    f"{form}_{order}": NULLABLE_FORMS[form]
    for form in ("count", "word", "shade", "tags", "labels", "owner")
    for order in ("last", "first", "every")
}


@pytest.mark.cli_doc(
    options=[OPTION],
    option_description="""Read an allOf by its schema wherever it is written, not by the rules of its position.

The type of an allOf otherwise depends on where it stands. The allOf that adds a `maxLength` to a described string
keeps the description at a named schema and loses it at a property; an array item or a map value gets a wrapper class;
a named allOf of `enum` or `const` members is a model without fields, which rejects every value; a `format` beside the
allOf of a property is dropped. With this option a named schema, a property, an array item, a map value and a union
member read the same allOf the same way:

- An allOf of values is one value, typed as the same keywords written without allOf: the constraints of its members
  are intersected, `enum` and `const` are narrowed to the values every member admits, the one `format` is kept, and the
  description and examples of the members are kept where the allOf writes none. It takes null where the schema does: a
  `nullable` beside an allOf of enums makes the enum nullable, a `type` list with null beside a `$ref` that refuses null
  does not. The `nullable` of a member without a `type` counts as one beside the allOf, wherever the member stands.
- A pattern is written as in the schema without allOf, also one that needs Python's `re`, such as a look-ahead. Of
  patterns that no single regular expression checks together the first is kept, with a warning. The type of a `format`
  beside it is that of the schema without allOf too: with the presets a `$ref` to a `format: uri` beside a look-ahead is
  a string with that pattern.
- The bounds, `type`, `propertyNames` and `additionalProperties` beside the allOf are read as one more member of it. A
  `minLength` beside an allOf of a `$ref` to a union bounds the string branch of the union, and a `minProperties` beside
  one of a `$ref` to a map bounds that map. A branch that is a `$ref` to a model stays that model, and a union that is
  `nullable` keeps its null. A bound is not read this way beside a union with an `enum` or `const` branch or a model
  written in the branch, nor beside a `format`: the site keeps its type.
- An allOf of maps and open objects (`type: object` without properties) is one map: a `$ref` to an open object and a
  member that writes `additionalProperties` are the map of these values, and a `$ref` to a map beside one to an open
  object is the reference to that map. A member that is an allOf of maps itself is not read. A union does not check
  the number of keys that stands beside the allOf, as in the schema written without it, but one that a member writes.
- A `contains`, `not`, `if`, `then` or `else` does not keep the keywords beside it from being read. The types do not
  check these five; with `--generate-schema-validators`, whose validators read them, such an allOf keeps its type.
- An allOf that adds nothing to its one `$ref` to an enum, a union or a value is that reference. Annotations, the `type`
  of the target and values the target has add nothing; a `nullable` beside an enum or a union makes it nullable.
- An allOf that needs a model is still a model, and one of a single `$ref` to an object is a subclass at a named schema
  and the referenced class elsewhere. An allOf that cannot be written as one value also keeps its type: where no value
  satisfies every member, a member lists the schemas of tuple items, two members write a `contains`, `not` or `if`, an
  `enum` or `const` lists arrays beside an array, the `items` beside the `$ref` of a member do not combine with those of
  the array it names, or `nullable` stands beside one `$ref` to a value or an array. A bound beside a `$ref` to an array
  keeps the type too where the output does not check it (a standard library dataclass, a TypedDict) or writes it beside
  the reference (msgspec, type aliases).

A wrapper class that only held such a value is no longer written, and its description goes with it where an array item,
a map value or a union member has no place for one. The class of a named schema can go too: a named allOf of an open
object and `additionalProperties` was a model and is now a `dict` where it is used, so its name can no longer be
imported. A referenced enum that the allOf narrows becomes an enum of its own, and a named `$ref` to a union is no
longer distributed over the branches of the union. A length beside a `format` whose type takes no length is dropped, as
it is without allOf.

The option turns on `--keep-allof-member-annotations`, `--intersect-allof-keywords`,
`--use-site-models-for-constrained-refs`, `--distribute-allof-over-unions`, `--intersect-merged-allof-members`,
`--read-allof-parents-as-their-models` and `--read-one-member-combinators-as-their-member`, also where one of them is
turned off. Without it the output is unchanged, as in 0.115.0.""",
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
    assert_output(_verdicts(tmp_path, DATA / "positions.json", "Order", PAYLOADS), name="verdicts")


@pytest.mark.parametrize("rule", ADDED_KEYWORDS)
def test_allof_adds_its_keywords_at_every_position(tmp_path: Path, rule: str) -> None:
    """Check what an allOf adds to its ``$ref`` at a named schema, a property, an item, a map value and a union member.

    Each form of ``ADDED_KEYWORDS`` gets one value the schema admits and one it refuses for the added keyword.
    ``conditions`` has a ``$ref`` to an array with a ``contains``, to a string with a ``not`` or an ``if``, or to a
    union with such a branch (#8371), ``unions`` a bound or a ``type`` beside an allOf of a ``$ref`` to a union (#8385),
    ``maps`` a count, key names or a tighter value beside one to a map (#8386) and ``objects`` an open object beside
    what types it as a map (#8387). The count of a map in a union is not checked, as in the schema written without
    allOf, but in ``counts``: there a member or the ``$ref`` has it, and a union checks it too. The forms of
    ``references`` have a ``minLength`` beside a union of a model and a string, which the released item applies to the
    model too.
    """
    payloads = [
        json.dumps(payload)
        for form, values in ADDED_KEYWORDS[rule].items()
        for value in values
        for payload in _places(form, value)
    ]
    assert_output(
        _verdicts(
            tmp_path, DATA / ("beside" if rule in BESIDE else "allof") / f"{rule}.json", rule.capitalize(), payloads
        ),
        name="verdicts",
    )


@pytest.mark.parametrize("arg_set", ["default", "preset"])
@pytest.mark.parametrize("rule", BESIDE)
def test_keywords_beside_an_allof_are_a_member_of_it(tmp_path: Path, rule: str, arg_set: str) -> None:
    """Type the keywords beside an allOf as the same schema written without it, at every position (#8385, #8386, #8387).

    ``plain/`` has the keywords of ``beside/`` in the map or in the branches of the union that admit them, so the two
    runs are one output (``model``). ``Contact`` repeats the types of the union its ``$ref`` names, so it stays that
    reference. ``Widened`` admits a null value that the map its ``$ref`` names refuses, so it has the values of
    that map. ``Listed`` and ``Stored`` are a ``$ref`` beside one to an open object, which adds nothing, so they are
    that ``$ref``.
    """
    for form in ("beside", "plain"):
        run_main_case(
            tmp_path / f"{form}.py",
            DATA / form / f"{rule}.json",
            "jsonschema",
            [*ARG_SETS[arg_set], *COMMON_ARGS, OPTION],
            name="model",
        )


def test_allof_of_a_nullable_union_takes_null(tmp_path: Path) -> None:
    """Keep the null of the union that an allOf bounds, at a named schema, a property and an item (#8385).

    ``line`` says ``nullable: false`` and ``minutes`` has a nullable member beside a ``$ref`` that refuses null, so
    neither takes null.
    """
    source = API_DATA / "nullable.yaml"
    called = {"contact": 7, "named": 7, "contacts": []}
    payloads = (
        {"contact": None, "named": None, "contacts": [None]},
        {"contact": "abc", "named": 7, "contacts": ["abc", 7]},
        {"contact": "abcdef", "named": 7, "contacts": []},
        {"contact": 7, "named": 7, "contacts": ["abcdef"]},
        called | {"line": "abc", "minutes": [{"may": 1}]},
        called | {"line": "abcdef"},
        called | {"line": None},
        called | {"minutes": [{"may": "x"}]},
        called | {"minutes": [None]},
    )
    output_path = tmp_path / "model.py"
    run_main_case(output_path, source, "openapi", [*ARG_SETS["preset"], *COMMON_ARGS, OPTION], name="model")
    with _generated_model(output_path, "allof_site_forms_nullable_union", "Caller") as model:
        verdicts = [f"{json.dumps(order)}: {_word(_accepts(model, json.dumps(order)))}\n" for order in payloads]
    assert_output("".join(verdicts), name="verdicts")


@pytest.mark.parametrize("arg_set", ARG_SETS)
def test_null_of_an_allof_member_is_that_of_the_allof(tmp_path: Path, arg_set: str) -> None:
    """Read the ``nullable`` of a member without a ``type`` as that of the allOf, in every order and position (#8372).

    ``beside/`` writes the ``nullable`` beside the allOf, ``last/`` and ``first/`` in its last and its first member,
    alone or beside a length, a count or a description, so the three runs are one output (``model``). ``title`` has it
    in the allOf its ``$ref`` names and ``extension`` in the union. The null of a member with a ``type`` is its own:
    ``code`` refuses null, as its ``$ref`` does, and ``handle`` takes it from its ``$ref`` that takes it too. ``roster``
    writes its own ``type`` with the ``nullable``, and ``button`` refuses null with ``nullable: false`` beside the
    allOf, whatever its members say.
    """
    for order in ("beside", "last", "first"):
        run_main_case(
            tmp_path / f"{order}.py",
            API_DATA / order / "nulls.yaml",
            "openapi",
            [*ARG_SETS[arg_set], *COMMON_ARGS, OPTION],
            name="model",
        )


def test_allof_member_null_payloads(tmp_path: Path) -> None:
    """Take the null of the first member everywhere, but for ``code``, ``button`` and the enum ``size_by_key`` (#8372).

    A map takes no null for an inline enum that does not list it, as without allOf.
    """
    verdicts = []
    for name, options in OPTION_SETS.items():
        output_path = tmp_path / f"{name}.py"
        arguments = [*ARG_SETS["preset"], *COMMON_ARGS, *options]
        run_main_case(output_path, API_DATA / "first" / "nulls.yaml", "openapi", arguments, name=name)
        with _generated_model(output_path, f"allof_member_null_{name.replace('-', '_')}", "Record") as model:
            verdicts.append(_null_verdicts(name, partial(_accepts, model), NULLABLE_FORMS))
    assert_output("".join(verdicts), name="verdicts")


def test_allof_typed_null_payloads(tmp_path: Path) -> None:
    """Take the null of a ``type`` list only where every typed member lists it, in both orders (#8372).

    The ``$ref`` of ``every`` takes null and that of ``first`` and ``last`` does not.
    """
    source = DATA / "typed_nulls.json"
    schema = json.loads(source.read_text(encoding="utf-8"))
    validator = validator_for(schema)(schema)
    verdicts = [_null_verdicts("schema", lambda payload: validator.is_valid(json.loads(payload)), TYPED_NULL_FORMS)]
    for name, options in OPTION_SETS.items():
        output_path = tmp_path / f"{name}.py"
        run_main_case(output_path, source, "jsonschema", [*ARG_SETS["preset"], *COMMON_ARGS, *options], name=name)
        with _generated_model(output_path, f"allof_typed_null_{name.replace('-', '_')}", "Record") as model:
            verdicts.append(_null_verdicts(name, partial(_accepts, model), TYPED_NULL_FORMS))
    assert_output("".join(verdicts), name="verdicts")


def _places(form: str, value: object) -> list[dict[str, object]]:
    """Return ``value`` at a named schema, a property, an item, a map value and a union member of ``form``."""
    return [
        {f"{form}_named": value},
        {form: value},
        {f"{form}_items": [value]},
        {f"{form}_by_key": {"a": value}},
        {f"{form}_or_other": value},
    ]


def _null_verdicts(reader: str, accepts: Callable[[str], bool], values: Mapping[str, object]) -> str:
    """Return the places of each form where ``reader`` accepts null in a document of all ``values``."""
    places = chain.from_iterable(starmap(_places, values.items()))
    document = {key: value for place in places for key, value in place.items()}
    lines = [f"{reader} {_word(accepts(json.dumps(document)))} the values\n"]
    for form in values:
        taken = [*chain.from_iterable(place for place in _places(form, None) if accepts(json.dumps(document | place)))]
        lines.append(f"{reader} accepts null at: {', '.join(taken)}\n" if taken else f"{reader} rejects null: {form}\n")
    return "".join(lines)


def _verdicts(tmp_path: Path, source: Path, model_name: str, payloads: Iterable[str]) -> str:
    """Return whether the schema ``source`` and its model without and with the option accept each payload."""
    schema = json.loads(source.read_text(encoding="utf-8"))
    validator = validator_for(schema)(schema)
    verdicts = {payload: [f"schema {_word(validator.is_valid(json.loads(payload)))}"] for payload in payloads}
    for name, options in (("released", ()), ("by-schema", (OPTION,))):
        output_path = tmp_path / f"{name}.py"
        run_main_case(
            output_path,
            source,
            "jsonschema",
            [*ARG_SETS["default"], *COMMON_ARGS, *options],
            name=name,
        )
        with _generated_model(output_path, f"allof_site_forms_{name.replace('-', '_')}", model_name) as model:
            for payload, words in verdicts.items():
                words.append(f"{name} {_word(_accepts(model, payload))}")
    return "".join(f"{payload}: {', '.join(words)}\n" for payload, words in verdicts.items())


def test_allof_member_rule_is_not_mixed_with_the_rule_beside_it(tmp_path: Path) -> None:
    """Read the ``if`` and ``contains`` beside an allOf without the ``else`` and ``minContains`` of its one member.

    The keywords of one rule say something only together. Where both schemas write the rule, the one beside the allOf is
    kept whole, so no value that the schema admits is refused; the member's own is not checked, as under
    ``--read-one-member-combinators-as-their-member`` (#8379).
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
            f"model {_word(_accepts(model, payload))}\n"
            for payload in RULE_PAYLOADS
        ]
    assert_output("".join(words), name="verdicts")


def _accepts(model: type[pydantic.BaseModel], payload: str) -> bool:
    try:
        model.model_validate_json(payload)
    except pydantic.ValidationError:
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
        ("conditions", "default"),
        ("conditions", "preset"),
        ("letters", "default"),
        ("letters", "preset"),
        ("letters", "msgspec"),
        ("api", "default"),
        ("api", "preset"),
    ],
)
def test_allof_site_is_the_schema_written_without_allof(tmp_path: Path, pair: str, arg_set: str) -> None:
    """Type each form at each position as the same schema written without allOf.

    ``allof/`` and ``plain/`` hold the same forms, each at a named schema, a property, an array item, a map value and a
    union member, so the two runs are one output (``model``). ``values`` has value members: a string with a pattern and
    lengths, a bounded integer with a default, a format in one member, enums narrowed to two values and to one (the
    ``title`` beside ``Grade`` is the case of #7825 where the const was lost), a number or null, a deprecated const and
    a ``type`` list with null: beside lengths (``Memo``), beside enums that list null (``Mood``) and that do not
    (``Tie``), and beside a ``$ref`` that takes no null (``Tone``, ``Surname``). ``Finish`` and ``Rank`` refuse the null
    of the ``type`` in one member where the property is required, as their ``enum`` does not list it, and ``Urgency``
    keeps the names of the values left of an ``enum`` with ``x-enum-varnames``. ``Mode`` and ``Step`` have the ``const``
    of their one member beside an annotation (#8379). ``references`` has one ``$ref`` to an enum, a union and a string
    beside a description, the same enum narrowed by a one-value ``enum`` and by a ``const``, with and without a
    ``$comment`` or an ``x-`` key on the allOf, a ``$ref`` beside ``deprecated`` or ``examples`` in the one member of a
    described allOf (``Alias``), and a ``$ref`` to a string and to base64 text beside a length. From ``Shade`` on, what
    stands beside the ``$ref`` adds nothing to it (its ``type``, its values in another order, a ``format`` or length
    every value has), so it stays the reference. ``Codes`` has the item length that a member writes beside its ``$ref``
    to an array, and ``Trim`` an ``enum`` without the null of the string it narrows. ``Owner`` and ``Keeper`` have a
    length beside a union of a model and a string, which only the string takes. ``keys`` writes such forms as
    ``propertyNames``. ``conditions`` has a bound beside a ``contains``, ``not`` or ``if`` of the target, of the allOf
    or of a member (#8371), and in ``Ranks`` a ``contains`` that counts every item. ``letters`` has a length beside a
    pattern that Python's ``re`` does not read, which msgspec leaves out with a warning (#8370). ``api`` has the OpenAPI
    3.0 forms: a ``$ref`` beside ``nullable`` on the allOf and in a member, with and without the ``type``, a ``format``
    beside an allOf of a ``$ref`` and a length (#8366), and such an allOf beside ``nullable: false``, which refuses null
    where the property is optional (``Pin``).
    """
    data, file_name, input_file_type = PAIRS[pair]
    for form in ("allof", "plain"):
        with (
            pytest.warns(UserWarning, match="is left out: no regex engine of the output compiles it")
            if (pair, arg_set) == ("letters", "msgspec")
            else nullcontext()
        ):
            run_main_case(
                tmp_path / f"{form}.py",
                data / form / file_name,
                input_file_type,
                [*ARG_SETS[arg_set], *COMMON_ARGS, OPTION],
                name="model",
            )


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


def test_allof_sites_that_are_no_single_value_are_kept(tmp_path: Path) -> None:
    """Leave the sites that need a model or have no one value to their position, as the options it implies do.

    No text is as short and as long as ``Never`` asks, ``Pair`` lists the schemas of its items, ``Moment`` has two
    formats, ``Owner`` and ``Member`` are models and ``Either`` has a union member. ``Tags`` and ``Note`` are a ``$ref``
    to an array and to a string beside ``nullable``, ``Hue`` is one to an enum beside ``nullable: false``, and ``Cost``
    names its own type. ``Row`` and ``Unit`` list the arrays a ``$ref`` to an array may be, which a value would type as
    the array or one of them, and ``Mixed`` asks for integers beside a ``$ref`` to an array of strings. ``Level`` names
    three values beside an allOf that leaves two of them, which would take the names of others. The preset sets the
    other options the option implies, so the two runs are one output (``model``); the option also warns that no value
    satisfies ``Never`` where it is a map value.
    """
    for run, option, reported in (
        ("implied", "--keep-allof-member-annotations", "never"),
        ("by-schema", OPTION, "never_by_key/additionalProperties"),
    ):
        with pytest.warns(UserWarning, match=f"kept.json#/properties/{reported}: no value satisfies every part"):
            run_main_case(
                tmp_path / f"{run}.py",
                DATA / "kept.json",
                "jsonschema",
                [*ARG_SETS["preset"], *COMMON_ARGS, option],
                name="model",
            )


def test_allof_keywords_that_leave_the_site_as_it_is(tmp_path: Path) -> None:
    """Leave the allOf whose keywords need a model, add nothing or cannot be one member of it as released.

    ``both`` writes a ``not`` beside that of ``Login``, ``closed`` admits no key of an open object, ``needed`` and
    ``pet`` need a model, ``matched`` types some keys only, ``named`` has properties, ``either`` has an enum in a branch
    and ``typed`` a model that its ``type`` refuses, ``plain`` repeats the ``type`` of its ``$ref`` and ``nullable``
    takes a null that its ``$ref`` refuses. ``tagged`` and ``spelled`` are the map with the count or key names of their
    member already, ``unkeyed`` closes an open object and ``untyped`` admits every value but objects of other sizes. The
    options that the option implies give the same output (``model``).
    """
    for run, option in (("implied", "--keep-allof-member-annotations"), ("by-schema", OPTION)):
        run_main_case(
            tmp_path / f"{run}.py",
            DATA / "kept_keywords.json",
            "jsonschema",
            [*ARG_SETS["preset"], *COMMON_ARGS, option],
            name="model",
        )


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
