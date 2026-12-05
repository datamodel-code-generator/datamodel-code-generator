"""Call generated clients through HTTPX2: parameters, bodies, responses, headers, options, and failures."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("httpx2")

from typing import TYPE_CHECKING, Final

from tests.api_generation.scenarios.client_allowreserved import reserved_version_report
from tests.api_generation.support.client_generation import client_readme_report
from tests.api_generation.support.client_runtime import client_copied_runtime_report
from tests.api_generation.support.client_scenarios import BACKENDS, SCENARIOS, client_runtime_report
from tests.capabilities import needs
from tests.conftest import assert_generated_modules_output, assert_output

if TYPE_CHECKING:
    from pathlib import Path


def test_client_copied_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make a real TLS call and locate the imported runtime inside the generated package."""
    monkeypatch.setenv("DATAMODEL_CODE_GENERATOR_CLIENT_COPIED_RUNTIME_E2E", "1")
    assert_output(client_copied_runtime_report(tmp_path))


# The scenarios whose generated packages import pydantic.MISSING through a pydantic_v2.dataclass backend.
# Must match the failures of a run on Pydantic 2.13.
PUBLIC_MISSING_CASES: Final = frozenset({
    "native-codec-backends",
    "multipart-kinds",
    "held-extras",
    "held-extras-forbid",
    "held-extras-allow",
    "native-boundaries",
    "missing-sentinel",
    "nullable-bodies",
    "parameter-kinds",
    "parameter-kinds-decimal",
    "parameter-kinds-literal",
    "parameter-kinds-strict",
    "signatures",
    "signatures-unpack",
    "protocol-contracts",
    "pagination-backends",
    "pagination-count-values",
    "pagination-count-defaults",
    "pagination-resume",
    "stream-backends",
    "ndjson-backends",
    "tools",
    "tools-extras",
    "tools-strict",
    "tools-mcp",
    "asyncapi-subclass-sends",
    "cache-backends",
    "evolution",
    "fields",
    "webhook-backends",
    "unions",
    "unions-legacy",
    "unions-split",
})
PUBLIC_MISSING = needs("public-missing-sentinel")


@pytest.mark.parametrize(
    "case",
    [
        *(pytest.param(case, marks=PUBLIC_MISSING) for case in SCENARIOS if case in PUBLIC_MISSING_CASES),
        *(case for case in SCENARIOS if case not in PUBLIC_MISSING_CASES),
        "allowreserved-path-30-shorthand",
        "allowreserved-path-31-shorthand",
        "allowreserved-path-32-unknown",
    ],
)
def test_client_runtime(case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Generate each client and exercise real TLS exchanges and injected failures in both execution modes."""
    isolated = {"http_proxy", "https_proxy", "all_proxy", "no_proxy", "ssl_cert_file", "ssl_cert_dir", "request_method"}
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "ambient-ca-does-not-exist.pem"))
    for key in tuple(os.environ):
        if key.casefold() in isolated:
            monkeypatch.delenv(key)
    monkeypatch.setenv("NO_PROXY", "*")
    if case.endswith(("-shorthand", "-unknown")):
        case, _, variant = case.rpartition("-")
        version = "3.10.0" if variant == "unknown" else f"3.{case[-1]}"
        modules, report = reserved_version_report(case, version, BACKENDS, tmp_path)
        assert_generated_modules_output(modules)
        assert_output(report)
        return
    assert_output(client_runtime_report(case, tmp_path), varies_with=("windows",))


@pytest.mark.parametrize("case", ["pets", "auth", "streams", "sockets", "ndjson-split", "asyncapi-market-v3"])
def test_client_readme_examples(case: str, tmp_path: Path) -> None:
    """Run the quick start, asynchronous, and error examples of a client README as far as they run without an API.

    The quick start calls the first operation that is a plain request and response; a client without one opens the
    first operation that has a WebSocket or stream helper through that helper, as WebSockets and streams are read.
    """
    assert_output(client_readme_report(case, tmp_path))
