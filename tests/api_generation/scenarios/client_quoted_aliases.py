"""Evaluate and call a client whose models alias their models by quoted names in another module.

A type alias written ``EventRef: TypeAlias = "Event"`` is the string ``"Event"`` at runtime, which no client module
binds, so the client writes the value of such an alias wherever it would name the alias: its annotations evaluate and
its codecs decode the nested models.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import typing
from functools import partial
from typing import TYPE_CHECKING

from tests.api_generation.support.client_runtime import Exchange, json_response, outcome, record, request_body

if TYPE_CHECKING:
    from collections.abc import Iterator
    from types import ModuleType

_CHECKED = ("_generated", "protocols", "resources", "types", "webhooks")


def _annotated(package: ModuleType) -> Iterator[tuple[str, object]]:
    """Yield every module, class method and function of the checked parts of a client, with its dotted name.

    A package imports some of its modules only on first use, so each module is imported by its name.
    """
    names = [info.name for info in pkgutil.walk_packages(package.__path__, f"{package.__name__}.")]
    for name in names:
        if name.removeprefix(f"{package.__name__}.").partition(".")[0] not in _CHECKED:
            continue
        module = importlib.import_module(name)
        yield name, module
        for attribute, value in vars(module).items():
            if inspect.isclass(value) and value.__module__ == module.__name__:
                yield from (
                    (f"{name}.{attribute}.{member}", method)
                    for member, method in vars(value).items()
                    if inspect.isfunction(method)
                )
            elif inspect.isfunction(value) and value.__module__ == module.__name__:
                yield f"{name}.{attribute}", value


def _body(package: ModuleType, operation_id: str, wire: object) -> object:
    """Return the model value a JSON body's wire value builds."""
    return request_body(package, operation_id, "application/json", wire)


def quoted_aliases(package: ModuleType, lines: list[str]) -> None:
    """Evaluate every annotation of the client, then send and decode nested events and trees."""
    prefix = f"{package.__name__}."
    results = {
        name.removeprefix(prefix): outcome(partial(typing.get_type_hints, target))
        for name, target in _annotated(package)
    }
    failing = [f"{name} {result}" for name, result in results.items() if not result.startswith("returned")]
    lines.append(f"  annotations evaluated {len(results)}, failing {failing}")
    exchange = Exchange(lines)
    exchange.respond(
        json_response(200, {"name": "child", "parent": {"name": "root"}}),
        json_response(200, [{"name": "first", "parent": {"name": "root"}}]),
        json_response(200, {"children": [{"children": []}], "other": None}),
    )
    with exchange.client() as http, package.Client(http_client=http) as api:
        record(lines, "post event", lambda: api.events.post_event(body=_body(package, "postEvent", {"name": "child"})))
        record(lines, "list events", api.events.list_events)
        record(lines, "put trees", lambda: api.trees.put_trees(body=_body(package, "putTrees", [{"children": []}])))
