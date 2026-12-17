"""Write a TypedDict whose key narrows a key of its base without the base, which a type checker would hold it to."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING, Any, get_type_hints

import msgspec
import pytest
from jsonschema import Draft202012Validator
from referencing import Registry
from referencing.jsonschema import DRAFT202012

from tests.conftest import assert_output
from tests.main.conftest import (
    DATA_PATH,
    JSON_SCHEMA_DATA_PATH,
    _generated_model,
    _generated_package_module,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from pathlib import Path

INPUT_PATH = JSON_SCHEMA_DATA_PATH / "typed_dict_narrowed_keys.json"
OVERRIDDEN_INPUT_PATH = JSON_SCHEMA_DATA_PATH / "typed_dict_overridden_narrowed_keys.json"
DOCUMENTS_PATH = DATA_PATH / "payloads" / "typed_dict_narrowed_keys" / "documents.json"


def _verdict(model: Any, document: dict[str, Any]) -> str:
    """Return whether a generated TypedDict accepts a JSON document."""
    try:
        msgspec.convert(document, model)
    except msgspec.ValidationError:
        return "rejects"
    return "accepts"


@pytest.mark.parametrize(
    "options",
    [
        pytest.param([], id="default"),
        pytest.param(["--base-class", "typing_extensions.TypedDict"], id="base-class"),
        pytest.param(["--base-class-map", '{"Base": "typing_extensions.TypedDict"}'], id="base-class-map"),
    ],
)
def test_typed_dict_narrowed_keys(output_file: Path, options: list[str]) -> None:
    """Declare every key of the bases on a TypedDict that declares a key of a base with another annotation.

    ``NullDropped`` drops the null of ``a``, ``TypeNarrowed`` types ``b`` by a model and ``Required`` requires ``a``,
    which a type checker rejects as a mutable key of a subclass; ``Restated`` declares ``c`` as ``Base`` does and keeps
    its base. ``NarrowedAgain`` narrows the key ``NullDropped`` narrowed, and ``KeptNarrowing`` declares it as
    ``NullDropped`` does, so it keeps that base once ``NullDropped`` writes its keys itself. A class that drops its
    bases takes the configured base class; where ``--base-class-map`` gives ``Base`` one the others do not take, they
    keep their bases. The models accept the documents of the schema and reject the others.
    """
    run_main_and_assert(
        input_path=INPUT_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--formatters", "builtin", "--output-model-type", "typing.TypedDict", *options],
    )
    validator = Draft202012Validator(json.loads(INPUT_PATH.read_text()))
    lines: list[str] = []
    with _generated_model(output_file, "typed_dict_narrowed_keys_model", "Model") as model:
        get_type_hints(model, localns=vars(sys.modules[model.__module__]))
        lines.extend(
            f"{json.dumps(document)}: schema {'accepts' if validator.is_valid(document) else 'rejects'}, "
            f"model {_verdict(model, document)}\n"
            for document in json.loads(DOCUMENTS_PATH.read_text())
        )
    assert_output("".join(lines), name="payloads")


def test_typed_dict_narrowed_keys_of_one_python_name(output_file: Path) -> None:
    """Keep apart the keys of one Python name where a TypedDict that narrows a key writes the keys of its base.

    ``Child`` narrows ``x`` and declares ``foo_bar`` beside the ``foo-bar`` of ``Base``, so it declares both keys, each
    required as its own schema says. The model accepts the documents of the schema and rejects the others.
    """
    input_path = JSON_SCHEMA_DATA_PATH / "typed_dict_narrowed_keys_python_names.json"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--formatters", "builtin", "--output-model-type", "typing.TypedDict"],
    )
    validator = Draft202012Validator(json.loads(input_path.read_text()))
    documents = [
        {"foo_bar": 1},
        {"foo_bar": 1, "foo-bar": "s", "x": "t"},
        {"foo-bar": "s"},
        {"foo_bar": 1, "foo-bar": 2},
        {"foo_bar": 1, "x": None},
    ]
    with _generated_model(output_file, "typed_dict_narrowed_keys_python_names_model", "Model") as model:
        lines = [
            f"{json.dumps(document)}: schema {'accepts' if validator.is_valid(document) else 'rejects'}, "
            f"model {_verdict(model, document)}\n"
            for document in documents
        ]
    assert_output("".join(lines), name="payloads")


def test_typed_dict_narrowed_keys_modules(output_dir: Path) -> None:
    """Import the models the keys of a base in another module name where a TypedDict writes them without the base.

    ``Child`` narrows ``a`` of ``Base``, so it writes ``detail`` and ``other`` itself and imports ``Detail`` from the
    module of ``Base`` and ``Other`` from its own module, but no longer ``Base``; ``GrandChild`` keeps ``Child``.
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "typed_dict_narrowed_keys_modules",
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=["--formatters", "builtin", "--output-model-type", "typing.TypedDict"],
    )
    with _generated_package_module(output_dir, "grand_child") as module:
        get_type_hints(module.GrandChild)


