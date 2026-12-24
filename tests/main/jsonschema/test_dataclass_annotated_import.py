"""Import Annotated for the types a Pydantic dataclass field writes beside metadata it assigns."""

from __future__ import annotations

import json
from contextlib import nullcontext
from pathlib import Path

import pytest
from pydantic import ValidationError

from datamodel_code_generator.model.base import TEMPLATE_DIR
from tests.capabilities import needs
from tests.conftest import assert_output
from tests.main.conftest import (
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    _generated_model,
    _generated_package_module,
    run_main_case,
)

SCHEMA = JSON_SCHEMA_DATA_PATH / "annotated_types_with_default_factories.json"
ENGINE_SCHEMA = JSON_SCHEMA_DATA_PATH / "python_engine_pattern_beside_all_of_in_defaults.json"
ARGS = ("--output-model-type", "pydantic_v2.dataclass", "--formatters", "builtin", "--disable-timestamp")
OPTION_SETS = {
    "options": (
        "--use-annotated",
        "--collapse-root-models",
        "--collapse-constrained-root-models-as-annotated",
    ),
    "preset": ("--preset", "standard-py314-20261222", "--target-python-version", "3.14"),
}
INVALID = {
    "stops": ["tokyo"],
    "fares": {"adult": "free"},
    "zones": ["Z0"],
    "legs": [["T"]],
    "closed": ["2026-12-31T00:00"],
    "names": [1],
}
"""A value of each property that its annotation refuses."""
CODES = {"type": "array", "items": {"type": "string", "pattern": "^[A-Z]{3}$"}}
KIND = {"oneOf": [{"const": "local", "description": "Every stop"}, {"const": "rapid", "description": "Main stops"}]}
REQUIRED = {
    "alias": ({"stop-codes": CODES}, ("--target-pydantic-version", "2")),
    "kw_only": ({"stops": {**CODES, "kw_only": True}}, ("--field-extra-keys", "kw_only")),
    "described_enum": (
        {"kind": KIND, "stops": {**CODES, "kw_only": True}},
        ("--field-extra-keys", "kw_only"),
    ),
}
"""Required properties, with the options that make the dataclass assign the metadata of the last one."""

NAME = {"type": "string"}
BOUND = {
    "additional_import": (
        {**CODES, "default": []},
        None,
        ("--additional-imports", "typing.Annotated", "--formatters", "black"),
    ),
    "header": ({**CODES, "default": []}, None, ("--custom-file-header", "from typing import Annotated")),
    "guarded_header": (
        {**CODES, "default": []},
        None,
        (
            "--custom-file-header",
            "try:\n    from typing import Annotated\nexcept ImportError:\n    from typing_extensions import Annotated",
        ),
    ),
    "star_header": ({**CODES, "default": []}, None, ("--custom-file-header", "from typing import *  # noqa: F403")),
    "class": (
        {"type": "array", "items": {"$ref": "#/definitions/Annotated"}, "default": []},
        {"Annotated": {"type": "object", "properties": {"note": NAME}}},
        (),
    ),
}
"""The stop codes, the definitions and the options of modules that bind the name without the import of a field."""

BASE_CODES = {"plain": {}, "engine": {"pattern": "^(?!x)[a-z]+$"}, "rejected": {"pattern": "^\\p{L}+$"}}
"""Base properties: without a pattern, with one that selects Python's engine and with one that engine cannot build."""


def test_dataclass_of_annotated_types_with_default_factories(output_file: Path) -> None:
    """A class whose fields all have a default factory imports the Annotated their types write."""
    run_main_case(output_file, SCHEMA, "jsonschema", [*ARGS, *OPTION_SETS["options"]])


@pytest.mark.parametrize("options", ["options", pytest.param("preset", marks=needs("native-deferred-annotations"))])
@pytest.mark.parametrize("name", INVALID)
def test_dataclass_field_imports_the_annotated_of_its_type(name: str, options: str, tmp_path: Path) -> None:
    """Without another field that imports it, each type gets Annotated, and one that writes none gets no import."""
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    schema["properties"] = {name: schema["properties"][name]}
    input_path = tmp_path / "route.json"
    input_path.write_text(json.dumps(schema), encoding="utf-8")
    output_path = tmp_path / "model.py"
    run_main_case(output_path, input_path, "jsonschema", [*ARGS, *OPTION_SETS[options]])
    with _generated_model(output_path, "route_model", "Route") as model:
        assert_output(f"{model()}\n", name="default")
        with pytest.raises(ValidationError):
            model(**{name: INVALID[name]})


def _write_schema(
    path: Path, properties: dict[str, object], required: list[str], definitions: dict[str, object] | None = None
) -> Path:
    schema = {"title": "Route", "type": "object", "properties": properties, "required": required}
    path.write_text(json.dumps(schema | {"definitions": definitions or {}}), encoding="utf-8")
    return path


@pytest.mark.parametrize("case", REQUIRED)
def test_required_dataclass_field_imports_the_annotated_of_its_type(case: str, tmp_path: Path) -> None:
    """A required field that assigns an alias or a keyword-only flag gets Annotated as one with a factory does."""
    properties, options = REQUIRED[case]
    input_path = _write_schema(tmp_path / "route.json", properties, list(properties))
    output_path = tmp_path / "model.py"
    run_main_case(output_path, input_path, "jsonschema", [*ARGS, *OPTION_SETS["options"], *options])
    *_, last = properties
    values = {name: "local" if name == "kind" else ["TYO"] for name in properties}
    with _generated_model(output_path, "route_model", "Route") as model:
        assert_output(f"{model(**values)}\n", name="value")
        with pytest.raises(ValidationError):
            model(**{**values, last: ["tokyo"]})


