"""Name a class that has the name of a builtin by an alias where the module reads it before the class, opt-in."""

from __future__ import annotations

import sys
from contextlib import nullcontext
from types import SimpleNamespace
from typing import TYPE_CHECKING

import msgspec
import pytest
from pydantic import BaseModel, TypeAdapter
from pydantic.errors import PydanticUserError

from datamodel_code_generator import InputFileType
from datamodel_code_generator.format import Formatter
from tests.capabilities import needs
from tests.conftest import assert_output
from tests.main.conftest import (
    JSON_SCHEMA_DATA_PATH,
    _clear_typing_caches,
    _generated_model,
    _generated_package_module,
    run_generate_file_and_assert,
    run_main_case,
)

if TYPE_CHECKING:
    from contextlib import AbstractContextManager
    from pathlib import Path
    from types import ModuleType

OPTION = "--alias-classes-named-like-builtins"
SCHEMA = JSON_SCHEMA_DATA_PATH / "alias_classes_named_like_builtins.json"
MODULES = JSON_SCHEMA_DATA_PATH / "alias_classes_named_like_builtins_modules"
REDECLARED = JSON_SCHEMA_DATA_PATH / "alias_classes_named_like_builtins_redeclared"
TAKEN_NAME = JSON_SCHEMA_DATA_PATH / "alias_classes_named_like_builtins_taken_name.json"
COMMON_ARGS = ("--formatters", "builtin", "--disable-timestamp")
OPTION_SETS = {"without-option": (), "with-option": (OPTION,)}
TYPES = {
    "pydantic": "pydantic_v2.BaseModel",
    "pydantic-dataclass": "pydantic_v2.dataclass",
    "dataclass": "dataclasses.dataclass",
    "msgspec": "msgspec.Struct",
}
DEFERRED = needs("native-deferred-annotations")
SETTINGS = {
    "default": (),
    "annotated": ("--use-annotated", "--disable-future-imports"),
    "type-alias": ("--use-type-alias", "--field-constraints"),
    "base-class": ("--base-class", "run_log_bases.Base"),
    "py314": ("--target-python-version", "3.14"),
    "preset": ("--preset", "standard-py314-20261222"),
    "early": ("--target-python-version", "3.10", "--disable-future-imports"),
    "hidden": ("--target-python-version", "3.10", "--set-default-enum-member"),
    "root": ("--target-python-version", "3.10"),
}
NATIVE = {"py314", "preset"}
STEP = {"name": "build", "outcome": {"reason": "cached"}, "notes": {"count": 1, "disk": {"text": "full"}}}
FAILURE = {"kind": "io", "message": {"text": "read"}, "innerExceptions": [{"kind": "disk", "message": "gone"}]}
WARNING = {"text": "slow", "causes": ["load", {"text": "disk"}]}
DOCUMENTS = {
    "Run": {"tool": "make", "warning": WARNING, "steps": [STEP], "timeout": {**FAILURE, "seconds": 2.5}},
    "Exception": FAILURE,
    "Warning": WARNING,
}
GROUP = {"text": "all", "batch": {"warning": {"text": "slow"}}, "exceptions": [{"text": "disk"}]}
ERROR = {"Message": "read", "Exception": {"Message": "disk"}, "Event": {"Message": "retry"}}
SETTING_DOCUMENTS = {
    "early": {"Batch": {"group": GROUP}, "ExceptionGroup": GROUP},
    "hidden": {
        "LogEvent": {"Message": "stop", "Error": ERROR, "Threshold": "low"},
        "Exception": ERROR,
        "TimeoutError": {**ERROR, "Seconds": 2},
    },
    "root": {"Trace": {"last": {"a": "b", "c": {"d": "e"}}}, "TimeoutError": {"c": {"d": "e"}}},
}
"""The documents of the settings that read a schema of their own, named by the setting."""


def _msgspec_warning(model_type: str) -> AbstractContextManager[object]:
    """Expect the warning of the union of two untagged Structs, which msgspec cannot decode."""
    if model_type == "msgspec":
        return pytest.warns(UserWarning, match="msgspec cannot decode the union Step.outcome")
    return nullcontext()


