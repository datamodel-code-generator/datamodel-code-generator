"""Dataclass defaults holding objects for models, built as those models under ``--deserialize-default-values model``."""

from __future__ import annotations

import re
from contextlib import nullcontext
from dataclasses import fields, is_dataclass
from typing import TYPE_CHECKING

import pytest

from tests.conftest import assert_output
from tests.main.conftest import (
    DATA_PATH,
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    InputFileTypeLiteral,
    _generated_model,
    _generated_package_module,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from pathlib import Path

    from _typeshed import DataclassInstance

COMMON_ARGS = ["--output-model-type", "dataclasses.dataclass", "--disable-timestamp", "--formatters", "builtin"]
"""The arguments of every dataclass generation of the module."""


def _shape(value: object) -> str:
    """Return what a default holds at every depth: the class of each dataclass, ``dict`` for an object left as it is.

    A field with no default that ``__init__`` does not set (``init=False``), or that no ``__init__`` sets (a class
    decorated with ``init=False``), shows as ``<unset>``.
    """
    match value:
        case list() | tuple():
            opening, closing = "[]" if isinstance(value, list) else "()"
            return f"{opening}{', '.join(_shape(item) for item in value)}{closing}"
        case dict():
            return f"dict({', '.join(f'{key}={_shape(item)}' for key, item in value.items())})"
    if is_dataclass(value) and not isinstance(value, type):
        items = (f"{field.name}={_shape(getattr(value, field.name, '<unset>'))}" for field in fields(value))
        return f"{type(value).__name__}({', '.join(items)})"
    return repr(value)


def _defaults(instance: DataclassInstance) -> str:
    """Return the shape of each field of a dataclass built without arguments, a line each."""
    return "".join(f"{field.name}: {_shape(getattr(instance, field.name, '<unset>'))}\n" for field in fields(instance))


@pytest.mark.cli_doc(
    options=["--deserialize-default-values"],
    option_description="""Build the models a dataclass default holds at every depth with the `model` value.

A dataclass does not validate its defaults, so a schema default that holds objects for models must be written as those
models. Without `model` only a default that is one object for the field's model is built
(`home: Address = field(default_factory=lambda: Address(city='Osaka'))`), and the fields of that object keep their JSON
values, enum and decimal values included; the objects inside a list, tuple or map
default stay dicts, so `Order().stops[0]` is a dict, as in 0.108.0. With `--deserialize-default-values model` they are
built at every depth, in the fields of a model too:
`stops: list[Address] = field(default_factory=lambda: [Address(city='Tokyo')])`. With `decimal` and `enum` beside
`model`, the Decimal and enum values of every list, tuple, set and map default are deserialized at every depth too,
also where it holds no model (a `dict[str, Level]` default `{'a': 2}` gives `{'a': Level.integer_2}`), and not only
where the field's own type is a Decimal or an enum: `Route(color=Color.red, price=Decimal('2.5'))`. A default holding
an object that builds no model or more than one, or a model the field's module does not name, is written as without
`model`. Pydantic,
msgspec and TypedDict output are not changed.""",
    input_schema="jsonschema/model_instances_in_defaults.json",
    cli_args=["--output-model-type", "dataclasses.dataclass", "--deserialize-default-values", "model"],
    golden_output="main/deserialize_model_defaults/deserialize_model_default_values[model].py",
    comparison_output="main/deserialize_model_defaults/deserialize_model_default_values[released].py",
    related_options=["--preset"],
)
@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="released"),
        pytest.param(["--deserialize-default-values", "model"], id="model"),
    ],
)
def test_deserialize_model_default_values(output_file: Path, extra_args: list[str]) -> None:
    """Build the models a list, tuple, map or nested model default holds with ``model``, keep them dicts without it."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "model_instances_in_defaults.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[*COMMON_ARGS, *extra_args],
        force_exec_validation=True,
    )
    with _generated_model(output_file, "model_instances_in_defaults", "Order") as order:
        assert_output(_defaults(order()), name="defaults")


@pytest.mark.parametrize(
    "output_model_type", ["pydantic_v2.BaseModel", "pydantic_v2.dataclass", "msgspec.Struct", "typing.TypedDict"]
)
def test_deserialize_model_default_values_leave_other_output_types(output_model_type: str, tmp_path: Path) -> None:
    """Write the same output for the other output types with and without ``model``.

    msgspec warns about the unions of Structs it cannot decode either way.
    """
    for index, extra_args in enumerate(([], ["--deserialize-default-values", "model"])):
        with (
            pytest.warns(UserWarning, match="msgspec cannot decode")
            if output_model_type == "msgspec.Struct"
            else nullcontext()
        ):
            run_main_and_assert(
                input_path=JSON_SCHEMA_DATA_PATH / "model_instances_in_defaults.json",
                output_path=tmp_path / f"output{index}.py",
                input_file_type="jsonschema",
                extra_args=[
                    "--output-model-type",
                    output_model_type,
                    "--disable-timestamp",
                    "--formatters",
                    "builtin",
                    *extra_args,
                ],
                name="model",
            )


def test_deserialize_model_default_values_in_fixed_length_tuples(output_file: Path) -> None:
    """Build each item of a fixed-length tuple default as the model of the tuple's items."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "model_instances_in_defaults.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[*COMMON_ARGS, "--use-tuple-for-fixed-length-arrays", "--deserialize-default-values", "model"],
        force_exec_validation=True,
    )
    with _generated_model(output_file, "model_instances_in_defaults", "Order") as order:
        assert_output(_defaults(order()), name="defaults")


