"""Print the tests of scripts/ that a pull request leaves out on a Python other than `SCRIPTS_PYTHON`, one per line.

They are the modules ``scripts`` of tests/os_selection.toml names, then as ``!test`` the tests of them that this Python
runs and `SCRIPTS_PYTHON` skips, which would run nowhere otherwise: an ``--exclude`` list of
scripts/select_ci_test_shard.py (the shard selection of .github/workflows/test.yaml).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.check_source_rules import Tree
from scripts.os_selection import ROOT, SELECTION, Selection
from tests.capabilities import expected_environment_facts, missing

SCRIPTS_PYTHON = "3.14"
"""The Python that runs the tests of scripts/ in a pull request."""


def left_out(selection: Selection) -> list[str]:
    """Return the modules to leave out and the tests to keep; one with a ``pytest.param`` to keep is kept whole."""
    modules = selection.script_modules()
    here = expected_environment_facts()
    there = {**here, "python": SCRIPTS_PYTHON}
    kept = {
        need.test
        for need in Tree(selection.root, modules).test_needs
        if missing(tuple(need.names), there) and not missing(tuple(need.names), here)
    }
    return [*sorted(modules), *(f"!{test}" for test in sorted(kept))]


if __name__ == "__main__":
    print(*left_out(Selection.load(SELECTION, ROOT)), sep="\n")
