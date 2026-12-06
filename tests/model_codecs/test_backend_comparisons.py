"""Compare the builtin codecs generated for all five model backends over one set of wire cases."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.api_generation.support.model_codec_builtin import backend_comparison_report
from tests.capabilities import needs
from tests.conftest import assert_output

DATA = Path(__file__).parents[1] / "data"
CODECS = DATA / "generation_platform/codecs"


@needs("public-missing-sentinel")
@pytest.mark.parametrize(
    ("source", "cases"),
    [
        ("pydantic/pets", "backends"),
        ("pydantic/containers", "containers"),
        ("pydantic/names", "names"),
        ("pydantic/names", "names-noalias"),
    ],
)
def test_backend_comparisons(source: str, cases: str, tmp_path: Path) -> None:
    """Decode and echo the same wire values through every backend, grouping the backends whose outcome agrees."""
    assert_output(
        backend_comparison_report(CODECS / f"{source}.yaml", CODECS / "structural" / f"{cases}.json", tmp_path)
    )
