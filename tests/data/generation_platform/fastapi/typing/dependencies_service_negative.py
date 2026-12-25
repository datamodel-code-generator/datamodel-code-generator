"""Serve methods that cannot receive the session, as type checkers must reject: one error on each line marked error."""

from __future__ import annotations

from shop_models import Item
from typing_extensions import override

from shop.services import ItemsService


class WithoutSession(ItemsService[str]):
    @override
    def get_item(self, *, item_id: int, db_1: str | None) -> Item:  # error
        raise NotImplementedError


class WrongSession(ItemsService[str]):
    @override
    def create_item(self, *, principal: str, db: int, body: Item) -> Item:  # error
        raise NotImplementedError
