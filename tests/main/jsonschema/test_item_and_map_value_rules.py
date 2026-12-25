"""Give an array item, a tuple member, a union member and a map value the rules of a property, opt-in."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import msgspec
import pydantic
import pytest
from jsonschema import Draft202012Validator, FormatChecker

from tests.capabilities import needs
from tests.conftest import assert_output, capture_warnings
from tests.main.conftest import (
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    _generated_model,
    _model_json_validator,
    run_main_case,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

DATA = JSON_SCHEMA_DATA_PATH / "item_and_map_value_rules"
OPTION = "--keep-constraints-of-items-and-map-values"
OPTION_SETS = {"released": (), "kept": (OPTION,)}
COMMON_ARGS = ("--use-tuple-for-closed-arrays", "--formatters", "builtin", "--disable-timestamp")
KEEPING_ARGS = (
    "--field-constraints",
    "--use-annotated",
    "--use-single-dict-for-object-maps",
    "--enum-field-as-literal",
    "all",
)
ARG_SETS = {
    "default": ("--output-model-type", "pydantic_v2.BaseModel"),
    "pydantic": ("--output-model-type", "pydantic_v2.BaseModel", *KEEPING_ARGS),
    "msgspec": ("--output-model-type", "msgspec.Struct", *KEEPING_ARGS),
    "collapsed": (
        "--output-model-type",
        "pydantic_v2.BaseModel",
        *KEEPING_ARGS,
        "--collapse-root-models",
        "--collapse-constrained-root-models-as-annotated",
        "--enum-field-as-literal",
        "none",
    ),
}
VALIDATOR_ARGS = (*ARG_SETS["pydantic"], "--generate-schema-validators", "--allow-population-by-field-name")
TYPED_VALUES = ("--use-typed-nullable-map-values", "--use-typed-map-values-beside-other-types")
TYPED_MAP_ARGS = (*KEEPING_ARGS, *TYPED_VALUES)
EXTRA_KEY_OUTPUTS = (
    ("pydantic_v2.BaseModel",),
    ("pydantic_v2.BaseModel", "--extra-fields", "ignore"),
    ("pydantic_v2.dataclass",),
    ("msgspec.Struct",),
    ("typing.TypedDict",),
)
VALUES: dict[str, tuple[object, ...]] = {
    "email": ({"to": "a"}, {"to": 1}),
    "emails": ([{"to": "a"}], [{"to": 1}]),
    "sources": ([{"path": "a"}], [{"path": 1}], ["a"], [""]),
    "steps": ([{"run": "a"}], [{"run": 1}], ["ab"], ["a"]),
    "position": (["a", {"line": 1}], ["a", {"line": "b"}]),
    "untyped": ([{"id": "a"}], ["a"], [3]),
    "definitions": ([{"text": "a"}], [{"note": "a"}], [{}]),
    "named_definitions": ([{"text": "a"}], [{"note": 1}], [{"A": 1}]),
    "names_or_contacts": (["ab"], ["a"], [{"name": "a"}], [{"name": 1}], [{"phone": "1"}]),
    "label": ({"a": "b"}, {}, {"a": "b", "c": "d"}, {"A": "b"}),
    "labels": ([{"a": "b"}], [{}], [{"a": "b", "c": "d"}], [{"A": "b"}]),
    "labels_by_name": ({"x": {"a": "b"}}, {"x": {}}, {"x": {"A": "b"}}),
    "untyped_labels": ([{"a": "b"}], [{}]),
    "owners": ([{"team": "a", "lead": "b"}], [{"team": "a"}]),
    "limits": ([{"a": 1}], [None], [{}]),
    "limits_by_name": ({"x": {"a": 1}}, {"x": None}, {"x": {}}),
    "host": ("a.example", "a b"),
    "hosts": (["a.example"], ["a b"]),
    "hosts_by_zone": ({"x": "a.example"}, {"x": "a b"}),
    "host_and_port": (["a.example", 1], ["a b", 1]),
    "host_or_port": ("a.example", 1, "a b"),
    "names_or_maps": (["a"], [""], [{"a": 1}]),
    "maps_or_states": (["on"], ["no"], [{"a": 1}]),
    "hosts_or_contacts": (["a.example"], ["long.example"], ["a b"], [{"name": "a"}]),
    "flags_or_contacts": ([True], [{"name": "a"}], [{"name": 1}]),
    "names_or_rooms": (["a"], [{"floor": 1}]),
    "host_or_address": ("a.example", "192.0.2.1", "a b"),
    "hosts_or_null": (["a.example"], [None], ["a b"]),
    "ids": (["12345678-1234-1234-1234-123456789012"], ["a.example"]),
}
"""Values of each property of ``sites.json``, some that its schema admits and some that it refuses."""
COUNTED_VALUES: dict[str, tuple[object, ...]] = {
    "hosts": ({"primary": "a.example"}, {"other": "a.example"}, {"primary": "a b"}),
    "teams": ({"main": {"lead": "a", "deputy": "b"}}, {"other": {"lead": "a", "deputy": "b"}}, {"main": {"lead": "a"}}),
    "folder": ({"trees": {"root": {}}}, {"trees": {"other": {}}}),
    **{name: VALUES[name] for name in ("owners", "limits", "labels")},
}
"""Values of each property of ``counted_maps.json``."""
EXTRA_KEY_VALUES: dict[str, tuple[object, ...]] = {
    "sources": ([{"path": "a"}], [{"note": "a"}], [{"note": 1}], ["a"], [""]),
    "links": ([{"path": "a"}], [{"path": 1}], [{"note": 1}], [""]),
    "jobs": ([{"test": {"run": "a"}}], [{"test": {}}]),
    "limits": ({"x": "a.example"}, {"x": "a b"}, {}, None),
}
"""Values of each property of ``extra_keys.json``."""
NULLABLE_MAP_VALUES: dict[str, tuple[object, ...]] = {
    "labels": ({"a": "bc"}, {"a": "b"}, {"a": 1}, None),
    "groups": ([{"a": "b"}, None], [{"a": 1}], [{}]),
}
"""Values of each property of ``nullable_maps.json``."""


def _verdict(read: Callable[[str], object], payload: str) -> str:
    try:
        read(payload)
    except (pydantic.ValidationError, msgspec.ValidationError):
        return "rejects"
    except TypeError:
        return "raises TypeError"
    return "accepts"


@pytest.mark.cli_doc(
    options=[OPTION],
    option_description="""Keep the rules of array items and map values that a property of the same schema keeps.

