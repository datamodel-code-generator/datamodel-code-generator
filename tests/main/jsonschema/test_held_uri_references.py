"""References that name a document of the run by the URI it declares as its `$id`.

A `$ref` is a URI reference: it is joined with the `$id` of its document and its dot segments are removed (RFC 3986
5.2). Up to 0.116.0 the joined URL kept them, so it matched the `$id` of no input (#7966), and a URN was read as a file
path (#7967): both runs failed. What the generator read before is still read first, so a run that worked keeps its
output and its requests.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.conftest import (
    MockHttpxResponse,
    assert_httpx_get_kwargs,
    assert_warnings_contain,
    assert_warnings_do_not_contain,
    capture_warnings,
)
from tests.main.conftest import BUILTIN_NO_TS_ARGS, JSON_SCHEMA_DATA_PATH, run_main_case

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import HttpxGetMockFactory

OUTPUT_MODEL_TYPES = (
    "pydantic_v2.BaseModel",
    "pydantic_v2.dataclass",
    "dataclasses.dataclass",
    "typing.TypedDict",
    "msgspec.Struct",
)
PUBLISHED_BASE = """{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://example.com/published/2-0-2/Base.json",
  "$defs": {"BaseFacet": {"type": "object", "properties": {"published": {"type": "integer"}}}}
}"""
"""A copy of the base document at its URL that differs from the input."""


@pytest.mark.parametrize("output_model_type", OUTPUT_MODEL_TYPES)
@pytest.mark.parametrize("identifiers", ["dots", "subdirectory", "urn"])
def test_held_uri_references(
    identifiers: str, output_model_type: str, mock_httpx_get: HttpxGetMockFactory, output_dir: Path
) -> None:
    """Read the input that declares the URI of a reference, by a pointer, by an anchor and as a whole document.

    `dots` refers to `../../2-0-2/Base.json` from a file beside the base, `subdirectory` from one in a subdirectory.
    `urn` refers to `urn:example:spec:base`, and from a file without an `$id` to the anchor of a draft 7 document
    (`$id: "#named"`).
    """
    httpx_get_mock = mock_httpx_get()
    run_main_case(
        output_dir,
        JSON_SCHEMA_DATA_PATH / f"held_uri_references_{identifiers}",
        "jsonschema",
        [*BUILTIN_NO_TS_ARGS, "--no-allow-remote-refs", "--output-model-type", output_model_type],
        force_exec_validation=True,
    )
    assert_httpx_get_kwargs(httpx_get_mock, called=False)


@pytest.mark.parametrize("inputs", ["urn_bundle", "read_first", "unread_mapping", "path_mapping"])
def test_held_uri_references_beside_others(inputs: str, mock_httpx_get: HttpxGetMockFactory, output_dir: Path) -> None:
    """Read only the reference that finds no document by the URI another input declares.

    `urn_bundle` names an anchor that a schema embedded in the base declares too. In `read_first` the file `base.json`
    beside the reference is read, although another input declares its URI. `unread_mapping` refers to files, and its
    discriminator maps the tags to URLs, which are not requested. The mapping of `path_mapping` names the `$id`s of the
    variants, which it does not read either: the output is that of 0.116.0.
    """
    httpx_get_mock = mock_httpx_get(
        *([MockHttpxResponse("https://example.com/spec/owners/v1/../units/Unit.json", "", 404)])
        if inputs == "unread_mapping"
        else ()
    )
    run_main_case(
        output_dir,
        JSON_SCHEMA_DATA_PATH / f"held_uri_references_{inputs}",
        "jsonschema",
        [*BUILTIN_NO_TS_ARGS, "--allow-remote-refs"],
        force_exec_validation=True,
    )
    assert_httpx_get_kwargs(httpx_get_mock, call_count=int(inputs == "unread_mapping"))


@pytest.mark.parametrize("option", ["default", "option"])
def test_held_uri_references_published(option: str, mock_httpx_get: HttpxGetMockFactory, output_dir: Path) -> None:
    """Read a document from its URL, as before, where the URL answers, and a URN from the input that declares it.

    The URL of `Base.json`, requested with its dot segments, serves another copy than the input, also under
    --read-refs-in-their-resources.
    """
    url = "https://example.com/published/facets/1-0-0/../../2-0-2/Base.json"
    httpx_get_mock = mock_httpx_get(MockHttpxResponse(url, PUBLISHED_BASE))
    run_main_case(
        output_dir,
        JSON_SCHEMA_DATA_PATH / "held_uri_references_published",
        "jsonschema",
        [
            *BUILTIN_NO_TS_ARGS,
            "--allow-remote-refs",
            *(["--read-refs-in-their-resources"] if option == "option" else []),
        ],
        force_exec_validation=True,
    )
    assert_httpx_get_kwargs(httpx_get_mock, expected_url=url)


@pytest.mark.parametrize("order", ["default", "document_order"])
def test_held_uri_references_anchor_twice(order: str, output_dir: Path) -> None:
    """Read an anchor two schemas declare below a URN as the document itself reads it: the last, or the first.

    The first is that of --read-dynamic-anchors-in-document-order.
    """
    options = ["--read-dynamic-anchors-in-document-order"] if order == "document_order" else []
    with pytest.warns(UserWarning, match="The anchor 'facet' is declared by more than one schema"):
        run_main_case(
            output_dir,
            JSON_SCHEMA_DATA_PATH / "held_uri_references_urn_anchor_twice",
            "jsonschema",
            [*BUILTIN_NO_TS_ARGS, "--no-allow-remote-refs", *options],
            force_exec_validation=True,
        )


@pytest.mark.parametrize("option", ["--allow-remote-refs", "--untrusted-input"])
def test_held_uri_references_outside(option: str, output_dir: Path) -> None:
    """Read the input that declares the URI under --untrusted-input, also where a file outside the input is there.

    The path `../person.json` finds a file beside the input folder, which is read first otherwise, and
    `../no_such_file.json` finds none. Inputs declare both URIs.
    """
    run_main_case(
        output_dir,
        JSON_SCHEMA_DATA_PATH / "held_uri_references_outside",
        "jsonschema",
        [*BUILTIN_NO_TS_ARGS, option],
        force_exec_validation=True,
    )


@pytest.mark.parametrize("option", ["default", "tuple"])
def test_held_uri_references_positions(option: str, mock_httpx_get: HttpxGetMockFactory, output_dir: Path) -> None:
    """Read the input that declares the URI of a position of `prefixItems`, as a reference under `items` does (#8495).

    The positions name a URL, a relative and a path-absolute reference and a URN. Only the positions of two classes are
    warned about, and not where --use-tuple-for-closed-arrays writes them as a tuple.
    """
    httpx_get_mock = mock_httpx_get()
    with capture_warnings(UserWarning) as warned:
        run_main_case(
            output_dir,
            JSON_SCHEMA_DATA_PATH / "held_uri_references_positions",
            "jsonschema",
            [
                *BUILTIN_NO_TS_ARGS,
                "--no-allow-remote-refs",
                *(["--use-tuple-for-closed-arrays"] if option == "tuple" else []),
            ],
            force_exec_validation=True,
            runtime_validation_module="Line_schema",
            runtime_validation_model_name="Line",
            runtime_validation_data={
                "ends": [{"name": "Harbour"}],
                "stop_and_depot": [{"platform": 2}, {"city": "Oslo"}],
            },
        )
    unchecked = "the positions of prefixItems are not checked"
    if option == "default":
        assert_warnings_contain(warned, f"Line.schema.json#/properties/stop_and_depot: {unchecked}")
    for name in ("ends", "depots", "zones", "from_and_to", *(["stop_and_depot"] if option == "tuple" else [])):
        assert_warnings_do_not_contain(warned, f"/{name}: {unchecked}")
    assert_httpx_get_kwargs(httpx_get_mock, called=False)


def test_held_uri_references_positions_published(mock_httpx_get: HttpxGetMockFactory, output_dir: Path) -> None:
    """Read a position from its URL, as before, where the URL answers, so the tuple of 0.117.0 stays.

    The copy at the URL is that of the input, whose own reference is read below the URL there.
    """
    freight = JSON_SCHEMA_DATA_PATH / "held_uri_references_positions_published"
    urls = {"https://example.com/freight/port": "Port.json", "https://example.com/freight/Berth.json": "Berth.json"}
    httpx_get_mock = mock_httpx_get(
        *(MockHttpxResponse(url, (freight / name).read_text(encoding="utf-8")) for url, name in urls.items())
    )
    run_main_case(
        output_dir,
        freight,
        "jsonschema",
        [*BUILTIN_NO_TS_ARGS, "--allow-remote-refs", "--use-tuple-for-closed-arrays"],
        force_exec_validation=True,
    )
    assert_httpx_get_kwargs(httpx_get_mock, call_count=2)
