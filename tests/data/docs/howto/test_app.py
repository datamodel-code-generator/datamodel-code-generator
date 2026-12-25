from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import problems
from app.main import app

client = TestClient(app)
ALICE = {"Authorization": "Bearer secret-token"}
JSON = {"Content-Type": "application/json"}
MISMATCH = "The request does not match the API"


def test_upload_and_get_photo() -> None:
    uploaded = client.put("/pets/1/photo", headers=ALICE, files={"file": b"\x89PNG"}, data={"caption": "Rex"})
    assert uploaded.status_code == 201
    assert uploaded.json() == {"petId": 1, "size": 4, "owner": "alice", "caption": "Rex"}
    assert client.get("/pets/1/photo").json() == uploaded.json()


def test_photos_per_tenant() -> None:
    client.put("/pets/2/photo", headers={**ALICE, "X-Tenant": "shelter"}, files={"file": b"..."})
    assert client.get("/pets/2/photo", headers={"X-Tenant": "shelter"}).status_code == 200
    missing = client.get("/pets/2/photo")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Pet 2 has no photo"}


def test_credentials() -> None:
    assert client.put("/pets/1/photo", files={"file": b""}).status_code == 401
    wrong = {"Authorization": "Bearer wrong"}
    assert client.put("/pets/1/photo", headers=wrong, files={"file": b""}).status_code == 403


def test_validation_errors() -> None:
    response = client.get("/pets/one/photo")
    assert response.status_code == 422
    assert response.json() == {
        "detail": [
            {
                "type": "int_parsing",
                "loc": ["path", "petId"],
                "msg": "Input should be a valid integer, unable to parse string as an integer",
            }
        ]
    }


def test_source_document() -> None:
    document = client.get("/openapi.json").json()
    assert document["paths"]["/pets/{petId}/photo"]["put"]["operationId"] == "uploadPhoto"


def test_describe_photo() -> None:
    client.put("/pets/3/photo", headers=ALICE, files={"file": b"..."})
    described = client.patch("/pets/3/photo", headers=ALICE, json={"caption": "Rex"})
    assert described.status_code == 200
    assert described.json() == {"petId": 3, "size": 3, "owner": "alice", "caption": "Rex"}
    missing = client.patch("/pets/4/photo", headers=ALICE, json={"caption": "Rex"})
    assert missing.headers["content-type"] == "application/problem+json"
    assert missing.json() == {"type": "about:blank", "status": 404, "detail": "Pet 4 has no photo"}


REJECTED = [
    pytest.param({"json": {"caption": "Rex"}}, 401, 401, "Not authenticated", id="no-token"),
    pytest.param({"headers": ALICE | JSON, "content": "{"}, 422, 400, "Malformed JSON", id="malformed-json"),
    pytest.param({"headers": ALICE, "json": {}}, 422, 422, MISMATCH, id="missing-field"),
    pytest.param({"headers": ALICE, "json": {"caption": ["s3cret"]}}, 422, 422, MISMATCH, id="secret-in-a-bad-field"),
]


@pytest.mark.parametrize(("sent", "before", "after", "detail"), REJECTED)
@pytest.mark.parametrize("application", [problems.app, problems.own_app], ids=["create_app", "own_app"])
def test_declared_errors(application: FastAPI, sent: dict[str, Any], before: int, after: int, detail: str) -> None:
    default = client.patch("/pets/1/photo", **sent)
    assert (default.status_code, default.headers["content-type"]) == (before, "application/json")
    response = TestClient(application).patch("/pets/1/photo", **sent)
    assert (response.status_code, response.headers["content-type"]) == (after, "application/problem+json")
    assert response.json() == {"type": "about:blank", "status": after, "detail": detail}
    challenge = "Bearer" if after == 401 else None
    assert default.headers.get("www-authenticate") == response.headers.get("www-authenticate") == challenge
    assert "s3cret" not in response.text


def test_own_routes_keep_their_errors() -> None:
    own = TestClient(problems.own_app)
    assert own.get("/health").json() == {"ok": True, "verbose": False}
    invalid = own.get("/health?verbose=s3cret")
    assert (invalid.status_code, invalid.headers["content-type"]) == (422, "application/json")
    assert [record["loc"] for record in invalid.json()["detail"]] == [["query", "verbose"]]
    assert own.get("/unknown").json() == {"detail": "Not Found"}
    unknown = TestClient(problems.app).get("/unknown")
    assert unknown.json() == {"type": "about:blank", "status": 404, "detail": "Not Found"}