A property writes its rules on its field. An array item, a tuple member, a member of an `anyOf` or `oneOf` and a map
value have no field, so a rule is kept there only where the value gets a type of its own. With this option:

- With `--field-constraints`, an object with `properties` beside a keyword that does not constrain objects, such as
  `minLength` or `maxItems`, is its class there, not a `dict[str, Any]`, and so is the object of a type list or a union.
- With `--field-constraints`, `format: hostname` is checked by the pattern that a property has. The string is then a
  root model, as one with a `pattern` is, unless root models are collapsed. In a union with another string format or an
  enum, a text that the other member admits can be read as that member, such as an `AnyUrl` where it was a `str`.
- A map that is an item or a map value keeps its `minProperties` and `maxProperties` beside `required` and, with
  `--use-single-dict-for-object-maps`, beside `patternProperties` or a null type.

As any other class, it drops the keys that no property names, unless `--extra-fields` or `additionalProperties: true`
keeps them. Such an object keeps its `dict` where the class would check less, refuse a valid value or could not be read:

- If it also has `minProperties`, `maxProperties`, `propertyNames` or `patternProperties`, because no class checks the
  number or the names of its keys. If these are the only keywords beside `properties`, the object is a class with and
  without this option, and they are not checked.
- In a union with a keyword beside it, unless every other member is a string, a number or null without a rule of its
  own, or an object that can be its class too. Pydantic raises `TypeError` where such a keyword meets a class.
- If the `dict` checks the values of the keys that `properties` does not name, as with
  `--use-typed-nullable-map-values`, and the class does not. A msgspec class, a dataclass and a class under
  `--extra-fields ignore` check none. A `TypedDict` checks them if it is closed and they are no objects or arrays.
- If it has the `nullable: true` of OpenAPI 3.0 and `--strict-nullable` is off, because the class would refuse null.
- In a union with another object in msgspec, which cannot decode such a union of classes.

A map that is a member of an `anyOf` or `oneOf` still loses its counts. msgspec checks no rule of a union of several
strings, or of the positions of a `prefixItems` written as a list, that not all of them share. The pattern of a hostname
is such a rule, so the rules of the strings beside it are left out too, with a warning.

