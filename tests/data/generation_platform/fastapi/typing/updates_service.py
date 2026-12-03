"""A user's orders service, written against the first version of the shop document and kept across regenerations."""

from __future__ import annotations

from shop_models import OrdersGetResponse, Order
from typing_extensions import override

from shop import create_app
from shop.services import OrdersService


class Orders(OrdersService):
    @override
    def list_orders(self, *, limit: int | None) -> OrdersGetResponse:
        orders = [Order(id=1, total=3), Order(id=2, total=5)]
        return OrdersGetResponse(orders if limit is None else orders[:limit])

    @override
    def get_order(self, *, id: int) -> Order:  # noqa: A002
        return Order(id=id, total=3)

    @override
    def delete_order(self, *, id: int) -> None:  # noqa: A002
        del id


app = create_app(orders=Orders())