@pytest.mark.cli_doc(
    options=[OPTION],
    option_description="""Name a class that has the name of a Python builtin by an alias where it can give the builtin.

A schema type called `Exception`, `Warning` or `TimeoutError` becomes a class of that name. Until the module reaches the
class, the name gives Python's builtin, so an annotation written before the class (`warning: Warning | None`) reads the
builtin: Pydantic refuses it and the module cannot be imported, or it takes the builtin as the type of the field under
`arbitrary_types_allowed`. With this option Pydantic models, dataclasses and msgspec Structs name each such class
`<Name>_aliased` wherever they read it before it is bound, and `<Name>_aliased = <Name>` stands after the class. The
option asks nothing about what a library accepts, so it also writes the alias in modules that work without it.

A field that has the name of the class hides the class too (`Exception: Exception | None = None`), and the class bodies
that it hides the class in read the class by the alias as well.

The names of the classes do not change. `<Name>_aliased` is a new name in the module; where the module already has a
class or a field of that name the alias is `<Name>_aliased_1`. Pydantic can name a `$defs` entry of the JSON schema
after the alias.

A run without the option, and the dated presets before 20261225, still write the module that cannot be imported.

Three forms work without the option and not with it. On Python 3.14 with Pydantic 2.12.5, a Pydantic dataclass that
inherits from another one and names a class written at or after it cannot be imported, whatever that class is called; a
module of this form that imports today because Pydantic takes the builtin as the type, as it does `type`, or any builtin
under `arbitrary_types_allowed`, stops importing. msgspec refuses a union of the class that it refuses for a class of
any other name, such as one with another untagged Struct or a map, where it took the builtin before. And Pydantic before
2.14 completes a Pydantic dataclass that reads itself through the alias, directly or through a type alias, only at its
first use, as other dataclasses that it completes late, and can then fail to dump it (an error that names `MockValSer`):
inside the `SerializeAsAny` of `--use-serialize-as-any`, in some unions of type aliases, and with Pydantic 2.12 in a
field that can be `MISSING` (`--use-missing-sentinel`). Pydantic 2.14 dumps all of them.

`--model-name-map` renames the classes instead.""",
    input_schema="jsonschema/alias_classes_named_like_builtins.json",
    cli_args=["--output-model-type", "pydantic_v2.BaseModel", OPTION],
    golden_output="main/jsonschema/alias_classes_named_like_builtins/alias_classes_named_like_builtins[with-option-pydantic].py",
    comparison_output="main/jsonschema/alias_classes_named_like_builtins/alias_classes_named_like_builtins[without-option-pydantic].py",
)
@pytest.mark.parametrize("model_type", TYPES)
@pytest.mark.parametrize("option_set", OPTION_SETS)
def test_alias_classes_named_like_builtins(output_file: Path, option_set: str, model_type: str) -> None:
    """Name ``Exception``, ``Warning`` and ``TimeoutError`` by their aliases before their classes (#8380, #8390, #8413).

    ``Run.warning`` names a later class, ``Step.outcome`` a union of it with another later class, ``Notes`` the type of
    its additional properties and ``Message`` a member of a root type. ``TimeoutError`` inherits from ``Exception``
    after that class, by its own name.

    Pydantic cannot import the module without the option: it reads the builtin ``Warning`` as the type.
    """
    with _msgspec_warning(model_type):
        run_main_case(
            output_file,
            SCHEMA,
            "jsonschema",
            ["--output-model-type", TYPES[model_type], *COMMON_ARGS, *OPTION_SETS[option_set]],
        )


def test_typed_dict_names_no_alias(output_file: Path) -> None:
    """The option leaves a TypedDict module as it is: Pydantic reads its names after the module has run."""
    for option in OPTION_SETS.values():
        run_main_case(
            output_file,
            SCHEMA,
            "jsonschema",
            ["--output-model-type", "typing.TypedDict", *COMMON_ARGS, *option],
            name="model",
        )


def _read_document(module: ModuleType, name: str, document: object, model_type: str) -> str:
    """Return the document of a class as the class reads and writes it back, or the error of its library."""
    try:
        if model_type == "msgspec":
            return msgspec.json.encode(msgspec.convert(document, getattr(module, name))).decode()
        adapter = TypeAdapter(getattr(module, name))
        return adapter.dump_json(adapter.validate_python(document), exclude_unset=True).decode()
    except (PydanticUserError, TypeError) as error:
        return type(error).__name__


BASES = {"pydantic": BaseModel, "pydantic-dataclass": object}
"""What the custom base class inherits from, for the output types that take one here."""
SETTING_TYPES = {"base-class": BASES, "root": ("pydantic",)}
"""The output types of the settings that do not run all."""


