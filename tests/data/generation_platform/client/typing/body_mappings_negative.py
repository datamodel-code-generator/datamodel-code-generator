"""Reject a mapping for a form body, one keyed by other than strings, a body that is no object, and body with fields."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

    from pets import Client


def wrong_bodies(client: Client, sent: Mapping[str, object], keyed: Mapping[int, object]) -> None:
    """Reject each body its media does not take."""
    client.default.create_pet(body=sent, media_type="application/x-www-form-urlencoded")  # error
    client.default.create_pet(body=keyed, media_type="application/json")  # error
    client.default.create_pet(body=["Mimi"], media_type="application/json")  # error
    client.default.create_pet(body=sent, name="Mimi", media_type="application/json")  # error
