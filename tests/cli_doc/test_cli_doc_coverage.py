"""Tests to track CLI documentation coverage.

These tests verify that every CLI option (rows of _option_table.py) has a section in docs/cli-reference (unless in
MANUAL_DOCS). ``scripts/build_cli_docs.py`` writes the sections from the cli_doc markers of the tests, and its
``--check`` keeps the two equal.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from datamodel_code_generator.cli_options import (
    CLI_OPTION_META,
    MANUAL_DOCS,
    get_all_canonical_options,
    get_canonical_option,
)

CLI_REFERENCE = Path(__file__).parents[2] / "docs" / "cli-reference"


class TestCLIDocCoverage:
    """Documentation coverage tests."""

    def test_all_options_have_cli_doc_markers(self) -> None:
        documented = {
            get_canonical_option(option)
            for page in CLI_REFERENCE.glob("*.md")
            for option in re.findall(r"^## `(-[^`]+)`", page.read_text(encoding="utf-8"), re.MULTILINE)
        }
        missing = get_all_canonical_options() - MANUAL_DOCS - documented
        if missing:
            pytest.fail(
                "CLI options missing cli_doc marker:\n"
                + "\n".join(f"  - {opt}" for opt in sorted(missing))
                + "\n\nAdd @pytest.mark.cli_doc(...) to tests for these options, then build docs/cli-reference: "
                "pytest --collect-cli-docs -p no:xdist && python scripts/build_cli_docs.py"
            )

    def test_meta_options_not_manual(self) -> None:
        meta_options = set(CLI_OPTION_META.keys())
        overlap = meta_options & MANUAL_DOCS
        if overlap:
            pytest.fail(
                "Options in both CLI_OPTION_META and MANUAL_DOCS:\n"
                + "\n".join(f"  - {opt}" for opt in sorted(overlap))
            )
