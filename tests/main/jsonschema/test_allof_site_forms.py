"""Read an allOf by its schema wherever it is written, opt-in."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pydantic
import pytest
from jsonschema.validators import validator_for

from tests.conftest import assert_output
from tests.main.conftest import JSON_SCHEMA_DATA_PATH, OPEN_API_DATA_PATH, _generated_model, run_main_case

if TYPE_CHECKING:
    from collections.abc import Iterable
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
    },
}
RULE_PAYLOADS = (
    '{"route": {"kind": "y", "b": "1"}}',
    '{"route": {"kind": "x", "a": "1"}}',
    '{"route": {"kind": "x"}}',
    '{"marks": ["x", "y", "y"]}',
    '{"marks": ["y", "y"]}',
)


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
  does not.
- An allOf that adds nothing to its one `$ref` to an enum, a union or a value is that reference. Annotations, the `type`
  of the target and values the target has add nothing; a `nullable` beside an enum or a union makes it nullable.
- An allOf that needs a model is still a model, and one of a single `$ref` to an object is a subclass at a named schema
  and the referenced class elsewhere. An allOf that cannot be written as one value also keeps its type: where no value
  satisfies every member, a pattern does not run alike on every regular expression engine, a member lists the schemas of
  tuple items, an `enum` or `const` lists arrays beside an array, the `items` beside the `$ref` of a member do not
  combine with those of the array it names, or `nullable` stands beside one `$ref` to a value or an array. A bound
  beside a `$ref` to an array keeps the type too where the output does not check it (a standard library dataclass, a
  TypedDict) or writes it beside the reference (msgspec, type aliases).

A wrapper class that only held such a value is no longer written, and its description goes with it where an array item,
a map value or a union member has no place for one. A referenced enum that the allOf narrows becomes an enum of its own,
and a named `$ref` to a union is no longer distributed over the branches of the union. A length beside a `format` whose
type takes no length is dropped, as it is without allOf.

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
    ``conditions`` has a ``$ref`` to an array with a ``contains`` or to a string with a ``not`` or an ``if`` (#8371).
    """
    payloads = [
        json.dumps(payload)
        for form, values in ADDED_KEYWORDS[rule].items()
        for value in values
        for payload in (
            {f"{form}_named": value},
            {form: value},
            {f"{form}_items": [value]},
            {f"{form}_by_key": {"a": value}},
            {f"{form}_or_other": value},
        )
    ]
    assert_output(
        _verdicts(tmp_path, DATA / "allof" / f"{rule}.json", rule.capitalize(), payloads),
        name="verdicts",
    )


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
    to an array, and ``Trim`` an ``enum`` without the null of the string it narrows. ``keys`` writes such forms as
    ``propertyNames``. ``conditions`` has a bound beside a ``contains``, ``not`` or ``if`` of the target, of the allOf
    or of a member (#8371), and in ``Ranks`` a ``contains`` that counts every item. ``api`` has the OpenAPI 3.0 forms: a
    ``$ref`` beside ``nullable`` on the allOf and in a member, with and without the ``type``, a ``format`` beside an
    allOf of a ``$ref`` and a length (#8366), and such an allOf beside ``nullable: false``, which refuses null where the
    property is optional (``Pin``).
    """
    data, file_name, input_file_type = PAIRS[pair]
    for form in ("allof", "plain"):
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

    No text is as short and as long as ``Never`` asks, the pattern of ``Letters`` does not run alike on every regular
    expression engine, ``Pair`` lists the schemas of its items, ``Moment`` has two formats, ``Owner`` and ``Member`` are
    models and ``Either`` has a union member. ``Tags`` and ``Note`` are a ``$ref`` to an array and to a string beside
    ``nullable``, ``Hue`` is one to an enum beside ``nullable: false``, and ``Cost`` names its own type. ``Row`` and
    ``Unit`` list the arrays a ``$ref`` to an array may be, which a value would type as the array or one of them, and
    ``Mixed`` asks for integers beside a ``$ref`` to an array of strings. ``Level`` names three values beside an allOf
    that leaves two of them, which would take the names of others. The preset sets the other options the option implies,
    so the two runs are one output (``model``); the option also warns that no value satisfies ``Never`` where it is a
    map value.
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