@pytest.mark.parametrize(
    "extra_args",
    [pytest.param([], id="released"), pytest.param(["--deserialize-default-values", "model"], id="model")],
)
def test_deserialize_model_default_values_across_modules(tmp_path: Path, extra_args: list[str]) -> None:
    """Build a model of another module where the field's module names it, by a field of its class or by class name.

    ``orders.Order`` names ``shared.Address`` by its ``primary`` field and ``routes.Network`` defines ``Hop`` itself;
    ``trips.Trip`` names ``shared.Address`` nowhere, so its default stays as without ``model``.
    """
    output_path = tmp_path / "models"
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "model_instances_in_defaults_modules.yaml",
        output_path=output_path,
        input_file_type="openapi",
        extra_args=[*COMMON_ARGS, *extra_args],
        name="tree",
    )
    lines: list[str] = []
    for module_path, class_name in (("orders", "Order"), ("routes", "Network"), ("trips", "Trip")):
        with _generated_package_module(output_path, module_path) as module:
            lines.append(f"{module_path}.{class_name}\n{_defaults(getattr(module, class_name)())}")
    assert_output("".join(lines), name="defaults")


@pytest.mark.parametrize(
    "extra_args",
    [pytest.param([], id="released"), pytest.param(["--deserialize-default-values", "model"], id="model")],
)
def test_deserialize_model_default_values_of_avro_records(output_file: Path, extra_args: list[str]) -> None:
    """Build the records an Avro array or map default holds as their dataclasses with ``model`` (#7749)."""
    run_main_and_assert(
        input_path=DATA_PATH / "avro" / "record_defaults_in_containers.avsc",
        output_path=output_file,
        input_file_type="avro",
        extra_args=[*COMMON_ARGS, *extra_args],
        force_exec_validation=True,
    )
    with _generated_model(output_file, "record_defaults_in_containers", "Order") as order:
        assert_output(_defaults(order()), name="defaults")


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param(["--deserialize-default-values", "decimal", "enum"], id="decimal-enum"),
        pytest.param(["--deserialize-default-values", "decimal", "enum", "model"], id="decimal-enum-model"),
    ],
)
def test_deserialize_model_default_values_of_leaf_values(output_file: Path, extra_args: list[str]) -> None:
    """Write the enum members and decimals of a default at every depth, inside the models it builds too."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "model_instances_in_defaults_leaf_values.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[*COMMON_ARGS, *extra_args],
        force_exec_validation=True,
    )
    with _generated_model(output_file, "model_instances_in_defaults_leaf_values", "Order") as order:
        assert_output(_defaults(order()), name="defaults")


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="released"),
        pytest.param(["--deserialize-default-values", "enum"], id="enum"),
        pytest.param(["--deserialize-default-values", "enum", "model"], id="enum-model"),
    ],
)
def test_deserialize_model_default_values_of_enum_member_in_model(output_file: Path, extra_args: list[str]) -> None:
    """Write the enum member a model default holds as the member with ``enum model``, as text with ``enum`` (#7821)."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "model_instances_in_defaults_enum_member.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[*COMMON_ARGS, *extra_args],
        force_exec_validation=True,
    )
    with _generated_model(output_file, "model_instances_in_defaults_enum_member", "Order") as order:
        assert_output(_defaults(order()), name="defaults")


