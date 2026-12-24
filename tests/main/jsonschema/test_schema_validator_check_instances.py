"""Check the schema rules on model instances under --schema-validator-check-instances (#8438, #8439).

Every call is stored with the model's answer and with the schema's own answers for the JSON its instances write in each
form that leaves out members: the ones that were not given, the null ones, the ones equal to their default, and each
combination of the three. The option refuses a call only where the schema refuses all seven forms.
"""

from __future__ import annotations

import json
import sys
from itertools import product
from typing import TYPE_CHECKING

import pytest
from jsonschema.validators import validator_for
from pydantic import ConfigDict, TypeAdapter, ValidationError, create_model, field_validator

from datamodel_code_generator import DataModelType, InputFileType, chdir
from datamodel_code_generator.__main__ import Exit
from datamodel_code_generator.format import Formatter
from tests.conftest import assert_output
from tests.main.conftest import (
    BUILTIN_NO_TS_ARGS,
    DATA_PATH,
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    PYDANTIC_V2_ARGS,
    _generated_model,
    _generated_package_module,
    run_generate_and_assert,
    run_main_case,
    run_main_with_args,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path
    from types import ModuleType

    Calls = dict[str, Callable[[ModuleType], object]]

OPTION = "--schema-validator-check-instances"
VALIDATORS = "--generate-schema-validators"
EXAMPLE_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_check_instances.json"
PYPROJECT_PATH = DATA_PATH / "config" / "pyproject_schema_validator_check_instances.toml"
RULES_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_check_instances_rules.json"

FORMS = [
    {"exclude_unset": unset, "exclude_none": none, "exclude_defaults": defaults}
    for unset, none, defaults in product((True, False), repeat=3)
    if unset or none or defaults
]

WITH_AND_WITHOUT = pytest.mark.parametrize(
    "option", [pytest.param((OPTION,), id="with-option"), pytest.param((), id="without-option")]
)


@pytest.mark.cli_doc(
    options=["--schema-validator-check-instances"],
    option_description="""Check a model instance by the schema rules of the model that holds it.

`--generate-schema-validators` (or `--schema-validator-type pydantic-v2`) writes validators for rules that a type
cannot express, such as a `not: {required: ...}` beside a `$ref`, `contains` with `maxContains`, or `uniqueItems`. They
read dicts and JSON text. A value given as an already built model, such as `Order(owner=User(name="a", password="x"))`,
is not read, except that `uniqueItems` compares such values with `==`. With `--schema-validator-check-instances`, the
model that holds the instance also checks it, as the JSON that `model_dump(mode="json", by_alias=True)` writes at that
moment. Dicts and JSON text are checked as before, and the instance itself is kept as it was given.

`model_dump` can leave out the members that were not given (`exclude_unset=True`), the ones that are `None`
(`exclude_none=True`) and the ones equal to their default (`exclude_defaults=True`). The check reads the JSON of each of
these and of each combination, and refuses the call only if every one of them breaks a rule. It does not read the JSON
with all members: there an optional member is always present, as `null`, so a rule that asks for one would never refuse.

Not checked are an instance whose `model_dump` fails, such as one holding bytes that are not text, or returns no dict;
an instance in a set or a generator; one that `model_construct` puts into a model; and an instance that is itself the
input of a model (other than a root model), such as an object that a FastAPI endpoint returns for its `response_model`.

The check runs when the outer model is built, or when a field is assigned under `validate_assignment`, so it also
refuses calls whose final JSON would be valid:

- a member that is only left out when the JSON is written: `order.model_dump(exclude={"owner": {"password"}})`, an
  `include=`, or FastAPI's `response_model_exclude`, where the endpoint then answers with status 500;
- a value that changes after the check: `order.owner.password = None`, `order.model_copy(update=...)`, a validator of
  the field (`before` or `after`, also from `--validators`), or an `after` validator or a serializer of the outer model;
- an instance of a subclass, or of another class under `from_attributes`, with a member that a rule names: the outer
  model writes only the members of the field's own type;
- an instance whose class has its own `model_dump` that writes other members than the outer model does, or ignores the
  `exclude_...` arguments;
- `uniqueItems` with instances that differ only in a `format: password` member, which JSON writes as stars;
- with `--no-alias`, `--serialization-aliases`, or several names for a member in `--aliases`: a rule that asks for a
  name of the schema that the model does not write;
- an instance that is valid only with every member written, such as one that has a required member only as the `null`
  of a member that was not given. Give that `None` yourself and it counts as present.

Clean the object before you put it into the outer model, or leave the option off.

The check writes every held instance as JSON, so building a model from many instances takes several times as long (for
2,000 small ones about 7 ms instead of 1 ms); dicts and JSON text take up to a quarter longer.

With `--allow-population-by-field-name`, which every dated preset sets, the rules beside a `$ref` and the `contains`
rules that name members are not generated and a warning says so, so an instance is not checked by them either. Add
`--no-allow-population-by-field-name` to a preset to generate them.

The option works for `pydantic_v2.BaseModel` output and needs `--generate-schema-validators` or
`--schema-validator-type`. Without them, or where a `--custom-template-dir` writes the validators with its own
`pydantic_v2/schema_runtime_validation_helpers.jinja2`, it has no effect and a warning says so. It cannot be used with
`--use-serialization-alias`. It is experimental, as `--generate-schema-validators` is.""",
    input_schema="jsonschema/schema_validator_check_instances.json",
    cli_args=["--generate-schema-validators", "--schema-validator-check-instances"],
    golden_output="main/jsonschema/schema_validator_check_instances/schema_validator_check_instances[with-option].py",
    comparison_output="main/jsonschema/schema_validator_check_instances/schema_validator_check_instances[without-option].py",
)
@WITH_AND_WITHOUT
def test_schema_validator_check_instances(output_file: Path, option: tuple[str, ...]) -> None:
    """The example of the documentation: a user with a password and a second gift line."""
    _assert_calls(
        output_file,
        EXAMPLE_PATH,
        option,
        {
            "a user with a password": lambda m: {"owner": m.User(name="a", password="x")},
            "a user without a password": lambda m: {"owner": m.User(name="a")},
            "two gift lines": lambda m: {"lines": [m.Line(sku="a", gift=True), m.Line(sku="b", gift=True)]},
            "one gift line": lambda m: {"lines": [m.Line(sku="a", gift=True), m.Line(sku="b")]},
        },
    )


@WITH_AND_WITHOUT
def test_site_rules(output_file: Path, option: tuple[str, ...]) -> None:
    """A not required beside a ``$ref`` reads an instance wherever the site holds it (#8438)."""
    _assert_calls(
        output_file,
        RULES_PATH,
        option,
        {
            "instance": lambda m: {"owner": _person(m)},
            "dict": lambda _: {"owner": {"name": "a", "password": "x"}},
            "aliased member": lambda m: {"buyer-info": m.Person.model_validate({"api-key": "k"})},
            "list": lambda m: {"team": [m.Person(name="b"), _person(m)]},
            "tuple given for the list": lambda m: {"team": (_person(m),)},
            "map": lambda m: {"by_role": {"admin": _person(m)}},
            "tuple type": lambda m: {"pair": (_person(m), 1)},
            "none of anyOf": lambda m: {"contact": m.Person(avatar=b"a")},
            "valid list, map and tuple type": lambda m: {
                "team": [m.Person(name="a")],
                "by_role": {"admin": m.Person()},
                "pair": (m.Person(), 1),
            },
        },
    )


@WITH_AND_WITHOUT
def test_contains_counts(output_file: Path, option: tuple[str, ...]) -> None:
    """The contains counts read the instances of a list (#8439)."""
    _assert_calls(
        output_file,
        RULES_PATH,
        option,
        {
            "two matches": lambda m: {"lines": [m.Line(sku="a", qty=5), m.Line(sku="b", qty=6)]},
            "two matches in a tuple": lambda m: {"lines": (m.Line(sku="a", qty=5), m.Line(sku="b", qty=6))},
            "an instance beside a dict": lambda m: {"lines": [m.Line(sku="a", qty=5), {"sku": "b", "qty": 6}]},
            "one match": lambda m: {"lines": [m.Line(sku="a", qty=5), m.Line(sku="b", qty=2)]},
            "no match for minContains": lambda m: {"gifts": [m.Line(sku="a")]},
            "a match for minContains": lambda m: {"gifts": [m.Line(sku="a", kind="gift")]},
        },
    )


@WITH_AND_WITHOUT
def test_other_rules(output_file: Path, option: tuple[str, ...]) -> None:
    """An if over a scalar root model, uniqueItems, and a root model of a list."""
    _assert_calls(
        output_file,
        RULES_PATH,
        option,
        {
            "then without its member": lambda m: {"channel": m.Channel("web")},
            "then with its member": lambda m: {"channel": m.Channel("web"), "total": 1},
            "another channel": lambda m: {"channel": m.Channel("shop")},
            "equal people": lambda m: {"people": [m.Person(name="a"), m.Person(name="a")]},
            "different people": lambda m: {"people": [m.Person(name="a"), m.Person(name="b")]},
            "one gift in a root model": lambda m: {"basket": m.Basket([m.Line(sku="a", kind="gift")])},
        },
    )
    with _generated_model(output_file, RULES_PATH.stem, "Basket") as basket:
        line = _module(basket).Line
        gifts = [line(sku="a", kind="gift"), line(sku="b", kind="gift")]
        assert_output(_answers({"two gifts in a root model": lambda: basket(gifts)}), name="root_model")


@WITH_AND_WITHOUT
def test_modules(output_dir: Path, option: tuple[str, ...]) -> None:
    """A model checks its own rules and those of its base class in another module."""
    input_path = OPEN_API_DATA_PATH / "schema_validator_check_instances_modules.yaml"
    _generate(output_dir, input_path, *option, stored=bool(option))
    with _generated_package_module(output_dir, "shop.big") as big:
        person = big.people.Person
        assert_output(
            _answers({
                "base rule": lambda: big.Order(owner=person(password="x")),
                "own rule": lambda: big.Order(helper=person()),
                "both valid": lambda: big.Order(owner=person(name="a"), helper=person(name="a")),
            }),
            name="calls",
        )


def test_accepted(output_file: Path) -> None:
    """Accept what one form of the JSON makes valid and leave an instance without a JSON form unread."""
    _assert_calls(
        output_file,
        RULES_PATH,
        (OPTION,),
        {
            "unset member": lambda m: {"owner": m.Person(name="a")},
            "explicit None": lambda m: {"owner": m.Person(name="a", password=None)},
            "a default the rule needs": lambda m: {"fresh": [m.Line(sku="a")]},
            "another value than the default": lambda m: {"fresh": [m.Line(sku="a", status="old")]},
            "an unset default beside an explicit None": lambda m: {"bare": [m.Line(sku="a", kind=None)]},
            "an unset default and an explicit None in two": lambda m: {
                "bare": [m.Line(sku="a"), m.Line(sku="b", kind=None)]
            },
            "a given default": lambda m: {"bare": [m.Line(sku="a", status="new")]},
            "a given default beside an explicit None": lambda m: {"bare": [m.Line(sku="a", status="new", kind=None)]},
            "a value beside an unset default": lambda m: {"bare": [m.Line(sku="a", kind="gift")]},
        },
    )
    with _generated_model(output_file, RULES_PATH.stem, "Order") as order:
        person, line = _module(order).Person, _module(order).Line

        class Cleaning(person):
            def model_dump(self, **options: object) -> dict[str, object]:
                return {name: value for name, value in super().model_dump(**options).items() if value}

        class Labelled(line):
            def model_dump(self, **options: object) -> dict[str, object]:
                members = super().model_dump(**options)
                return {**members, "label": members["status"].upper()}

        class Text(line):
            def model_dump(self, **options: object) -> str:
                return self.model_dump_json(**{name: options[name] for name in ("by_alias", "exclude_none")})

        held = person(name="a")
        assert_output(
            _answers({
                "bytes that are not text": lambda: order(owner=person(avatar=b"\xff\xfe", password="x")),
                "own model_dump that drops an empty password": lambda: order(owner=Cleaning(name="a", password="")),
                "own model_dump that fails without a default": lambda: order(gifts=[Labelled(sku="a", kind="gift")]),
                "own model_dump that returns text": lambda: order(gifts=[Text(sku="a", kind="gift")]),
            })
            + f"the model holds the instance it was given: {order(owner=held).owner is held}\n",
            name="unread",
        )


def test_input_is_an_instance(output_file: Path) -> None:
    """Take the members of another class as without the option: an input that is an instance is no held value."""
    _generate(output_file, RULES_PATH, OPTION)
    with _generated_model(output_file, RULES_PATH.stem, "Order") as order:
        viewer = _module(order).Viewer
        account = create_model("Account", name=(str, ...), password=(str, ...))(name="a", password="x")
        visit = create_model("Visit", viewer=(type(account), ...))(viewer=account)
        assert_output(
            "".join(
                f"{name}: {read(value, from_attributes=True)!r}\n"
                for name, read, value in (
                    ("an account for a viewer", viewer.model_validate, account),
                    ("accounts for a list of viewers", TypeAdapter(list[viewer]).validate_python, [account]),
                    ("an account in a dict", TypeAdapter(dict[str, viewer]).validate_python, {"viewer": account}),
                    ("an account in another class", create_model("Page", viewer=(viewer, ...)).model_validate, visit),
                )
            )
            + _answers({"a dict for a viewer": lambda: viewer.model_validate({"name": "a", "password": "x"})}),
            name="calls",
        )


def test_assignment(output_file: Path) -> None:
    """Refuse a bad value under validate_assignment, keep the old one, and take the next good one."""
    _generate(output_file, RULES_PATH, OPTION)
    with _generated_model(output_file, RULES_PATH.stem, "Order") as order:
        person = _module(order).Person
        assigning = create_model("Assigning", __base__=order)
        assigning.model_config = ConfigDict(validate_assignment=True)
        assigning.model_rebuild(force=True)
        first = person(name="a")
        held = assigning(owner=first)
        refused = _answers({"a bad owner": lambda: setattr(held, "owner", person(password="x"))})
        kept = held.owner is first
        accepted = _answers({
            "a good owner": lambda: setattr(held, "owner", person(name="b")),
            "a total beside a good owner": lambda: setattr(held, "total", 1),
        })
        assert_output(f"{refused}the old owner stays: {kept}\n{accepted}", name="assignments")


def test_documented_calls(output_file: Path) -> None:
    """Refuse the calls the documentation lists although the JSON written in the end would be valid.

    The same steps in the other order, cleaning the instance first, are accepted.
    """
    _generate(output_file, RULES_PATH, OPTION)
    with _generated_model(output_file, RULES_PATH.stem, "Order") as order:
        person, line = _module(order).Person, _module(order).Line
        viewer = _module(order).Viewer
        member = create_model("Member", __base__=viewer, token=(str, ...))

        class Shouting(line):
            def model_dump(self, **options: object) -> dict[str, object]:
                return {**super().model_dump(**options), "status": "NEW"}

        class Emptying(order):
            _drop_password = field_validator("owner", mode="before")(
                staticmethod(lambda owner: owner.model_copy(update={"password": None}))
            )

        def left_out_at_the_dump() -> None:
            order(owner=person(name="a", password="x")).model_dump(exclude={"owner": {"password"}})

        def cleaned_afterwards() -> None:
            order(owner=person(name="a", password="x")).owner.password = None

        def cleaned_first() -> None:
            owner = person(name="a", password="x")
            owner.password = None
            order(owner=owner)

        def copied_first() -> None:
            order(owner=person(name="a", password="x").model_copy(update={"password": None}))

        assert_output(
            _answers({
                "left out at the dump": left_out_at_the_dump,
                "cleaned afterwards": cleaned_afterwards,
                "cleaned first": cleaned_first,
                "copied without the password first": copied_first,
                "cleaned by a before validator of the field": lambda: Emptying(owner=person(password="x")),
                "a member of a subclass": lambda: order(guest=member(name="a", token="t")),
                "an own model_dump that writes another member": lambda: order(bare=[Shouting(sku="a")]),
                "uniqueItems, only the pins differ": lambda: order(people=[person(pin="1"), person(pin="2")]),
                "only the null of a member that was not given": lambda: order(host=viewer(name="a")),
                "the same null given": lambda: order(host=viewer(name="a", note=None)),
            }),
            name="calls",
        )


def test_documented_serialization_aliases(output_file: Path) -> None:
    """Refuse an instance that writes a member the rule asks for under another name."""
    _generate(output_file, RULES_PATH, OPTION, "--serialization-aliases", '{"kind": "lineKind"}', stored=False)
    with _generated_model(output_file, RULES_PATH.stem, "Order") as order:
        line = _module(order).Line
        assert_output(
            _answers({
                "a gift as an instance": lambda: order(gifts=[line(sku="a", kind="gift")]),
                "a gift as a dict": lambda: order(gifts=[{"sku": "a", "kind": "gift"}]),
            }),
            name="calls",
        )


@pytest.mark.usefixtures("warnings_on_stderr")
@pytest.mark.parametrize(
    "options",
    [
        pytest.param((), id="no-schema-validators"),
        pytest.param(
            (VALIDATORS, "--custom-template-dir", str(DATA_PATH / "templates/mapping_legacy_helper")),
            id="own-helper-template",
        ),
    ],
)
def test_option_relations(output_file: Path, options: tuple[str, ...], capsys: pytest.CaptureFixture[str]) -> None:
    """Warn that the option has no effect and write the output of a run without it."""
    for option in ((), (OPTION,)):
        run_main_case(
            output_file,
            EXAMPLE_PATH,
            "jsonschema",
            [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, *options, *option],
            name="model",
        )
    assert_output(capsys.readouterr().err, name="stderr")


def test_option_relations_serialization_alias(output_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_main_case(
        output_file,
        EXAMPLE_PATH,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, VALIDATORS, OPTION, "--use-serialization-alias"],
        expected_exit=Exit.ERROR,
        output_should_not_exist=True,
    )
    assert_output(capsys.readouterr().err)


def test_schema_validator_type(output_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """--schema-validator-type alone turns the check on, without the warning that the option has no effect."""
    for validators in ((VALIDATORS,), ("--schema-validator-type", "pydantic-v2")):
        run_main_case(
            output_file,
            EXAMPLE_PATH,
            "jsonschema",
            [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--use-annotated", *validators, OPTION],
            name="model",
            capsys=capsys,
            assert_no_stderr=True,
        )


def test_pyproject_and_generate(output_file: Path, tmp_path: Path) -> None:
    """The pyproject.toml key and the argument of generate() write the output of the command line option."""
    run_main_case(
        output_file,
        EXAMPLE_PATH,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, VALIDATORS, OPTION],
        name="model",
    )
    with chdir(tmp_path):
        run_main_case(
            output_file,
            EXAMPLE_PATH,
            "jsonschema",
            BUILTIN_NO_TS_ARGS,
            name="model",
            copy_files=[(PYPROJECT_PATH, tmp_path / "pyproject.toml")],
        )
    run_generate_and_assert(
        EXAMPLE_PATH,
        input_file_type=InputFileType.JsonSchema,
        output=output_file,
        output_model_type=DataModelType.PydanticV2BaseModel,
        generate_schema_validators=True,
        schema_validator_check_instances=True,
        disable_timestamp=True,
        formatters=[Formatter.BUILTIN],
        name="model",
    )


def _generate(output_path: Path, input_path: Path, *options: str, stored: bool = True) -> None:
    """Generate the model; an output that only serves to call its classes is not stored."""
    arguments = [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, VALIDATORS, *options]
    if stored:
        run_main_case(output_path, input_path, None, arguments)
    else:
        run_main_with_args(["--input", str(input_path), "--output", str(output_path), *arguments])


def _assert_calls(output_file: Path, input_path: Path, option: tuple[str, ...], calls: Calls) -> None:
    """Generate the model and store the schema's answers and the model's for each call."""
    _generate(output_file, input_path, *option, stored=bool(option) or input_path == EXAMPLE_PATH)
    schema = json.loads(input_path.read_text(encoding="utf-8"))
    validator = validator_for(schema)(schema)
    written = TypeAdapter(object)
    with _generated_model(output_file, input_path.stem, "Order") as order:
        module = _module(order)
        lines = []
        for name, call in calls.items():
            value = call(module)
            valid = sum(
                validator.is_valid(written.dump_python(value, mode="json", by_alias=True, **form)) for form in FORMS
            )
            answer = _answer(lambda value=value: order.model_validate(value))
            lines.append(f"{name} (valid in {valid} of {len(FORMS)} forms): {answer}\n")
        assert_output("".join(lines), name="calls")


def _module(model: type) -> ModuleType:
    return sys.modules[model.__module__]


def _person(module: ModuleType) -> object:
    return module.Person(name="a", password="x")


def _answers(calls: dict[str, Callable[[], object]]) -> str:
    return "".join(f"{name}: {_answer(call)}\n" for name, call in calls.items())


def _answer(call: Callable[[], object]) -> str:
    try:
        call()
    except ValidationError as error:
        return error.errors()[0]["msg"]
    return "accepted"
