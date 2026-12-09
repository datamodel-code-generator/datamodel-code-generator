"""Reject reading a field of a declared 304's result before narrowing it away from None."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pets import Client
    from pets_models import Item


def unnarrowed(client: Client) -> None:
    """Reject each use of an optional result as the model."""
    name = client.default.get_item().name  # error
    item: Item = client.default.get_stale()  # error
    del name, item
