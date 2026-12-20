"""Send objects whose properties only an annotation of a mapping types."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests.api_generation.support.client_runtime import Exchange, argument, raw_response, record, request_body

if TYPE_CHECKING:
    from types import ModuleType


def mapping_annotations(package: ModuleType, lines: list[str]) -> None:
    """Send each mapping as a query parameter and one as a URL-encoded body, and leave out two that cannot be."""
    exchange = Exchange(lines)
    wire = {"a": 1, "b": 2}
    with exchange.client() as http, package.Client(http_client=http) as api:
        for name in ("dict", "dict_or_none", "dict_of_any", "bare_dict", "builtins_dict", "deep", "component"):
            operation = f"get{name.title().replace('_', '')}"
            labels = argument(package, operation, "query", "labels", wire)
            exchange.respond(raw_response(204))
            record(lines, name, lambda name=name, labels=labels: getattr(api.default, f"get_{name}")(labels=labels))
        form = request_body(package, "postForm", None, wire)
        exchange.respond(raw_response(204))
        record(lines, "form", lambda: api.default.post_form(body=form))
        exchange.respond(raw_response(204))
        record(lines, "joined_cookie", lambda: api.default.get_joined_cookie(page=2))
        named = request_body(package, "postFormProperty", None, {"name": "x"})
        exchange.respond(raw_response(204))
        record(lines, "form_property", lambda: api.default.post_form_property(body=named))


def mapping_annotation_of_lists(package: ModuleType, lines: list[str]) -> None:
    """Send a mapping of lists, whose plan is an object: an empty one, and one with a list, which is refused."""
    exchange = Exchange(lines)
    with exchange.client() as http, package.Client(http_client=http) as api:
        for wire in ({}, {"a": [1, 2]}):
            labels = argument(package, "getMappingOfLists", "query", "labels", wire)
            exchange.respond(raw_response(204))
            record(lines, f"{wire}", lambda labels=labels: api.default.get_mapping_of_lists(labels=labels))
