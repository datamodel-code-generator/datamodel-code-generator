"""Compare parameter styles, media types, and the runtime's imports and derived modules against expectations."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts import build_stdlib_codecs
from tests.api_generation.support.model_codec_reports import (
    alias_hint_report,
    media_report,
    parameter_decoding_report,
    parameter_encoding_report,
    runtime_import_report,
)
from tests.conftest import assert_output

DATA = Path(__file__).parents[1] / "data"
CODECS = DATA / "generation_platform/codecs"
EXPECTED = DATA / "expected/main/generation_platform/codecs"
RUNTIME = Path(__file__).parents[2] / "src/datamodel_code_generator/_runtime"


def test_parameter_style_encoding() -> None:
    assert_output(parameter_encoding_report(CODECS / "parameter-encoding.json"))


def test_parameter_raw_decoding() -> None:
    assert_output(parameter_decoding_report(CODECS / "parameter-decoding.json"))


def test_media_types_and_error_records() -> None:
    assert_output(media_report(CODECS / "media-types.json"))


def test_wire_alias_hints() -> None:
    assert_output(alias_hint_report())


def test_runtime_imports_stay_embeddable() -> None:
    assert_output(runtime_import_report(RUNTIME))


@pytest.mark.allow_direct_assert(
    "a stored failing status would let --inline-snapshot=fix accept a drift of the generated files"
)
def test_stdlib_codecs_match_their_source(capsys: pytest.CaptureFixture[str]) -> None:
    status = build_stdlib_codecs.main(["--check"])
    stderr = capsys.readouterr().err
    assert status == 0, stderr
    assert_output(f"status: {status}\n{stderr}")
