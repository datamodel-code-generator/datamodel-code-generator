"""Keep the discriminator of a discriminated union root model that --collapse-root-models inlines at a nested site."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pydantic
import pytest

from tests.conftest import assert_output
from tests.main.conftest import OPEN_API_DATA_PATH, _generated_model, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path

INPUT = OPEN_API_DATA_PATH / "collapse_nested_discriminators.yaml"
KEEP = "--keep-discriminators-on-collapsed-root-models"
OPTION_SETS = {"released": (), "keep": (KEEP,)}
COMMON_ARGS = ("--collapse-root-models", "--formatters", "builtin", "--disable-timestamp")
LIST_SITES = ("items", "nullableItems")
MAP_SITES = ("values", "nullableValues", "aliasValues")
SITES = (
    "plain",
    "oneOfNull",
    "mappedNull",
    "ownNull",
    "aliasNull",
    *LIST_SITES,
    *MAP_SITES,
    "besideString",
    "besideModel",
)
VALID = (
    {
        "plain": {"kind": "a"},
        "items": [{"kind": "b"}],
        "oneOfNull": None,
        "mappedNull": {"kind": "b"},
        "ownNull": None,
        "aliasNull": {"kind": "a"},
        "nullableItems": [None, {"kind": "a"}],
        "values": {"x": {"kind": "b"}},
        "nullableValues": {"x": None, "y": {"kind": "a"}},
        "aliasValues": {"x": {"kind": "a"}},
        "besideString": "text",
        "besideModel": {"text": "t"},
    },
    {"oneOfNull": {"kind": "b"}, "ownNull": {"kind": "a"}, "besideString": {"kind": "b"}, "besideModel": {"kind": "a"}},
)
INVALID_MEMBERS = ({"kind": "c"}, {})


@pytest.mark.cli_doc(
    options=[KEEP],
    option_description="""Keep the discriminator of a discriminated union root model wherever collapse inlines it.

`--collapse-root-models` writes the union of a root model with a `discriminator` at each site that names it. A field
that names the root model, and a list item, keep `Field(discriminator=...)`; earlier releases wrote the plain union
at every other site: beside null (`anyOf: [$ref, {type: null}]`) or other types, as a map value, or as a list item
that admits null. Pydantic then tries each variant in turn, reports every variant's error for a wrong tag, and the
JSON Schema of the model has no discriminator. With this option those sites write
`Annotated[A | B, Field(discriminator='kind')]`, so Pydantic picks the variant by its tag and reports
`union_tag_invalid` or `union_tag_not_found`. Valid payloads parse to the same values.""",
    input_schema="openapi/collapse_nested_discriminators.yaml",
    cli_args=["--collapse-root-models", KEEP],
    golden_output="main/openapi/collapse_discriminators/collapse_nested_discriminators[pydantic_v2-keep].py",
    comparison_output="main/openapi/collapse_discriminators/collapse_nested_discriminators[pydantic_v2-released].py",
)
@pytest.mark.parametrize("option_set", OPTION_SETS)
@pytest.mark.parametrize(
    "output_model_type",
    ["pydantic_v2.BaseModel", "pydantic_v2.dataclass"],
    ids=["pydantic_v2", "pydantic_v2_dataclass"],
)
def test_collapse_nested_discriminators(output_file: Path, output_model_type: str, option_set: str) -> None:
    """Write the discriminator at every nested site under the option (#7397).

    Without it only ``plain`` and ``items`` keep it, as in 0.108.0, and ``f`` of ``Row``, the issue's nullable field,
    writes ``A | B | None``. With it every site validates by the tag: valid payloads parse to the same values, a
    wrong or missing tag reports ``union_tag_invalid`` or ``union_tag_not_found``, and the JSON Schema of each site
    carries the discriminator.
    """
    run_main_and_assert(
        input_path=INPUT,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--output-model-type", output_model_type, *COMMON_ARGS, *OPTION_SETS[option_set]],
    )
    invalid = [{site: _at_site(site, member)} for site in SITES for member in INVALID_MEMBERS]
    documents = [
        *((f"valid {json.dumps(payload)}", payload) for payload in VALID),
        *((f"invalid {json.dumps(document)}", document) for document in invalid),
    ]
    with _generated_model(output_file, "collapse_nested_discriminators_model", "Sites") as model:
        adapter = pydantic.TypeAdapter(model)
        sites = adapter.json_schema()["properties"]
        verdicts = "".join(f"{label}: {_verdict(adapter, document)}\n" for label, document in documents)
        schemas = "".join(f"schema {site}: {'discriminator' in json.dumps(sites[site])}\n" for site in SITES)
    with _generated_model(output_file, "collapse_nested_discriminators_row", "Row") as row:
        row_adapter = pydantic.TypeAdapter(row)
        issue = "".join(
            f"Row {json.dumps(document)}: {_verdict(row_adapter, document)}\n"
            for document in ({"f": None}, {"f": {"kind": "a"}}, {"f": {"kind": "c"}})
        )
    assert_output(verdicts + schemas + issue, name="payloads")


@pytest.mark.parametrize("output_model_type", ["dataclasses.dataclass", "typing.TypedDict"])
def test_collapse_nested_discriminators_of_models_without_argument(output_file: Path, output_model_type: str) -> None:
    """Write the same models with and without the option where the output type writes no ``discriminator=``."""
    for option_set in OPTION_SETS.values():
        run_main_and_assert(
            input_path=INPUT,
            output_path=output_file,
            input_file_type="openapi",
            extra_args=["--output-model-type", output_model_type, *COMMON_ARGS, *option_set],
            name="model",
        )


def test_collapse_nested_discriminators_of_msgspec_structs(output_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Write the same Structs with and without the option: msgspec tags the variants, not the union.

    Both runs warn that msgspec cannot decode ``besideModel``, whose ``Note`` carries no tag.
    """
    monkeypatch.delenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", raising=False)
    for option_set in OPTION_SETS.values():
        with pytest.warns(UserWarning, match=r"msgspec cannot decode the union Sites\.besideModel"):
            run_main_and_assert(
                input_path=INPUT,
                output_path=output_file,
                input_file_type="openapi",
                extra_args=["--output-model-type", "msgspec.Struct", *COMMON_ARGS, *option_set],
                name="model",
            )


def _at_site(site: str, member: dict[str, str]) -> object:
    """Return ``member`` where ``site`` holds a union member: in a list, as a map value or as the value itself."""
    if site in LIST_SITES:
        return [member]
    if site in MAP_SITES:
        return {"x": member}
    return member


def _verdict(adapter: pydantic.TypeAdapter[object], document: object) -> str:
    """Return the dumped value a document parses to, or the sorted error types it is rejected with."""
    try:
        parsed = adapter.validate_python(document)
    except pydantic.ValidationError as error:
        return "rejected " + ",".join(sorted({detail["type"] for detail in error.errors()}))
    return f"accepted {json.dumps(adapter.dump_python(parsed, mode='json', exclude_none=True))}"