@pytest.mark.parametrize("case", BOUND)
def test_dataclass_module_that_binds_annotated_keeps_its_imports(case: str, tmp_path: Path) -> None:
    """A module that has the import from an option, or whose own class has the name, gets no second one."""
    codes, definitions, options = BOUND[case]
    input_path = _write_schema(tmp_path / "route.json", {"name": NAME, "stop-codes": codes}, ["name"], definitions)
    output_path = tmp_path / "model.py"
    run_main_case(output_path, input_path, "jsonschema", [*ARGS, *OPTION_SETS["options"], *options])
    with _generated_model(output_path, "route_model", "Route") as model:
        assert_output(f"{model(name='Yamanote')}\n", name="value")


def test_dataclass_template_that_imports_annotated_keeps_its_module(tmp_path: Path) -> None:
    """A class that a custom template writes with the import gets no second one."""
    template = Path("pydantic_v2", "dataclass.jinja2")
    custom = tmp_path / "templates" / template
    custom.parent.mkdir(parents=True)
    custom.write_text(
        f"from typing import Annotated\n{(TEMPLATE_DIR / template).read_text(encoding='utf-8')}", encoding="utf-8"
    )
    input_path = _write_schema(tmp_path / "route.json", {"stops": {**CODES, "default": []}}, [])
    options = ("--formatters", "black", "--custom-template-dir", str(tmp_path / "templates"))
    output_path = tmp_path / "model.py"
    run_main_case(output_path, input_path, "jsonschema", [*ARGS, *OPTION_SETS["options"], *options])
    with _generated_model(output_path, "route_model", "Route") as model:
        assert_output(f"{model()}\n", name="value")


def test_dataclass_in_a_cycle_imports_the_annotated_of_its_described_fields(output_file: Path) -> None:
    """A field that loses its default factory to a cycle, and so writes its description in the type, gets Annotated."""
    options = ("--use-annotated", "--use-default-factory-for-optional-nested-models")
    run_main_case(
        output_file, JSON_SCHEMA_DATA_PATH / "described_parent_in_a_cycle.json", "jsonschema", [*ARGS, *options]
    )
    with _generated_model(output_file, "folder_model", "Folder") as model:
        assert_output(f"{model(parent={'target': {'name': 'root'}})}\n", name="value")


def test_dataclass_redeclaring_a_field_without_its_pattern_keeps_its_imports(output_dir: Path) -> None:
    """A module whose class writes an inherited field without the pattern its engine cannot build gets no import."""
    input_path = OPEN_API_DATA_PATH / "python_engine_beside_rejected_in_other_modules.yaml"
    with pytest.warns(UserWarning, match="regex engine"):
        run_main_case(output_dir, input_path, "openapi", [*ARGS, *OPTION_SETS["options"]])
    with _generated_package_module(output_dir, "c") as module:
        assert_output(f"{module.Both(tint='12')}\n", name="value")


@pytest.mark.parametrize("name", ["hosts", "aliases"])
def test_dataclass_builds_the_inlined_pattern_with_the_engine_it_needs(name: str, tmp_path: Path) -> None:
    """A pattern only Python reads, taken from a root type inlined into an item or a map value, selects the engine."""
    schema = json.loads(ENGINE_SCHEMA.read_text(encoding="utf-8"))
    properties = {key: schema["properties"][key] for key in ("owner", name)}
    input_path = _write_schema(tmp_path / "deployment.json", properties, [], schema["definitions"])
    output_path = tmp_path / "model.py"
    run_main_case(output_path, input_path, "jsonschema", [*ARGS, *OPTION_SETS["options"]])
    value, refused = (["db"], ["DB"]) if name == "hosts" else ({"main": "db"}, {"main": "DB"})
    with _generated_model(output_path, "deployment_model", "Route") as model:
        assert_output(f"{model(owner={'email': 'ops@example.com'}, **{name: value})}\n", name="value")
        with pytest.raises(ValidationError):
            model(**{name: refused})


@pytest.mark.parametrize("base", BASE_CODES)
def test_dataclass_that_selects_the_engine_keeps_its_base(base: str, tmp_path: Path) -> None:
    """A base keeps its pattern and its config items, and a subclass that takes its engine gets no config of its own."""
    schema = json.loads(ENGINE_SCHEMA.read_text(encoding="utf-8"))
    schema["definitions"]["Base"] = {
        "type": "object",
        "properties": {"code": NAME | BASE_CODES[base]},
        "additionalProperties": False,
    }
    schema["properties"] = {"hosts": schema["properties"]["hosts"]}
    input_path = tmp_path / "deployment.json"
    input_path.write_text(json.dumps(schema | {"allOf": [{"$ref": "#/definitions/Base"}]}), encoding="utf-8")
    output_path = tmp_path / "model.py"
    with pytest.warns(UserWarning, match="regex engine") if base == "rejected" else nullcontext():
        run_main_case(output_path, input_path, "jsonschema", [*ARGS, *OPTION_SETS["options"]])
    with _generated_model(output_path, "deployment_model", "Deployment") as model:
        assert_output(f"{model(code='ab', hosts=['db'])}\n", name="value")
        with pytest.raises(ValidationError):
            model(hosts=["DB"])