The option is on in the presets dated 20261225. Without it the output is unchanged, as in 0.116.0.""",
    input_schema="jsonschema/item_and_map_value_rules/service.json",
    cli_args=[*ARG_SETS["pydantic"], OPTION],
    golden_output="main/jsonschema/item_and_map_value_rules/item_and_map_value_rules[pydantic-kept].py",
    comparison_output="main/jsonschema/item_and_map_value_rules/item_and_map_value_rules[pydantic-released].py",
)
@pytest.mark.parametrize("option_set", OPTION_SETS)
@pytest.mark.parametrize("arg_set", ["pydantic", "msgspec"])
def test_item_and_map_value_rules(output_file: Path, arg_set: str, option_set: str) -> None:
    """Write the class of ``emails`` (#6852), the count of ``labels`` (#8407) and the pattern of ``hosts`` (#8410)."""
    run_main_case(
        output_file, DATA / "service.json", "jsonschema", [*ARG_SETS[arg_set], *COMMON_ARGS, *OPTION_SETS[option_set]]
    )


@pytest.mark.parametrize(
    ("file_name", "values", "args"),
    [
        *(pytest.param("sites.json", VALUES, args, id=arg_set) for arg_set, args in ARG_SETS.items()),
        pytest.param("counted_maps.json", COUNTED_VALUES, VALIDATOR_ARGS, id="schema-validators"),
        pytest.param(
            "nullable_maps.json", NULLABLE_MAP_VALUES, (*ARG_SETS["collapsed"], *TYPED_VALUES), id="nullable-maps"
        ),
        *(
            pytest.param(
                "extra_keys.json",
                EXTRA_KEY_VALUES,
                ("--output-model-type", *args, *TYPED_MAP_ARGS),
                id="-".join(args),
                marks=needs("typed-dict-validation") if "typing.TypedDict" in args else (),
            )
            for args in EXTRA_KEY_OUTPUTS
        ),
    ],
)
def test_item_and_map_value_payloads(
    tmp_path: Path, file_name: str, values: dict[str, tuple[object, ...]], args: tuple[str, ...]
) -> None:
    """Refuse with the option what the rules of an item or map value refuse, and accept what the schema admits.

    ``emails``, ``sources``, ``steps``, ``position`` and ``names_or_contacts`` hold a class with the option and a
    ``dict[str, Any]`` without it (#6852). An object keeps its dict where a class would lose a check or a value:
    ``definitions`` and ``named_definitions``, whose count and keys no class checks, ``hosts_or_contacts``, whose
    length has to stay on the union for the host, ``names_or_rooms`` and ``names_or_contacts`` in msgspec, which decodes
    one object of a union, and the ``sources`` and ``jobs`` of ``extra_keys.json`` where the class does not check the
    keys it does not name. ``untyped``, which admits a string, stays ``Any``. The maps of ``labels``, ``owners`` and
    ``limits`` keep their property counts (#8407), and each host is checked by the pattern of ``host`` (#8410), which
    is not written on the class that ``ids`` names. The length of ``maps_or_states`` and ``flags_or_contacts`` raises
    ``TypeError`` for some of their values with and without the option. With ``--generate-schema-validators`` a map
    checks its ``required`` whatever type its values name, and the class of ``labels`` holds its count without the
    option too. The count of the nullable ``groups`` leaves the values of the other maps their types.
    """
    schema = json.loads((DATA / file_name).read_text(encoding="utf-8"))
    checker = FormatChecker(formats=())
    checker.checks("hostname")(lambda value: not isinstance(value, str) or " " not in value)
    checker.checks("ipv4")(lambda value: not isinstance(value, str) or value.replace(".", "").isdigit())
    validator = Draft202012Validator(schema, format_checker=checker)
    payloads = [json.dumps({name: value}) for name, tried in values.items() for value in tried]
    schema_words = {
        payload: f"schema {'accepts' if validator.is_valid(json.loads(payload)) else 'rejects'}" for payload in payloads
    }
    verdicts = _verdicts_of_outputs(tmp_path, DATA / file_name, "jsonschema", args, schema_words)
    assert_output(verdicts, name="verdicts")


@pytest.mark.parametrize(
    "args",
    [
        pytest.param((), id="nullable-unread"),
        pytest.param(("--strict-nullable", "--keep-null-of-nullable-items"), id="nullable-read"),
    ],
)
def test_nullable_object_items(tmp_path: Path, args: tuple[str, ...]) -> None:
    """Accept the null of a ``nullable`` item: the class writes it where the options read it, else the dict stays."""
    payloads = dict.fromkeys(map(json.dumps, ({"emails": [None]}, {"emails": [{"to": 1}]})), "")
    verdicts = _verdicts_of_outputs(
        tmp_path,
        OPEN_API_DATA_PATH / "nullable_object_items.yaml",
        "openapi",
        ("--output-model-type", "pydantic_v2.BaseModel", "--field-constraints", *args),
        payloads,
    )
    assert_output(verdicts, name="verdicts")


def _verdicts_of_outputs(
    tmp_path: Path, input_path: Path, input_type: str, args: tuple[str, ...], payloads: dict[str, str]
) -> str:
    """Return what the outputs without and with the option do with each payload, after its words, and their warnings."""
    verdicts = {payload: [words] if words else [] for payload, words in payloads.items()}
    warned: list[str] = []
    for name, options in OPTION_SETS.items():
        output_path = tmp_path / f"{name}.py"
        with capture_warnings() as recorded:
            run_main_case(output_path, input_path, input_type, [*args, *COMMON_ARGS, *options], name=name)
        messages = [str(warning.message) for warning in recorded]
        warned += (f"{name} warns: {message}\n" for message in messages if "without this constraint" in message)
        with _generated_model(output_path, f"item_and_map_value_rules_{name}", "Service") as model:
            is_struct = isinstance(model, type) and issubclass(model, msgspec.Struct)
            read = msgspec.json.Decoder(model).decode if is_struct else _model_json_validator(model)
            for payload, words in verdicts.items():
                words.append(f"{name} {_verdict(read, payload)}")
    lines = (f"{payload}: {', '.join(words)}\n" for payload, words in verdicts.items())
    return "".join([*lines, *warned])
