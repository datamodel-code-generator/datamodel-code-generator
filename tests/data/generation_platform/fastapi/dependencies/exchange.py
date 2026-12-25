"""Send requests to an application and print the answers with what happened to the session of each request."""

from __future__ import annotations

from collections.abc import Callable

from app.deps import EVENTS, Session
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

SEEN: list[Session] = []


def authorize(_: object, credentials: object) -> str:
    EVENTS.append("authorize")
    if "refused" in str(credentials):
        raise HTTPException(403, "Unknown token")
    return "alice"


def exchange(app: FastAPI, get_db: Callable[..., object]) -> None:
    client = TestClient(app, raise_server_exceptions=False)

    def send(method: str, url: str, **options: object) -> None:
        response = client.request(method, url, **options)
        print(method, url, response.status_code, repr(response.text), EVENTS)
        EVENTS.clear()

    item = {"id": 1, "name": "a"}
    send("POST", "/items", json=item, headers={"Authorization": "Bearer token"})
    send("POST", "/items", json=item, headers={"Authorization": "Bearer refused"})
    send("GET", "/items/1?db=wire")
    send("GET", "/items/2")
    send("GET", "/items/3")
    send("GET", "/items")
    print("the route dependency and the method share the session:", len(SEEN) == 2 and SEEN[0] is SEEN[1])
    send("GET", "/health")
    app.dependency_overrides[get_db] = Fake
    send("GET", "/items/1")


class Fake(Session):
    def __init__(self) -> None:
        EVENTS.append("override")

    def get(self, key: int) -> str:
        return f"fake {key}"


def refused(create: Callable[[], FastAPI]) -> None:
    try:
        create()
    except TypeError as error:
        print("create_app:", error)