@pytest.mark.parametrize("option_set", OPTION_SETS)
@pytest.mark.parametrize(
    ("setting", "model_type"),
    [
        pytest.param(setting, model_type, marks=[DEFERRED] if setting in NATIVE else [])
        for setting in SETTINGS
        for model_type in SETTING_TYPES.get(setting, TYPES)
    ],
)
def test_module_with_aliased_classes_reads_documents(
    setting: str, model_type: str, option_set: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The module that reads its classes by their aliases reads the documents; without the option Pydantic refuses it.

    msgspec and the standard dataclasses of most settings leave the names unread until the module is whole, so their
    modules work without the option and read the same values with it. The module is imported here, as a file of its
    name: the shared check runs it in a namespace whose module is ``builtins``, where every such name is found.
    msgspec decodes ``Run`` in no module: ``Step`` has a union of two untagged Structs.

    ``early`` has a builtin that its target 3.10 lacks (``ExceptionGroup``) and a default object of a quoted class. In
    ``hidden`` the classes hold properties of their names, which hide the class ``Exception`` from its own annotation
    and the enum ``Warning`` from the default of ``Threshold``: without the option the module imports the builtins for
    them. In ``root`` a map holds itself, and its class statement reads the class.
    """
    documents = SETTING_DOCUMENTS.get(setting, DOCUMENTS)
    monkeypatch.setitem(
        sys.modules, "run_log_bases", SimpleNamespace(Base=type("Base", (BASES.get(model_type, object),), {}))
    )
    output_path = tmp_path / "run_log.py"
    with _msgspec_warning(model_type if documents is DOCUMENTS else ""):
        run_main_case(
            output_path,
            SCHEMA if documents is DOCUMENTS else SCHEMA.with_stem(f"{SCHEMA.stem}_{setting}"),
            "jsonschema",
            ["--output-model-type", TYPES[model_type], *COMMON_ARGS, *SETTINGS[setting], *OPTION_SETS[option_set]],
            name="model",
            skip_code_validation=True,
        )
    _clear_typing_caches()
    try:
        with _generated_model(output_path, "run_log", next(iter(documents))):
            record = "".join(
                f"{name}: {_read_document(sys.modules['run_log'], name, document, model_type)}\n"
                for name, document in documents.items()
            )
    except (PydanticUserError, AttributeError) as error:
        record = f"{type(error).__name__}\n"
    assert_output(record, name="documents")


def test_redeclared_field_of_an_imported_base(output_dir: Path) -> None:
    """A field of a base in another module hides the class of a field that the subclass declares anew.

    Pydantic reads ``Failure.Cause`` in the namespace of ``Entry`` too, where ``Exception`` is the default of a field.
    """
    package = output_dir / "log"
    model_type = TYPES["pydantic-dataclass"]
    run_main_case(package, REDECLARED, "jsonschema", ["--output-model-type", model_type, *COMMON_ARGS, OPTION])
    with _generated_package_module(package, "failure") as module:
        document = {"Exception": "io", "Cause": {"Message": "disk"}}
        assert_output(f"{TypeAdapter(module.Failure).validate_python(document)!r}\n", name="document")


@pytest.mark.parametrize("exact_imports", ["module-imports", "exact-imports"])
def test_package_with_aliased_classes(output_dir: Path, exact_imports: str) -> None:
    """Each module of a package binds the aliases of its own classes, also the one that import cycles merge."""
    options = ("--use-exact-imports",) if exact_imports == "exact-imports" else ()
    package = output_dir / "run_log"
    run_main_case(
        package,
        MODULES,
        "jsonschema",
        ["--output-model-type", "pydantic_v2.BaseModel", *COMMON_ARGS, *options, OPTION],
    )
    with _generated_package_module(package, "run") as module:
        run = module.Run.model_validate({
            "last": {"cause": {"kind": "io", "failure": {}}},
            "warnings": [{"text": "slow", "run": {}}],
        })
        assert_output(f"{run!r}\n", name="document")


def test_alias_keeps_off_the_names_of_the_module(output_file: Path) -> None:
    """A class ``Exception_aliased`` and a field ``Warning_aliased`` of the schema keep their names.

    The command line writes the class as ``ExceptionAliased``, so only a custom class name generator gives it the name
    of the alias.
    """
    run_generate_file_and_assert(
        TAKEN_NAME,
        output_file,
        InputFileType.JsonSchema,
        disable_timestamp=True,
        formatters=[Formatter.BUILTIN],
        custom_class_name_generator=lambda name: name,
        alias_classes_named_like_builtins=True,
    )
