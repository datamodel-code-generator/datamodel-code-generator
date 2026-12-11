"""msgspec output beside a standard-library class msgspec does not constrain (#7870)."""

from __future__ import annotations

import json
import sys
import warnings
from typing import TYPE_CHECKING

import msgspec
import pytest

from tests.conftest import assert_output
from tests.main.conftest import JSON_SCHEMA_DATA_PATH, _generated_model, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path

ARGS = ("--output-model-type", "msgspec.Struct", "--formatters", "builtin", "--disable-timestamp")
OPTION_SETS = {
    "plain": ("--target-python-version", "3.11"),
    "standard": ("--preset", "standard-py311-20261208"),
}
META_MODULE = "msgspec_meta_on_standard_classes_model"
META_DOCUMENTS = (
    ("valid", {"ratio": "1/2", "share": 0.5, "limit": "3", "channel": "app", "status": 200, "code": "abc", "count": 5}),
    ("ratio beyond maximum", {"ratio": "11"}),
    ("limit beyond maximum", {"limit": "11"}),
    ("status beyond maximum", {"status": 500}),
    ("code beyond maxLength", {"code": "abcd"}),
    ("count beyond maximum", {"count": 11}),
)


@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_msgspec_meta_on_standard_classes(output_file: Path, monkeypatch: pytest.MonkeyPatch, option_set: str) -> None:
    """Leave out a keyword msgspec.Meta does not take on a standard-library class the msgspec type table does not list.

    ``Fraction`` (by ``x-python-type`` beside ``maximum`` on a string and ``minimum`` on a number, and as the type
    alias ``Limit``), ``Logger`` beside ``minLength`` and ``HTTPStatus`` (by ``customTypePath``) beside ``maximum`` were
    written as ``Annotated[<class>, Meta(...)]``, which msgspec refuses when a decoder is built, so every decode
    failed. Each is now written without the keyword, with the warning a known class gets. ``Limit`` stays an alias
    under the standard preset, which collapses root models, as the constraint on it kept it named before.
    ``typing.Text`` and ``int`` keep their keywords, which msgspec checks.
    """
    monkeypatch.delenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", raising=False)
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", UserWarning)
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "msgspec_meta_on_standard_classes.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[*ARGS, *OPTION_SETS[option_set]],
        )
    assert_output(
        "".join(sorted({f"{record.message}\n" for record in recorded if record.category is UserWarning})),
        name="warnings",
    )
    with _generated_model(output_file, META_MODULE, "Reading") as model:
        decoder = msgspec.json.Decoder(model, dec_hook=_construct)
        verdicts = "".join(f"{label}: {_verdict(decoder, document)}\n" for label, document in META_DOCUMENTS)
        verdicts += f"alias Limit: {'written' if hasattr(sys.modules[META_MODULE], 'Limit') else 'missing'}\n"
    assert_output(verdicts, name="payloads")


def _construct(type_: type, value: object) -> object:
    """Build a class msgspec has no decoder for from its JSON value."""
    return type_(value)


def _verdict(decoder: msgspec.json.Decoder[object], document: object) -> str:
    """Return whether the decoder accepts a JSON document."""
    try:
        decoder.decode(json.dumps(document))
    except msgspec.ValidationError:
        return "rejected"
    return "accepted"
