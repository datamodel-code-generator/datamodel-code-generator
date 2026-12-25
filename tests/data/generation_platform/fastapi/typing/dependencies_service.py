"""Serve methods that receive a session: checkers read the `Annotated` alias as the type it annotates."""

from __future__ import annotations

from deps import Session, SessionDep
from fastapi import FastAPI
from shop_models import Item, ItemsGetResponse
from typing_extensions import assert_type, override

from shop import create_app
from shop.services import DefaultService, ItemsService


class Items(ItemsService[str]):
    @override
    def get_item(self, *, db: Session, item_id: int, db_1: str | None) -> Item:
        assert_type(db, Session)
        return Item(id=item_id, name=db.get(item_id) or "unnamed")

    @override
    def export_items(self, *, db: SessionDep) -> ItemsGetResponse:
        assert_type(db, Session)
        return ItemsGetResponse(db.get(1) or "")

    @override
    def create_item(self, *, principal: str, db: Session, body: Item) -> Item:
        db.add(body.id, body.name)
        return body


class Default(DefaultService):
    @override
    def health(self) -> None:
        pass


def authorize(requirement_sets: object, credentials: object) -> str:
    return "alice"


app: FastAPI = create_app(items=Items(), default=Default(), authorize=authorize)
