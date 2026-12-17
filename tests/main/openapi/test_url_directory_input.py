"""Read an input URL whose path ends in a slash, or holds an empty segment, as the document it fetched."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.conftest import MockHttpxResponse, assert_httpx_get_kwargs
from tests.main.conftest import OPEN_API_DATA_PATH, run_main_url_and_assert

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import HttpxGetMockFactory

PARENT_DOCUMENT = """\
openapi: "3.0.0"
info:
  title: Pets
  version: 1.0.0
paths: {}
components:
  schemas:
    Pet:
      type: object
      properties:
        owner:
          $ref: "child.yaml#/components/schemas/Owner"
"""
CHILD_DOCUMENT = """\
openapi: "3.0.0"
info:
  title: Owners
  version: 1.0.0
paths: {}
components:
  schemas:
    Owner:
      type: object
      properties:
        in_dir:
          type: string
"""


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("https://example.com/schemas/", id="directory"),
        pytest.param("https://example.com/", id="host-root"),
        pytest.param("https://example.com/api//openapi.yaml", id="double-slash"),
    ],
)
def test_main_http_openapi_reads_local_refs_from_the_fetched_document_at_any_url_path(
    mock_httpx_get: HttpxGetMockFactory, output_file: Path, url: str
) -> None:
    """A URL ending in a slash or holding an empty segment is fetched once: local refs read the fetched document."""
    httpx_get_mock = mock_httpx_get(MockHttpxResponse(url, OPEN_API_DATA_PATH / "lazy_resolved_models.yaml"))

    run_main_url_and_assert(
        url=url,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--disable-timestamp"],
    )

    assert_httpx_get_kwargs(httpx_get_mock, expected_url=url, call_count=1)


def test_main_http_openapi_at_directory_url_reads_relative_refs_under_it(
    mock_httpx_get: HttpxGetMockFactory, output_file: Path
) -> None:
    """A relative ref in a document fetched from a URL ending in a slash resolves under that directory (RFC 3986)."""
    httpx_get_mock = mock_httpx_get(
        MockHttpxResponse("https://example.com/schemas/", PARENT_DOCUMENT),
        MockHttpxResponse("https://example.com/schemas/child.yaml", CHILD_DOCUMENT),
    )

    run_main_url_and_assert(
        url="https://example.com/schemas/",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--disable-timestamp"],
    )

    assert_httpx_get_kwargs(
        httpx_get_mock,
        expected_urls=["https://example.com/schemas/", "https://example.com/schemas/child.yaml"],
        call_count=2,
    )
