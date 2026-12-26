"""Name enum members so that the generated module imports: Enum refuses the name ``_x_`` in a class body."""

from __future__ import annotations

from typing import TYPE_CHECKING

import msgspec
import pytest
from pydantic import TypeAdapter

from tests.conftest import assert_output
from tests.main.conftest import BUILTIN_NO_TS_ARGS, JSON_SCHEMA_DATA_PATH, _generated_model, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path

DOCUMENTS = (
    {},
    *({"discount": discount} for discount in ("0%", "0", "50%", "50.%")),
    {"hosts": ["<all_urls>", "activeTab"]},
    *({"source": source} for source in (1, 2, 3)),
    {"kept": "shop"},
    *({"rate": rate} for rate in ("0%", "x", "0", "y")),
)


@pytest.mark.parametrize(
    "extra_args",
    [(), ("--set-default-enum-member", "--capitalise-enum-members")],
    ids=["raw-default", "capitalised-default-member"],
)
@pytest.mark.parametrize(
    "output_model_type", ["pydantic_v2.BaseModel", "pydantic_v2.dataclass", "dataclasses.dataclass", "msgspec.Struct"]
)
def test_enum_names_enum_refuses(output_model_type: str, extra_args: tuple[str, ...], output_file: Path) -> None:
    """A ``_x_`` name takes one more underscore, also in a merged enum; the names a module imports with today stay."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "enum_names_enum_refuses.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *BUILTIN_NO_TS_ARGS,
            "--output-model-type",
            output_model_type,
            "--special-field-name-prefix",
            "",
            *extra_args,
        ],
    )
    with _generated_model(output_file, "_enum_names_enum_refuses", "Coupon") as model:
        read = msgspec.convert if output_model_type == "msgspec.Struct" else _validate
        assert_output("".join(f"{document}: {read(document, model)}\n" for document in DOCUMENTS), name="payloads")


def _validate(document: object, model: type) -> object:
    return TypeAdapter(model).validate_python(document)