@pytest.mark.parametrize(
    "extra_args",
    [pytest.param([], id="released"), pytest.param(["--deserialize-default-values", "model"], id="model")],
)
def test_deserialize_model_default_values_of_models_two_levels_down(tmp_path: Path, extra_args: list[str]) -> None:
    """Build a model of another module one and two levels down, and tell two classes of one name apart.

    ``orders.Order`` holds ``shared.Address`` (with a ``shared.Geo`` inside), the ``orders.Address`` of its own module,
    and the ``shared.Dog`` and ``shared.Cat`` of a discriminated union; its ``shared.Wrapper`` default would name
    ``other.Inner``, a module ``orders`` names nowhere, so it stays as without ``model``, while ``trips.Trip`` names
    ``other`` and builds the same wrapper.
    """
    output_path = tmp_path / "models"
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "model_instances_in_defaults_modules_deep.yaml",
        output_path=output_path,
        input_file_type="openapi",
        extra_args=[*COMMON_ARGS, *extra_args],
        name="tree",
    )
    lines: list[str] = []
    for module_path, class_name in (("orders", "Order"), ("trips", "Trip")):
        with _generated_package_module(output_path, module_path) as module:
            lines.append(f"{module_path}.{class_name}\n{_defaults(getattr(module, class_name)())}")
    assert_output("".join(lines), name="defaults")


@pytest.mark.parametrize(
    ("stem", "extra_args", "classes"),
    [
        pytest.param(
            "model_instances_in_defaults_from_imports",
            ["--use-exact-imports"],
            (("orders", "Order"), ("trips", "Trip")),
            id="exact-imports",
        ),
        pytest.param(
            "model_instances_in_defaults_import_cycle", [], (("orders", "Order"),), id="modules-importing-each-other"
        ),
        pytest.param(
            "model_instances_in_defaults_import_cycle",
            ["--use-exact-imports"],
            (("orders", "Order"),),
            id="exact-imports-beside-a-class-of-the-same-name",
        ),
    ],
)
def test_deserialize_model_default_values_import_what_the_default_names(
    tmp_path: Path, stem: str, extra_args: list[str], classes: tuple[tuple[str, str], ...]
) -> None:
    """Keep the import of a model or enum that only a built default names, where the module imports classes by name.

    ``orders.Order`` names ``shared.Address`` by its field, and its default also builds a ``Geo`` and a ``Color`` of
    other modules; ``trips.Trip`` names ``shared.Paint``, and its default names ``Color`` only. Instantiating the
    class runs the default factories, so a missing import fails with a ``NameError``.
    """
    output_path = tmp_path / "models"
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{stem}.yaml",
        output_path=output_path,
        input_file_type="openapi",
        extra_args=[*COMMON_ARGS, "--deserialize-default-values", "decimal", "enum", "model", *extra_args],
        name="tree",
    )
    lines: list[str] = []
    for module_path, class_name in classes:
        with _generated_package_module(output_path, module_path) as module:
            lines.append(f"{module_path}.{class_name}\n{_defaults(getattr(module, class_name)())}")
    assert_output("".join(lines), name="defaults")


_CYCLES: tuple[Path, InputFileTypeLiteral, str] = (
    JSON_SCHEMA_DATA_PATH / "model_instances_in_defaults_cycles.json",
    "jsonschema",
    "Order",
)
"""The input of models holding themselves, its type and the model built without arguments."""
_NESTED_FACTORY_CYCLE: tuple[Path, InputFileTypeLiteral, str] = (
    OPEN_API_DATA_PATH / "annotated_model_defaults.yaml",
    "openapi",
    "Folder",
)
"""An input whose ``Folder.readme`` default sets no ``folder`` of ``Document``, which holds ``Folder`` again."""
_DROPPED_NESTED_FACTORY = ["--use-default-factory-for-optional-nested-models", "--strip-default-none"]
"""The options under which the cycle of ``Folder`` and ``Document`` drops the factory of ``Document.folder``."""
_INIT_EXCLUDED: tuple[Path, InputFileTypeLiteral, str] = (
    JSON_SCHEMA_DATA_PATH / "model_instances_in_defaults_init_excluded.json",
    "jsonschema",
    "Order",
)
"""An input of models whose ``init: false`` object defaults build them again, beside ones whose defaults end."""
_INIT_EXCLUDED_REQUIRED: tuple[Path, InputFileTypeLiteral, str] = (
    JSON_SCHEMA_DATA_PATH / "model_instances_in_defaults_init_excluded_required.json",
    "jsonschema",
    "B",
)
"""An input whose required ``init: false`` field holds a default the renderer drops, beside ``B.a``."""
_READ_INIT = ["--field-extra-keys", "init"]
"""The options that read ``init: false`` into ``field(init=False)``."""
_NO_INIT = ["--dataclass-arguments", '{"init": false}']
"""The options that set ``init=False`` for the decorator; it writes it under ``--keep-false-dataclass-arguments``."""


