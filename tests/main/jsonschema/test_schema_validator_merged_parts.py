"""Check the rules that two parts of one value state, each by itself, under --generate-schema-validators."""

from __future__ import annotations

from itertools import combinations
from typing import TYPE_CHECKING

import pytest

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


INPUT_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_merged_parts.json"
COMPARED_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_merged_parts_compared.json"
NULLABLE_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_merged_parts_nullable.json"
REPEATED_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_merged_parts_repeated.json"
FILES_PATH = JSON_SCHEMA_DATA_PATH / "schema_validator_merged_parts_files"
OPTION = "--generate-schema-validators"
LEDGER_ARGS = (*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--field-include-all-keys")
PAYMENTS = (
    {"kind": "card", "card": "1", "limit": 900},
    {"kind": "bank", "iban": "1", "limit": 9},
    {"kind": "card"},
    {"kind": "bank"},
    {"kind": "bank", "iban": "1", "limit": 900},
)
ROLES = (["guest", "owner"], ["guest", "owner", "admin"], ["guest"], ["owner"], ["guest", "guest", "owner"])
KEYS = ({"a": 1, "c": 1}, {"a": 1, "b": 1}, {"b": 1, "c": 1}, {"c": 1, "d": 1}, {"c": 1})
FLAGS = ({"a": 1}, {"a": 9}, {"a": 1, "d": 1}, {"a": 1, "b": 1}, {"b": 1, "d": 1})
DOCUMENTS = (
    *({"members": {"pay": pay}} for pay in PAYMENTS),
    *({"members": {"roles": roles}} for roles in ROLES),
    *({site: {"keys": keys}} for site in ("members", "gift") for keys in KEYS),
    *({"members": {"one": one}} for one in ({"a": 1}, {"b": 1, "d": 1}, {}, {"a": 1, "b": 1})),
    *({"members": {"some": some}} for some in ({"a": 1, "c": 1}, {"b": 1, "c": 1}, {"a": 1}, {"b": 1}, {"c": 1})),
    *({"members": {"rows": [pay]}} for pay in PAYMENTS),
    *({"members": {"mails": mails}} for mails in (["a@b.example", "guest"], ["a@b.example"])),
    *({site: {"flags": flags}} for site in ("members", "beside") for flags in FLAGS),
    *({"members": {"terms": terms}} for terms in ({"a": 1, "b": 1, "c": 1, "n1": 1, "t1": "x"}, {"n1": "x"}, {"a": 1})),
    *({"beside": {"pay": pay}} for pay in PAYMENTS),
    *({"beside": {"roles": roles}} for roles in ROLES),
    *({"branch": {"pay": pay}} for pay in PAYMENTS),
    *({"byName": {"x": pay}} for pay in PAYMENTS),
    *({"override": {"pay": pay}} for pay in (*PAYMENTS, {"card": "1"})),
    *({"gift": {"pay": pay}} for pay in (*PAYMENTS, {"iban": "1", "card": "1"}, {"code": "x", "limit": 9})),
    *(
        {"nested": {"roles": roles}}
        for roles in (["guest", "admin", "owner"], *combinations(("guest", "admin", "owner"), 2))
    ),
    *({"override": {"memo": memo}} for memo in ("ab", "a")),
    *({"override": {"steps": steps}} for steps in ([["guest"], ["guest"]], [["guest"], []])),
)
CONTACTS = ({}, {"email": "a"}, {"email": "a", "phone": "b"}, None)
ORDERS = (
    *({"delivery": {"contact": contact}} for contact in CONTACTS),
    *({"delivery": {"others": [contact]}} for contact in CONTACTS),
    *({"contact": contact} for contact in CONTACTS),
    *({"account": {"contact": contact}} for contact in CONTACTS),
)


@pytest.mark.parametrize(
    "option",
    [(OPTION,), ()],
    ids=["checked", "without_option"],
)
def test_schema_validator_merged_parts(
    output_file: Path, recwarn: pytest.WarningsRecorder, option: tuple[str, ...]
) -> None:
    """Two rules of one keyword stay two rules where a merge writes one value for both.

    The parts are allOf members (a third one between them states a rule in ``some`` only), a ``$ref`` and the properties
    beside it (one names two parts, ``nested``), a property and a oneOf branch, two maps and a base class with its
    subclass, whose allOf replaces the one that holds both conditions of the base (or no rule, ``memo``). The class at
    the end of three subclasses checks the rules of every declaration above it (``gift``). The warning
    names the part no validator reads (``mails``, ``flags``) and not the one beside it; dependentRequired is named in
    both. Without the option no rule of a part is kept or printed.
    """
    run_main_case(output_file, INPUT_PATH, "jsonschema", [*LEDGER_ARGS, *option])
    assert_output(
        "".join(f"{warning.message}\n" for warning in recwarn if issubclass(warning.category, UserWarning)),
        name="warnings",
    )
    with _generated_model(output_file, INPUT_PATH.stem, "Ledger") as model:
        assert_output(_verdicts(INPUT_PATH, model, DOCUMENTS), name="payloads")


def test_schema_validator_merged_parts_of_two_files(output_dir: Path) -> None:
    """Two parts that write the same local ``$ref`` in two files name two schemas, and each is checked."""
    run_main_case(output_dir, FILES_PATH, "jsonschema", [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, OPTION])
    with _generated_package_module(output_dir, "order") as module:
        assert_output(
            "".join(
                f"{roles}: {_accepts(module.Order.model_validate, {'roles': roles})}\n"
                for roles in (["owner", "guest"], ["owner"], ["guest"])
            ),
            name="payloads",
        )


@pytest.mark.parametrize("option", [(OPTION,), ()], ids=["checked", "without_option"])
def test_schema_validator_merged_parts_compared(
    output_file: Path, recwarn: pytest.WarningsRecorder, option: tuple[str, ...]
) -> None:
    """Two schemas that differ only in the rules kept of their parts are one schema.

    ``Folder`` and ``Limited``, as ``Person`` and ``Employee``, hold each other in an allOf, so each reading of it
    merges one more part: no class is written for that. The two patterns of ``tags``, one of them declared again by the
    subclass, have one value schema: no warning says they differ.
    """
    run_main_case(
        output_file,
        COMPARED_PATH,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--use-single-dict-for-object-maps", *option],
    )
    assert_output(
        "".join(f"{warning.message}\n" for warning in recwarn if issubclass(warning.category, UserWarning)),
        name="warnings",
    )


def test_schema_validator_merged_parts_nullable(output_file: Path) -> None:
    """The branches of a nullable union keep their required groups where two parts write the union.

    The parts are allOf members (a property and array items), a ``$ref`` and the union beside it, and a base class with
    its subclass.
    """
    run_main_case(output_file, NULLABLE_PATH, "jsonschema", [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, OPTION])
    with _generated_model(output_file, NULLABLE_PATH.stem, "Order") as model:
        assert_output(_verdicts(NULLABLE_PATH, model, ORDERS), name="payloads")


def test_schema_validator_merged_parts_repeated(output_file: Path, recwarn: pytest.WarningsRecorder) -> None:
    """A rule that a class and its base both write in a described one-member allOf is checked: no warning names it."""
    run_main_case(
        output_file,
        REPEATED_PATH,
        "jsonschema",
        [*PYDANTIC_V2_ARGS, *BUILTIN_NO_TS_ARGS, "--preset", "standard-py314-20261222", OPTION],
    )
    assert_output(
        "".join(f"{warning.message}\n" for warning in recwarn if issubclass(warning.category, UserWarning)),
        name="warnings",
    )
    documents = (
        *({"pay": pay} for pay in PAYMENTS[:4]),
        *({"keys": keys} for keys in ({"a": "x"}, {"a": "x", "b": "x"})),
    )
    with _generated_model(output_file, REPEATED_PATH.stem, "Invoice") as model:
        assert_output(_verdicts(REPEATED_PATH, model, documents), name="payloads")
