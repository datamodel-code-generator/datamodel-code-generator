"""Import two classes of one name from two modules under two names (#7436, #8146)."""

from __future__ import annotations

import functools
import json
import operator
import sys
from contextlib import contextmanager
from typing import TYPE_CHECKING, get_args, get_type_hints

import pydantic
import pytest

from tests.conftest import assert_output
from tests.main.conftest import (
    JSON_SCHEMA_DATA_PATH,
    _forget_generated_package,
    _generated_model,
    _generated_package_module,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path
    from types import ModuleType

INPUTS = JSON_SCHEMA_DATA_PATH / "import_name_collisions"
CONFIGURED_CLASSES = {
    "billing/base.py": ("Base", "BaseModel", "Money", "Note"),
    "crm/base.py": ("Base", "Money"),
}
"""The classes the outputs import: ``billing`` and ``crm`` both name a class ``Base`` and ``Money``, ``billing`` also
one named like Pydantic's ``BaseModel`` and one named like the generated ``Note``."""
BILLING_AND_CRM = json.dumps({"Tag": "billing.base.Base", "Note": "crm.base.Base"})

WRITTEN_INPUTS: dict[str, tuple[str, dict[tuple[str, ...], object]]] = {
    "custom_base_path.json": (
        "tag_note.json",
        {("$defs", "Tag", "customBasePath"): "billing.base.Base", ("$defs", "Note", "customBasePath"): "crm.base.Base"},
    ),
    "stand_in_shadowed.json": (
        "stand_in.json",
        {("properties", "p"): {"$ref": "#/$defs/Parent"}, ("properties", "Base"): {"type": "string"}},
    ),
    "extra_items.json": (
        "tag_note.json",
        {
            ("additionalProperties",): {"$ref": "#/$defs/Extra"},
            ("$defs", "Extra"): {"type": "object", "x-python-import": {"module": "crm.base", "name": "Money"}},
        },
    ),
}
"""The inputs the test writes: a stored input and the value each key path of it takes. A stored input whose every run
imports packages the behaviour gate does not have would be compared failing on both sides."""


@pytest.mark.parametrize(
    ("input_name", "options"),
    [
        pytest.param("tag_note.json", ("--base-class-map", BILLING_AND_CRM), id="base-class-map"),
        pytest.param(
            "tag_note.json",
            ("--base-class", "crm.base.Base", "--base-class-map", json.dumps({"Tag": "billing.base.Base"})),
            id="base-class-beside-base-class-map",
        ),
        pytest.param("custom_base_path.json", (), id="custom-base-path"),
        pytest.param(
            "tag_note.json",
            ("--base-class-map", json.dumps({"Tag": "billing.base.BaseModel"})),
            id="named-like-the-library-base",
        ),
        pytest.param(
            "tag_note.json",
            ("--base-class-map", json.dumps({"Tag": ["billing.base.Base", "crm.base.Base"]})),
            id="one-class-two-bases",
        ),
        pytest.param(
            "tag_note.json",
            ("--type-overrides", json.dumps({"Root.t": "billing.base.Money", "Root.n": "crm.base.Money"})),
            id="type-overrides",
        ),
        pytest.param(
            "tag_note.json",
            (
                *("--type-overrides", json.dumps({"Tag.name": "crm.base.Base"})),
                *("--base-class-map", json.dumps({"Note": "billing.base.Base"})),
            ),
            id="type-override-beside-base",
        ),
        pytest.param(
            "parent.json",
            (
                *("--type-overrides", json.dumps({"Parent": "crm.base.Base"})),
                *("--base-class-map", json.dumps({"Note": "billing.base.Base"})),
            ),
            id="model-type-override-beside-base",
        ),
        pytest.param(
            "stand_in.json", ("--base-class-map", json.dumps({"Note": "billing.base.Base"})), id="x-python-import-base"
        ),
        pytest.param("stand_in_shadowed.json", (), id="x-python-import-base-shadowed-by-a-field"),
        pytest.param(
            "tag_note.json",
            ("--base-class-map", json.dumps({"Tag": "billing.base.Note"})),
            id="named-like-a-generated-class",
        ),
    ],
)
def test_import_name_collisions(
    output_file: Path, input_name: str, options: tuple[str, ...], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Give each class the base and each field the type its configuration names, where two share a name.

    The second of two imports that bind one name takes the alias ``<name>_aliased``; Pydantic's ``BaseModel``, which
    the templates write by name, keeps its name. Up to 0.112.0 both imports were written and the later one bound the
    name for every class, so ``Tag`` inherited ``crm.base.Base`` and a class listing both bases failed to import. A
    base named like a generated class still renames the class (``NoteModel``). A stand-in base whose import a field
    named like it aliases is written by that alias: up to 0.112.0 ``class Tag(Base)`` named the field's name.
    """
    run_main_and_assert(
        input_path=_input_path(input_name, tmp_path),
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[*("--formatters", "builtin", "--disable-timestamp"), *options],
    )
    with _configured_classes(tmp_path, monkeypatch), _generated_model(output_file, "collisions_output", "Root") as root:
        assert_output(_classes_record(sys.modules[root.__module__]), name="classes")


def test_import_name_collisions_in_a_module_of_a_package(
    output_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Alias the second ``Base`` in the module of a package that imports both, as in a single file (#7436)."""
    run_main_and_assert(
        input_path=INPUTS / "modules.json",
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=[
            *("--formatters", "builtin", "--disable-timestamp"),
            *("--base-class-map", json.dumps({"pkg.Tag": "billing.base.Base", "pkg.Note": "crm.base.Base"})),
        ],
    )
    with _configured_classes(tmp_path, monkeypatch), _generated_package_module(output_dir, "pkg") as module:
        assert_output(_classes_record(module), name="classes")


def test_import_name_collisions_in_extra_items(
    output_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spell the class ``extra_items`` names by the alias of its import, as a field type is (#7436)."""
    run_main_and_assert(
        input_path=_input_path("extra_items.json", tmp_path),
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *("--formatters", "builtin", "--disable-timestamp", "--output-model-type", "typing.TypedDict"),
            *("--type-overrides", json.dumps({"Root.t": "billing.base.Money"})),
        ],
    )
    with _configured_classes(tmp_path, monkeypatch), _generated_model(output_file, "collisions_output", "Root") as root:
        assert_output(
            f"t={_qualified(get_type_hints(root)['t'])}\nextra_items={_qualified(root.__extra_items__)}\n",
            name="classes",
        )


def _input_path(input_name: str, tmp_path: Path) -> Path:
    """Return the stored input of a test, or the input it writes into ``tmp_path`` (``WRITTEN_INPUTS``)."""
    if (written := WRITTEN_INPUTS.get(input_name)) is None:
        return INPUTS / input_name
    source, changes = written
    schema = json.loads((INPUTS / source).read_text(encoding="utf-8"))
    for (*parents, key), value in changes.items():
        functools.reduce(operator.getitem, parents, schema)[key] = value
    (path := tmp_path / input_name).write_text(json.dumps(schema), encoding="utf-8")
    return path


@contextmanager
def _configured_classes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Write the classes of ``CONFIGURED_CLASSES`` as Pydantic models and make them importable."""
    for module, names in CONFIGURED_CLASSES.items():
        (path := tmp_path / "configured" / module).parent.mkdir(parents=True, exist_ok=True)
        path.write_text("import pydantic\n\n" + "".join(f"class {name}(pydantic.BaseModel): ...\n" for name in names))
    monkeypatch.syspath_prepend(str(tmp_path / "configured"))
    packages = ("billing", "crm")
    for package in packages:
        _forget_generated_package(package)
    try:
        yield
    finally:
        for package in packages:
            _forget_generated_package(package)


def _classes_record(module: ModuleType) -> str:
    """Return each model class of ``module`` with the classes it inherits and the classes each of its fields names."""
    return "".join(
        f"{name}({', '.join(map(_qualified, value.__bases__))}): "
        + ", ".join(f"{field}={_annotation_classes(info.annotation)}" for field, info in value.model_fields.items())
        + "\n"
        for name, value in sorted(vars(module).items())
        if isinstance(value, type) and issubclass(value, pydantic.BaseModel) and value.__module__ == module.__name__
    )


def _annotation_classes(annotation: object) -> str:
    """Return the classes an annotation names besides None, its members' for a union."""
    return "|".join(_qualified(item) for item in get_args(annotation) or (annotation,) if item is not type(None))


def _qualified(value: object) -> str:
    """Return the module and name of a class, or the text of another annotation."""
    return f"{value.__module__}.{value.__qualname__}" if isinstance(value, type) else str(value)
