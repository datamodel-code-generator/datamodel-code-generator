"""The dependencies of the application: a session per request, whose steps are recorded, and the row a path names."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from typing import Annotated

from fastapi import Depends

EVENTS: list[str] = []
ROWS: dict[int, str] = {}


class Session:
    def get(self, key: int) -> str | None:
        return ROWS.get(key)

    def add(self, key: int, name: str) -> None:
        ROWS[key] = name


def get_db() -> Iterator[Session]:
    EVENTS.append("open")
    try:
        yield Session()
    finally:
        EVENTS.append("close")


async def get_async_db() -> AsyncIterator[Session]:
    EVENTS.append("open")
    try:
        yield Session()
    finally:
        EVENTS.append("close")


SessionDep = Annotated[Session, Depends(get_db)]
AsyncSessionDep = Annotated[Session, Depends(get_async_db)]


def load_item(item: int, db: SessionDep) -> str:
    return db.get(item) or "missing"


ItemDep = Annotated[str, Depends(load_item)]
