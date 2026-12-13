"""Tell a field named like its type from that type, in a class and in the classes that redeclare it (#7103, #7358)."""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING

import pytest
from pydantic import TypeAdapter

from tests.capabilities import needs
from tests.conftest import assert_output
from tests.main.conftest import (
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    _generated_model,
    _generated_package_module,
    run_main_and_assert,
)

if TYPE_CHECKING:
    from pathlib import Path

    from tests.main.conftest import InputFileTypeLiteral

REDECLARED = JSON_SCHEMA_DATA_PATH / "field_named_like_type_redeclared.json"
ASSIGNED = JSON_SCHEMA_DATA_PATH / "field_named_like_type_assigned.json"
GUARDS = JSON_SCHEMA_DATA_PATH / "field_named_like_type_guards.json"
THROUGH_ALIAS = JSON_SCHEMA_DATA_PATH / "field_named_like_type_through_alias.json"
THROUGH_ROOT_ALIAS = JSON_SCHEMA_DATA_PATH / "field_named_like_type_through_root_alias.json"
THROUGH_ALIAS_OPENAPI = OPEN_API_DATA_PATH / "field_named_like_type_through_alias.yaml"
BASE_IN_ANOTHER_MODULE = JSON_SCHEMA_DATA_PATH / "field_named_like_type_base_in_another_module.json"
BASE_FIELD_IN_ANOTHER_MODULE = JSON_SCHEMA_DATA_PATH / "field_named_like_type_base_field_in_another_module.json"
PYDANTIC_DATACLASS_2 = ["--output-model-type", "pydantic_v2.dataclass", "--target-pydantic-version", "2"]
THROUGH_ALIAS_DATA = {
    "Event": "y",
    "last": {"parent": {}, "Other": "y", "other": {"Other": "y", "back": {}}},
    "events": [{"parent": {"parent": None}}],
    "Step": "y",
    "first": {"next": {}},
    "Item": "y",
    "item": {"parent": {}},
    "derived": {"Event": "y", "Other": "y", "last": {}, "other": {"Other": "y"}, "first": {"next": {}}},
    "Twin": "y",
    "twin": {"next": {}},
    "note": {"Event": "y", "last": {}},
    "kept": {"Event": "y", "last": {}},
}
THROUGH_ROOT_ALIAS_DATA = {"Log": "y", "parent": {"Log": "z"}, "feed": {"Log": "y", "up": {}}}
FOLLOW = "--rename-redeclared-fields-hiding-types"
FROM_CHECKERS = "--rename-fields-hiding-types-from-type-checkers"
BACKENDS = [
    "pydantic_v2.BaseModel",
    "pydantic_v2.dataclass",
    "dataclasses.dataclass",
    "msgspec.Struct",
    "typing.TypedDict",
]


def _round_trip(model: object, data: dict[str, object]) -> str:
    """Return ``data`` as the generated model reads it, dumped by the wire names."""
    adapter = TypeAdapter(model)
    return json.dumps(adapter.dump_python(adapter.validate_python(data), by_alias=True, mode="json"), indent=2) + "\n"


def _fields_of_the_key(model: type) -> str:
    """Return, for each class of the module, the names of its fields that read the wire key ``Pet``."""
    namespace = vars(sys.modules[model.__module__])
    lines = []
    for name in ("Base", "Owner", "Mid", "Leaf", "Plain", "Hiding", "Bridge", "Below", "Top", "Middle", "Bottom"):
        fields = namespace[name].model_fields
        lines.append(f"{name}: {sorted(field for field, info in fields.items() if (info.alias or field) == 'Pet')}\n")
    return "".join(lines)


