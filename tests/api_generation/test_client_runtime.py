"""Call generated clients through HTTPX2: parameters, bodies, responses, headers, options, and failures."""

from __future__ import annotations

import os

import pytest

pytest.importorskip("httpx2")

from typing import TYPE_CHECKING, Final

from tests.api_generation.scenarios.client_allowreserved import reserved_version_report
from tests.api_generation.scenarios.client_event_streams_text import object_schema_text, open_feed, raw_events
from tests.api_generation.scenarios.client_not_modified import (
    cache_not_modified,
    declared_not_modified,
    declared_redirects,
    paged_not_modified,
)
from tests.api_generation.support.client_generation import client_readme_report
from tests.api_generation.support.client_runtime import client_copied_runtime_report, generated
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
    "body-mappings",
    "body-mappings-refused",
    "webhook-backends",
    "unions",
    "unions-legacy",
    "unions-split",
})
PUBLIC_MISSING = needs("public-missing-sentinel")
HTTPX2_VERSION_FACTS: Final = {
    "native-wire": ("httpx2-returns-unusable-redirect",),
    "sockets": ("httpx2-wraps-reader-failure",),
}
"""The cases whose report depends on the httpx2 version, with the capabilities that say how."""


def _isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the ambient proxies, certificates and request method out of a client's exchanges."""
    isolated = {"http_proxy", "https_proxy", "all_proxy", "no_proxy", "ssl_cert_file", "ssl_cert_dir", "request_method"}
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "ambient-ca-does-not-exist.pem"))
    for key in tuple(os.environ):
        if key.casefold() in isolated:
            monkeypatch.delenv(key)
    monkeypatch.setenv("NO_PROXY", "*")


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
    _isolate(tmp_path, monkeypatch)
    if case.endswith(("-shorthand", "-unknown")):
        case, _, variant = case.rpartition("-")
        version = "3.10.0" if variant == "unknown" else f"3.{case[-1]}"
        modules, report = reserved_version_report(case, version, BACKENDS, tmp_path)
        assert_generated_modules_output(modules)
        assert_output(report)
        return
    assert_output(client_runtime_report(case, tmp_path), varies_with=("windows", *HTTPX2_VERSION_FACTS.get(case, ())))


@pytest.mark.parametrize("case", ["pets", "auth", "streams", "sockets", "ndjson-split", "asyncapi-market-v3"])
def test_client_readme_examples(case: str, tmp_path: Path) -> None:
    """Run the quick start, asynchronous, and error examples of a client README as far as they run without an API.

    The quick start calls the first operation that is a plain request and response; a client without one opens the
    first operation that has a WebSocket or stream helper through that helper, as WebSockets and streams are read.
    """
    assert_output(client_readme_report(case, tmp_path))


def test_declared_not_modified_returns_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Return None for a 304 an operation declares, with or without content or a configured status, and a 200's model.

    Both execution modes take it, and the response view keeps the 304.
    """
    _isolate(tmp_path, monkeypatch)
    assert_output(generated("not-modified", "pydantic_v2.BaseModel", tmp_path / "package", declared_not_modified))


def test_pager_stops_at_bodyless_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Raise an unexpected status failure when a pager's next page is a declared bodyless 304 or 204, in both modes."""
    _isolate(tmp_path, monkeypatch)
    assert_output(generated("not-modified", "pydantic_v2.BaseModel", tmp_path / "package", paged_not_modified))


def test_declared_redirect_still_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Raise for a declared exact redirect or 3XX range, and for a 304 the operation does not declare."""
    _isolate(tmp_path, monkeypatch)
    assert_output(generated("not-modified", "pydantic_v2.BaseModel", tmp_path / "package", declared_redirects))


def test_cache_helper_declared_not_modified(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Revalidate through the cache helper of an operation declaring a 304, which answers from its stored entry."""
    _isolate(tmp_path, monkeypatch)
    assert_output(generated("not-modified", "pydantic_v2.BaseModel", tmp_path / "package", cache_not_modified))


def test_event_stream_schema_streams_raw_events(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Stream a 3.1 event stream's events with their data as text, for a string, an empty, and no schema.

    Both execution modes stream it, and the operation's own method still reads the whole body.
    """
    _isolate(tmp_path, monkeypatch)
    assert_output(generated("event-streams-text", "pydantic_v2.BaseModel", tmp_path / "package", raw_events))


def test_event_stream_schema_yields_before_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Give the first event of a feed whose body has not ended, and end it with close(), in both modes."""
    _isolate(tmp_path, monkeypatch)
    assert_output(generated("event-streams-text", "pydantic_v2.BaseModel", tmp_path / "package", open_feed))


def test_event_stream_object_schema_keeps_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep each event's data as text where the 3.1 response names an object schema for the whole body."""
    _isolate(tmp_path, monkeypatch)
    assert_output(generated("event-streams-text", "pydantic_v2.BaseModel", tmp_path / "package", object_schema_text))