@pytest.mark.parametrize(
    ("source", "extra_args"),
    [
        pytest.param(_CYCLES, [], id="released"),
        pytest.param(_CYCLES, ["--deserialize-default-values", "model"], id="model"),
        pytest.param(
            _CYCLES, ["--field-extra-keys", "init", "--deserialize-default-values", "model"], id="model-init-excluded"
        ),
        pytest.param(_NESTED_FACTORY_CYCLE, _DROPPED_NESTED_FACTORY, id="dropped-nested-factory-released"),
        pytest.param(
            _NESTED_FACTORY_CYCLE,
            [*_DROPPED_NESTED_FACTORY, "--deserialize-default-values", "model"],
            id="dropped-nested-factory-model",
        ),
        pytest.param(
            _INIT_EXCLUDED,
            _READ_INIT,
            id="released-init-excluded-objects",
            marks=pytest.mark.cli_doc(
                options=["--field-extra-keys"],
                option_description="""Include specific extra keys in Field() definitions.

A field marked `init: false` (read with `--field-extra-keys init`) whose default would build its own model again keeps
the default as its JSON value.""",
                input_schema="jsonschema/model_instances_in_defaults_init_excluded.json",
                cli_args=[
                    "--output-model-type",
                    "dataclasses.dataclass",
                    "--disable-timestamp",
                    "--formatters",
                    "builtin",
                    "--field-extra-keys",
                    "init",
                ],
                golden_output="main/deserialize_model_defaults/deserialize_model_default_values_of_models_holding_themselves[released-init-excluded-objects].py",
            ),
        ),
        pytest.param(
            _INIT_EXCLUDED, [*_READ_INIT, "--deserialize-default-values", "model"], id="model-init-excluded-objects"
        ),
        pytest.param(
            _INIT_EXCLUDED,
            [*_READ_INIT, "--use-default-factory-for-optional-nested-models"],
            id="released-init-excluded-objects-nested-factory",
        ),
        pytest.param(_INIT_EXCLUDED_REQUIRED, _READ_INIT, id="released-init-excluded-required"),
        pytest.param(_INIT_EXCLUDED_REQUIRED, [*_READ_INIT, "--use-default"], id="use-default-init-excluded-required"),
        pytest.param(
            _INIT_EXCLUDED,
            [*_READ_INIT, *_NO_INIT, "--keep-false-dataclass-arguments"],
            id="released-init-excluded-objects-without-init",
        ),
        pytest.param(
            _INIT_EXCLUDED,
            [*_READ_INIT, *_NO_INIT, "--keep-false-dataclass-arguments", "--deserialize-default-values", "model"],
            id="model-init-excluded-objects-without-init",
        ),
        pytest.param(
            _INIT_EXCLUDED, [*_READ_INIT, *_NO_INIT], id="released-init-excluded-objects-init-false-unwritten"
        ),
    ],
)
def test_deserialize_model_default_values_of_models_holding_themselves(
    output_file: Path, source: tuple[Path, InputFileTypeLiteral, str], extra_args: list[str]
) -> None:
    """Keep a default that builds a model holding itself as without ``model``.

    It holds itself directly, through another model, or through the factory of an ``init=False`` field, which
    ``__init__`` runs too: an object default on such a cycle is written as its JSON value, even one the released row
    builds, unless the call it builds sets the field that would close the cycle. A class whose decorator writes
    ``init=False`` has no ``__init__`` to run a factory, so its defaults are written as released. A field whose nested
    model's factory such a cycle drops
    (``--use-default-factory-for-optional-nested-models``) has no default, so an object that does not set it builds
    nothing, with ``model`` or without.
    """
    input_path, input_file_type, root = source
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type=input_file_type,
        extra_args=[*COMMON_ARGS, *extra_args],
        force_exec_validation=True,
    )
    with _generated_model(output_file, input_path.stem, root) as model:
        assert_output(_defaults(model()), name="defaults")


