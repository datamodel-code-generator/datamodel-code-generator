"""The union of a discriminator base with allOf subtypes and the schemas its mapping names that do not allOf it.

A `$ref` to a discriminator base is written as the union of the schemas that `allOf` it; its `mapping` is read only
when none does. A schema the mapping names that does not `allOf` the base was left out of that union, so a document
tagged by its mapping key was refused (#8122). ``--use-mapped-variants-beside-subtypes`` adds those schemas after the
subtypes.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pydantic
import pytest

from datamodel_code_generator import DanglingRefWarning
from tests.conftest import assert_output
from tests.main.conftest import OPEN_API_DATA_PATH, _generated_model, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path

DATA_PATH = OPEN_API_DATA_PATH / "discriminator_mapped_variants"
OPTION = "--use-mapped-variants-beside-subtypes"
OPTION_SETS = {"released": (), "mapped": (OPTION,)}
COMMON_ARGS = ("--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", "--disable-timestamp")
DOCUMENTS = (
    {"pet": {"kind": "dog", "bark": True}},
    {"pet": {"kind": "cat"}},
    {"pet": {"kind": "Bird", "fly": True}},
    {"pet": {"kind": "Dog"}},
    {"pet": {"kind": "Cat"}},
)


@pytest.mark.cli_doc(
    options=[OPTION],
    option_description="""Add the schemas a discriminator mapping names beside the allOf subtypes of its base.

