"""Send each object typed by a mapping annotation through the client and report what the server's service receives."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests.api_generation.support.cross_targets import service

if TYPE_CHECKING:
    from types import ModuleType

    from tests.api_generation.support.cross_targets import Calls, Kit, Recorder

DOCUMENT = "client/mapping-annotations.yaml"


def services(server: ModuleType, models: ModuleType, record: Recorder) -> dict[str, object]:
    """Return a service whose every method records its typed arguments."""
    del models
    return {"default": service(server.services.DefaultService, record)}


def calls(kit: Kit) -> Calls:
    """Return a call of each query parameter, of the form body, and of the two places no object is written in."""
    api, models = kit.api.default, kit.models
    wire = {"a": 1, "b": 2}
    return [
        ("get_dict", lambda: api.get_dict(labels=wire)),
        ("get_dict_or_none", lambda: api.get_dict_or_none(labels=wire)),
        ("get_dict_of_any", lambda: api.get_dict_of_any(labels=wire)),
        ("get_bare_dict", lambda: api.get_bare_dict(labels=wire)),
        ("get_builtins_dict", lambda: api.get_builtins_dict(labels=wire)),
        ("get_deep", lambda: api.get_deep(labels=wire)),
        ("get_component", lambda: api.get_component(labels=models.Counts(wire))),
        ("post_form", lambda: api.post_form(body=models.Counts(wire))),
        ("get_joined_cookie", lambda: api.get_joined_cookie(page=2)),
    ]
