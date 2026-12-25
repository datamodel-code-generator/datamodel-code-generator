"""Serve coroutine methods that receive the session of an async generator dependency."""

from collections.abc import AsyncIterator

from app import models
from app.deps import EVENTS, AsyncSessionDep, Session, get_async_db
from app.server import HTTPResult, create_app
from app.server.main import app as entrypoint
from app.server.services import DefaultService, ItemsService
from exchange import SEEN, authorize, exchange, refused
from fastapi import Depends
from fastapi.responses import StreamingResponse


class Items(ItemsService[str]):
    async def get_item(self, *, db: Session, item_id: int, db_1: str | None) -> models.Item | HTTPResult[models.Item]:
        if item_id == 3:
            raise RuntimeError("no such row")
        if (name := db.get(item_id)) is None:
            return HTTPResult(404)
        return models.Item(id=item_id, name=f"{name} {db_1}")

    async def export_items(self, *, db: Session) -> StreamingResponse:
        SEEN.append(db)

        async def rows() -> AsyncIterator[str]:
            for key in (1, 2):
                EVENTS.append(f"row {key}")
                yield f"{key},{db.get(key)}\n"

        return StreamingResponse(rows(), media_type="text/csv")

    async def create_item(self, *, principal: str, db: Session, body: models.Item) -> models.Item:
        db.add(body.id, f"{body.name} of {principal}")
        return body


class Health(DefaultService):
    async def health(self) -> None:
        EVENTS.append("health")


class WithoutSession(Items):
    async def get_item(self, *, item_id: int, db_1: str | None) -> models.Item:
        raise NotImplementedError


async def audit(db: AsyncSessionDep) -> None:
    SEEN.append(db)


print("entrypoint with the stubs:", type(entrypoint).__name__)
dependencies = {"export_items": [Depends(audit)]}
app = create_app(items=Items(), default=Health(), authorize=authorize, operation_dependencies=dependencies)
exchange(app, get_async_db)
refused(lambda: create_app(items=WithoutSession(), default=Health(), authorize=authorize))
