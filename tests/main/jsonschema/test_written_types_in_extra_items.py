"""Write the type of a class that is not in the output in the ``extra_items`` of a TypedDict, opt-in."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import pytest
from pydantic import TypeAdapter
from pydantic.errors import PydanticUserError

from tests.capabilities import needs
from tests.conftest import CHECK_MODULE_IMPORTS_ENV, assert_output
from tests.main.conftest import (
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    _accepts,
    _generated_model,
    _generated_package_module,
    run_main_case,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

OPTION = "--use-written-types-in-extra-items"
SCHEMA = JSON_SCHEMA_DATA_PATH / "written_types_in_extra_items.json"
OPENAPI_SCHEMA = OPEN_API_DATA_PATH / SCHEMA.name
COMMON_ARGS = ("--output-model-type", "typing.TypedDict", "--formatters", "builtin", "--disable-timestamp")
COLLAPSE = ("--collapse-root-models", "--remove-unused-models-beside-type-overrides")
OPTION_SETS = {"without-option": (), "with-option": (OPTION,)}
CASES = {
    "collapsed": (SCHEMA, ("--collapse-root-models",)),
    "overridden": (
        SCHEMA.with_stem(f"{SCHEMA.stem}_overridden"),
        ("--type-overrides", '{"Price": "decimal.Decimal", "UUID": "uuid.UUID"}'),
    ),
}
DOCUMENTS = {
    "collapsed": {
        "Lints": [{"default": "warn", "dead_code": {"level": "deny"}}, {"dead_code": "loud"}],
        "GroupedLints": [{"name": "style", "wrapping": ["warn"]}, {"wrapping": ["loud"]}],
        "OptionalLints": [{"dead_code": None}, {"dead_code": "loud"}],
        "LintsOrCounts": [{"dead_code": 3}, {"dead_code": "loud"}],
    },
    "overridden": {
        "Prices": [{"base": "1.5", "sale": "1.25"}, {"sale": "cheap"}],
        "Owners": [{"first": "2f1e1f0c-9d0b-4a53-8f55-0f6e7d1c2b3a"}, {"first": "nobody"}],
        "PriceHistory": [{"tea": ["1", "2"]}, {"tea": ["cheap"]}],
        "OptionalPrices": [{"tea": None}, {"tea": "cheap"}],
        "PricesOrNotes": [{"tea": {"text": "sold out"}}, {"tea": "cheap"}],
    },
}
"""Two documents of each class: one its schema or the type that overrides it takes, and one it refuses."""


def _read_documents(module: object, documents: Mapping[str, Sequence[object]]) -> str:
    """Return per class whether Pydantic takes each document, or the error that says it cannot build the class."""
    lines = []
    for name, values in documents.items():
        for value in values:
            try:
                outcome = _accepts(TypeAdapter(getattr(module, name)).validate_python, value)
            except PydanticUserError as error:
                outcome = type(error).__name__
            lines.append(f"{name} {value}: {outcome}\n")
    return "".join(lines)


@pytest.mark.cli_doc(
    options=[OPTION],
    option_description="""Write the type itself where the `extra_items` of a TypedDict names a class that is not there.

The type of the additional properties of a closed TypedDict stands in its class statement, as `extra_items`. Two options
take a class out of the module and leave its name there: `--type-overrides` replaces the class by a type of your own,
and `--collapse-root-models`, which every dated preset sets, writes the type of a root model in the place of its name.
The class statement then reads `class Lints(TypedDict, extra_items='Lint')` in a module without `Lint`. The module can
be imported, and a plain dict, msgspec and Pydantic before 2.12 work, but Pydantic 2.12 and later refuse every value of
`Lints`, also a valid one.

With this option the class statement names the type that the fields have:
`extra_items=DetailedLint | Literal['allow', 'warn', 'deny']`. Pydantic 2.12 and later then read the class and check the
extra keys. The other classes of the module keep their names and types. An import that only the missing name needed goes
away, and the import of the type that replaces the class is added. In a package the option can change which modules are
written as one, and with it the name of a class that only the merge renamed.

The type can differ from that of the fields in two cases: where `--use-unique-items-as-set-by-value` writes the unique
items of a collapsed root model as a set in the fields, `extra_items` has a list, and where `--strict-nullable` drops
the null of a collapsed root model from the fields, `extra_items` keeps it.

The name stays as it is today where the module cannot write the type there:

- a recursive type, or one that names a class written after this one;
- a type that names a class of another module, or needs an import this module does not have;
- a name that another class of the output has;
- an override whose import has the name of a class of the module, as that class would get another name;
- an `anyOf` or an enum with null that `--no-use-union-operator` writes as `Optional[...]`, unless the module imports
  `Union` too;
- an override by a type of the same name (`{"Money": "app.Money"}`) that a field of the module takes too: the module
  has that name, so Pydantic can read the class in a model of the same module, but still not from another module.

Pyright and ty report the missing name in the generated module today and check nothing about the extra keys. With the
option they check them, so they can report new errors in your own code where it gives an extra key a value of another
type.

