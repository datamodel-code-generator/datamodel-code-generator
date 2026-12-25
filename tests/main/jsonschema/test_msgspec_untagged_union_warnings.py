"""Advise ``--use-msgspec-tagged-unions`` for a union msgspec refuses only where the option tags it."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, get_type_hints

import msgspec
import pytest
from jsonschema import Draft202012Validator

from tests.conftest import assert_output
from tests.main.conftest import DATA_PATH, JSON_SCHEMA_DATA_PATH, _generated_model, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path

INPUT_PATH = JSON_SCHEMA_DATA_PATH / "msgspec_untagged_union_warnings.json"
PAYLOADS_PATH = DATA_PATH / "payloads" / "msgspec_untagged_union_warnings" / "msgspec_untagged_union_warnings.json"
OPTION_SETS = {
    "default": (),
    "tagged_unions": ("--use-msgspec-tagged-unions",),
}


def _verdict(field_type: type, document: dict[str, object]) -> str:
    """Return whether a field type decodes a JSON document, or that msgspec refuses the type."""
    try:
        msgspec.json.decode(json.dumps(document), type=field_type)
    except msgspec.ValidationError:
        return "rejects"
    except TypeError:
        return "type refused by msgspec"
    return "accepts"


@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_msgspec_untagged_union_warnings(output_file: Path, recwarn: pytest.WarningsRecorder, option_set: str) -> None:
    """Say what the option does for each union, and warn about each union it leaves refused.

    Without the option, only the unions it tags (``tagged``, ``Small``, ``animal``) get the advice to pass it: a
    variant that is an alias or a nullable wrapper of a struct stays untagged with it. With the option, a union that
    stays untagged is still reported (#8396). The payloads show both runs.
    """
    run_main_and_assert(
        input_path=INPUT_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--formatters", "builtin", "--output-model-type", "msgspec.Struct", *OPTION_SETS[option_set]],
    )
    assert_output(
        "".join(f"{warning.message}\n" for warning in recwarn if warning.category is UserWarning), name="warnings"
    )
    schema = json.loads(INPUT_PATH.read_text())
    lines: list[str] = []
    with _generated_model(output_file, "msgspec_untagged_union_warnings_model", "Model") as model:
        hints = get_type_hints(model)
        for name, documents in json.loads(PAYLOADS_PATH.read_text()).items():
            validator = Draft202012Validator({"$ref": f"#/properties/{name}", **schema})
            lines.extend(
                f"{name} {json.dumps(document)}: schema {'accepts' if validator.is_valid(document) else 'rejects'}, "
                f"model {_verdict(hints[name], document)}\n"
                for document in documents
            )
    assert_output("".join(lines), name="payloads")