_OWN_MODEL_ROOTS = (
    ("trees", "Node"),
    ("trees", "Forest"),
    ("threads", "Comment"),
    ("menus", "MenuItem"),
    ("org", "Unit"),
    ("people", "Person"),
)
"""The classes of ``model_defaults_building_their_own_model.yaml`` that build with no arguments."""


@pytest.mark.parametrize(
    ("output_model_type", "extra_args", "roots"),
    [
        pytest.param("pydantic_v2.BaseModel", [], _OWN_MODEL_ROOTS, id="base-model"),
        pytest.param("pydantic_v2.BaseModel", ["--use-annotated"], _OWN_MODEL_ROOTS, id="base-model-annotated"),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--use-default"],
            (*_OWN_MODEL_ROOTS, ("catalog", "Category")),
            id="base-model-use-default",
            marks=pytest.mark.cli_doc(
                options=["--use-default"],
                option_description="""Use default values from schema in generated models.

A required field whose object default would build its own model again keeps the default as its JSON value, so the
model builds without the field.""",
                input_schema="openapi/model_defaults_building_their_own_model.yaml",
                cli_args=[
                    "--output-model-type",
                    "pydantic_v2.BaseModel",
                    "--disable-timestamp",
                    "--formatters",
                    "builtin",
                    "--use-default",
                ],
                golden_output="main/deserialize_model_defaults/defaults_building_their_own_model[base-model-use-default].tree",
            ),
        ),
        pytest.param(
            "pydantic_v2.BaseModel",
            ["--disable-future-imports"],
            _OWN_MODEL_ROOTS,
            id="base-model-disable-future-imports",
        ),
        pytest.param("pydantic_v2.dataclass", [], _OWN_MODEL_ROOTS, id="pydantic-dataclass"),
        pytest.param(
            "pydantic_v2.dataclass",
            ["--disable-future-imports"],
            _OWN_MODEL_ROOTS,
            id="pydantic-dataclass-disable-future-imports",
        ),
        pytest.param("msgspec.Struct", [], _OWN_MODEL_ROOTS, id="msgspec"),
        pytest.param(
            "msgspec.Struct", ["--disable-future-imports"], _OWN_MODEL_ROOTS, id="msgspec-disable-future-imports"
        ),
        pytest.param(
            "msgspec.Struct",
            ["--use-default"],
            (*_OWN_MODEL_ROOTS, ("catalog", "Category")),
            id="msgspec-use-default",
            marks=pytest.mark.cli_doc(
                options=["--use-default"],
                option_description="""Use default values from schema in generated models.

A required field whose object default would build its own model again keeps the default as its JSON value, so the
model builds without the field.""",
                input_schema="openapi/model_defaults_building_their_own_model.yaml",
                cli_args=[
                    "--output-model-type",
                    "msgspec.Struct",
                    "--disable-timestamp",
                    "--formatters",
                    "builtin",
                    "--use-default",
                ],
                golden_output="main/deserialize_model_defaults/defaults_building_their_own_model[msgspec-use-default].tree",
            ),
        ),
    ],
)
def test_defaults_building_their_own_model(
    tmp_path: Path, output_model_type: str, extra_args: list[str], roots: tuple[tuple[str, str], ...]
) -> None:
    """Keep a default that would build its own model again as its JSON value, so the model builds without the field.

    Pydantic validates such a default (``validate_default``) and msgspec converts it (``convert``) each time a call
    leaves the field out, which builds the model again without end: directly (``trees.Node.child``), through a list or
    a mapping (``threads``, ``menus``) or through a model of another module (``org`` and ``people``, written into one
    module as they import each other). Such a field is neither validated nor converted; a default that builds another
    model once (``trees.Forest.root``) stays built. A required field's default builds only under ``--use-default``.
    A default written cast to its field's type names the models in the cast's string unquoted, even where the
    annotation quotes them (``--disable-future-imports``).
    """
    output_path = tmp_path / "models"
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "model_defaults_building_their_own_model.yaml",
        output_path=output_path,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--disable-timestamp",
            "--formatters",
            "builtin",
            *extra_args,
        ],
        name="tree",
    )
    lines: list[str] = []
    for module_path, class_name in roots:
        with _generated_package_module(output_path, module_path) as module:
            lines.append(f"{module_path}.{class_name}: {getattr(module, class_name)()!r}\n")
    assert_output("".join(lines), name="defaults")


