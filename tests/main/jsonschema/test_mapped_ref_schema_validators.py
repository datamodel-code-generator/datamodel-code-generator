"""Leave a ``$ref`` that --external-ref-mapping maps unread by --generate-schema-validators (#6756)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.main.conftest import BUILTIN_ARGS, JSON_SCHEMA_DATA_PATH, PYDANTIC_V2_ARGS, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path

MAPPED_REF_SCHEMA_VALIDATORS = JSON_SCHEMA_DATA_PATH / "mapped_ref_schema_validators"


@pytest.mark.parametrize("name", ["order", "order_unique_items", "order_all_of", "order_contains"])
def test_schema_validators_do_not_read_mapped_ref_under_any_of(output_file: Path, name: str) -> None:
    run_main_and_assert(
        input_path=MAPPED_REF_SCHEMA_VALIDATORS / f"{name}.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *PYDANTIC_V2_ARGS,
            *BUILTIN_ARGS,
            "--strict-refs",
            "--external-ref-mapping",
            f"{MAPPED_REF_SCHEMA_VALIDATORS / 'absent_shared.json'}=mycompany.shared",
            "--generate-schema-validators",
        ],
    )
