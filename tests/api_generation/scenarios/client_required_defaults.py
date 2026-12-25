"""Send values that leave fields with defaults unset, some of which their schemas require."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final

import httpx2

from tests.api_generation.scenarios.client_asyncapi_sockets import _collecting, _models
from tests.api_generation.support.client_runtime import Exchange, raw_response, record
from tests.api_generation.support.fixture_websocket import Play, SocketServer, client_context

if TYPE_CHECKING:
    from types import ModuleType

_BOUNDARY: Final = re.compile(r"\b[0-9a-f]{32}\b")


def required_defaults(package: ModuleType, lines: list[str]) -> None:
    """Send items, a box that holds them, an account, a form, and form data, and an item by its fields.

    A model of Pydantic keeps an event's defaults as the document writes them; the other backends' cannot be sent.
    """
    models, exchange, sent = _models(package), Exchange(lines), []
    item, busy, entry = models.Item, models.Busy, models.Entry
    kept = item(name="kept")
    calls = {
        "item": ("send_item", {"body": kept}),
        "item set": ("send_item", {"body": item(kind="k", name="n", note="", tag="t", memo="m")}),
        "item null": ("send_item", {"body": item(name="n", note=None, memo=None)}),
        "item fields": ("send_item", {"name": "n"}),
        "item fields set": ("send_item", {"name": "n", "kind": "k", "note": None, "tag": "t"}),
        "box": (
            "send_box",
            {
                "body": models.Box(
                    item=kept,
                    items=[kept, item(name="n", kind="k")],
                    by_key={"k": item(name="n")},
                    event=busy(detail="d"),
                    box=models.Box(item=item(name="deep")),
                )
            },
        ),
        "box empty": ("send_box", {"body": models.Box()}),
        "list": ("send_list", {"body": getattr(models, "ListsPostRequest", list)([item(name="n")])}),
        "form": ("send_form", {"body": entry(name="n")}),
        "upload": ("send_upload", {"body": models.UploadsPostRequest(item=item(name="n"))}),
        "query": ("find_items", {"filter": item(name="n"), "entry": entry(name="n")}),
    }
    if hasattr(kept, "model_fields_set"):
        calls |= {
            "event": ("send_event", {"body": models.Event()}),
            "event constructed": ("send_event", {"body": models.Event.model_construct()}),
            "event set": ("send_event", {"body": models.Event(level="high", data="YUdrPQ==", token="t")}),
        }
    with exchange.client() as http, package.Client(http_client=http) as api:
        for label, (method, arguments) in calls.items():
            exchange.respond(raw_response(204))
            record(sent, label, lambda method=method, given=arguments: getattr(api.default, method)(**given))
        exchange.respond(raw_response(200, b'{"id":1,"name":"n"}', "application/json"))
        record(sent, "account", lambda: api.default.send_account(body=models.Account(name="n")))
    lines[:] = [_BOUNDARY.sub("<boundary>", line) for line in (*lines, *sent)]
    lines.append(f"  kept {kept!r} {sorted(getattr(kept, 'model_fields_set', ()))}")


def asyncapi_required_sends(package: ModuleType, lines: list[str]) -> None:
    """Send a message whose tag only its default sets, and one that sets every field."""
    models, server, seen = _models(package), SocketServer(), []
    try:
        (played,) = server.play(Play(talk=_collecting(seen, 2)))
        with (
            httpx2.Client(verify=client_context()) as http,
            package.Client(base_url=server.url, http_client=http) as client,
            client.feed.connect() as session,
        ):
            session.send(models.Subscribe(channels=["a"]))
            session.send(models.Unsubscribe(op="unsubscribe", channels=["b"]))
        report = played.report()
        lines.extend((f"    feed server saw {', '.join(seen)}", report))
    finally:
        server.stop()
