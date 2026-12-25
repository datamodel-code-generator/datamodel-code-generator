"""Regression tests for Issue #8474: preserve schema-required defaulted fields in FastAPI responses."""

from __future__ import annotations

import importlib
import sys
from typing import TYPE_CHECKING

import pytest

pytest.importorskip("fastapi")  # ruff: ignore[banned-api]

from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, TypeAdapter

from datamodel_code_generator.__main__ import main
from datamodel_code_generator._runtime.model_codecs.pydantic_required_defaults import required_defaults_json

if TYPE_CHECKING:
    from pathlib import Path

_DISCRIMINATED_OPENAPI = """\
openapi: 3.1.0
info:
  title: Reproduction
  version: '1.0'
paths:
  /items:
    get:
      operationId: getItems
      tags: [items]
      responses:
        '204':
          description: Success
        '409':
          description: Request could not be completed
          content:
            application/problem+json:
              schema:
                oneOf:
                  - $ref: '#/components/schemas/Busy'
                  - $ref: '#/components/schemas/Conflict'
                discriminator:
                  propertyName: type
                  mapping:
                    busy: '#/components/schemas/Busy'
                    conflict: '#/components/schemas/Conflict'
  /status:
    get:
      operationId: getStatus
      tags: [items]
      responses:
        '200':
          description: Current status
          content:
            application/json:
              schema:
                $ref: '#/components/schemas/Envelope'
components:
  schemas:
    Busy:
      type: object
      required: [type, detail]
      properties:
        type:
          type: string
          const: busy
          default: busy
        detail:
          type: string
        note:
          type: string
    Conflict:
      type: object
      required: [type, detail]
      properties:
        type:
          type: string
          const: conflict
          default: conflict
        detail:
          type: string
    Inner:
      type: object
      required: [kind-tag]
      properties:
        kind-tag:
          type: string
          const: inner
          default: inner
        optional_note:
          type: string
    Envelope:
      type: object
      required: [kind, items]
      properties:
        kind:
          type: string
          const: envelope
          default: envelope
        items:
          type: array
          items:
            $ref: '#/components/schemas/Inner'
        extra_opt:
          type: string
"""


def _generate_and_import(tmp_path: Path, pkg_name: str, *, use_default: bool) -> tuple[object, object, Path]:
    spec = tmp_path / "openapi.yaml"
    spec.write_text(_DISCRIMINATED_OPENAPI, encoding="utf-8")
    pkg_dir = tmp_path / pkg_name
    pkg_dir.mkdir()
    (pkg_dir / "__init__.py").write_text("", encoding="utf-8")

    args = [
        "--input",
        str(spec),
        "--input-file-type",
        "openapi",
        "--openapi-scopes",
        "schemas",
        "api",
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--formatters",
        "builtin",
        "--generate-server",
        "fastapi",
        "--output",
        str(pkg_dir / "models.py"),
        "--server-output",
        str(pkg_dir / "server"),
        "--server-package",
        f"{pkg_name}.server",
        "--server-model-package",
        f"{pkg_name}.models",
    ]
    if use_default:
        args.append("--use-default")

    assert main(args) == 0

    sys.path.insert(0, str(tmp_path))
    models_mod = importlib.import_module(f"{pkg_name}.models")
    server_mod = importlib.import_module(f"{pkg_name}.server")
    return models_mod, server_mod, pkg_dir


def test_http_result_preserves_required_discriminator_from_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pkg_name = "repro_issue_8474_defaults"
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        models_mod, server_mod, _ = _generate_and_import(tmp_path, pkg_name, use_default=True)
        busy_cls = models_mod.Busy
        inner_cls = models_mod.Inner
        envelope_cls = models_mod.Envelope
        http_result = server_mod.HTTPResult
        create_app = server_mod.create_app

        busy_instance = busy_cls(detail="Try again")
        inner_instance = inner_cls()
        envelope_instance = envelope_cls(items=[inner_instance])

        class Items:
            def get_items(self) -> object:
                return http_result(409, busy_instance)

            def get_status(self) -> object:
                return envelope_instance

        client = TestClient(create_app(items=Items()))

        # HTTPResult discriminated oneOf includes defaulted required discriminator and omits unset optional fields.
        resp = client.get("/items")
        assert resp.status_code == 409
        assert resp.headers["content-type"].startswith("application/problem+json")
        assert resp.json() == {"type": "busy", "detail": "Try again"}
        assert busy_instance.model_fields_set == {"detail"}

        # Primary 200 bare return also preserves nested and aliased required defaulted fields while omitting optionals.
        status_resp = client.get("/status")
        assert status_resp.status_code == 200
        assert status_resp.json() == {"kind": "envelope", "items": [{"kind-tag": "inner"}]}
        assert envelope_instance.model_fields_set == {"items"}
        assert inner_instance.model_fields_set == set()
    finally:
        for mod_name in [name for name in sys.modules if name == pkg_name or name.startswith(f"{pkg_name}.")]:
            sys.modules.pop(mod_name, None)