@pytest.mark.cli_doc(
    options=[FOLLOW],
    option_description="""Give a field that a subclass redeclares the name its base's field was given.

A field named like its type (`Pet: Pet`) is renamed with the wire name as its alias (`Pet_1` with `alias='Pet'`). A
subclass that redeclares the field with another type (`Pet: Dog`) has no type of that name to hide, so it kept its own
name beside the inherited renamed field, and the class held two fields that read the key `Pet`: a payload set both
and a dump by alias wrote the key twice. With the option the redeclared field takes the name of the field of its
family that was renamed, and overrides it; without it the output is as in 0.100.0. The option also applies to what
`--rename-fields-hiding-types-from-type-checkers` renames.""",
    input_schema="jsonschema/field_named_like_type_redeclared.json",
    cli_args=[FOLLOW, "--output-model-type", "pydantic_v2.BaseModel"],
    golden_output="main/jsonschema/field_named_like_type_options/redeclared_field_follows_rename[option].py",
    comparison_output="main/jsonschema/field_named_like_type_options/redeclared_field_follows_rename[released].py",
)
@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="released"),
        pytest.param([FOLLOW], id="option"),
        pytest.param([FOLLOW, "--use-annotated"], id="option-annotated"),
        pytest.param([FOLLOW, "--allow-population-by-field-name"], id="option-population-by-name"),
        pytest.param([FOLLOW, "--field-type-collision-strategy", "rename-type"], id="option-rename-type"),
    ],
)
def test_redeclared_field_follows_rename(extra_args: list[str], output_file: Path) -> None:
    """Rename the field that a subclass redeclares as its base's field was renamed, only under the option.

    ``Owner`` redeclares ``Pet: Pet`` of ``Base`` as ``Pet: Dog``, ``Leaf`` redeclares it a third time down a chain, and
    ``Hiding`` is the reverse: its base redeclares nothing and it is the subclass whose own type hides the name. Without
    the option these classes hold two fields for the key, as in 0.100.0; under ``rename-type`` no field is renamed.
    ``Below`` and ``Top`` redeclare the field across a class that only inherits it (``Bridge``, ``Middle``), below the
    renamed field and above it.
    """
    run_main_and_assert(
        input_path=REDECLARED,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", *extra_args],
        force_exec_validation=True,
    )
    with _generated_model(output_file, "field_named_like_type_redeclared", "Kennel") as model:
        assert_output(_fields_of_the_key(model), name="fields")


@pytest.mark.parametrize(
    ("backend", "extra_args"),
    [
        pytest.param("pydantic_v2.BaseModel", [], id="released"),
        pytest.param("pydantic_v2.BaseModel", [FOLLOW], id="option"),
        pytest.param("msgspec.Struct", [FROM_CHECKERS], id="option-msgspec"),
    ],
)
def test_redeclared_field_follows_rename_only_where_it_is_the_same_field(
    backend: str, extra_args: list[str], output_file: Path
) -> None:
    """Keep the name of a redeclared field that is not the field its base renamed.

    ``Aliased`` redeclares ``Pet`` under another wire key (``animal``), ``Crowded`` has a field of the new name
    already, and ``Sibling`` only shares the base ``Mixin`` with ``Both``, a subclass of the renamed field's class.
    """
    run_main_and_assert(
        input_path=GUARDS,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--output-model-type", backend, "--aliases", '{"Aliased.animal": "Pet"}', *extra_args],
        force_exec_validation=True,
    )


def test_redeclared_field_follows_rename_in_modules(output_dir: Path) -> None:
    """Rename the redeclared field of a class whose module is processed before and after the module of its base.

    ``a_owner`` redeclares the field of a base in ``b_base``, which is processed after it, and ``z_owner`` the field of
    a base in ``y_base``, which is processed before it.
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "field_named_like_type_modules",
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", FOLLOW],
        force_exec_validation=True,
    )


@pytest.mark.cli_doc(
    options=[FROM_CHECKERS],
    option_description="""Tell a field named like its type from that type for type checkers.