`--no-use-closed-typed-dict` writes no `extra_items` at all.""",
    input_schema="jsonschema/written_types_in_extra_items.json",
    cli_args=["--output-model-type", "typing.TypedDict", "--collapse-root-models", OPTION],
    golden_output="main/jsonschema/written_types_in_extra_items/written_types_in_extra_items[collapsed-with-option].py",
    comparison_output="main/jsonschema/written_types_in_extra_items/written_types_in_extra_items[collapsed-without-option].py",
)
@pytest.mark.parametrize("option_set", OPTION_SETS)
@pytest.mark.parametrize("case", CASES)
def test_written_types_in_extra_items(output_file: Path, case: str, option_set: str) -> None:
    """Write the type of a collapsed root model (#8381) and of an overridden class (#8158) in ``extra_items``.

    The missing class is named directly, in a list, in a union, beside null and through an inherited ``extra_items``.
    No field names ``UUID``, so only the option imports the type that overrides it. The fields import the ``Decimal``
    that renames the class ``Decimal`` with and without the option. Without the option Pydantic cannot build the
    classes.
    """
    schema, args = CASES[case]
    run_main_case(output_file, schema, "jsonschema", [*COMMON_ARGS, *args, *OPTION_SETS[option_set]])


@needs("typed-dict-validation")
@pytest.mark.parametrize("option_set", OPTION_SETS)
@pytest.mark.parametrize("case", CASES)
def test_extra_items_check_documents(output_file: Path, case: str, option_set: str) -> None:
    """Pydantic takes and refuses extra keys by the written type; without the option it cannot build the class."""
    schema, args = CASES[case]
    run_main_case(output_file, schema, "jsonschema", [*COMMON_ARGS, *args, *OPTION_SETS[option_set]], name="model")
    documents = DOCUMENTS[case]
    with _generated_model(output_file, "written_extra_items", next(iter(documents))):
        assert_output(_read_documents(sys.modules["written_extra_items"], documents), name="documents")


@needs("typed-dict-validation")
@pytest.mark.parametrize(
    "args",
    [
        pytest.param(("--strict-nullable",), id="null-of-the-name"),
        pytest.param(("--keep-reference-null-on-collapsed-root-models",), id="null-of-the-root"),
        pytest.param(("--strict-nullable", "--no-use-union-operator"), id="optional"),
        pytest.param((), id="dropped-from-the-fields"),
    ],
)
def test_written_null_of_a_nullable_root(output_file: Path, args: tuple[str, ...]) -> None:
    """The written type of a nullable root model takes null once, where today's name or the field beside it takes it.

    Without an option that keeps the null of a collapsed root model the fields drop it, and so does the written type.
    """
    run_main_case(
        output_file,
        OPENAPI_SCHEMA.with_stem(f"{SCHEMA.stem}_nullable_root"),
        "openapi",
        [*COMMON_ARGS, "--collapse-root-models", *args, OPTION],
        name="model",
    )
    documents = {
        "TagsByRegion": [{"eu": None}, {"eu": ["new"]}, {"eu": "new"}],
        "LabelsByRegion": [{"eu": None}, {"eu": "new"}, {"eu": ["new"]}],
        "StockByRegion": [{"eu": None}, {"eu": 3}],
    }
    with _generated_model(output_file, "written_null", next(iter(documents))):
        assert_output(_read_documents(sys.modules["written_null"], documents), name="documents")


@needs("typed-dict-validation")
def test_written_types_beside_a_module_named_like_a_builtin(output_dir: Path) -> None:
    """The package has a module ``list``, so its ``__init__.py`` writes the builtin of both types by its alias."""
    package = output_dir / "written_builtins"
    run_main_case(
        package,
        OPENAPI_SCHEMA.with_stem(f"{SCHEMA.stem}_builtin_modules"),
        "openapi",
        [*COMMON_ARGS, *COLLAPSE, "--type-overrides", '{"Money": "decimal.Decimal"}', OPTION],
    )
    documents = {
        "TagsByRegion": [{"eu": ["new"]}, {"eu": "new"}],
        "PricesByRegion": [{"eu": ["1.5"]}, {"eu": ["cheap"]}],
    }
    with _generated_package_module(package, "") as module:
        assert_output(_read_documents(module, documents), name="documents")


@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_written_types_in_the_modules_of_a_package(
    output_dir: Path, option_set: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each module writes the types it can: ``Shop`` that of the override, ``Units`` that of the root model.

    The text stays in ``Rules``, whose type names a class of another module, in ``Notes``, whose type needs an import
    that the module does not have, and in ``Labels``, which has a class of the name of the missing one. Pydantic cannot
    build a class that names a missing one. The import check of the tests is off, as it reports every missing name that
    a module qualifies by another module.
    """
    monkeypatch.setenv(CHECK_MODULE_IMPORTS_ENV, "0")
    run_main_case(
        output_dir / "shop",
        SCHEMA.with_name(f"{SCHEMA.stem}_modules"),
        "jsonschema",
        [
            *COMMON_ARGS,
            *COLLAPSE,
            "--type-overrides",
            '{"Money": "decimal.Decimal", "Notes.first": "int"}',
            *OPTION_SETS[option_set],
        ],
    )


@needs("typed-dict-validation")
@pytest.mark.parametrize(
    ("schema", "args", "module_name", "documents"),
    [
        pytest.param(
            "own_class_modules",
            (*COLLAPSE, "--enum-field-as-literal", "none"),
            "stock",
            {"Stock": [{"tea": {"north": 3}}, {"tea": {"west": 3}}]},
            id="class-of-this-module",
        ),
        *(
            pytest.param(
                "shared_module",
                (*COLLAPSE, *args),
                "stock",
                {"Stock": [{"shelf": {"bin": {"code": "a"}}, "tea": 3}, {"tea": "three"}]},
                id=f"beside-its-class{suffix}",
            )
            for args, suffix in (((), ""), (("--use-exact-imports",), "-exact-imports"))
        ),
        pytest.param(
            "taken_name",
            ("--type-overrides", '{"Point": "decimal.Decimal"}'),
            "route",
            {"Step": [{"note": "start", "x": "1.5"}, {"x": "far"}]},
            id="merged-modules",
        ),
    ],
)
def test_written_types_of_another_module(
    output_dir: Path, schema: str, args: tuple[str, ...], module_name: str, documents: dict[str, list[object]]
) -> None:
    """A type of another module is written with the names of this one, also in modules that a merge writes as one.

    The dict of ``Counts`` has the enum ``Region`` of the module that names ``Counts`` as its keys. The import of the
    other module goes with the last name: ``Shelf`` still names ``Bin`` where ``Stock`` no longer names ``Count``.
    """
    package = output_dir / "written_package"
    run_main_case(
        package,
        SCHEMA.with_name(f"{SCHEMA.stem}_{schema}"),
        "jsonschema",
        [*COMMON_ARGS, *args, OPTION],
    )
    with _generated_package_module(package, module_name) as module:
        assert_output(_read_documents(module, documents), name="documents")


@pytest.mark.parametrize(
    ("schema", "args"),
    [
        pytest.param("recursive", COLLAPSE, id="recursive"),
        pytest.param("same_name", ("--type-overrides", '{"Decimal": "decimal.Decimal"}'), id="same-name"),
        pytest.param(
            "same_name", (*COLLAPSE, "--type-overrides", '{"Decimal": "decimal.Decimal"}'), id="same-name-collapsed"
        ),
        pytest.param("class_name", ("--type-overrides", '{"PartId": "uuid.UUID"}'), id="class-name"),
    ],
)
def test_kept_extra_items(output_file: Path, schema: str, args: tuple[str, ...]) -> None:
    """The text stays for a type that names the class itself and for an override of the same name that a field takes.

    It stays too where the import of the override would rename a class of the module (``UUID``). Pydantic cannot build
    these classes from another module, with and without the option.
    """
    for option in OPTION_SETS.values():
        run_main_case(
            output_file,
            SCHEMA.with_stem(f"{SCHEMA.stem}_{schema}"),
            "jsonschema",
            [*COMMON_ARGS, *args, *option],
            name="model",
        )


def test_kept_extra_items_of_a_reused_class(output_file: Path) -> None:
    """The text stays for a class that is no root model and that reuse took out of the output.

    Pydantic cannot build these classes, with and without the option.
    """
    for option in OPTION_SETS.values():
        run_main_case(
            output_file,
            OPENAPI_SCHEMA.with_stem(f"{SCHEMA.stem}_reused_class"),
            "openapi",
            [
                *COMMON_ARGS,
                "--reuse-model",
                "--collapse-reuse-models",
                "--read-only-write-only-model-type",
                "request-response",
                *option,
            ],
            name="model",
        )


@pytest.mark.parametrize(
    ("schema", "args"),
    [
        pytest.param("recursive_modules", ("--collapse-root-models",), id="recursive"),
        pytest.param("taken_name", ("--type-overrides", '{"Step": "uuid.UUID"}'), id="taken"),
        pytest.param(
            "taken_name",
            ("--collapse-root-models", "--type-overrides", '{"Step": "uuid.UUID"}'),
            id="taken-collapsed",
        ),
        pytest.param("hidden_module.json", ("--collapse-root-models",), id="hidden-module"),
    ],
)
def test_kept_extra_items_of_a_package(
    output_dir: Path, schema: str, args: tuple[str, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The option leaves the modules as they are for a taken name and a recursive type of another module.

    Two modules that import each other are written as one, which renames one ``Step``; the module it came from still
    binds it by that name. Where the package hides its module ``annotations``, ``Count``, which no module writes, is
    not imported from that module. Pydantic cannot build these classes, with and without the option.
    """
    monkeypatch.setenv(CHECK_MODULE_IMPORTS_ENV, "0")
    for directory, option in OPTION_SETS.items():
        run_main_case(
            output_dir / directory,
            SCHEMA.with_name(f"{SCHEMA.stem}_{schema}"),
            "jsonschema",
            [*COMMON_ARGS, *args, *option],
            name="package",
        )