A property that `$ref`s an OpenAPI discriminator base is written as the union of the schemas that `allOf` the base;
its `mapping` is read only when no schema does. A schema the mapping names that does not `allOf` the base (a
stand-alone schema, or one in another file) is then missing from the union, and a document tagged by its mapping key
is refused. With this option those schemas follow the subtypes in mapping order and take their mapping key as their
tag. A subtype the mapping does not name keeps its place and its schema-name tag, as the OpenAPI Discriminator Object
describes.""",
    input_schema="openapi/discriminator_mapped_variants/beside_subtypes.yaml",
    cli_args=[OPTION],
    golden_output="main/openapi/discriminator_mapped_variants/mapped_variants_beside_subtypes[beside_subtypes-mapped].py",
    comparison_output=(
        "main/openapi/discriminator_mapped_variants/mapped_variants_beside_subtypes[beside_subtypes-released].py"
    ),
)
@pytest.mark.parametrize("option_set", OPTION_SETS)
@pytest.mark.parametrize("document", ["beside_subtypes", "mapped_in_other_file"])
def test_mapped_variants_beside_subtypes(output_file: Path, document: str, option_set: str) -> None:
    """Write ``Cat``, which the mapping names and which does not allOf ``Animal``, into the union under the option.

    Without it the union is ``Dog | Bird``, as in 0.112.0, and ``{"kind": "cat"}`` is refused. With it the union is
    ``Dog | Bird | Cat`` and ``Cat.kind`` is ``Literal['cat']``, also where ``Cat`` is in another file; ``Bird``,
    which the mapping does not name, keeps its schema-name tag either way.
    """
    run_main_and_assert(
        input_path=DATA_PATH / f"{document}.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*COMMON_ARGS, *OPTION_SETS[option_set]],
    )
    with _generated_model(output_file, f"discriminator_mapped_variants_{document}", "Owner") as owner:
        adapter = pydantic.TypeAdapter(owner)
        verdicts = "".join(f"{json.dumps(payload)}: {_verdict(adapter, payload)}\n" for payload in DOCUMENTS)
    assert_output(verdicts, name="payloads")


@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_mapped_variants_reach_the_usage_sides(output_file: Path, option_set: str) -> None:
    """Follow the added variant in the walk of ``--open-enums responses``, which reads the same union.

    ``Cat`` is reached from the response only through the union, so its ``color`` enum is opened under the option and
    stays an ``Enum`` without it.
    """
    run_main_and_assert(
        input_path=DATA_PATH / "beside_subtypes.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*COMMON_ARGS, "--open-enums", "responses", *OPTION_SETS[option_set]],
    )


def test_mapped_variants_leave_other_unions_alone(output_file: Path) -> None:
    """Write the same models with and without the option where it adds no schema to a union.

    ``vehicle``: the mapping names every subtype (``Boat``, which no mapping names and which does not allOf the base,
    stays out). ``shape``: no schema allOfs the base, so the union is its mapping, as before. ``plant``: subtypes and
    no mapping.
    """
    for option_set in OPTION_SETS.values():
        run_main_and_assert(
            input_path=DATA_PATH / "controls.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[*COMMON_ARGS, *option_set],
            name="model",
        )


@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_mapped_variants_one_member_set_per_base(output_file: Path, option_set: str) -> None:
    """Give every field of the base the same members when the mapped file declares another subtype of it.

    ``Cat`` is in a file that also declares ``Bird``, an allOf subtype of ``Animal``. Under the option ``Holder.pets``
    and ``Holder.pet`` both hold ``Dog | Bird | Cat``: the mapped file is loaded before the first union reads the
    subtypes of ``Animal``, so ``pets`` does not miss ``Bird``. Without it both hold ``Dog``, as in 0.112.0.
    """
    run_main_and_assert(
        input_path=DATA_PATH / "late_subtype.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*COMMON_ARGS, *OPTION_SETS[option_set]],
    )


@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_mapped_variants_one_member_set_for_the_usage_sides(output_file: Path, option_set: str) -> None:
    """Give the walk of ``--open-enums responses`` the members the union has when the mapped file declares a subtype.

    A request sends ``Animal`` and a response ``Bird``, an allOf subtype of ``Animal`` in the file that the mapping
    names for ``cat`` and the only holder of the enum ``State``. Under the option the walk reads that file before the
    members of ``Animal``, so the request reaches ``Bird`` as ``Holder.pet`` does and ``State`` stays an ``Enum``.
    Without it the walk reads the members of ``Animal`` first and opens ``State``, as in 0.112.0.
    """
    run_main_and_assert(
        input_path=DATA_PATH / "request_side_subtype.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*COMMON_ARGS, "--open-enums", "responses", *OPTION_SETS[option_set]],
    )


def test_mapped_variants_leave_a_mapped_file_unread(output_file: Path) -> None:
    """Read no file that ``--external-ref-mapping`` maps for the members of a base: its classes are imported.

    ``Cat`` is imported from ``shared.models`` and the union is ``Dog | Cat``: ``Bird``, which the mapped file
    declares, is not added, as no other reference reads that file either.
    """
    run_main_and_assert(
        input_path=DATA_PATH / "late_subtype.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=[*COMMON_ARGS, OPTION, "--external-ref-mapping", "late_subtype_cat.yaml=shared.models"],
    )


def test_mapped_variants_unread_mapped_document_warns_in_the_usage_walk(output_file: Path) -> None:
    """Warn that the walk of ``--open-enums responses`` cannot read ``Animal`` and still write ``Keep``.

    The mapping names a document that does not exist. Reading its members is a read of the walk like any other, so
    the walk keeps its conservative result instead of failing before the schemas are selected.
    """
    with pytest.warns(DanglingRefWarning, match=r"--open-enums responses cannot read the schema"):
        run_main_and_assert(
            input_path=DATA_PATH / "mapped_document_missing.yaml",
            output_path=output_file,
            input_file_type="openapi",
            extra_args=[*COMMON_ARGS, OPTION, "--open-enums", "responses", "--openapi-include-schemas", "Keep"],
        )


def _verdict(adapter: pydantic.TypeAdapter[object], document: object) -> str:
    """Return the class a document parses to, or the sorted error types it is refused with."""
    try:
        parsed = adapter.validate_python(document)
    except pydantic.ValidationError as error:
        return "refused " + ",".join(sorted({detail["type"] for detail in error.errors()}))
    return f"accepted {parsed!r}"