A field that the class body assigns (`Address: Address | None = None`, `field(...)`) and that is named like the type
of its annotation is read by type checkers as the field itself, so ty and Pyright reject the annotation, although the
generated class works at run time. With the option `msgspec.Struct` output renames the field and keeps the wire name in
`name=` (`Address_1: Address | UnsetType = field(name='Address', default=UNSET)`), and `dataclasses.dataclass` output,
which has no alias to keep the wire name, renames the type (`class Address_1`), as `--field-type-collision-strategy
rename-type` does for Pydantic. A field that the class body does not assign, and a `TypedDict` key, keep their names.
A subclass that redeclares a renamed field takes its name, as with `--rename-redeclared-fields-hiding-types`. Without
the option the output is as in 0.100.0.""",
    input_schema="jsonschema/field_named_like_type_assigned.json",
    cli_args=[FROM_CHECKERS, "--output-model-type", "dataclasses.dataclass"],
    golden_output="main/jsonschema/field_named_like_type_options/static_hide_renames[option-dataclasses.dataclass].py",
    comparison_output="main/jsonschema/field_named_like_type_options/static_hide_renames[released-dataclasses.dataclass].py",
)
@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize(
    "extra_args",
    [pytest.param([], id="released"), pytest.param([FROM_CHECKERS], id="option")],
)
def test_static_hide_renames(backend: str, extra_args: list[str], output_file: Path) -> None:
    """Rename the field, or its type, that type checkers read as the field, for every output, only under the option.

    ``Phone`` and the list of ``Tag`` are optional, so the class body assigns them; ``Address`` is required with no
    default, so nothing binds its name; ``Business`` redeclares the inherited ``Phone`` with another type and
    ``Branch`` with its own type, which hides it again. Pydantic output renames the assigned fields without the
    option, and a TypedDict has no class attribute to hide a type.
    """
    run_main_and_assert(
        input_path=ASSIGNED,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--output-model-type", backend, *extra_args],
        force_exec_validation=True,
    )


@pytest.mark.parametrize(
    ("input_path", "input_file_type", "extra_args", "data"),
    [
        pytest.param(THROUGH_ALIAS, "jsonschema", [], THROUGH_ALIAS_DATA, id="described"),
        pytest.param(
            THROUGH_ALIAS,
            "jsonschema",
            ["--target-python-version", "3.14"],
            THROUGH_ALIAS_DATA,
            id="python-3.14",
            marks=needs("native-deferred-annotations"),
        ),
        pytest.param(THROUGH_ALIAS, "jsonschema", ["--use-annotated"], THROUGH_ALIAS_DATA, id="annotated"),
        pytest.param(THROUGH_ALIAS, "jsonschema", ["--keyword-only"], THROUGH_ALIAS_DATA, id="keyword-only"),
        pytest.param(
            THROUGH_ALIAS,
            "jsonschema",
            ["--use-plain-alias-for-recursive-models"],
            THROUGH_ALIAS_DATA,
            id="plain-alias-for-recursive-models",
        ),
        pytest.param(
            THROUGH_ALIAS, "jsonschema", ["--collapse-root-models"], THROUGH_ALIAS_DATA, id="collapse-root-models"
        ),
        pytest.param(THROUGH_ALIAS, "jsonschema", ["--reuse-model"], THROUGH_ALIAS_DATA, id="reuse-model"),
        pytest.param(
            THROUGH_ALIAS,
            "jsonschema",
            ["--field-type-collision-strategy", "rename-type"],
            THROUGH_ALIAS_DATA,
            id="rename-type",
        ),
        pytest.param(THROUGH_ROOT_ALIAS, "jsonschema", [], THROUGH_ROOT_ALIAS_DATA, id="root-alias"),
        pytest.param(THROUGH_ALIAS_OPENAPI, "openapi", [], {"Event": "y", "last": {"parent": {}}}, id="openapi"),
    ],
)
def test_field_named_like_type_an_alias_quotes(
    input_path: Path,
    input_file_type: InputFileTypeLiteral,
    extra_args: list[str],
    data: dict[str, object],
    output_file: Path,
) -> None:
    """Write a plain alias whose quoted name a class's field hides after the class the name gives (#7958, #8005).

    Written before ``Event``, which names it back, ``EventRef: TypeAlias = Annotated["Event", Field(...)]`` holds the
    string ``"Event"``, which Pydantic resolves in the class whose annotation names the alias: there the field
    ``Event`` was found first and the class did not build or read every valid value of ``last`` as ``None``. Written
    after ``Event``, the alias holds the class, so every field keeps its name: a field with a description, a list of
    the alias, a chain of aliases (``First``, ``Second``), a model titled like the field (``Item``), a class reading its
    own field's name (``Other``), an optional field with no default (``Note``), the root alias
    ``Model: TypeAlias = "Log"`` read through ``$ref: "#"``, and under every listed option, ``rename-type`` too. The
    field of a base (``Base``) binds the name on ``Derived`` only on Pydantic 2.0, below the releases target ``2`` is
    tested on, and moves nothing. A required field with no default (``Kept``) binds no name in the class. Valid data
    keeps its values.
    """
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type=input_file_type,
        extra_args=[*PYDANTIC_DATACLASS_2, *extra_args],
        force_exec_validation=True,
    )
    with _generated_model(output_file, f"field_named_like_type_alias_{input_path.stem}", "Log") as model:
        assert_output(_round_trip(model, data), name="parsed")


@pytest.mark.parametrize(
    ("input_path", "extra_args"),
    [
        pytest.param(BASE_IN_ANOTHER_MODULE, [], id="kept"),
        pytest.param(BASE_IN_ANOTHER_MODULE, ["--untrusted-input"], id="untrusted-input"),
        pytest.param(
            BASE_IN_ANOTHER_MODULE,
            ["--untrusted-input", "--field-type-collision-strategy", "rename-type"],
            id="untrusted-input-rename-type",
        ),
        pytest.param(BASE_FIELD_IN_ANOTHER_MODULE, [], id="base-field-kept"),
        pytest.param(BASE_FIELD_IN_ANOTHER_MODULE, ["--untrusted-input"], id="base-field-untrusted-input"),
    ],
)
def test_field_named_like_type_an_alias_quotes_in_another_module(
    input_path: Path, extra_args: list[str], output_dir: Path
) -> None:
    """Keep the field of a base in another module that a class reads through the quoted name of a plain alias.

    ``b.Log`` inherits the field ``Event`` from ``a.Base`` and reads ``EventRef: TypeAlias = Annotated["Event", ...]``.
    Only Pydantic 2.0 resolves that string in the namespace of ``Log`` and finds the field of the base there; target
    ``2`` is tested on Pydantic 2.8.2 and later, where it resolves to the class, so with or without the option that
    reads the input alone every name and the alias stay as 0.111.0 wrote them. Valid data keeps its values.

    Where the field of ``a.Base`` is required and has a description (``base-field-kept`` and
    ``base-field-untrusted-input``), Pydantic keeps its ``FieldInfo`` as the attribute of the base, which a class below
    it finds first on every release. The input of another module is read only with ``--untrusted-input``, which then
    moves the alias after ``Event``; without it the output stays as 0.111.0 wrote it, which Pydantic 2.8.2 and 2.10 do
    not build.
    """
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=[*PYDANTIC_DATACLASS_2, *extra_args],
        force_exec_validation=True,
    )
    with _generated_package_module(output_dir, "b") as module:
        assert_output(_round_trip(module.Log, {"Event": "y", "last": {"parent": {}}}), name="parsed")


@pytest.mark.parametrize(
    ("input_path", "data"),
    [
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "field_named_like_type_through_alias_chain.json",
            {"Event": "y", "last": {"parent": {}}, "first": {"parent": {"parent": None}}},
            id="chain",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "field_named_like_type_through_alias_chain_both_named.json",
            {"Event": "y", "EventRef": "r", "last": {"parent": {}}},
            id="chain-both-named",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "field_named_like_type_through_mutual_aliases.json",
            {"team": {"lead": {"team": {}}, "Person": "p"}, "person": {"Team": "t", "team": {"lead": None}}},
            id="mutual",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "field_named_like_type_through_root_alias_list.json",
            {"Node": "n", "children": [{"Node": "c", "children": []}]},
            id="root-alias-list",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "field_named_like_type_through_alias_base_field.json",
            {"Event": "y", "last": {"parent": {}}, "other": {"label": "o"}},
            id="base-field",
        ),
    ],
)
def test_alias_read_by_a_class_moves_after_its_class(
    input_path: Path, data: dict[str, object], output_file: Path
) -> None:
    """Move each alias whose quoted name a class hides after the class or the alias its value names.

    ``EventLink`` quotes ``"EventRef"``, which quotes ``"Event"``. Where only ``Event`` is hidden (``chain``),
    ``EventRef`` moves after ``Event`` and ``EventLink`` keeps its place and its string, which no class binds. Where
    ``Log`` hides both names (``chain-both-named``), ``EventLink`` moves after ``EventRef``, which moves after
    ``Event`` first. Two classes that each hide the other's name (``mutual``) take each alias after its own class, and
    a list of the root model (``root-alias-list``) takes the root alias after the class. A field of a base that the
    library keeps as an attribute (``base-field``, a required field with a description) hides the name in the classes
    below it, so the alias moves too. Every field keeps its name and valid data keeps its values.
    """
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=PYDANTIC_DATACLASS_2,
        force_exec_validation=True,
    )
    root = json.loads(input_path.read_text(encoding="utf-8"))["$ref"].rsplit("/", 1)[1]
    with _generated_model(output_file, f"field_named_like_type_alias_{input_path.stem}", root) as model:
        assert_output(_round_trip(model, data), name="parsed")