def test_contract_omits_required_defaults_when_none_exist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pkg_name = "repro_issue_8474_no_defaults"
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        _, _, pkg_dir = _generate_and_import(tmp_path, pkg_name, use_default=False)
        contract_text = (pkg_dir / "server" / "_generated" / "contract.py").read_text(encoding="utf-8")
        assert "required_defaults_json" not in contract_text
        assert not (pkg_dir / "server" / "_runtime" / "model_codecs" / "pydantic_required_defaults.py").exists()
    finally:
        for mod_name in [name for name in sys.modules if name == pkg_name or name.startswith(f"{pkg_name}.")]:
            sys.modules.pop(mod_name, None)


_UNIQUE_ITEMS_SET_OPENAPI = """\
openapi: 3.1.0
info:
  title: UniqueItemsSet
  version: '1.0'
paths:
  /bundle:
    get:
      operationId: getBundle
      tags: [items]
      responses:
        '200':
          description: Bundle
          content:
            application/json:
              schema:
                $ref: '#/components/schemas/Bundle'
components:
  schemas:
    Item:
      type: object
      required: [kind]
      properties:
        kind:
          type: string
          const: item
          default: item
        note:
          type: string
    Bundle:
      type: object
      required: [items]
      properties:
        items:
          type: array
          uniqueItems: true
          items:
            $ref: '#/components/schemas/Item'
"""


def test_required_defaults_preserved_inside_sets_and_frozensets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pkg_name = "repro_issue_8474_unique_sets"
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        spec = tmp_path / "openapi.yaml"
        spec.write_text(_UNIQUE_ITEMS_SET_OPENAPI, encoding="utf-8")
        pkg_dir = tmp_path / pkg_name
        pkg_dir.mkdir()
        (pkg_dir / "__init__.py").write_text("", encoding="utf-8")

        args = [
            "--input",
            str(spec),
            "--input-file-type",
            "openapi",
            "--openapi-scopes",
            "schemas",
            "api",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--generate-server",
            "fastapi",
            "--use-default",
            "--use-unique-items-as-set",
            "--use-unique-items-as-set-by-value",
            "--enable-faux-immutability",
            "--output",
            str(pkg_dir / "models.py"),
            "--server-output",
            str(pkg_dir / "server"),
            "--server-package",
            f"{pkg_name}.server",
            "--server-model-package",
            f"{pkg_name}.models",
        ]
        assert main(args) == 0

        models_mod = importlib.import_module(f"{pkg_name}.models")
        server_mod = importlib.import_module(f"{pkg_name}.server")

        item_instance = models_mod.Item()
        bundle_instance = models_mod.Bundle(items={item_instance})

        class Items:
            def get_bundle(self) -> object:
                return bundle_instance

        client = TestClient(server_mod.create_app(items=Items()))
        resp = client.get("/bundle")
        assert resp.status_code == 200
        assert resp.json() == {"items": [{"kind": "item"}]}
        assert item_instance.model_fields_set == set()
    finally:
        for mod_name in [name for name in sys.modules if name == pkg_name or name.startswith(f"{pkg_name}.")]:
            sys.modules.pop(mod_name, None)

    class FrozenItem(BaseModel):
        model_config = ConfigDict(frozen=True)
        kind: str = "item"
        note: str | None = None

    class FrozenEnvelope(BaseModel):
        items: frozenset[FrozenItem]

    frozen_item = FrozenItem()
    envelope = FrozenEnvelope(items=frozenset({frozen_item}))
    dump = required_defaults_json({FrozenItem: ("kind",)})
    assert dump(TypeAdapter(FrozenEnvelope), envelope) == b'{"items":[{"kind":"item"}]}'
    assert frozen_item.model_fields_set == set()
