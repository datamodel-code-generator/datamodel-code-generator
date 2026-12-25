"""Serve a method that receives the row its path names, from a dependency named like the path parameter it reads."""

from app import models
from app.deps import ROWS
from app.server import create_app
from app.server.services import ItemsService
from fastapi.testclient import TestClient


class Items(ItemsService):
    def get_item(self, *, item: str, item_1: int) -> models.Item:
        return models.Item(id=item_1, name=item)


ROWS[5] = "stored"
app = create_app(items=Items(), source_openapi=False)
response = TestClient(app).get("/items/5")
print("GET /items/5", response.status_code, response.text)
print("FastAPI's own document:", *app.openapi()["paths"])