@pytest.mark.parametrize("output_model_type", ["pydantic_v2.BaseModel", "pydantic_v2.dataclass", "msgspec.Struct"])
def test_default_of_another_kind_builds_no_model(tmp_path: Path, output_model_type: str) -> None:
    """Keep validating an object default of an array of the own model: it builds no model, so no build repeats.

    Pydantic refuses the object as a list (``list_type``) when a call leaves ``Node.children`` out, as it did before;
    no cycle of builds goes through a value its type refuses.
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "model_default_of_another_kind.json",
        output_path=tmp_path / "model.py",
        input_file_type="jsonschema",
        extra_args=["--output-model-type", output_model_type, "--disable-timestamp", "--formatters", "builtin"],
        name="model",
    )


def _field_source(text: str) -> str:
    """Return the source of the ``children_by_py_name`` field of ``Order`` as a comment, the one field compared."""
    order = re.search(r"^class Order\b.*?(?=^\S)", text, re.DOTALL | re.MULTILINE)
    field = re.search(
        r"^    children_by_py_name:.*?(?=^    [A-Za-z_]|\Z)", order[0] if order else "", re.DOTALL | re.MULTILINE
    )
    source = re.sub(r"([(\[{]) | ([)\]}])", r"\1\2", " ".join(field[0].split())) if field else ""
    return f"# {source}\n"


def test_deserialize_model_default_values_with_snake_case_field(tmp_path: Path) -> None:
    """Write the default of a field by its Python name as without ``model``, and build a default by a schema key."""
    for index, extra_args in enumerate(([], ["--deserialize-default-values", "model"])):
        output_file = tmp_path / f"output{index}.py"
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "model_instances_in_defaults_cycles.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[*COMMON_ARGS, "--snake-case-field", *extra_args],
            transform=_field_source,
            name="children_by_py_name",
        )
        if extra_args:
            with _generated_model(output_file, "model_instances_in_defaults_cycles", "Order") as order:
                assert_output(_defaults(order()), name="defaults")


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="released"),
        pytest.param(["--deserialize-default-values", "enum"], id="enum"),
        pytest.param(["--deserialize-default-values", "enum", "model"], id="enum-model"),
    ],
)
def test_deserialize_model_default_values_in_a_custom_template(output_file: Path, extra_args: list[str]) -> None:
    """Hand a custom dataclass template the default as released, not the call the built-in template writes."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "model_instances_in_defaults_enum_member.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *COMMON_ARGS,
            "--custom-template-dir",
            str(DATA_PATH / "templates_dataclass_default_text"),
            *extra_args,
        ],
        skip_code_validation=True,
    )


@pytest.mark.parametrize("stem", ["unbuilt", "root_models", "shadowed_import"])
def test_deserialize_model_default_values_of_other_shapes(output_file: Path, stem: str) -> None:
    """Build what a default builds and keep the rest: unbuilt objects, root models, a name another field hides.

    A tuple default is a tuple, and a factory where it holds a list; a map beside another member reads its values.
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / f"model_instances_in_defaults_{stem}.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            *COMMON_ARGS,
            "--use-tuple-for-fixed-length-arrays",
            "--deserialize-default-values",
            "decimal",
            "enum",
            "model",
        ],
        force_exec_validation=True,
    )
    with _generated_model(output_file, f"model_instances_in_defaults_{stem}", "Order") as order:
        assert_output(_defaults(order()), name="defaults")


def test_deserialize_model_default_values_of_pydantic_values_of_another_kind(output_file: Path) -> None:
    """Read an object default of an array type by the type of its items, as released: a strict date becomes one."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "model_instances_in_defaults_wrong_kind.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--strict-types",
            "date",
            "--deserialize-default-values",
            "decimal",
            "enum",
        ],
        skip_code_validation=True,
    )