@pytest.mark.parametrize(
    "options",
    [
        pytest.param(["--type-overrides", '{"Id": "uuid.UUID"}'], id="model"),
        pytest.param(["--type-overrides", '{"Base.x": "uuid.UUID"}'], id="key-of-base"),
        pytest.param(["--type-overrides", '{"RequiredX.x": "uuid.UUID"}'], id="key-of-subclass"),
        pytest.param(
            ["--type-overrides", '{"Id": "uuid.UUID"}', "--type-overrides-replace-whole-type"], id="whole-type"
        ),
    ],
)
def test_typed_dict_overridden_inherited_keys(output_file: Path, options: list[str]) -> None:
    """Keep a key of a base whose type ``--type-overrides`` wrote where a TypedDict writes the keys of its base (#7448).

    ``Narrowed`` and ``DescribedX`` narrow ``y`` of ``Base`` and ``RequiredX`` requires ``x``, so each writes the keys
    of ``Base`` itself; ``DescribedX`` gives ``x`` no type of its own and ``Grand`` keeps ``Narrowed``. Every class
    keeps ``x`` with the type the override wrote; where it names the key of one class, a class that declares ``x``
    itself keeps the type of the schema. ``Retyped`` narrows the optional ``w`` of ``Base`` to a reference the override
    maps, so ``w`` stays optional and takes the type of the override, not the type of ``Base``. The models
    accept the documents of the schema with the keys typed and reject an ``x`` that is no UUID
    where the override reaches it.
    """
    run_main_and_assert(
        input_path=OVERRIDDEN_INPUT_PATH,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--formatters", "builtin", "--output-model-type", "typing.TypedDict", *options],
    )
    validator = Draft202012Validator(json.loads(OVERRIDDEN_INPUT_PATH.read_text()))
    uuid = "6f1c5e0a-3b2d-4c8e-9a7f-1d2e3f4a5b6c"
    valid = {
        "base": {"x": uuid, "y": "b"},
        "narrowed": {"x": uuid, "y": "a"},
        "required_x": {"x": uuid},
        "described_x": {"x": uuid},
        "retyped": {"w": uuid},
        "grand": {"x": uuid, "z": 1},
    }
    documents = [
        valid,
        {"base": {"x": "s"}},
        {"narrowed": {"x": "s"}},
        {"required_x": {}},
        {"required_x": {"x": "s"}},
        {"described_x": {"x": "s"}},
        {"retyped": {}},
        {"retyped": {"w": "s"}},
        {"grand": {"x": "s"}},
    ]
    with _generated_model(output_file, "typed_dict_overridden_narrowed_keys_model", "Model") as model:
        get_type_hints(model, localns=vars(sys.modules[model.__module__]))
        lines = [
            f"{json.dumps(document)}: schema {'accepts' if validator.is_valid(document) else 'rejects'}, "
            f"model {_verdict(model, document)}\n"
            for document in documents
        ]
        lines.append(f"parsed: {msgspec.json.encode(msgspec.convert(valid, model)).decode()}\n")
    assert_output("".join(lines), name="payloads")


def test_typed_dict_overridden_inherited_keys_modules(output_dir: Path) -> None:
    """Keep a key of a base in another module whose type ``--type-overrides`` wrote where a TypedDict writes it (#7448).

    ``Child`` narrows ``a`` of ``Base``, so it writes the required ``detail`` of ``Base`` itself, typed by the override
    of ``Detail`` as ``Base`` types it; ``GrandChild`` keeps ``Child``.
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "typed_dict_narrowed_keys_modules",
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=[
            "--formatters",
            "builtin",
            "--output-model-type",
            "typing.TypedDict",
            "--type-overrides",
            '{"Detail": "uuid.UUID"}',
        ],
    )
    with _generated_package_module(output_dir, "grand_child") as module:
        get_type_hints(module.GrandChild)


def test_functional_typed_dict_inherited_keys_modules(output_dir: Path, tmp_path: Path) -> None:
    """Import the types of the keys a functional TypedDict copies from a base in another module (#6323).

    The functional form, written for the key ``a-b``, writes no base, so it declares the key ``q`` of the base itself
    and imports ``Foo`` from the module of the base, but no longer the base. The model accepts the documents of the
    schema and rejects the others.
    """
    base = {
        "$defs": {"Foo": {"type": "object", "properties": {"x": {"type": "string"}}}},
        "type": "object",
        "properties": {"q": {"$ref": "#/$defs/Foo"}},
    }
    child = {"allOf": [{"$ref": "base.json"}, {"type": "object", "properties": {"a-b": {"type": "string"}}}]}
    (input_path := tmp_path / "functional_inherited_keys").mkdir()
    (input_path / "base.json").write_text(json.dumps(base), encoding="utf-8")
    (input_path / "child.json").write_text(json.dumps(child), encoding="utf-8")
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=["--formatters", "builtin", "--output-model-type", "typing.TypedDict"],
    )
    validator = Draft202012Validator(
        child, registry=Registry().with_resource("base.json", DRAFT202012.create_resource(base))
    )
    documents = [{"q": {"x": "s"}, "a-b": "t"}, {}, {"q": {"x": 1}}, {"q": "s"}, {"a-b": 1}]
    with _generated_package_module(output_dir, "child") as module:
        get_type_hints(module.Model)
        assert_output(
            "".join(
                f"{json.dumps(document)}: schema {'accepts' if validator.is_valid(document) else 'rejects'}, "
                f"model {_verdict(module.Model, document)}\n"
                for document in documents
            ),
            name="payloads",
        )
