"""Detecting XML Schema must preserve the location of a file's dependencies."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from datamodel_code_generator.__main__ import Exit
from tests.main.conftest import XML_SCHEMA_DATA_PATH, run_main_and_assert

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    "filename",
    [
        "include_local_elements.xsd",
        "import_namespace.xsd",
        "schema_composition.xsd",
        "simple_content_inheritance/redefined.xsd",
        "versioning_include.xsd",
        "purchase_order.xsd",
        "fixed_decimal.xsd",
    ],
)
def test_detected_schema_matches_explicit(filename: str, output_file: Path) -> None:
    """Resolve includes, imports, redefinitions and overrides beside the detected file (#7890)."""
    for input_type in ("xmlschema", "auto"):
        run_main_and_assert(
            input_path=XML_SCHEMA_DATA_PATH / filename,
            input_file_type=input_type,
            output_path=output_file,
            name="model",
        )


@pytest.mark.parametrize("untrusted", [False, True])
def test_detected_schema_blocks_outside_input(
    untrusted: bool, tmp_path: Path, output_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An inferred source must honour both the base directory and the untrusted input boundary."""
    project = tmp_path / "project"
    project.mkdir()
    root = project / "order.xsd"
    location = "types.xsd" if untrusted else "../types.xsd"
    root.write_text(
        f'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"><xs:include schemaLocation="{location}"/></xs:schema>',
        encoding="utf-8",
    )
    (project / location).write_text('<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"/>', encoding="utf-8")
    run_main_and_assert(
        input_path=root,
        input_file_type="auto",
        output_path=output_file,
        extra_args=["--untrusted-input"] if untrusted else [],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=(
            "is refused under --untrusted-input" if untrusted else "Blocked unsafe XML Schema schemaLocation"
        ),
        output_should_not_exist=True,
    )


def test_anonymous_xml_keeps_its_source(output_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A text read from stdin has no input filename to add to its source."""
    run_main_and_assert(
        stdin_path=XML_SCHEMA_DATA_PATH / "fixed_decimal.xsd",
        monkeypatch=monkeypatch,
        input_file_type="auto",
        output_path=output_file,
    )


@pytest.mark.parametrize("sibling", [True, False])
def test_detected_schema_keeps_accepted_location(sibling: bool, tmp_path: Path, output_file: Path) -> None:
    """Keep a location already inside the input directory, even if the named file is absent."""
    project = tmp_path / "schemas"
    nested = project / "schemas"
    nested.mkdir(parents=True)
    document = project / "order.xsd"
    order = (XML_SCHEMA_DATA_PATH / "purchase_order.xsd").read_text(encoding="utf-8")
    common = (XML_SCHEMA_DATA_PATH / "common.xsd").read_text(encoding="utf-8")
    if sibling:
        (project / "common.xsd").write_text(common, encoding="utf-8")
    (nested / "common.xsd").write_text(common.replace("[A-Z]{2}", "[a-z]{3}"), encoding="utf-8")
    document.write_text(order, encoding="utf-8")
    run_main_and_assert(input_path=document, input_file_type="xmlschema", output_path=output_file, name="model")
    document.write_text(
        order.replace('schemaLocation="common.xsd"', 'schemaLocation="schemas/common.xsd"'), encoding="utf-8"
    )
    run_main_and_assert(input_path=document, input_file_type="auto", output_path=output_file, name="model")
