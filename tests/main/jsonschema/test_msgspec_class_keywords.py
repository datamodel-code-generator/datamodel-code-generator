"""Name the keywords beside a class that msgspec.Meta does not take, wherever msgspec output writes the class."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import msgspec
import pytest

from tests.conftest import assert_output, capture_warnings
from tests.main.conftest import JSON_SCHEMA_DATA_PATH, _generated_model, run_main_case

if TYPE_CHECKING:
    from pathlib import Path

ARGS = ("--output-model-type", "msgspec.Struct", "--formatters", "builtin", "--disable-timestamp")
ARGS += ("--target-python-version", "3.11")
CASES = {
    "default": (),
    "by-option": ("--use-x-python-type-for-every-object", "--collapse-root-models", "--use-annotated"),
    "without-meta": ("--no-use-annotated",),
}
DOCUMENTS = (
    {"total": 5, "rates": [1], "steps": [[1]], "fees": {"a": 1}, "discount": 1, "digest": "YWI=", "plain": [1]},
    {"tally": {"a": 1}, "votes": {"a": 1}, "pages": [{"a": 1}], "labels": {"a": "b"}, "counts": {"a": 1}},
    {"total": 11},
    {"rates": [11]},
    {"steps": [[0]]},
    {"fees": {"a": 10.25}},
    {"discount": 2},
    {"tally": {}},
    {"votes": {}},
    {"pages": [{"a": 1, "b": 2, "c": 3}]},
    {"labels": {}},
    {"rates": []},
    {"counts": {}},
    {"digest": "YWJjZGVmZ2hpag=="},
)


@pytest.mark.parametrize("case", CASES)
def test_msgspec_class_keywords(output_file: Path, monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    """Warn about each keyword beside a named class that msgspec.Meta does not take, wherever the class stands (#7992).

    The schema bounds classes that ``x-python-type`` and ``customTypePath`` name as items, map values and union members,
    and the size of maps msgspec does not measure: the model decodes the documents that break those keywords, and only
    ``total`` had a warning. The keywords msgspec checks (of ``rates`` itself, ``counts`` and ``digest``) have none, nor
    has any under --no-use-annotated, which writes no ``Meta``.
    """
    monkeypatch.delenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", raising=False)
    schema = JSON_SCHEMA_DATA_PATH / "msgspec_keywords_beside_named_classes.json"
    with capture_warnings(UserWarning) as recorded:
        run_main_case(output_file, schema, "jsonschema", [*ARGS, *CASES[case]])
    assert_output("".join(f"{record.message}\n" for record in recorded), name="warnings")
    with _generated_model(output_file, "msgspec_class_keywords_model", "Bill") as model:
        verdicts = "".join(f"{json.dumps(document)}: {_verdict(model, document)}\n" for document in DOCUMENTS)
    assert_output(verdicts, name="payloads")


def _verdict(model: type, document: object) -> str:
    """Return whether the generated model decodes a JSON document."""
    try:
        msgspec.json.decode(json.dumps(document), type=model, dec_hook=lambda type_, value: type_(value))
    except msgspec.ValidationError:
        return "rejected"
    return "accepted"
