"""Call generated clients through HTTPX2: request encoding, response dispatch, and injected failure paths."""

from __future__ import annotations

import gzip
import importlib
import inspect
import json
import re
import typing
import zlib
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

import httpx2

from datamodel_code_generator import Error
from tests.api_generation.scenarios.client_allowreserved import reserved_paths
from tests.api_generation.scenarios.client_asyncapi_sockets import (
    asyncapi_connections,
    asyncapi_enum_tag_sends,
    asyncapi_handshake,
    asyncapi_handshake_models,
    asyncapi_message_codecs,
    asyncapi_messages,
    asyncapi_optional_tags,
    asyncapi_perspective,
    asyncapi_schema_formats,
    asyncapi_serverless,
    asyncapi_sockets,
    asyncapi_subclass_sends,
    asyncapi_union_sends,
)
from tests.api_generation.scenarios.client_asyncapi_streams import asyncapi_event_unions, asyncapi_events
from tests.api_generation.scenarios.client_auth_errors import auth_errors
from tests.api_generation.scenarios.client_auth_flows import auth_flows
from tests.api_generation.scenarios.client_auth_values import auth_parameters, auth_shared_wire, auth_values
from tests.api_generation.scenarios.client_bodies import bodies
from tests.api_generation.scenarios.client_body_replay import body_replay, multipart_replay
from tests.api_generation.scenarios.client_body_replay_faults import body_replay_faults
from tests.api_generation.scenarios.client_caching import cache_backends, cache_stores, caching
from tests.api_generation.scenarios.client_call_layers import call_layers
from tests.api_generation.scenarios.client_compression import compression
from tests.api_generation.scenarios.client_deadline_cleanup import deadline_cleanup
from tests.api_generation.scenarios.client_deadline_options import deadline_options
from tests.api_generation.scenarios.client_deadline_races import deadline_races
from tests.api_generation.scenarios.client_deadline_streams import deadline_streams
from tests.api_generation.scenarios.client_error_copies import error_copies
from tests.api_generation.scenarios.client_fields import fields, optional_models, stripped_fields, stripped_nullable
from tests.api_generation.scenarios.client_headers import headers, native_boundaries
from tests.api_generation.scenarios.client_held_extras import held_extras
from tests.api_generation.scenarios.client_hooks import hooks
from tests.api_generation.scenarios.client_item_streams import item_streams
from tests.api_generation.scenarios.client_mapping_annotations import mapping_annotation_of_lists, mapping_annotations
from tests.api_generation.scenarios.client_missing_sentinel import missing_members
from tests.api_generation.scenarios.client_mock_transport import mock_transport
from tests.api_generation.scenarios.client_multipart import (
    kinded_parts,
    media_text_parts,
    multipart,
    split_parts,
    text_files,
)
from tests.api_generation.scenarios.client_naming import (
    naming,
    naming_full_path,
    naming_parent_prefixed,
    naming_primary_first,
    naming_snake,
)
from tests.api_generation.scenarios.client_native import native_codec_backends, native_faults, native_wire
from tests.api_generation.scenarios.client_nullable_enums import nullable_enums
from tests.api_generation.scenarios.client_nullable_parameters import nullable_bodies, nullable_parameters
from tests.api_generation.scenarios.client_oauth_client_credentials import oauth_client_credentials
from tests.api_generation.scenarios.client_oauth_refresh import oauth_refresh
from tests.api_generation.scenarios.client_pagination import pagination, pagination_backends, pagination_limits
from tests.api_generation.scenarios.client_pagination_count_values import (
    pagination_count_defaults,
    pagination_count_values,
    pagination_exact_totals,
)
from tests.api_generation.scenarios.client_pagination_counts import pagination_counts
from tests.api_generation.scenarios.client_pagination_links import pagination_links
from tests.api_generation.scenarios.client_pagination_null_body import pagination_null_body
from tests.api_generation.scenarios.client_pagination_resume import pagination_resume
from tests.api_generation.scenarios.client_pagination_sessions import pagination_auth, pagination_sessions
from tests.api_generation.scenarios.client_pagination_targets import (
    pagination_paths,
    pagination_querystring,
    pagination_targets,
    path_arguments,
)
from tests.api_generation.scenarios.client_parameter_kinds import parameter_kinds
from tests.api_generation.scenarios.client_polling import polling
from tests.api_generation.scenarios.client_polling_resume import polling_resume
from tests.api_generation.scenarios.client_protocol_contracts import protocol_contracts
from tests.api_generation.scenarios.client_protocol_errors import protocol_errors
from tests.api_generation.scenarios.client_query import bracketed, free_objects, item_or_array, query
from tests.api_generation.scenarios.client_quoted_aliases import quoted_aliases
from tests.api_generation.scenarios.client_raw import raw
from tests.api_generation.scenarios.client_redirects import head_redirects, redirects
from tests.api_generation.scenarios.client_regressions import (
    json_decode_errors,
    modelless_bodies,
    no_success,
    route_text,
)
from tests.api_generation.scenarios.client_required_defaults import asyncapi_required_sends, required_defaults
from tests.api_generation.scenarios.client_response_keys import response_keys
from tests.api_generation.scenarios.client_retry_boundaries import retry_boundaries
from tests.api_generation.scenarios.client_retry_calls import retry_calls
from tests.api_generation.scenarios.client_retry_errors import retry_errors
from tests.api_generation.scenarios.client_retry_options import retry_options
from tests.api_generation.scenarios.client_retry_policy import retry_policy
from tests.api_generation.scenarios.client_signatures import keywords, signatures
from tests.api_generation.scenarios.client_sockets import sockets
from tests.api_generation.scenarios.client_stream_lifetimes import stream_lifetimes
from tests.api_generation.scenarios.client_stream_resume import stream_resume
from tests.api_generation.scenarios.client_streams import (
    ndjson,
    ndjson_backends,
    ndjson_split,
    stream_backends,
    streams,
)
from tests.api_generation.scenarios.client_streams import stream_lifetimes as event_stream_lifetimes
from tests.api_generation.scenarios.client_tool_server import tool_descriptions, tool_patterns, tool_server
from tests.api_generation.scenarios.client_tools import (
    tool_described,
    tool_extras,
    tool_not_tools,
    tool_strict,
    tool_untrusted,
    tools,
)
from tests.api_generation.scenarios.client_unions import (
    allof_nested_sites,
    allof_polymorphism,
    allof_shapes,
    allof_sites,
    allof_things,
    copied_unions,
    enum_tag_bodies,
    listed_schemas,
    merged_listed_schemas,
    nullable_pets,
    nullable_unions,
    split_unions,
    unions,
)
from tests.api_generation.scenarios.client_uploads import upload_compression, uploads, uploads_oauth
from tests.api_generation.scenarios.client_webhook_adapters import (
    webhook_adapter_imports,
    webhook_adapters,
    webhook_mapped_backends,
    webhook_unsigned,
)
from tests.api_generation.scenarios.client_webhook_contracts import webhook_contracts
from tests.api_generation.scenarios.client_webhook_errors import webhook_errors
from tests.api_generation.scenarios.client_webhook_public_keys import webhook_public_keys
from tests.api_generation.scenarios.client_webhooks import webhook_backends, webhook_verification
from tests.api_generation.support.client_evolution import evolution
from tests.api_generation.support.client_runtime import (
    Exchange,
    abroken,
    agreeing_backends,
    arecord,
    argument,
    broken,
    chunked_response,
    failing,
    generated,
    injected,
    json_response,
    outcome,
    raw_response,
    record,
    request_body,
    run,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import ModuleType


def _modules(package: ModuleType, *names: str) -> list[ModuleType]:
    return [importlib.import_module(f"{package.__name__}.{name}") for name in names]


def _error_copies(package: ModuleType, lines: list[str]) -> None:
    errors, responses = _modules(package, "errors", "responses")
    protocols = _modules(package, "protocols")[0] if "ProtocolDataError" in errors.__all__ else None
    error_copies(errors, responses, protocols, lines)


def _pet(package: ModuleType, operation: str) -> object:
    return argument(package, operation, "path", "petId", 3)


def _trace(package: ModuleType, value: str = "t") -> object:
    return argument(package, "listPets", "header", "X-Trace", value)


def _options(package: ModuleType, lines: list[str]) -> None:
    (options,) = _modules(package, "options")
    selection = options.ServerSelection
    for label, build in (
        ("server and base_url", lambda: options.RequestOptions(server=selection(), base_url="https://a.example.com")),
        ("client server and base_url", lambda: package.Client(server=selection(), base_url="https://a.example.com")),
        ("server index", lambda: selection(index=-1)),
        ("server variables", lambda: selection(variables={"region": 1})),
        ("server", lambda: selection(index=0, variables={"region": "eu"})),
    ):
        record(lines, f"options {label}", build)


def _headers(package: ModuleType, lines: list[str]) -> None:
    (responses,) = _modules(package, "responses")
    view = responses.HeadersView([("Set-Cookie", "a=1"), ("X-Id", "7"), ("set-cookie", "b=2")])
    lines.extend((
        f"  headers {view!r} {len(view)} {list(view)} {view.items()}",
        f"  headers get {view.get('SET-COOKIE')} {view.get('x-missing')} {view.get_all('set-cookie')}",
        f"  headers contains {'x-id' in view} {'missing' in view} {5 in view}",
        f"  headers equal {view == responses.HeadersView(view.items())} {view == 5}",
        f"  headers hash {hash(view) == hash(responses.HeadersView(view.items()))}",
    ))


def _errors(package: ModuleType, lines: list[str]) -> None:
    (errors,) = _modules(package, "errors")
    record(lines, "error condition", lambda: errors.ConfigurationError(reason="invalid_value"))
    error = errors.SDKError()
    lines.append(f"  error bare {error} {error.reason} {errors.APIConnectionError()}")


def _lifecycle(package: ModuleType, lines: list[str]) -> None:
    owned = package.Client()
    owned.close()
    owned.close()
    borrowed_http = httpx2.Client()
    with package.Client(http_client=borrowed_http):
        pass
    lines.append(f"  lifecycle borrowed closed {borrowed_http.is_closed}")
    borrowed_http.close()
    record(lines, "client http_client", lambda: package.Client(http_client="http"))
    lines.append(f"  client unknown keyword {outcome(lambda: package.Client(options='fast'))}")


def _list_pets(package: ModuleType, api: Any, exchange: Exchange, lines: list[str]) -> None:
    types, errors = _modules(package, "types.pets", "errors")
    limit = argument(package, "listPets", "query", "limit", 5)
    labels = argument(package, "listPets", "query", "tags", ["a b", "c"])
    trace = argument(package, "listPets", "header", "X-Trace", "t1")
    session = argument(package, "listPets", "cookie", "session", "s1")
    headers = {"X-Rate": "10", "X-Next": "abc", "X-Request-Id": "req-1"}
    pets = [{"id": 1, "name": "cat", "tag": None}]
    exchange.respond(json_response(200, pets, **headers))
    record(lines, "list", lambda: api.pets.list_pets(limit=limit, labels=labels, X_Trace=trace, session=session))
    exchange.respond(json_response(200, pets))
    for label, value in (
        ("cookie as given", "a%20b+c"),
        ("cookie delimiter", "a;b"),
        ("cookie non-ASCII", "caf\u00e9"),
    ):
        cookie = argument(package, "listPets", "cookie", "session", value)
        record(lines, label, lambda cookie=cookie: api.pets.list_pets(X_Trace=trace, session=cookie))
    exchange.respond(json_response(200, pets, **{"X-Rate": "10"}))
    response = record(lines, "list response", lambda: api.pets.with_response.list_pets(X_Trace=trace))
    info = response.info
    lines.append(f"  info {info.status_code} {info.content_type} {info.request_id} {info.headers!r}")
    for name in ("X-Next", "x-rate", "X-Other"):
        record(lines, f"header {name}", lambda name=name: types.decode_list_pets_header(info, name=name))
    for label, extra in (("missing", {}), ("invalid", {"X-Rate": "many"})):
        exchange.respond(json_response(200, pets, **extra))
        response = api.pets.with_response.list_pets(X_Trace=trace)
        record(
            lines,
            f"header {label}",
            lambda response=response: types.decode_list_pets_header(response.info, name="X-Rate"),
        )
    exchange.respond(lambda _: httpx2.Response(200, headers=[("X-Rate", "1"), ("X-Rate", "2")], json=pets))
    response = api.pets.with_response.list_pets(X_Trace=trace)
    record(lines, "header repeated", lambda: types.decode_list_pets_header(response.info, name="X-Rate"))
    for label, responder, attempts in (
        ("error", json_response(500, {"code": 7, "message": "boom"}), 3),
        ("error syntax", raw_response(500, b"{", "application/json"), 3),
        ("error media", raw_response(503, b"down", "text/plain"), 3),
        ("error bare", raw_response(502, b"down"), 3),
        ("error long", raw_response(500, b"y" * 600, "text/plain"), 3),
        ("redirect", raw_response(302, b"", Location="https://elsewhere.example.com"), 1),
        ("success default", json_response(201, {"code": 1}), 1),
        ("success media", raw_response(200, b"[]"), 1),
        ("success syntax", raw_response(200, b"[", "application/json"), 1),
        ("success value", json_response(200, [{"id": "one"}]), 1),
        ("success empty", raw_response(204), 1),
    ):
        exchange.respond(*((responder,) * attempts))
        error = record(lines, f"list {label}", lambda: api.pets.list_pets(X_Trace=trace))
        if error is None and label == "redirect":
            exchange.respond(raw_response(302, b"", Location="https://elsewhere.example.com"))
            try:
                api.pets.list_pets(X_Trace=trace)
            except Exception as failure:  # ruff: ignore[catch-exception-or-base-exception]
                lines.append(f"  redirect info {failure.status_code} {failure.headers!r}")
        if error is None and label == "error":
            exchange.respond(*((json_response(500, {"code": 7}),) * 3))
            try:
                api.pets.list_pets(X_Trace=trace)
            except errors.InternalServerError as failure:
                lines.append(
                    f"  error info {failure.status_code} {failure.headers!r} {failure.request_id} "
                    f"{failure.reason} {failure.body!r}"
                )
                record(
                    lines,
                    "header error",
                    lambda failure=failure: types.decode_list_pets_header(failure.info, name="X-Next"),
                )
    unset = importlib.import_module(f"{package.__name__}.options").UNSET
    record(lines, "list missing", lambda: api.pets.list_pets(X_Trace=unset))
    record(lines, "list invalid", lambda: api.pets.list_pets(X_Trace=_trace(package, "line\nbreak")))
    record(lines, "list lone surrogate", lambda: api.pets.list_pets(X_Trace="x\ud800"))


def _create_pet(package: ModuleType, api: Any, exchange: Exchange, lines: list[str]) -> None:
    text = request_body(package, "createPet", "text/plain", "bird")
    created = {"id": 2, "name": "dog"}
    exchange.respond(json_response(201, created), json_response(201, created), json_response(201, created))
    dog = request_body(package, "createPet", "application/json", {"name": "dog"})
    record(lines, "create", lambda: api.pets.create_pet(body=dog, media_type="application/json"))
    native = request_body(package, "createPet", "application/json", {"name": "dog", "tag": "x"})
    record(lines, "create native", lambda: api.pets.create_pet(body=native, media_type="Application/JSON"))
    record(lines, "create text", lambda: api.pets.create_pet(body=text, media_type="text/plain"))
    record(lines, "create missing media", lambda: api.pets.create_pet(body=native))
    unset = importlib.import_module(f"{package.__name__}.options").UNSET
    record(lines, "create without body", lambda: api.pets.create_pet(body=unset))
    record(lines, "create undeclared media", lambda: api.pets.create_pet(body=native, media_type="text/csv"))
    record(lines, "create invalid media", lambda: api.pets.create_pet(body=native, media_type="not media"))
    record(lines, "create invalid body", lambda: api.pets.create_pet(body=object(), media_type="application/json"))
    exchange.respond(json_response(422, {"code": 22}))
    record(lines, "create rejected", lambda: api.pets.create_pet(body=native, media_type="application/json"))


def _get_pet(package: ModuleType, api: Any, exchange: Exchange, lines: list[str]) -> None:
    pet = {"id": 3, "name": "fox"}
    for label, responder, media in (
        ("get", json_response(200, pet), None),
        ("get again", json_response(200, pet), None),
        ("get text", raw_response(200, b"fox", "text/plain; charset=latin-1"), "text/plain"),
        ("get flowed", raw_response(200, b"fox", "text/plain; format=flowed"), "text/plain"),
        ("get text mismatch", json_response(200, pet), "text/plain"),
        ("get missing", raw_response(404), None),
        ("get missing body", raw_response(404, b"gone", "text/plain"), None),
        ("get created", json_response(201, pet), None),
    ):
        exchange.respond(responder)
        record(
            lines,
            label,
            lambda media=media: api.pets.get_pet(petId=_pet(package, "getPet"), response_media_type=media),
        )
    pet = _pet(package, "getPet")
    record(lines, "get undeclared", lambda: api.pets.get_pet(petId=pet, response_media_type="image/png"))
    record(lines, "get invalid", lambda: api.pets.get_pet(petId=pet, response_media_type="png"))
    exchange.respond(raw_response(204), injected(raw_response(204, b"x", "text/plain")), raw_response(200))
    deleted = _pet(package, "DELETE /pets/{petId}")
    record(lines, "delete", lambda: api.pets.delete_pets_by_pet_id(petId=deleted))
    record(lines, "delete body", lambda: api.pets.delete_pets_by_pet_id(petId=deleted))
    record(lines, "delete ok", lambda: api.pets.delete_pets_by_pet_id(petId=deleted))
    exchange.respond(raw_response(200, ETag='"v1"'))
    response = record(lines, "head", lambda: api.pets.with_response.head_pet(petId=_pet(package, "headPet")))
    types = importlib.import_module(f"{package.__name__}.types.pets")
    record(lines, "head etag", lambda: types.decode_head_pet_header(response.info, name="ETag"))


def _upload(package: ModuleType, api: Any, exchange: Exchange, lines: list[str]) -> None:
    exchange.respond(raw_response(200, b"\x89PNG", "image/png"), raw_response(200, b"{}", "application/json"))
    pet = _pet(package, "uploadPhoto")
    record(lines, "upload", lambda: api.pets.photos.upload(petId=pet, body=b"\x00\x01"))
    record(lines, "upload empty", lambda: api.pets.photos.upload(petId=pet))
    record(lines, "upload text", lambda: api.pets.photos.upload(petId=pet, body="text"))
    record(lines, "upload media", lambda: api.pets.photos.upload(petId=pet, media_type="application/octet-stream"))
    _range_responses(api.pets.photos, exchange, lines, "upload", {"petId": pet})


def _servers(package: ModuleType, api_options: Any, exchange: Exchange, lines: list[str]) -> None:
    (options,) = _modules(package, "options")
    selection = options.ServerSelection
    http = exchange.client()
    pet = _pet(package, "DELETE /pets/{petId}")
    with package.Client(http_client=http, base_url="https://override.example.com/root/") as api:
        exchange.respond(raw_response(204), raw_response(204))
        record(lines, "base_url", lambda: api.pets.delete_pets_by_pet_id(petId=pet))
        eu = options.RequestOptions(server=selection(variables={"region": "eu"}))
        record(lines, "server eu", lambda: api.pets.delete_pets_by_pet_id(petId=pet, options=eu))
        for label, chosen in (
            ("server moon", selection(variables={"region": "moon"})),
            ("server zone", selection(variables={"zone": "west"})),
            ("server index", selection(index=3)),
        ):
            record(
                lines,
                label,
                lambda chosen=chosen: api.pets.delete_pets_by_pet_id(
                    petId=pet, options=options.RequestOptions(server=chosen)
                ),
            )
    http.close()
    del api_options


def _transports(package: ModuleType, api: Any, exchange: Exchange, lines: list[str]) -> None:
    for error, attempts in (
        (httpx2.ConnectError, 3),
        (httpx2.ConnectTimeout, 3),
        (httpx2.PoolTimeout, 1),
        (httpx2.WriteError, 1),
        (httpx2.WriteTimeout, 1),
        (httpx2.ReadTimeout, 1),
        (httpx2.ReadError, 1),
        (httpx2.RemoteProtocolError, 1),
    ):
        exchange.respond(*(failing(error) for _ in range(attempts)))
        record(lines, f"transport {error.__name__}", lambda: api.pets.get_pet(petId=_pet(package, "getPet")))
    exchange.respond(broken)
    record(lines, "transport broken", lambda: api.pets.get_pet(petId=_pet(package, "getPet")))


def type_checking_pets(package: ModuleType, lines: list[str]) -> None:
    """Call every pets operation, then read the root client's annotations, which name imports kept for type checkers."""
    pets(package, lines)
    record(lines, "client annotations", lambda: typing.get_type_hints(package.Client.__init__))


def pets(package: ModuleType, lines: list[str]) -> None:
    """Call every pets operation synchronously, then its async client, covering each success and failure."""
    runtime = Path(package.__file__).parent / "_runtime" / "protocols"
    optional = ("client", "caches", "options", "origins")
    (options,) = _modules(package, "options")
    lines.extend((
        f"  helper modules copied={[name for name in optional if (runtime / f'{name}.py').is_file()]}",
        f"  helper protocols keyword={'protocols' in inspect.signature(package.Client).parameters}",
    ))
    exchange = Exchange(lines)
    with (
        exchange.client() as http,
        package.Client(http_client=http, retry=options.RetryOptions(initial_delay=0)) as api,
    ):
        for step in (_list_pets, _create_pet, _get_pet, _upload, _transports):
            step(package, api, exchange, lines)
    _servers(package, None, exchange, lines)
    _options(package, lines)
    _headers(package, lines)
    _errors(package, lines)
    _lifecycle(package, lines)
    run(lambda: _async_pets(package, exchange, lines))
    run(lambda: _async_range_responses(package, lines, "pets"))


async def _async_pets(package: ModuleType, exchange: Exchange, lines: list[str]) -> None:
    (options,) = _modules(package, "options")
    http = exchange.async_client()
    trace, pet = _trace(package), _pet(package, "getPet")
    (_types,) = _modules(package, "types.pets")
    text = request_body(package, "createPet", "text/plain", "dog")
    async with package.AsyncClient(http_client=http, retry=options.RetryOptions(initial_delay=0)) as api:
        exchange.respond(json_response(200, [{"id": 1, "name": "cat"}], **{"X-Rate": "1"}))
        await arecord(lines, "async list", lambda: api.pets.list_pets(X_Trace=trace))
        exchange.respond(json_response(201, {"id": 2, "name": "dog"}))
        await arecord(
            lines, "async create", lambda: api.pets.with_response.create_pet(body=text, media_type="text/plain")
        )
        exchange.respond(failing(httpx2.ConnectError))
        await arecord(lines, "async connect", lambda: api.pets.get_pet(petId=pet))
        exchange.respond(abroken)
        await arecord(lines, "async broken", lambda: api.pets.get_pet(petId=pet))
    lines.append(f"  async borrowed closed {http.is_closed}")
    await http.aclose()
    owned = package.AsyncClient()
    await owned.aclose()
    await owned.aclose()
    transferred = exchange.async_client()
    async with package.AsyncClient(http_client=transferred):
        pass
    lines.append(f"  async borrowed second closed {transferred.is_closed}")
    await transferred.aclose()
    await arecord(lines, "async http_client", _async_invalid(package))


def _async_invalid(package: ModuleType) -> Callable[[], Any]:
    async def build() -> object:  # ruff: ignore[unused-async] - The scenario calls this factory through the async entry point.
        return package.AsyncClient(http_client=httpx2.Client())

    return build


def media(package: ModuleType, lines: list[str]) -> None:
    """Send forms, pairs, documents, and notes, and decode forms, texts, documents, and object headers."""
    _, documents = _modules(package, "types.forms", "types.documents")
    exchange = Exchange(lines)
    with exchange.client() as http, package.Client(http_client=http) as api:
        form = request_body(package, "submitForm", None, {"name": "a b", "count": 2, "labels": ["x", "y"]})
        exchange.respond(
            raw_response(200, b"name=a+b&count=2", "application/x-www-form-urlencoded"),
            raw_response(200, b"count=many", "application/x-www-form-urlencoded"),
        )
        record(lines, "form", lambda: api.forms.submit_form(body=form))
        record(lines, "form invalid", lambda: api.forms.submit_form(body=form))
        exchange.respond(
            raw_response(200, b"name=known&unknown=first&unknown=last", "application/x-www-form-urlencoded")
        )
        record(lines, "form repeated undeclared member", lambda: api.forms.submit_form(body=form))
        exchange.respond(
            raw_response(200, b"a=1&a=2&b=%20", "application/x-www-form-urlencoded"),
            raw_response(200, b"a=%zz", "application/x-www-form-urlencoded"),
        )
        record(lines, "pairs", lambda: api.forms.submit_pairs(body=(("a", "1"), ("a", "2"), ("b", " "))))
        record(lines, "pairs invalid", api.forms.submit_pairs)
        record(lines, "pairs body", lambda: api.forms.submit_pairs(body=[("a", "1")]))
        search = request_body(
            package,
            "submitSearch",
            None,
            {
                "term": "a b",
                "filter": {"name": "x y", "min": 2},
                "tags": ["a", "b"],
                "ids": [1, 2],
                "meta": {"city": "Oslo"},
                "path": "/a?b",
                "extra": {"page": "2"},
            },
        )
        exchange.respond(raw_response(204))
        record(lines, "search", lambda: api.forms.submit_search(body=search))
        clash = request_body(package, "submitSearch", None, {"term": "a", "extra": {"term": "b"}})
        record(lines, "search of an extra named as another member", lambda: api.forms.submit_search(body=clash))
        _documents(package, api, exchange, lines, documents)
        _files(package, api, exchange, lines)
        _range_responses(api.files, exchange, lines, "store_file", {"body": b"image", "media_type": "image/jpeg"})
        exchange.respond(raw_response(204))
        record(
            lines,
            "range bodyless",
            lambda: api.files.store_file(body=b"image", media_type="image/jpeg", response_media_type="image/jpeg"),
        )
    run(lambda: _async_range_responses(package, lines, "media"))


def _files(package: ModuleType, api: Any, exchange: Exchange, lines: list[str]) -> None:
    """Send concrete media types within declared ranges, never a range, and narrow a response to one concrete type.

    A concrete type goes to its most specific declaration, whose encoding it takes, and text takes its named charset.
    """
    address = request_body(package, "storeFile", "application/json", {"city": "Oslo"})
    record(lines, "store file of a media range", lambda: api.files.store_file(body=address, media_type="image/*"))
    csv = request_body(package, "storeFile", "text/*", "a,b")
    exchange.respond(raw_response(204), raw_response(204), raw_response(204), raw_response(204))
    record(lines, "store png", lambda: api.files.store_file(body=b"\x89PNG", media_type="image/png"))
    record(lines, "store pdf", lambda: api.files.store_file(body=b"%PDF", media_type="application/pdf"))
    record(lines, "store csv in UTF-16", lambda: api.files.store_file(body=csv, media_type="text/csv; charset=utf-16"))
    record(
        lines, "replace with octets", lambda: api.files.replace_file(body=b"x", media_type="application/octet-stream")
    )
    record(lines, "store video outside the ranges", lambda: api.files.store_file(body=b"x", media_type="video/mp4"))
    exchange.respond(raw_response(201, b"png", "image/png"), raw_response(200, b"jpeg", "image/jpeg"))
    for label in ("store file narrowed", "store file narrowed to another image"):
        record(
            lines,
            label,
            lambda: api.files.store_file(body=address, media_type="application/json", response_media_type="image/png"),
        )
    exchange.respond(raw_response(204))
    record(lines, "replace file without a body", api.files.replace_file)


def _range_responses(resource: Any, exchange: Exchange, lines: list[str], name: str, arguments: dict[str, Any]) -> None:
    """Select a concrete image through a range declaration in every synchronous view."""
    for view in (resource, resource.with_response):
        exchange.respond(raw_response(200, b"jpeg", "image/jpeg"))
        record(
            lines,
            f"range {name} {type(view).__name__}",
            lambda view=view: getattr(view, name)(**arguments, response_media_type="image/jpeg"),
        )
    exchange.respond(raw_response(200, b"jpeg", "image/jpeg"))
    record(
        lines,
        f"range {name} raw",
        lambda: getattr(resource.with_raw_response, name)(**arguments, response_media_type="image/jpeg").read(),
    )
    exchange.respond(raw_response(200, b"jpeg", "image/jpeg"))
    with getattr(resource.with_streaming_response, name)(**arguments, response_media_type="image/jpeg") as response:
        record(lines, f"range {name} streaming", response.read)
    record(
        lines,
        f"response wildcard rejected {name}",
        lambda: getattr(resource, name)(**arguments, response_media_type="image/*"),
    )


async def _async_range_responses(package: ModuleType, lines: list[str], case: str) -> None:
    """Select concrete image responses through each asyncio view using the existing HTTPS recipes."""
    exchange = Exchange(lines)
    async with exchange.async_client() as http, package.AsyncClient(http_client=http) as api:
        if case == "pets":
            resource, name, arguments = api.pets.photos, "upload", {"petId": _pet(package, "uploadPhoto")}
        else:
            resource, name, arguments = api.files, "store_file", {"body": b"image", "media_type": "image/jpeg"}
        for view in (resource, resource.with_response):
            exchange.respond(raw_response(200, b"jpeg", "image/jpeg"))
            await arecord(
                lines,
                f"async range {name} {type(view).__name__}",
                lambda view=view: getattr(view, name)(**arguments, response_media_type="image/jpeg"),
            )

        async def raw() -> bytes:
            response = await getattr(resource.with_raw_response, name)(**arguments, response_media_type="image/jpeg")
            return await response.read()

        exchange.respond(raw_response(200, b"jpeg", "image/jpeg"))
        await arecord(lines, f"async range {name} raw", raw)
        exchange.respond(raw_response(200, b"jpeg", "image/jpeg"))
        async with getattr(resource.with_streaming_response, name)(
            **arguments, response_media_type="image/jpeg"
        ) as response:
            await arecord(lines, f"async range {name} streaming", response.read)
        await arecord(
            lines,
            f"async response wildcard rejected {name}",
            lambda: getattr(resource, name)(**arguments, response_media_type="image/*"),
        )


def _documents(package: ModuleType, api: Any, exchange: Exchange, lines: list[str], documents: ModuleType) -> None:
    for label, responder, call in (
        ("store", json_response(200, {"stored": True}), lambda: api.documents.store_document(body={"x": [1, 2]})),
        (
            "store text",
            raw_response(200, "caf\xe9".encode("latin-1"), "text/plain; charset=latin-1"),
            lambda: api.documents.store_document(body="note", media_type="text/plain; charset=utf-16"),
        ),
        (
            "store text of a charset named in capitals",
            raw_response(200, "caf\xe9".encode("latin-1"), "text/plain; CHARSET=latin-1"),
            lambda: api.documents.store_document(body="note", media_type="text/plain; charset=utf-16"),
        ),
        ("store moved", json_response(302, {"id": 1, "title": "t"}), lambda: api.documents.store_document(body=1)),
        ("store moved invalid", json_response(302, {"title": 5}), lambda: api.documents.store_document(body=1)),
        (
            "store failed",
            raw_response(500, b"down", "text/plain; charset=nope"),
            lambda: api.documents.store_document(body=1),
        ),
        ("store syntax", raw_response(200, b"\xff", "text/plain"), lambda: api.documents.store_document(body=1)),
        (
            "store narrowed",
            json_response(302, {"id": 1, "title": "t"}),
            lambda: api.documents.store_document(body=1, response_media_type="text/plain"),
        ),
    ):
        exchange.respond(responder)
        record(lines, label, call)
    record(lines, "store value", lambda: api.documents.store_document(body={1, 2}))
    read = argument(package, "readDocument", "path", "id", {"key": "a/b"})
    draft = raw_response(200, b'{"id":1,"title":"t"}', "application/vnd.api+json", **{"X-Draft": "id,1,title,h"})
    exchange.respond(draft, draft)
    record(lines, "read", lambda: api.documents.read_document(id=read, filter={"q": [1]}, X_Mode="fast"))
    info = api.documents.with_raw_response.read_document(id=read, filter={"q": [1]}, X_Mode="fast").info
    record(lines, "read header", lambda: documents.decode_read_document_header(info, name="X-Draft"))
    exchange.respond(raw_response(204), raw_response(204), raw_response(204))
    record(lines, "note", lambda: api.documents.store_note(body=[1], media_type="application/vnd.note+json"))
    record(lines, "note replace", api.documents.replace_note)
    record(lines, "note replace text", lambda: api.documents.replace_note(body="n", media_type="text/plain"))
    record(lines, "note replace value", lambda: api.documents.replace_note(body=5, media_type="text/plain"))
    del package


def querystring(package: ModuleType, lines: list[str]) -> None:
    """Send a whole query through one querystring parameter, which a call's extra query joins after its names."""
    _types, options = _modules(package, "types.default", "options")
    exchange = Exchange(lines)
    criteria = argument(
        package,
        "search",
        "querystring",
        "criteria",
        {
            "term": "a b",
            "page": 2,
        },
    )
    with exchange.client() as http, package.Client(http_client=http) as api:
        exchange.respond(json_response(200, ["a"]), json_response(200, []))
        record(lines, "search", lambda: api.default.search(criteria=criteria))
        record(lines, "search all", api.default.search)
        exchange.respond(json_response(200, []))
        extra = options.RequestOptions(extra_query={"page": "3", "sort": "name"})
        record(lines, "search with an extra query", lambda: api.default.search(criteria=criteria, options=extra))
        record(lines, "lookup with a non-finite member", lambda: api.default.lookup(filter={"page": float("inf")}))


def servers(package: ModuleType, lines: list[str]) -> None:
    """Resolve relative servers against their base, default server variables, and later servers by position."""
    (options,) = _modules(package, "options")
    exchange = Exchange(lines)
    with exchange.client() as http, package.Client(http_client=http) as api:
        exchange.respond(raw_response(204), raw_response(204), raw_response(204))
        record(lines, "status", api.default.get_status)
        record(lines, "regional", api.default.get_regional)
        backup = options.RequestOptions(server=options.ServerSelection(index=1))
        record(lines, "regional backup", lambda: api.default.get_regional(options=backup))


def default_server(package: ModuleType, lines: list[str]) -> None:
    """Send a request to the default base URL, and refuse a raw body a package without binary bodies cannot send."""
    exchange = Exchange(lines)
    with exchange.client() as http, package.Client(http_client=http) as api:
        exchange.respond(raw_response(204))
        record(lines, "status", api.default.get_status)
        record(
            lines,
            "raw body other than bytes",
            lambda: api.request_raw("POST", "https://default.example.com/raw", body=iter([b"x"])),
        )


_DOTS: Final = (".", "..", "...", ".a", "%2e", "")
_PATHS: Final = (
    *(("get_archive", {"name": value}) for value in (*_DOTS, "%2E%2E", "a.b", "a/b", "../a/b?c#d")),
    *(("get_file", {"name": value}) for value in (".", "")),
    *(
        ("get_pair", {"first": first, "second": second})
        for first, second in ((".", "."), ("", ".."), (".", "a"), ("", "."), ("..", "."))
    ),
    *(("get_reserved", {"name": value}) for value in (*_DOTS, "%2E.", "%2e%2f", "a/..")),
    *(("get_list", {"names": value}) for value in (["."], [".."], [".", "."], ["..", ""])),
    *(("get_label", {"name": value}) for value in _DOTS),
    *(("get_label_list", {"names": value}) for value in (["", ""], ["a", ""], ["."], [""])),
    *(("get_matrix", {"name": value}) for value in _DOTS),
    *(("get_matrix_list", {"names": value}) for value in ([".", ".."], [""])),
    *(("get_reserved_label", {"name": value}) for value in (*_DOTS, "%2E.")),
    *(("get_reserved_label_list", {"names": value}) for value in (["%2e"], ["%2e", "a"], ["", "%2E"])),
    *(
        ("get_dotted", {"first": first, "second": second})
        for first, second in (("", ""), ("a", ""), ("", "."), (".", ""), ("%2e", ""))
    ),
    *(("get_static", {"name": value}) for value in ("a", "..")),
    ("get_literal", {"name": "a\\b|c^[d]?#%20"}),
)


def _arguments(package: ModuleType, method: str, values: dict[str, object]) -> dict[str, object]:
    first, *rest = method.split("_")
    return path_arguments(package, first + "".join(part.title() for part in rest), values)


def paths(package: ModuleType, lines: list[str]) -> None:
    """Keep each call on its operation: a path value making its segment `.` or `..` is refused before sending.

    URL normalization would remove such a segment, and `%2E` is the `.` it is equivalent to, so no encoding of these
    values reaches the operation; every other value, `...` and `.a` among them, is sent as data. Literal path text RFC
    3986 does not allow in a path, a lone `%` among it, is sent percent-encoded, and the document's `%20` as it is.
    """
    exchange = Exchange(lines)
    with exchange.client() as http, package.Client(http_client=http) as api:
        for method, values in _PATHS:
            call = partial(getattr(api.default, method), **_arguments(package, method, values))
            exchange.responders[:] = [raw_response(204)]
            record(lines, f"{method} {values}", call)
    run(lambda: _async_paths(package, lines))


async def _async_paths(package: ModuleType, lines: list[str]) -> None:
    exchange = Exchange(lines)
    api: Any
    async with exchange.async_client() as http, package.AsyncClient(http_client=http) as api:
        for method, values in _PATHS:
            call = partial(getattr(api.default, method), **_arguments(package, method, values))
            exchange.responders[:] = [raw_response(204)]
            await arecord(lines, f"async {method} {values}", call)


_PET: Final = json.dumps({"id": 3, "name": "fox"}).encode()
_ERROR: Final = json.dumps({"code": 7, "message": "boom"}).encode()
_BOMB: Final = gzip.compress(b'{"id":3,"name":"' + b"x" * (2 * 1024 * 1024) + b'"}', compresslevel=9, mtime=0)


def _coded(coding: str, content: bytes, status: int = 200) -> Callable[[Any], Any]:
    return chunked_response(status, content, len(content), "application/json", **{"content-encoding": coding})


def _corrupt(content: bytes) -> bytes:
    return content[:-8] + bytes([content[-8] ^ 1]) + content[-7:]


def codings(package: ModuleType, lines: list[str]) -> None:
    """Remove gzip, deflate, and stacked codings with HTTPX2, refuse broken ones, and decode expanding ones whole."""
    exchange = Exchange(lines)
    pets = json.dumps([{"id": index, "name": "cat"} for index in range(4000)]).encode()
    (options,) = _modules(package, "options")
    with (
        exchange.client() as http,
        package.Client(http_client=http, retry=options.RetryOptions(initial_delay=0)) as api,
    ):
        pet, trace = _pet(package, "getPet"), _trace(package)
        for label, responder in (
            ("gzip", _coded("gzip", gzip.compress(_PET, compresslevel=9, mtime=0))),
            ("x-gzip", _coded("X-Gzip", gzip.compress(_PET, compresslevel=9, mtime=0))),
            ("deflate", _coded("deflate", zlib.compress(_PET))),
            ("stacked", _coded("gzip, deflate", zlib.compress(gzip.compress(_PET, compresslevel=9, mtime=0)))),
            ("identity", _coded("identity", _PET)),
            (
                "members",
                _coded(
                    "gzip",
                    gzip.compress(_PET[:5], compresslevel=9, mtime=0)
                    + gzip.compress(_PET[5:], compresslevel=9, mtime=0),
                ),
            ),
            ("layers", _coded("gzip, deflate, gzip", _PET)),
            ("unknown", _coded("gzip, compress", _PET)),
            ("truncated", _coded("gzip", gzip.compress(_PET, compresslevel=9, mtime=0)[:-4])),
            ("corrupt", _coded("gzip", _corrupt(gzip.compress(_PET, compresslevel=9, mtime=0)))),
            ("deflate trailing", _coded("deflate", zlib.compress(_PET) + b"x")),
            ("gzip trailing", _coded("gzip", gzip.compress(_PET, compresslevel=9, mtime=0) + b"garbage")),
        ):
            exchange.respond(responder)
            record(lines, f"coding {label}", lambda: api.pets.get_pet(petId=pet))
        exchange.respond(_coded("gzip", _BOMB))
        record(lines, "coding expanding to 2 MiB, decoded uncapped", lambda: len(api.pets.get_pet(petId=pet).name))
        exchange.respond(injected(lambda _: httpx2.Response(200, json={"id": 3, "name": "fox"})))
        record(lines, "coding pre-read", lambda: api.pets.get_pet(petId=pet))
        exchange.respond(
            chunked_response(
                200,
                gzip.compress(pets, compresslevel=9, mtime=0),
                100,
                "application/json",
                **{"content-encoding": "gzip", "X-Rate": "1"},
            )
        )
        record(lines, "coding chunked", lambda: len(api.pets.list_pets(X_Trace=trace).root))
        exchange.respond(
            *((_coded("gzip", gzip.compress(_ERROR, compresslevel=9, mtime=0), 500),) * 3),
            *((_coded("gzip", gzip.compress(_ERROR, compresslevel=9, mtime=0)[:-4], 500),) * 3),
            chunked_response(302, b"moved", 5, "text/plain", **{"content-encoding": "compress"}),
            chunked_response(204, b"", 1, "text/plain", **{"content-encoding": "compress"}),
        )
        record(lines, "coding error", lambda: api.pets.list_pets(X_Trace=trace))
        record(lines, "coding error truncated", lambda: api.pets.list_pets(X_Trace=trace))
        record(lines, "coding redirect", lambda: api.pets.list_pets(X_Trace=trace))
        record(
            lines,
            "coding bodyless",
            lambda: api.pets.delete_pets_by_pet_id(petId=_pet(package, "DELETE /pets/{petId}")),
        )
    run(lambda: _async_codings(package, exchange, lines))


async def _async_codings(package: ModuleType, exchange: Exchange, lines: list[str]) -> None:
    pet = _pet(package, "getPet")
    async with exchange.async_client() as http, package.AsyncClient(http_client=http) as api:
        exchange.respond(
            _coded("gzip, deflate", zlib.compress(gzip.compress(_PET, compresslevel=9, mtime=0))),
            _coded("identity", _PET),
            _coded("gzip", gzip.compress(_PET, compresslevel=9, mtime=0)[:-4]),
            injected(lambda _: httpx2.Response(200, json={"id": 3, "name": "fox"})),
            _coded("gzip", _corrupt(gzip.compress(_PET, compresslevel=9, mtime=0))),
        )
        await arecord(lines, "async coding stacked", lambda: api.pets.get_pet(petId=pet))
        await arecord(lines, "async coding identity", lambda: api.pets.get_pet(petId=pet))
        await arecord(lines, "async coding truncated", lambda: api.pets.get_pet(petId=pet))
        await arecord(lines, "async coding pre-read", lambda: api.pets.get_pet(petId=pet))
        await arecord(lines, "async coding corrupt", lambda: api.pets.get_pet(petId=pet))


BACKENDS: Final = (
    "pydantic_v2.BaseModel",
    "pydantic_v2.dataclass",
    "dataclasses.dataclass",
    "typing.TypedDict",
    "msgspec.Struct",
)
ALL_BUT_MSGSPEC: Final = BACKENDS[:-1]
STRUCTURAL: Final = BACKENDS[2:]
_ALLOF_BACKENDS: Final = ("pydantic_v2.BaseModel", "dataclasses.dataclass", "typing.TypedDict")
_ALLOF_SITE_BACKENDS: Final = ("dataclasses.dataclass", "typing.TypedDict")
_PYDANTIC_DOCS: Final = re.compile(r"errors\.pydantic\.dev/[0-9.]+/")
_VALIDATION_ERRORS: Final = re.compile(r"(?P<count>\d+) validation errors for [^\n]+\n")
_VALIDATION_ERROR: Final = re.compile(
    r"[^\n]*\n  [^\n]*\n    For further information visit https://errors\.pydantic\.dev/<version>/v/[\w-]+"
)


def _sorted_validation_errors(text: str) -> str:
    """Sort the errors of each multi-error validation message, whose order pydantic-core changed in 2.14."""
    parts = []
    position = 0
    for header in _VALIDATION_ERRORS.finditer(text):
        if header.start() < position:
            continue
        errors = []
        end = header.end()
        while len(errors) < int(header["count"]) and (error := _VALIDATION_ERROR.match(text, end)):
            errors.append(error[0])
            end = error.end() + 1
        if len(errors) == int(header["count"]):
            parts.extend((text[position : header.end()], "\n".join(sorted(errors))))
            position = end - 1
    return "".join((*parts, text[position:]))


SCENARIOS: Final[dict[str, tuple[str, tuple[str, ...], Callable[[ModuleType, list[str]], None]]]] = {
    "allowreserved-path-30": ("allowreserved-path-30", BACKENDS, reserved_paths),
    "allowreserved-path-31": ("allowreserved-path-31", BACKENDS, reserved_paths),
    "allowreserved-path-32": ("allowreserved-path-32", BACKENDS, reserved_paths),
    "no-success": ("no-success", BACKENDS, no_success),
    "no-success-unpack": ("no-success-unpack", BACKENDS, no_success),
    "modelless-bodies": ("modelless-bodies", BACKENDS, modelless_bodies),
    "json-decode-errors-sse": ("streams", ("pydantic_v2.BaseModel",), json_decode_errors),
    "json-decode-errors-ndjson": ("ndjson", ("pydantic_v2.BaseModel",), json_decode_errors),
    "route-text": ("route-text", ("pydantic_v2.BaseModel",), route_text),
    "response-keys": ("response-keys", ("pydantic_v2.BaseModel",), response_keys),
    "pets": ("pets", ("pydantic_v2.BaseModel", "typing.TypedDict"), pets),
    "type-checking-imports": ("type-checking-imports", ("msgspec.Struct",), type_checking_pets),
    "type-checking-imports-on": ("type-checking-imports-on", ("pydantic_v2.BaseModel",), pets),
    "auth-errors": ("auth", ("pydantic_v2.BaseModel",), auth_errors),
    "error-copies": ("pets-protocols", ("pydantic_v2.BaseModel",), _error_copies),
    "error-copies-auth": ("auth", ("pydantic_v2.BaseModel",), _error_copies),
    "auth-values": ("auth", ("pydantic_v2.BaseModel",), auth_values),
    "auth-flows": ("auth", ("pydantic_v2.BaseModel",), auth_flows),
    "auth-shared-wire": ("auth-shared-wire", ("pydantic_v2.BaseModel",), auth_shared_wire),
    "auth-parameters": ("auth-parameters", ("pydantic_v2.BaseModel",), auth_parameters),
    "deadline-options": ("pets", ("pydantic_v2.BaseModel",), deadline_options),
    "deadline-cleanup": ("pets", ("pydantic_v2.BaseModel",), deadline_cleanup),
    "deadline-races": ("pets", ("pydantic_v2.BaseModel",), deadline_races),
    "deadline-streams": ("pets", ("pydantic_v2.BaseModel",), deadline_streams),
    "retry-errors": ("pets", ("pydantic_v2.BaseModel",), retry_errors),
    "retry-calls": ("retries", ("pydantic_v2.BaseModel",), retry_calls),
    "retry-boundaries": ("retries", ("pydantic_v2.BaseModel",), retry_boundaries),
    "retry-options": ("retries", ("pydantic_v2.BaseModel",), retry_options),
    "retry-policy": ("retries", ("pydantic_v2.BaseModel",), retry_policy),
    "redirects": ("retries", ("pydantic_v2.BaseModel",), redirects),
    "redirect-head": ("pets", ("pydantic_v2.BaseModel",), head_redirects),
    "native-codec-backends": ("pets", BACKENDS, native_codec_backends),
    "native-wire": ("retries", ("pydantic_v2.BaseModel",), native_wire),
    "native-faults": ("retries", ("pydantic_v2.BaseModel",), native_faults),
    "mock-transport": ("pets", ("pydantic_v2.BaseModel",), mock_transport),
    "oauth-client-credentials": ("auth", ("pydantic_v2.BaseModel",), oauth_client_credentials),
    "oauth-refresh": ("auth", ("pydantic_v2.BaseModel",), oauth_refresh),
    "body-replay": ("retries", ("pydantic_v2.BaseModel",), body_replay),
    "body-replay-faults": ("media", ("pydantic_v2.BaseModel",), body_replay_faults),
    "multipart-replay": ("media", ("pydantic_v2.BaseModel",), multipart_replay),
    "media": ("media", ("pydantic_v2.BaseModel", "dataclasses.dataclass"), media),
    "querystring": ("querystring", ("pydantic_v2.BaseModel",), querystring),
    "servers": ("servers", ("pydantic_v2.BaseModel",), servers),
    "default-server": ("default-server", ("pydantic_v2.BaseModel",), default_server),
    "paths": ("paths", ("pydantic_v2.BaseModel",), paths),
    "codings": ("pets", ("pydantic_v2.BaseModel",), codings),
    "raw": ("pets", ("pydantic_v2.BaseModel",), raw),
    "stream-lifetimes": ("pets", ("pydantic_v2.BaseModel",), stream_lifetimes),
    "bodies": ("pets", ("pydantic_v2.BaseModel",), bodies),
    "multipart": ("media", ("pydantic_v2.BaseModel", "typing.TypedDict"), multipart),
    "multipart-split": ("multipart-split", STRUCTURAL, split_parts),
    "multipart-split-all": ("multipart-split-all", STRUCTURAL, split_parts),
    "multipart-kinds": ("multipart-kinds", ALL_BUT_MSGSPEC, kinded_parts),
    "multipart-text-files": ("multipart-text-files", ("pydantic_v2.BaseModel", "msgspec.Struct"), text_files),
    "multipart-media-text": ("multipart-media-text", ("pydantic_v2.BaseModel", "msgspec.Struct"), media_text_parts),
    "held-extras": ("held-extras", BACKENDS[:2], held_extras),
    "held-extras-forbid": ("held-extras-forbid", BACKENDS[:2], held_extras),
    "held-extras-allow": ("held-extras-allow", BACKENDS[:2], held_extras),
    "required-defaults": (
        "required-defaults",
        ("pydantic_v2.BaseModel", "dataclasses.dataclass", "msgspec.Struct"),
        required_defaults,
    ),
    "required-defaults-sends": ("required-defaults-literal", ("pydantic_v2.BaseModel",), asyncapi_required_sends),
    "headers": ("pets", ("pydantic_v2.BaseModel",), headers),
    "native-boundaries": ("native-boundaries", BACKENDS, native_boundaries),
    "call-layers": ("call-layers", ("pydantic_v2.BaseModel",), call_layers),
    "missing-sentinel": ("missing-sentinel", ("pydantic_v2.BaseModel", "pydantic_v2.dataclass"), missing_members),
    "nullable-enums": ("nullable-enums", ("dataclasses.dataclass", "msgspec.Struct"), nullable_enums),
    "nullable-parameters": ("nullable-parameters", ("pydantic_v2.BaseModel",), nullable_parameters),
    "nullable-bodies": ("nullable-parameters", BACKENDS, nullable_bodies),
    "parameter-kinds": ("parameter-kinds", BACKENDS, parameter_kinds),
    "parameter-kinds-decimal": ("parameter-kinds-decimal", BACKENDS, parameter_kinds),
    "parameter-kinds-literal": ("parameter-kinds-literal", BACKENDS, parameter_kinds),
    "parameter-kinds-strict": ("parameter-kinds-strict", BACKENDS, parameter_kinds),
    "query": ("pets", ("pydantic_v2.BaseModel",), query),
    "item-or-array": ("parameter-item-or-array", ("pydantic_v2.BaseModel", "msgspec.Struct"), item_or_array),
    "query-free-objects": ("query-free-objects", ("pydantic_v2.BaseModel", "msgspec.Struct"), free_objects),
    "deep-object-brackets": ("deep-object-brackets", ("pydantic_v2.BaseModel", "msgspec.Struct"), bracketed),
    "signatures": ("pets", BACKENDS, signatures),
    "signatures-unpack": ("pets-unpack", BACKENDS, signatures),
    "keywords": ("keywords", ("pydantic_v2.BaseModel",), keywords),
    "naming": ("naming", ("pydantic_v2.BaseModel",), naming),
    "naming-snake": ("naming-snake", ("pydantic_v2.BaseModel",), naming_snake),
    "naming-parent-prefixed": ("naming-parent-prefixed", ("pydantic_v2.BaseModel",), naming_parent_prefixed),
    "naming-full-path": ("naming-full-path", ("pydantic_v2.BaseModel",), naming_full_path),
    "naming-enclosing-model": ("naming-enclosing-model", ("pydantic_v2.BaseModel",), naming_full_path),
    "naming-primary-first": ("naming-primary-first", ("pydantic_v2.BaseModel",), naming_primary_first),
    "naming-definitions-first": ("naming-definitions-first", ("pydantic_v2.BaseModel",), naming_primary_first),
    "hooks": ("pets", ("pydantic_v2.BaseModel",), hooks),
    "webhook-contracts": ("pets-protocols", BACKENDS, webhook_contracts),
    "webhook-errors": ("pets-protocols", ("pydantic_v2.BaseModel",), webhook_errors),
    "protocol-contracts": ("pets-protocols", BACKENDS, protocol_contracts),
    "pagination": ("pagination", ("pydantic_v2.BaseModel",), pagination),
    "pagination-backends": ("pagination", BACKENDS, pagination_backends),
    "pagination-sessions": ("pagination", ("pydantic_v2.BaseModel",), pagination_sessions),
    "pagination-auth": ("pagination", ("pydantic_v2.BaseModel",), pagination_auth),
    "pagination-limits": ("pagination-limits", ("pydantic_v2.BaseModel",), pagination_limits),
    "pagination-targets": ("pagination-targets", ("pydantic_v2.BaseModel",), pagination_targets),
    "pagination-paths": ("pagination-paths", ("pydantic_v2.BaseModel",), pagination_paths),
    "pagination-querystring": ("pagination-querystring", ("pydantic_v2.BaseModel",), pagination_querystring),
    "pagination-count-values": ("pagination-counts", ALL_BUT_MSGSPEC, pagination_count_values),
    "pagination-count-defaults": ("pagination-counts", BACKENDS, pagination_count_defaults),
    "pagination-exact-totals": ("pagination-counts", ("pydantic_v2.BaseModel",), pagination_exact_totals),
    "pagination-counts": ("pagination-counts", ("pydantic_v2.BaseModel",), pagination_counts),
    "pagination-links": ("pagination-links", ("pydantic_v2.BaseModel",), pagination_links),
    "pagination-null-body": ("pagination-null-body", ("pydantic_v2.BaseModel",), pagination_null_body),
    "pagination-resume": ("pagination-resume", BACKENDS, pagination_resume),
    "polling": ("polling", ("pydantic_v2.BaseModel",), polling),
    "uploads": ("uploads", ("pydantic_v2.BaseModel",), uploads),
    "upload-compression-off": ("uploads", ("pydantic_v2.BaseModel",), upload_compression),
    "upload-compression": ("uploads-compression", ("pydantic_v2.BaseModel",), upload_compression),
    "uploads-oauth": ("uploads-oauth", ("pydantic_v2.BaseModel",), uploads_oauth),
    "polling-resume": ("polling", ("pydantic_v2.BaseModel",), polling_resume),
    "compression": ("compression", ("pydantic_v2.BaseModel",), compression),
    "streams": ("streams", ("pydantic_v2.BaseModel",), streams),
    "stream-events": ("streams", ("pydantic_v2.BaseModel",), event_stream_lifetimes),
    "stream-backends": ("streams", BACKENDS, stream_backends),
    "ndjson": ("ndjson", ("pydantic_v2.BaseModel",), ndjson),
    "ndjson-backends": ("ndjson", BACKENDS, ndjson_backends),
    "stream-resume": ("stream-resume", ("pydantic_v2.BaseModel",), stream_resume),
    "ndjson-split": ("ndjson-split", STRUCTURAL, ndjson_split),
    "item-streams": ("item-streams", ("pydantic_v2.BaseModel", "dataclasses.dataclass"), item_streams),
    "cross-module-quoted-alias": ("cross-module-quoted-alias", STRUCTURAL, quoted_aliases),
    "sockets": ("sockets", ("pydantic_v2.BaseModel",), sockets),
    "asyncapi-sockets": ("asyncapi-market-v3", ("pydantic_v2.BaseModel", "dataclasses.dataclass"), asyncapi_sockets),
    "asyncapi-perspective": ("asyncapi-perspective", ("pydantic_v2.BaseModel",), asyncapi_perspective),
    "tools": ("tools", ("pydantic_v2.BaseModel", "pydantic_v2.dataclass"), tools),
    "tools-extras": ("tools-extras", ("pydantic_v2.BaseModel", "pydantic_v2.dataclass"), tool_extras),
    "tools-strict": ("tools-strict", ("pydantic_v2.dataclass",), tool_strict),
    "tools-untrusted": ("tools-untrusted", ("pydantic_v2.BaseModel",), tool_untrusted),
    "tools-described": ("tools-described", ("pydantic_v2.BaseModel",), tool_described),
    "tools-described-untrusted": ("tools-described-untrusted", ("pydantic_v2.BaseModel",), tool_described),
    "tools-not-tools": ("tools-not-tools", ("pydantic_v2.BaseModel",), tool_not_tools),
    "tools-mcp": ("tools-mcp", ("pydantic_v2.BaseModel", "pydantic_v2.dataclass"), tool_server),
    "tools-mcp-adversarial": ("tools-mcp-adversarial", ("pydantic_v2.BaseModel",), tool_descriptions),
    "tools-mcp-untrusted": ("tools-mcp-untrusted", ("pydantic_v2.BaseModel",), tool_descriptions),
    "tools-mcp-patterns": ("tools-mcp-patterns", ("pydantic_v2.BaseModel",), tool_patterns),
    "asyncapi-serverless": ("asyncapi-serverless", ("pydantic_v2.BaseModel",), asyncapi_serverless),
    "asyncapi-schema-formats": ("asyncapi-schema-formats", ("pydantic_v2.BaseModel",), asyncapi_schema_formats),
    "asyncapi-message-codecs": ("asyncapi-message-codecs", ("pydantic_v2.BaseModel",), asyncapi_message_codecs),
    "asyncapi-handshake-models": ("asyncapi-handshake-models", ("pydantic_v2.BaseModel",), asyncapi_handshake_models),
    "asyncapi-messages": (
        "asyncapi-messages",
        ("pydantic_v2.BaseModel", "dataclasses.dataclass", "typing.TypedDict"),
        asyncapi_messages,
    ),
    "asyncapi-optional-tags": (
        "asyncapi-optional-tags",
        ("pydantic_v2.BaseModel", "dataclasses.dataclass"),
        asyncapi_optional_tags,
    ),
    "asyncapi-union-sends": ("asyncapi-messages-aliases", ("pydantic_v2.BaseModel",), asyncapi_union_sends),
    "asyncapi-subclass-sends": (
        "asyncapi-messages",
        ("pydantic_v2.BaseModel", "pydantic_v2.dataclass", "msgspec.Struct"),
        asyncapi_subclass_sends,
    ),
    "asyncapi-enum-tag-sends": ("asyncapi-messages-enums", ("typing.TypedDict",), asyncapi_enum_tag_sends),
    "asyncapi-handshake": ("asyncapi-handshake", ("pydantic_v2.BaseModel", "msgspec.Struct"), asyncapi_handshake),
    "asyncapi-connections": (
        "asyncapi-connections",
        ("pydantic_v2.BaseModel", "typing.TypedDict"),
        asyncapi_connections,
    ),
    "asyncapi-events": ("asyncapi-events", ("pydantic_v2.BaseModel", "msgspec.Struct"), asyncapi_events),
    "asyncapi-event-unions": ("asyncapi-events", ("pydantic_v2.BaseModel",), asyncapi_event_unions),
    "protocol-errors": ("pets-protocols", ("pydantic_v2.BaseModel",), protocol_errors),
    "cache": ("caching", ("pydantic_v2.BaseModel",), caching),
    "cache-stores": ("caching-oauth", ("pydantic_v2.BaseModel",), cache_stores),
    "cache-backends": ("caching-backends", BACKENDS, cache_backends),
    "evolution": ("evolution", ("pydantic_v2.BaseModel", "pydantic_v2.dataclass", "msgspec.Struct"), evolution),
    "evolution-forbid": ("evolution-forbid", ("pydantic_v2.BaseModel", "msgspec.Struct"), evolution),
    "evolution-allow": ("evolution-allow", ("pydantic_v2.BaseModel",), evolution),
    "fields": ("fields", ("pydantic_v2.BaseModel", "pydantic_v2.dataclass", "msgspec.Struct"), fields),
    "fields-structural": ("fields-structural", ("dataclasses.dataclass", "typing.TypedDict"), fields),
    "fields-unpack": ("fields-unpack", ("pydantic_v2.BaseModel",), fields),
    "fields-strip": ("fields-strip", ("pydantic_v2.BaseModel", "dataclasses.dataclass"), stripped_fields),
    "fields-strip-nullable": (
        "fields-strip-nullable",
        ("pydantic_v2.BaseModel", "pydantic_v2.dataclass"),
        stripped_nullable,
    ),
    "fields-optional-models": (
        "fields-optional-models",
        ("pydantic_v2.BaseModel", "dataclasses.dataclass", "msgspec.Struct"),
        optional_models,
    ),
    "webhook-verification": ("webhooks", ("pydantic_v2.BaseModel",), webhook_verification),
    "webhook-backends": ("webhooks", BACKENDS, webhook_backends),
    "webhook-public-keys": ("webhooks-public-keys", ("pydantic_v2.BaseModel",), webhook_public_keys),
    "webhook-adapters": ("webhooks-adapters", ("pydantic_v2.BaseModel",), webhook_adapters),
    "webhook-unsigned": ("webhooks-adapters", ("pydantic_v2.BaseModel",), webhook_unsigned),
    "webhook-mapped-backends": ("webhooks-adapters", BACKENDS, webhook_mapped_backends),
    "webhook-adapter-imports": ("webhooks-unsigned", ("pydantic_v2.BaseModel",), webhook_adapter_imports),
    "unions": ("unions", ("pydantic_v2.BaseModel", "pydantic_v2.dataclass"), unions),
    "unions-tagged": ("unions-tagged", ("msgspec.Struct",), unions),
    "unions-mapped": ("unions-mapped", BACKENDS, unions),
    "unions-legacy": ("unions-legacy", ("pydantic_v2.BaseModel", "pydantic_v2.dataclass"), unions),
    "unions-split": ("unions-split", ("pydantic_v2.BaseModel", "pydantic_v2.dataclass"), split_unions),
    "discriminator-copies": (
        "discriminator-copies",
        ("typing.TypedDict", "dataclasses.dataclass", "pydantic_v2.BaseModel"),
        copied_unions,
    ),
    "discriminator-variants": ("discriminator-variants", ("typing.TypedDict",), copied_unions),
    "discriminator-reuse": ("discriminator-reuse", ("typing.TypedDict", "dataclasses.dataclass"), copied_unions),
    "discriminator-values": (
        "discriminator-values",
        ("typing.TypedDict", "dataclasses.dataclass", "pydantic_v2.BaseModel"),
        unions,
    ),
    "discriminator-listed-schemas": (
        "discriminator-listed-schemas",
        ("dataclasses.dataclass",),
        listed_schemas,
    ),
    "discriminator-listed-schemas-merged": (
        "discriminator-listed-schemas-merged",
        ("dataclasses.dataclass",),
        merged_listed_schemas,
    ),
    "discriminator-values-unmapped": (
        "discriminator-values-unmapped",
        ("typing.TypedDict", "dataclasses.dataclass"),
        unions,
    ),
    "discriminator-enum-bodies": (
        "discriminator-values",
        ("typing.TypedDict", "dataclasses.dataclass"),
        enum_tag_bodies,
    ),
    "collapsed-nullable-discriminator": ("collapsed-nullable-discriminator", BACKENDS, nullable_unions),
    "nested-nullable-discriminator": ("nested-nullable-discriminator", BACKENDS, nullable_unions),
    "nullable-discriminator-30": (
        "nullable-discriminator-30",
        ("dataclasses.dataclass", "typing.TypedDict", "pydantic_v2.BaseModel"),
        nullable_pets,
    ),
    "allof-nullable-discriminator": ("allof-nullable-discriminator", _ALLOF_BACKENDS, allof_shapes),
    "allof-nullable-discriminator-collapsed": ("allof-nullable-discriminator-collapsed", _ALLOF_BACKENDS, allof_shapes),
    "allof-expanded-discriminator": ("allof-expanded-discriminator", _ALLOF_BACKENDS, allof_things),
    "allof-nested-unions": ("allof-nested-unions", _ALLOF_SITE_BACKENDS, allof_nested_sites),
    "allof-alias-members": ("allof-alias-members", _ALLOF_SITE_BACKENDS, allof_sites),
    "allof-read-through": ("allof-read-through", _ALLOF_SITE_BACKENDS, allof_sites),
    "allof-polymorphism-reused": ("allof-polymorphism-reused", _ALLOF_SITE_BACKENDS, allof_polymorphism),
    "mapping-annotations": ("mapping-annotations", BACKENDS, mapping_annotations),
    "mapping-annotation-of-lists": (
        "mapping-annotation-of-lists",
        ("pydantic_v2.BaseModel",),
        mapping_annotation_of_lists,
    ),
}


def client_runtime_report(name: str, root: Path) -> str:
    """Generate one scenario's package for each backend, run its calls, and report every exchange and outcome.

    A backend whose models the client cannot convert reports the generation refusal instead of the calls, and the
    Pydantic version in its error links is left out.
    """
    case, backends, scenario = SCENARIOS[name]
    reports: dict[str, str] = {}
    for backend in backends:
        try:
            report = generated(case, backend, root / backend.replace(".", "_"), scenario)
        except Error as error:
            if name != "webhook-backends" or "needs a declared discriminator" not in str(error):
                raise
            report = f"# {case} {backend}\n  generation {error}\n"
        reports[backend] = _sorted_validation_errors(_PYDANTIC_DOCS.sub("errors.pydantic.dev/<version>/", report))
    return agreeing_backends(reports)
