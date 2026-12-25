"""Tests for --input-model option."""

from __future__ import annotations

import importlib
import json
import os
import sys
import types
from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager, nullcontext
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING, Any, get_args, get_origin, get_type_hints

import pytest
from pydantic import TypeAdapter, ValidationError
from pydantic.json_schema import PydanticJsonSchemaWarning

from datamodel_code_generator import (
    DataModelType,
    GenerateConfig,
    InputFileType,
    PythonVersion,
    arguments,
)
from datamodel_code_generator import __main__ as main_module
from datamodel_code_generator.__main__ import Exit
from datamodel_code_generator.enums import InputModelRefStrategy
from datamodel_code_generator.format import Formatter
from datamodel_code_generator.input_model import load_model_schema
from tests.conftest import (
    BUILTIN_FORMATTER_VALUE,
    TEST_DEFAULT_FORMATTER_ENV,
    assert_inputs_not_mutated,
    assert_output,
    freeze_time,
)
from tests.data.python.input_model import (
    collision_a,
    collision_b,
    inherited_overrides,
    structured_annotations,
    union_annotations,
    wire_types,
)
from tests.data.python.input_model.inherited_override_runtime import CASES as INHERITED_OVERRIDE_CASES
from tests.data.python.input_model.structured_annotations import Thing
from tests.data.python.input_model.union_runtime import CASES, VALUES, describe
from tests.main.conftest import (
    DATA_PATH,
    _generated_model,
    _model_json_validator,
    _uses_external_test_default_formatter,
    run_generate_and_assert,
    run_main_case,
    run_main_with_args,
)

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from pydantic import BaseModel

TIMESTAMP = "1985-10-26T01:21:00-07:00"
_MISSING_SYS_MODULE = object()


def _assert_sys_module_missing(module_name: str) -> None:
    __tracebackhide__ = True
    if module_name in sys.modules:  # pragma: no cover
        pytest.fail(f"Expected sys.modules to not contain {module_name!r}")


def _assert_sys_module_is(module_name: str, expected_module: types.ModuleType) -> None:
    """Assert sys.modules contains the expected module object."""
    __tracebackhide__ = True
    actual_module = sys.modules.get(module_name)
    if actual_module is not expected_module:  # pragma: no cover
        pytest.fail(f"Expected sys.modules[{module_name!r}] to be restored")


def _assert_sys_modules_with_prefix(module_prefix: str, expected_modules: set[str]) -> None:
    """Assert sys.modules keys with module_prefix match the expected set."""
    __tracebackhide__ = True
    actual_modules = {module_name for module_name in sys.modules if module_name.startswith(module_prefix)}
    if actual_modules != expected_modules:  # pragma: no cover
        pytest.fail(f"Expected sys.modules keys with prefix {module_prefix!r} to be restored")


@contextmanager
def _without_sys_module(module_name: str) -> Generator[None, None, None]:
    """Temporarily remove a sys.modules entry and restore the previous state."""
    previous_module = sys.modules.pop(module_name, _MISSING_SYS_MODULE)
    try:
        yield
    finally:
        if previous_module is _MISSING_SYS_MODULE:
            sys.modules.pop(module_name, None)
        else:
            sys.modules[module_name] = previous_module


def _input_model_args(
    input_models: str | Sequence[str],
    *,
    output_path: Path | None = None,
    extra_args: Sequence[str] | None = None,
) -> list[str]:
    args: list[str] = []
    match input_models:
        case str():
            args.extend(["--input-model", input_models])
        case _:
            for input_model in input_models:
                args.extend(["--input-model", input_model])
    if output_path is not None:
        args.extend(["--output", str(output_path)])
    if not (extra := list(extra_args or ())):
        return args
    args.extend(extra)
    return args


def _run_input_model(
    *,
    input_model: str,
    output_path: Path,
    extra_args: Sequence[str] | None = None,
) -> str:
    """Run main with --input-model and return the generated file text."""
    __tracebackhide__ = True
    with freeze_time(TIMESTAMP):
        run_main_with_args(
            _input_model_args(input_model, output_path=output_path, extra_args=extra_args),
            use_parsed_source_cache=False,
            use_builtin_default_formatter=False,
            isolate_model_template_cache=True,
        )
    return output_path.read_text(encoding="utf-8")


_PYDANTIC_V2 = ("--output-model-type", "pydantic_v2.BaseModel")
_NO_TS_BUILTIN = ("--disable-timestamp", "--formatters", "builtin")
_BUILTIN_NO_TS = ("--formatters", "builtin", "--disable-timestamp")


def run_input_model_and_assert(
    output_path: Path,
    input_model: str,
    *extra_args: str,
    varies_with: tuple[str, ...] = (),
) -> None:
    """Run main with --input-model and assert results.

    ``varies_with`` names the capabilities whose facts decide the stored output.
    """
    __tracebackhide__ = True
    assert_output(
        _run_input_model(input_model=input_model, output_path=output_path, extra_args=extra_args or None),
        varies_with=varies_with,
    )


def run_input_model_error_and_assert(
    input_model: str,
    capsys: pytest.CaptureFixture[str],
    expected_stderr_contains: str,
    *extra_args: str,
) -> None:
    """Run main with --input-model expecting error and assert stderr."""
    __tracebackhide__ = True
    run_main_with_args(
        _input_model_args(input_model, extra_args=extra_args or None),
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=expected_stderr_contains,
        use_parsed_source_cache=False,
        use_builtin_default_formatter=False,
        isolate_model_template_cache=True,
    )


@pytest.fixture(autouse=True)
def reset_namespace(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reset the global namespace before each test."""
    new_namespace = Namespace(no_color=False)
    monkeypatch.setattr(arguments, "namespace", new_namespace)
    monkeypatch.setattr(main_module, "namespace", new_namespace)


@pytest.mark.cli_doc(
    options=["--input-model"],
    option_description="""Import a Python type or dict schema from a module or Python file.

Use the format `module:Object` or `path/to/file.py:Object` to specify the type.""",
    cli_args=["--input-model", "mymodule:MyModel"],
    input_model="mymodule:MyModel",
    expected_stdout="",
)
def test_input_model_pydantic_basemodel(tmp_path: Path) -> None:
    run_input_model_and_assert(tmp_path / "output.py", "tests.data.python.input_model.pydantic_models:User")


def test_input_model_pydantic_to_typeddict(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.pydantic_models:User",
        "--output-model-type",
        "typing.TypedDict",
    )


def test_input_model_pydantic_with_jsonschema_type(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py", "tests.data.python.input_model.pydantic_models:User", "--input-file-type", "jsonschema"
    )


def test_input_model_pydantic_non_jsonschema_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_input_model_error_and_assert(
        "tests.data.python.input_model.pydantic_models:User",
        capsys,
        "--input-file-type must be 'jsonschema'",
        "--input-file-type",
        "openapi",
        "--output",
        str(tmp_path / "output.py"),
    )


def test_input_model_dict_with_jsonschema(tmp_path: Path) -> None:
    from tests.data.python.input_model.dict_schemas import USER_SCHEMA

    with assert_inputs_not_mutated({"USER_SCHEMA": USER_SCHEMA}):
        run_input_model_and_assert(
            tmp_path / "output.py",
            "tests.data.python.input_model.dict_schemas:USER_SCHEMA",
            "--input-file-type",
            "jsonschema",
        )


def test_input_model_dict_without_type_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_input_model_error_and_assert(
        "tests.data.python.input_model.dict_schemas:USER_SCHEMA",
        capsys,
        "--input-file-type is required",
        "--output",
        str(tmp_path / "output.py"),
    )


def test_input_model_dict_openapi(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.dict_schemas:OPENAPI_SPEC",
        "--input-file-type",
        "openapi",
    )


def test_input_model_dict_preserves_json_round_trip(tmp_path: Path) -> None:
    from tests.data.python.input_model.dict_schemas import JSON_COERCIBLE_SCHEMA

    with assert_inputs_not_mutated({"JSON_COERCIBLE_SCHEMA": JSON_COERCIBLE_SCHEMA}):
        run_input_model_and_assert(
            tmp_path / "output.py",
            "tests.data.python.input_model.dict_schemas:JSON_COERCIBLE_SCHEMA",
            "--input-file-type",
            "jsonschema",
            "--disable-timestamp",
        )


def test_input_model_dict_rejects_non_json_value(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_input_model_error_and_assert(
        "tests.data.python.input_model.dict_schemas:NON_JSON_SCHEMA",
        capsys,
        "Object of type set is not JSON serializable",
        "--input-file-type",
        "jsonschema",
        "--output",
        str(tmp_path / "output.py"),
    )


def test_input_model_std_dataclass(tmp_path: Path) -> None:
    run_input_model_and_assert(tmp_path / "output.py", "tests.data.python.input_model.dataclass_models:User")


def test_input_model_pydantic_dataclass(tmp_path: Path) -> None:
    run_input_model_and_assert(tmp_path / "output.py", "tests.data.python.input_model.pydantic_dataclass_models:User")


def test_input_model_typeddict(tmp_path: Path) -> None:
    run_input_model_and_assert(tmp_path / "output.py", "tests.data.python.input_model.typeddict_models:User")


def test_input_model_dataclass_non_jsonschema_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_input_model_error_and_assert(
        "tests.data.python.input_model.dataclass_models:User",
        capsys,
        "--input-file-type must be 'jsonschema'",
        "--input-file-type",
        "openapi",
        "--output",
        str(tmp_path / "output.py"),
    )


def test_input_model_invalid_format(capsys: pytest.CaptureFixture[str]) -> None:
    run_input_model_error_and_assert("pydantic.BaseModel", capsys, "Invalid --input-model format")


def test_input_model_invalid_module(capsys: pytest.CaptureFixture[str]) -> None:
    run_input_model_error_and_assert("nonexistent_module_12345:Model", capsys, "Cannot find module")


def test_input_model_invalid_attr(capsys: pytest.CaptureFixture[str]) -> None:
    run_input_model_error_and_assert("pydantic:NonexistentClass12345", capsys, "has no attribute")


def test_input_model_unsupported_type(capsys: pytest.CaptureFixture[str]) -> None:
    run_input_model_error_and_assert("pathlib:Path", capsys, "is not a supported type")


def test_input_model_unsupported_msgspec_struct(capsys: pytest.CaptureFixture[str]) -> None:
    run_input_model_error_and_assert(
        "tests.data.python.input_model.mixed_nested:NestedStruct", capsys, "'NestedStruct' is not a supported type"
    )


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="default"),
        pytest.param(["--input-model-ref-strategy", "reuse-all"], id="reuse-all"),
    ],
)
def test_input_model_unsupported_dataclass_instance(capsys: pytest.CaptureFixture[str], extra_args: list[str]) -> None:
    """Test error when the object is an instance of a dataclass, as for an instance of a Pydantic model (#6884)."""
    run_input_model_error_and_assert(
        "tests.data.python.input_model.dataclass_models:default_user",
        capsys,
        "'default_user' is not a supported type. Supported: dict, Pydantic v2 BaseModel, dataclass, TypedDict",
        *(extra_args or ()),
    )


def test_input_model_mutual_exclusion_with_input(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_input_model_error_and_assert(
        "tests.data.python.input_model.pydantic_models:User",
        capsys,
        "--input-model cannot be used with --input or --url",
        "--input",
        str(tmp_path / "schema.json"),
    )


def test_input_model_mutual_exclusion_with_url(
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_input_model_error_and_assert(
        "tests.data.python.input_model.pydantic_models:User",
        capsys,
        "--input-model cannot be used with --input or --url",
        "--url",
        "https://example.com/schema.json",
    )


def test_input_model_mutual_exclusion_with_watch(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_input_model_error_and_assert(
        "tests.data.python.input_model.pydantic_models:User",
        capsys,
        "--watch cannot be used with --input-model",
        "--watch",
        "--output",
        str(tmp_path / "output.py"),
    )


def test_input_model_restores_cwd_in_sys_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cwd = str(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert cwd not in sys.path

    original_sys_path = sys.path.copy()
    try:
        run_input_model_and_assert(tmp_path / "output.py", "tests.data.python.input_model.pydantic_models:User")
        assert sys.path == original_sys_path
    finally:
        sys.path[:] = original_sys_path


def test_input_model_restores_cwd_package_modules(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datamodel_code_generator import InputFileType
    from datamodel_code_generator.input_model import Error, load_model_schema

    package_name = "_shadowed_input_package"
    helper_name = "_shadowed_input_helper"
    existing_modules = {name for name in sys.modules if name.startswith(package_name)}
    existing_helper = sys.modules.get(helper_name)
    for directory_name, marker in (("first", "first"), ("second", "second")):
        directory = tmp_path / directory_name
        package = directory / package_name
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
        (directory / f"{helper_name}.py").write_text(f"MARKER = {marker!r}\n", encoding="utf-8")
        (package / "model.py").write_text(
            "import importlib\n"
            "from pathlib import Path\n\n"
            "from pydantic import BaseModel\n\n"
            f"helper = importlib.import_module({helper_name!r})\n"
            "Path(__file__).parents[1].joinpath('loaded.txt').write_text(helper.MARKER, encoding='utf-8')\n\n"
            "class User(BaseModel):\n"
            "    name: str\n"
            "    age: int\n",
            encoding="utf-8",
        )

    monkeypatch.chdir(tmp_path / "first")
    with pytest.raises(Error):
        load_model_schema([f"{package_name}.model:Missing"], InputFileType.JsonSchema)
    _assert_sys_modules_with_prefix(package_name, existing_modules)
    _assert_sys_module_is(helper_name, existing_helper)

    for directory_name, marker in (("first", "first"), ("second", "second")):
        directory = tmp_path / directory_name
        monkeypatch.chdir(directory)
        assert_output(
            _run_input_model(input_model=f"{package_name}.model:User", output_path=directory / "output.py"),
            name="model",
        )
        assert (directory / "loaded.txt").read_text(encoding="utf-8") == marker
        _assert_sys_modules_with_prefix(package_name, existing_modules)
        _assert_sys_module_is(helper_name, existing_helper)


def test_input_model_preserves_unrelated_concurrent_import(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datamodel_code_generator import InputFileType
    from datamodel_code_generator.input_model import load_model_schema

    control_name = "_input_model_import_control"
    input_module_name = "_tracked_input_model"
    unrelated_module_name = "_unrelated_input_model_import"
    input_entered = Event()
    release_input = Event()
    unrelated_entered = Event()
    release_unrelated = Event()
    control = types.ModuleType(control_name)
    control.input_entered = input_entered
    control.release_input = release_input
    control.unrelated_entered = unrelated_entered
    control.release_unrelated = release_unrelated
    monkeypatch.setitem(sys.modules, control_name, control)
    monkeypatch.chdir(tmp_path)
    (tmp_path / f"{input_module_name}.py").write_text(
        f"from {control_name} import input_entered, release_input\n\n"
        "input_entered.set()\n"
        "release_input.wait(5)\n\n"
        "from pydantic import BaseModel\n\n"
        "class User(BaseModel):\n"
        "    name: str\n",
        encoding="utf-8",
    )
    unrelated_directory = tmp_path.parent / f"{tmp_path.name}_unrelated"
    unrelated_directory.mkdir()
    unrelated_path = unrelated_directory / f"{unrelated_module_name}.py"
    unrelated_path.write_text(
        f"from {control_name} import release_unrelated, unrelated_entered\n\n"
        "unrelated_entered.set()\n"
        "release_unrelated.wait(5)\n"
        "VALUE = 'unrelated'\n",
        encoding="utf-8",
    )

    def import_unrelated_module() -> types.ModuleType:
        spec = importlib.util.spec_from_file_location(unrelated_module_name, unrelated_path)
        assert spec is not None
        assert spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[unrelated_module_name] = module
        spec.loader.exec_module(module)
        return module

    with _without_sys_module(input_module_name), _without_sys_module(unrelated_module_name):
        try:
            with ThreadPoolExecutor(max_workers=2) as executor:
                input_future = executor.submit(
                    load_model_schema,
                    [f"{input_module_name}:User"],
                    InputFileType.JsonSchema,
                )
                assert input_entered.wait(timeout=5)
                unrelated_future = executor.submit(import_unrelated_module)
                assert unrelated_entered.wait(timeout=5)
                release_input.set()
                schema = input_future.result(timeout=5)
                release_unrelated.set()
                unrelated_module = unrelated_future.result(timeout=5)
        finally:
            release_input.set()
            release_unrelated.set()

        assert schema["title"] == "User"
        assert unrelated_module.VALUE == "unrelated"
        _assert_sys_module_missing(input_module_name)
        _assert_sys_module_is(unrelated_module_name, unrelated_module)


def test_input_model_does_not_reuse_another_loads_temporary_module(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datamodel_code_generator import InputFileType
    from datamodel_code_generator.input_model import load_model_schema

    control_name = "_input_model_temporary_control"
    module_name = "_input_model_temporary_collision"
    first_entered = Event()
    release_first = Event()
    second_started = Event()
    second_finished = Event()
    control = types.ModuleType(control_name)
    control.first_entered = first_entered
    control.release_first = release_first
    monkeypatch.setitem(sys.modules, control_name, control)

    first_directory = tmp_path / "first"
    second_directory = tmp_path / "second"
    first_directory.mkdir()
    second_directory.mkdir()
    first_path = first_directory / f"{module_name}.py"
    first_path.write_text(
        "from pydantic import BaseModel\n"
        f"from {control_name} import first_entered, release_first\n\n"
        "class Model(BaseModel):\n"
        "    first: str\n\n"
        "first_entered.set()\n"
        "release_first.wait(5)\n",
        encoding="utf-8",
    )
    (second_directory / f"{module_name}.py").write_text(
        "from pydantic import BaseModel\n\nclass Model(BaseModel):\n    second: int\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(second_directory)

    def load_second() -> dict[str, object]:
        second_started.set()
        try:
            return load_model_schema([f"{module_name}:Model"], InputFileType.JsonSchema)
        finally:
            second_finished.set()

    with _without_sys_module(module_name):
        try:
            with ThreadPoolExecutor(max_workers=2) as executor:
                first_future = executor.submit(
                    load_model_schema,
                    [f"{first_path}:Model"],
                    InputFileType.JsonSchema,
                )
                assert first_entered.wait(timeout=5)
                second_future = executor.submit(load_second)
                assert second_started.wait(timeout=5)
                assert not second_finished.wait(timeout=0.1)
                release_first.set()
                first_schema = first_future.result(timeout=5)
                second_schema = second_future.result(timeout=5)
        finally:
            release_first.set()

    assert "first" in first_schema["properties"]
    assert "second" in second_schema["properties"]
    _assert_sys_module_missing(module_name)


def test_input_model_path_format(tmp_path: Path) -> None:
    run_input_model_and_assert(tmp_path / "output.py", "tests/data/python/input_model/pydantic_models.py:User")


def test_input_model_path_format_restores_sys_modules(tmp_path: Path) -> None:
    model_path = tmp_path / "temporary_input_model.py"
    model_path.write_text(
        "from pydantic import BaseModel\n\nclass User(BaseModel):\n    name: str\n    age: int\n",
        encoding="utf-8",
    )
    module_name = model_path.stem

    with _without_sys_module(module_name):
        run_input_model_and_assert(tmp_path / "output.py", f"{model_path}:User")

        _assert_sys_module_missing(module_name)


def test_input_model_path_format_restores_existing_sys_modules(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_path = tmp_path / "existing_input_model.py"
    model_path.write_text(
        "from pydantic import BaseModel\n\nclass User(BaseModel):\n    name: str\n    age: int\n",
        encoding="utf-8",
    )
    module_name = model_path.stem
    existing_module = types.ModuleType(module_name)
    monkeypatch.setitem(sys.modules, module_name, existing_module)

    run_input_model_and_assert(tmp_path / "output.py", f"{model_path}:User")

    _assert_sys_module_is(module_name, existing_module)


def test_without_sys_module_restores_existing_module() -> None:
    module_name = "temporary_existing_input_model"
    existing_module = types.ModuleType(module_name)

    with _without_sys_module(module_name):
        sys.modules[module_name] = existing_module
        with _without_sys_module(module_name):
            _assert_sys_module_missing(module_name)

        _assert_sys_module_is(module_name, existing_module)

    _assert_sys_module_missing(module_name)


def test_input_model_state_cleanup_defensive_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datamodel_code_generator.input_model import (
        _module_is_from_directory,
        _path_is_within,
        _remove_input_model_path,
        _remove_local_module,
    )

    module = types.ModuleType("_input_model_cleanup_race")
    _remove_local_module(module.__name__, module)
    assert not _module_is_from_directory(object(), tmp_path)
    namespace_module = types.ModuleType("_input_model_namespace")
    namespace_module.__path__ = [str(tmp_path)]
    assert _module_is_from_directory(namespace_module, tmp_path)
    environment_directory = tmp_path / ".venv"
    environment_module = types.ModuleType("_input_model_environment")
    environment_module.__file__ = str(environment_directory / "site-packages" / "dependency.py")
    assert not _module_is_from_directory(environment_module, tmp_path, environment_directory)

    missing_path_entry = str(tmp_path / "already-removed")
    _remove_input_model_path(missing_path_entry)
    assert missing_path_entry not in sys.path

    def raise_os_error(_path: Path) -> Path:
        raise OSError

    monkeypatch.setattr(Path, "resolve", raise_os_error)
    assert not _path_is_within(tmp_path / "missing.py", tmp_path)


def test_input_model_path_format_filename_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pathlib import Path as PathLib

    monkeypatch.chdir(PathLib("tests/data/python/input_model"))
    run_input_model_and_assert(tmp_path / "output.py", "pydantic_models.py:User")


def test_input_model_path_file_not_found(capsys: pytest.CaptureFixture[str]) -> None:
    run_input_model_error_and_assert("./nonexistent_file_12345.py:Model", capsys, "File not found")


def test_input_model_path_cannot_load(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib.util

    test_file = tmp_path / "test_model.py"
    test_file.write_text("class Model: pass")

    monkeypatch.setattr(importlib.util, "spec_from_file_location", lambda *_a, **_kw: None)

    run_input_model_error_and_assert(f"{test_file}:Model", capsys, "Cannot load module")


def test_input_model_module_import_error(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib
    import importlib.util

    class FakeSpec:
        name = "fake_module"

    def fake_find_spec(_name: str) -> FakeSpec:
        return FakeSpec()

    def fake_import_module(_name: str) -> None:
        msg = "fake import error"
        raise ImportError(msg)

    monkeypatch.setattr(importlib.util, "find_spec", fake_find_spec)
    monkeypatch.setattr(importlib, "import_module", fake_import_module)

    run_input_model_error_and_assert("some_module:Model", capsys, "Cannot import module")


def test_path_module_name_keeps_same_file_module(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datamodel_code_generator.input_model import _get_path_module_name

    model_path = (tmp_path / "same_file_model.py").resolve()
    model_path.write_text("class Model: pass\n", encoding="utf-8")
    module_name = model_path.stem
    existing_module = types.ModuleType(module_name)
    existing_module.__file__ = str(model_path)
    monkeypatch.setitem(sys.modules, module_name, existing_module)

    assert _get_path_module_name(model_path) == module_name


def test_path_module_name_falls_back_when_existing_file_cannot_resolve(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datamodel_code_generator.input_model import _get_path_module_name

    model_path = (tmp_path / "unresolvable_existing_model.py").resolve()
    model_path.write_text("class Model: pass\n", encoding="utf-8")
    module_name = model_path.stem
    existing_module = types.ModuleType(module_name)
    existing_module.__file__ = "__unresolvable_existing_model__"
    monkeypatch.setitem(sys.modules, module_name, existing_module)

    def fake_resolve(_path: Path, *_args: object, **_kwargs: object) -> Path:
        msg = "cannot resolve"
        raise OSError(msg)

    monkeypatch.setattr(Path, "resolve", fake_resolve)

    assert _get_path_module_name(model_path) == module_name


def test_load_module_from_path_restores_sys_modules_on_exec_error(tmp_path: Path) -> None:
    from datamodel_code_generator.input_model import _load_module_from_path

    model_path = (tmp_path / "failing_input_model.py").resolve()
    model_path.write_text("raise RuntimeError('module failed')\n", encoding="utf-8")
    module_name = model_path.stem

    with _without_sys_module(module_name):
        with pytest.raises(RuntimeError, match="module failed"):
            _load_module_from_path(model_path, str(model_path))

        _assert_sys_module_missing(module_name)


def test_is_input_model_base_schema_requires_dict() -> None:
    from datamodel_code_generator.input_model import _is_input_model_base_schema

    assert not _is_input_model_base_schema("not a schema")


# ============================================================================
# x-python-type preservation tests
# ============================================================================


@pytest.mark.parametrize(
    "test_id",
    [
        "set_type",
        "frozenset_type",
        "mapping_type",
        "sequence_type",
        "nested_model_types",
    ],
)
def test_input_model_preserves_python_types(tmp_path: Path, test_id: str) -> None:
    del test_id
    run_input_model_and_assert(
        tmp_path / "output.py", "tests.data.python.input_model.pydantic_models:ModelWithPythonTypes"
    )


@pytest.mark.parametrize("output_model_type", ["typing.TypedDict", "dataclasses.dataclass"])
def test_input_model_x_python_type_output_formats(tmp_path: Path, output_model_type: str) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.pydantic_models:ModelWithPythonTypes",
        "--output-model-type",
        output_model_type,
    )


def test_input_model_dataclass_with_python_types(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py", "tests.data.python.input_model.dataclass_models:DataclassWithPythonTypes"
    )


def test_input_model_recursive_model_types(tmp_path: Path) -> None:
    run_input_model_and_assert(tmp_path / "output.py", "tests.data.python.input_model.pydantic_models:RecursiveNode")


def test_input_model_structured_runtime_annotations(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.structured_annotations:StructuredAnnotations",
        "--disable-timestamp",
    )


def test_input_model_transport_preserves_inheritance(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.structured_annotations:StructuredChild",
        "--disable-timestamp",
    )


def test_input_model_transport_preserves_nested_runtime_identity(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.structured_annotations:NestedRuntimeAnnotations",
        *_BUILTIN_NO_TS,
    )


@pytest.mark.parametrize(
    "test_id",
    [
        "optional_set",
        "union_none_frozenset",
        "optional_mapping_union_syntax",
    ],
)
def test_input_model_optional_types(tmp_path: Path, test_id: str) -> None:
    del test_id
    run_input_model_and_assert(
        tmp_path / "output.py", "tests.data.python.input_model.pydantic_models:ModelWithPythonTypes"
    )


# ============================================================================
# Callable and unserializable type tests
# ============================================================================


@pytest.mark.parametrize(
    "test_id",
    [
        "basic",
        "multi_param",
        "variadic",
        "no_param",
        "optional",
        "type_field",
        "nested",
    ],
)
def test_input_model_callable_types(tmp_path: Path, test_id: str) -> None:
    del test_id
    run_input_model_and_assert(
        tmp_path / "output.py", "tests.data.python.input_model.pydantic_models:ModelWithCallableTypes"
    )


def test_input_model_nested_model_with_callable(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py", "tests.data.python.input_model.pydantic_models:ModelWithNestedCallable"
    )


_UNSERIALIZABLE_HOLDERS = {
    "hooks": (
        "from collections.abc import Callable\n"
        "from dataclasses import dataclass\n"
        "from typing import Annotated, Generic, TypeVar\n\n"
        "from pydantic import BaseModel, Field, RootModel\n"
        "from pydantic.dataclasses import dataclass as pydantic_dataclass\n"
        "from typing_extensions import TypedDict\n\n"
        "T = TypeVar('T')\n\n\n"
        "@dataclass\n"
        "class Hook:\n"
        "    name: str\n"
        "    callback: Callable[[int], int]\n\n\n"
        "class Probe(TypedDict):\n"
        "    check: Callable[[str], bool] | None\n\n\n"
        "@pydantic_dataclass\n"
        "class Task:\n"
        "    run: Callable[[], None]\n\n\n"
        "@pydantic_dataclass\n"
        "class Aliased:\n"
        "    run: Annotated[Callable[[], None], Field(alias='runner')]\n\n\n"
        "class Handler(RootModel[Callable[[int], int]]):\n"
        "    pass\n\n\n"
        "class Inner(BaseModel):\n"
        "    callback: Callable[[int], int]\n\n\n"
        "@dataclass\n"
        "class Outer:\n"
        "    inner: Inner\n"
        "    hooks: list[Hook]\n"
        "    fallback: Callable[[int], int] | None = None\n\n\n"
        "class Holder(BaseModel):\n"
        "    hook: Hook\n"
        "    probe: Probe\n"
        "    task: Task\n"
        "    handler: Handler\n\n\n"
        "class Deep(BaseModel):\n"
        "    outer: Outer\n\n\n"
        "class AliasedHolder(BaseModel):\n"
        "    task: Aliased\n\n\n"
        "@dataclass\n"
        "class Box(Generic[T]):\n"
        "    callback: Callable[[T], T]\n\n\n"
        "class GenericHolder(BaseModel):\n"
        "    box: Box[int]\n"
    ),
    "first": (
        "from collections.abc import Callable\n"
        "from dataclasses import dataclass\n\n\n"
        "@dataclass\n"
        "class Hook:\n"
        "    run: Callable[[int], int]\n"
    ),
    "second": (
        "from collections.abc import Callable\n\n"
        "from typing_extensions import TypedDict\n\n\n"
        "class Hook(TypedDict):\n"
        "    stop: Callable[[str], str]\n"
    ),
    "both": (
        "from pydantic import BaseModel\n\n"
        "import first\n"
        "import second\n\n\n"
        "class Both(BaseModel):\n"
        "    first: first.Hook\n"
        "    second: second.Hook\n"
    ),
}


_ALL_KEYS = "--field-include-all-keys"


@pytest.mark.parametrize(
    ("input_models", "extra_args"),
    [
        pytest.param(["hooks:Holder"], [_ALL_KEYS], id="held-classes"),
        pytest.param(
            ["hooks:Holder"], ["--input-model-ref-strategy", "reuse-foreign"], id="held-classes-reuse-foreign"
        ),
        pytest.param(["hooks:Deep"], [_ALL_KEYS], id="nested-held-classes"),
        pytest.param(["hooks:Handler"], [], id="root-model-root"),
        pytest.param(["hooks:Holder", "hooks:Deep"], [], id="two-models"),
        pytest.param(
            ["hooks:AliasedHolder"], ["--read-input-model-dataclass-fields-by-alias"], id="pydantic-dataclass-by-alias"
        ),
        pytest.param(["hooks:AliasedHolder"], [_ALL_KEYS], id="pydantic-dataclass-by-name"),
        pytest.param(["hooks:GenericHolder"], [_ALL_KEYS], id="generic-dataclass"),
        pytest.param(["both:Both"], [_ALL_KEYS], id="same-named-classes"),
        pytest.param(["both:Both"], ["--input-model-ref-strategy", "reuse-all"], id="same-named-classes-reuse-all"),
    ],
)
def test_input_model_unserializable_fields_of_held_classes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, input_models: list[str], extra_args: list[str]
) -> None:
    """A field JSON Schema cannot express keeps its Python type in every kind of class the model holds (#6885).

    The class of a definition is the class the schema generation recorded for it, not a Pydantic model found by name:
    a dataclass, a TypedDict, a Pydantic dataclass and a ``RootModel`` held by the model keep their ``Callable``
    fields where the output used to type them ``str``, and so does a ``RootModel`` as the input.
    ``first.Hook`` and ``second.Hook`` share a name and each keeps its own field. A Pydantic dataclass read by name,
    not by alias, keeps its aliased ``Callable`` field too, paired by the property name Pydantic writes (#7706). A
    generic dataclass (the class recorded for ``Box[int]`` is ``Box``, whose annotation names ``T``) has no field to
    pair, and its internal marker leaves no trace in the output (``--field-include-all-keys`` writes every key of a
    field). The input modules are written for the test.
    """
    monkeypatch.chdir(tmp_path)
    for module, source in _UNSERIALIZABLE_HOLDERS.items():
        (tmp_path / f"{module}.py").write_text(source, encoding="utf-8")
    first, *others = input_models
    run_input_model_and_assert(
        tmp_path / "output.py",
        first,
        *(arg for other in others for arg in ("--input-model", other)),
        *extra_args,
        *_NO_TS_BUILTIN,
    )


_TYPED_ROOTS = (
    "from __future__ import annotations\n\n"
    "import collections.abc\n"
    "from dataclasses import dataclass, field\n"
    "from typing import Annotated, Callable, Generic, Optional, TypeVar, Union\n\n"
    "from pydantic import BaseModel, ConfigDict, Field\n"
    "from pydantic.dataclasses import dataclass as pydantic_dataclass\n"
    "from typing_extensions import NotRequired, TypedDict\n\n"
    "T = TypeVar('T')\n\n\n"
    "class Thing:\n"
    "    pass\n\n\n"
    "@dataclass\n"
    "class Job:\n"
    "    name: str\n"
    "    hook: Callable\n\n\n"
    "class Probe(TypedDict):\n"
    "    name: str\n"
    "    hook: Callable[[int], int]\n\n\n"
    "@pydantic_dataclass\n"
    "class Task:\n"
    "    name: str\n"
    "    hook: Callable[[int], int]\n\n\n"
    "@dataclass\n"
    "class Forms:\n"
    "    convert: Callable[[int], str]\n"
    "    count: collections.abc.Callable[..., int]\n\n\n"
    "@dataclass\n"
    "class OptionalHook:\n"
    "    name: str\n"
    "    hook: Optional[Callable[[int], int]] = None\n\n\n"
    "class OptionalProbe(TypedDict):\n"
    "    name: str\n"
    "    hook: Optional[Callable[[int], int]]\n\n\n"
    "@dataclass\n"
    "class Containers:\n"
    "    hooks: list[Callable[[int], int]]\n"
    "    table: dict[str, Callable[[int], int]]\n\n\n"
    "@dataclass\n"
    "class Pair:\n"
    "    pair: tuple[Callable[[int], int], int]\n\n\n"
    "@dataclass\n"
    "class Defaults:\n"
    "    name: str\n"
    "    printer: Callable[[object], None] = print\n"
    "    hooks: list[Callable[[], None]] = field(default_factory=list)\n\n\n"
    "class PartialProbe(TypedDict, total=False):\n"
    "    name: str\n"
    "    hook: Callable[[int], int]\n\n\n"
    "class LaterProbe(TypedDict):\n"
    "    name: str\n"
    "    hook: NotRequired[Callable[[int], int]]\n\n\n"
    "@dataclass\n"
    "class Box(Generic[T]):\n"
    "    name: str\n"
    "    hook: Callable[[T], T]\n\n\n"
    "@dataclass\n"
    "class Leaf:\n"
    "    run: Callable[[int], int]\n\n\n"
    "class LeafModel(BaseModel):\n"
    "    run: Callable[[int], int]\n\n\n"
    "class LeafProbe(TypedDict):\n"
    "    stop: Callable[[str], str]\n\n\n"
    "@dataclass\n"
    "class Tree:\n"
    "    name: str\n"
    "    leaf: Leaf\n"
    "    leaves: list[Leaf]\n"
    "    model: LeafModel\n\n\n"
    "class ProbeTree(TypedDict):\n"
    "    name: str\n"
    "    probe: LeafProbe\n"
    "    leaf: Leaf\n\n\n"
    "@dataclass\n"
    "class FailingUnion:\n"
    "    hook: Callable[[int], int]\n"
    "    value: Union[int, Callable]\n"
    "    kind: type[int]\n\n\n"
    "@pydantic_dataclass\n"
    "class Aliased:\n"
    "    name: str\n"
    "    run: Annotated[Callable[[], None], Field(alias='runner')]\n\n\n"
    "@pydantic_dataclass(config=ConfigDict(arbitrary_types_allowed=True))\n"
    "class Holder:\n"
    "    name: str\n"
    "    thing: Thing\n\n\n"
    "@dataclass\n"
    "class Plain:\n"
    "    tags: list[str]\n\n\n"
    "@dataclass\n"
    "class ReusedHook:\n"
    "    job: Plain\n"
    "    hook: Callable[[int], int]\n\n\n"
    "@dataclass\n"
    "class ReusedOptionalHook:\n"
    "    job: Plain\n"
    "    hook: Optional[Callable[[int], int]] = None\n\n\n"
    "@dataclass\n"
    "class ReusedUnion:\n"
    "    job: Plain\n"
    "    value: Union[int, Callable]\n"
    "    choice: Union[int, Callable, None] = None\n"
    "    values: list[Union[int, Callable]] = field(default_factory=list)\n\n\n"
    "@dataclass\n"
    "class ReusedType:\n"
    "    job: Plain\n"
    "    kind: type[int]\n\n\n"
    "class Wrapped(BaseModel, Generic[T]):\n"
    "    value: T\n\n\n"
    "@dataclass\n"
    "class ForeignGeneric:\n"
    "    box: Wrapped[int]\n"
    "    hook: Callable[[int], int]\n"
    "    value: Union[int, Callable]\n"
    "    kind: type[int]\n\n\n"
    "@pydantic_dataclass\n"
    "class Collide:\n"
    "    job: Plain\n"
    "    a: int = Field(validation_alias='b')\n"
    "    b: str = 'x'\n\n\n"
    "@dataclass\n"
    "class HeldHook:\n"
    "    hook: Callable[[int], int]\n"
    "    value: Union[int, Callable]\n"
    "    kind: type[int]\n"
    "    opt: Optional[Union[int, Callable]] = None\n\n\n"
    "@dataclass\n"
    "class ForeignHolds:\n"
    "    box: Wrapped[int]\n"
    "    held: HeldHook\n"
    "    items: list[HeldHook] = field(default_factory=list)\n\n\n"
    "@dataclass\n"
    "class WorkingUnion:\n"
    "    value: Union[int, Callable]\n\n\n"
    "class WorkingProbe(TypedDict):\n"
    "    value: Union[int, Callable]\n\n\n"
    "@dataclass\n"
    "class WorkingType:\n"
    "    kind: type[int]\n"
    "    inner: WorkingUnion\n\n\n"
    "@dataclass\n"
    "class WorkingKind:\n"
    "    kind: type[int]\n\n\n"
    "@dataclass\n"
    "class WorkingNested:\n"
    "    inner: WorkingUnion\n"
    "    inners: list[WorkingUnion] = field(default_factory=list)\n\n\n"
    "@dataclass\n"
    "class Settings:\n"
    "    retries: Union[int, Callable]\n"
    "    kind: type[int]\n"
)

_OUTPUT_MODEL_TYPES = (
    "pydantic_v2.BaseModel",
    "pydantic_v2.dataclass",
    "dataclasses.dataclass",
    "typing.TypedDict",
    "msgspec.Struct",
)
_REUSE_ALL = ("--input-model-ref-strategy", "reuse-all")


@pytest.mark.parametrize(
    ("root", "extra_args"),
    [
        *(
            pytest.param("Job", ["--output-model-type", output], id=f"dataclass-root-{output}")
            for output in _OUTPUT_MODEL_TYPES
        ),
        pytest.param("Probe", [], id="typeddict-root"),
        pytest.param("Task", [], id="pydantic-dataclass-root"),
        pytest.param("Forms", [], id="callable-forms"),
        pytest.param("OptionalHook", [], id="optional-callable"),
        pytest.param("OptionalProbe", ["--output-model-type", "typing.TypedDict"], id="optional-callable-typeddict"),
        pytest.param("Containers", [], id="callable-in-containers"),
        pytest.param("Pair", [], id="callable-in-tuple"),
        pytest.param("PartialProbe", ["--output-model-type", "typing.TypedDict"], id="typeddict-total-false"),
        pytest.param("LaterProbe", ["--output-model-type", "typing.TypedDict"], id="typeddict-not-required"),
        pytest.param("Box", [], id="generic-dataclass-root"),
        pytest.param("Tree", [], id="nested-held-classes"),
        pytest.param("Tree", ["--input-model-ref-strategy", "regenerate-all"], id="nested-held-classes-regenerate-all"),
        pytest.param("Tree", ["--input-model-ref-strategy", "reuse-foreign"], id="nested-held-classes-reuse-foreign"),
        pytest.param("ProbeTree", [], id="typeddict-holds-dataclass"),
        pytest.param("FailingUnion", [], id="union-in-failing-root"),
        pytest.param("Aliased", ["--read-input-model-dataclass-fields-by-alias"], id="pydantic-dataclass-by-alias"),
        pytest.param("Aliased", [_ALL_KEYS], id="pydantic-dataclass-by-name"),
        pytest.param("Holder", ["--output-model-type", "dataclasses.dataclass"], id="arbitrary-type"),
        pytest.param("ReusedHook", [*_REUSE_ALL, _ALL_KEYS], id="reuse-all-root-field"),
        *(
            pytest.param(
                "ReusedHook", [*_REUSE_ALL, "--output-model-type", output], id=f"reuse-all-root-field-{output}"
            )
            for output in _OUTPUT_MODEL_TYPES[1:]
        ),
        pytest.param("ReusedOptionalHook", [*_REUSE_ALL, _ALL_KEYS], id="reuse-all-optional"),
        pytest.param("ReusedUnion", list(_REUSE_ALL), id="reuse-all-union"),
        pytest.param("ReusedType", list(_REUSE_ALL), id="reuse-all-type-kept"),
        pytest.param("ForeignGeneric", ["--input-model-ref-strategy", "reuse-foreign"], id="reuse-foreign-generic"),
        pytest.param("Collide", [*_REUSE_ALL, _ALL_KEYS], id="reuse-all-field-name-marker"),
        pytest.param(
            "ForeignHolds", ["--input-model-ref-strategy", "reuse-foreign", _ALL_KEYS], id="reuse-foreign-held-class"
        ),
        pytest.param("WorkingUnion", [], id="working-union"),
        pytest.param("WorkingProbe", [], id="working-union-typeddict"),
        pytest.param("WorkingType", [], id="working-type"),
    ],
)
def test_input_model_unserializable_fields_of_typed_roots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, root: str, extra_args: list[str]
) -> None:
    """A dataclass or TypedDict root writes the fields JSON Schema cannot express as a Pydantic root does (#7435).

    A root whose schema Pydantic's standard generator cannot write, because a field of it or of a class it holds is a
    ``Callable`` or an arbitrary class, takes the generation of a Pydantic root: such a field keeps its Python type,
    where the run used to fail. On the reuse path (``reuse-all`` with held classes, ``reuse-foreign`` with a Pydantic
    generic) a ``Callable`` field the output typed ``str``, which refused every valid value, and wrote an internal
    number under ``--field-include-all-keys``, keeps its type too. A union with another branch and ``type[int]`` keep
    the forms the released output writes there (``int | str``, ``Any``), as does a root the standard generator writes
    (``int``, ``Any``). A Pydantic dataclass read by name, not by alias, keeps its aliased field's type, paired by the
    property name Pydantic writes, as for a held class (#7706). The input module is written for the test.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "typed_roots.py").write_text(_TYPED_ROOTS, encoding="utf-8")
    run_input_model_and_assert(tmp_path / "output.py", f"typed_roots:{root}", *extra_args, *_NO_TS_BUILTIN)


@pytest.mark.cli_doc(
    options=["--keep-typed-input-model-root-python-types"],
    option_description="""Write a dataclass or TypedDict root with the Python types of a Pydantic model root.

`--input-model` writes a Pydantic model with the Python types JSON Schema cannot spell: a `Callable` branch of a union
and a `type[X]` field keep their types. Outside the reuse path, a dataclass or TypedDict root takes the JSON Schema
Pydantic's standard generator writes for it instead, which drops the `Callable` branch (`retries: int`) and writes
`type[int]` as `Any`.
With this option such a root is written as a Pydantic model root is, so the output keeps both.""",
    cli_args=["--input-model", "mymodule:Settings", "--keep-typed-input-model-root-python-types"],
    input_model="mymodule:Settings",
    golden_output="input_model/keep_typed_input_model_root_python_types[option].txt",
    comparison_output="input_model/keep_typed_input_model_root_python_types[released].txt",
)
@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="released"),
        pytest.param(["--keep-typed-input-model-root-python-types"], id="option"),
        pytest.param(
            ["--keep-typed-input-model-root-python-types", "--no-keep-typed-input-model-root-python-types"],
            id="no-option",
        ),
        pytest.param(["--preset", "standard-py310-20261127"], id="preset"),
    ],
)
def test_input_model_keep_typed_input_model_root_python_types(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra_args: list[str]
) -> None:
    """Keep the Python types of a dataclass root under the option (#7565).

    Without it the root takes the forms of Pydantic's standard JSON Schema: ``retries: int`` without its ``Callable``
    branch, ``kind: Any``. The input module is written for the test.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "typed_roots.py").write_text(_TYPED_ROOTS, encoding="utf-8")
    run_input_model_and_assert(tmp_path / "output.py", "typed_roots:Settings", *extra_args, *_NO_TS_BUILTIN)


@pytest.mark.parametrize(
    ("root", "extra_args"),
    [
        pytest.param("WorkingUnion", [], id="union"),
        pytest.param("WorkingProbe", [], id="union-typeddict"),
        pytest.param("WorkingKind", [], id="type"),
        pytest.param("WorkingNested", [], id="nested-union"),
        pytest.param("WorkingType", [], id="type-and-nested-union"),
        pytest.param("Job", [], id="failing-root"),
        pytest.param("ReusedUnion", list(_REUSE_ALL), id="reuse-all-union"),
        pytest.param("ReusedType", list(_REUSE_ALL), id="reuse-all-type"),
        pytest.param("ForeignGeneric", ["--input-model-ref-strategy", "reuse-foreign"], id="reuse-foreign-generic"),
        pytest.param("WorkingUnion", ["--output-model-type", "dataclasses.dataclass"], id="union-dataclass"),
        pytest.param("WorkingUnion", ["--output-model-type", "msgspec.Struct"], id="union-msgspec"),
    ],
)
def test_input_model_typed_root_python_types_option(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, root: str, extra_args: list[str]
) -> None:
    """A dataclass or TypedDict root keeps its Python types under the option, as a Pydantic root does (#7565).

    A union keeps the branch Pydantic's standard JSON Schema drops (``int | Callable``) and ``type[int]`` is written
    as such, in the root and in the classes it holds, on the reuse path too. A root that already took the generation
    of a Pydantic model (``failing-root``) is written as without the option. Each case writes its output twice, with the
    option and without it, which the stored outputs compare. The input module is written for the test. msgspec has no
    decoder for ``Callable``, so it refuses ``int | Callable``, and the msgspec output warns about it under the option.
    msgspec takes no union of a custom type with another type, so the ``union-msgspec`` output keeps ``int | Callable``
    as written and does not build.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "typed_roots.py").write_text(_TYPED_ROOTS, encoding="utf-8")
    for name, option in (("released", []), ("option", ["--keep-typed-input-model-root-python-types"])):
        with (
            pytest.warns(UserWarning, match=r"msgspec cannot decode the union WorkingUnion\.value: .* Callable")
            if option and "msgspec.Struct" in extra_args
            else nullcontext()
        ):
            assert_output(
                _run_input_model(
                    input_model=f"typed_roots:{root}",
                    output_path=tmp_path / f"{name}.py",
                    extra_args=[*extra_args, *option, "--disable-timestamp", "--formatters", "builtin"],
                ),
                name=name,
            )


def test_input_model_typed_root_callable_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A dataclass root with ``Callable`` defaults writes them as a Pydantic root does (#7435).

    Pydantic cannot write the default ``print`` and warns, as for a Pydantic root, and the field is written optional
    with a ``None`` default. The input module is written for the test.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", raising=False)
    (tmp_path / "typed_roots.py").write_text(_TYPED_ROOTS, encoding="utf-8")
    with pytest.warns(PydanticJsonSchemaWarning, match=r"Default value <built-in function print> is not JSON"):
        run_input_model_and_assert(tmp_path / "output.py", "typed_roots:Defaults", *_NO_TS_BUILTIN)


def test_input_model_custom_class(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py", "tests.data.python.input_model.pydantic_models:ModelWithCustomClass"
    )


ARBITRARY_CLASSES_MODULE = "tests.data.python.input_model.structured_annotations"
_ROOT_MODEL_ALIAS = ("--use-root-model-type-alias",)
_TYPE_ALIAS = ("--use-type-alias",)
_DATACLASS = ("--output-model-type", "pydantic_v2.dataclass")
ARBITRARY_CLASS_CASES: dict[str, tuple[str, tuple[str, ...]]] = {
    "issue": ("Holder", ()),
    "containers": ("Containers", ()),
    "containers-only": ("ListOnly", ()),
    "containers-only-as-written": ("ListOnly", ("--use-x-python-type-as-written",)),
    "nested": ("Outer", ()),
    "holds-dataclass": ("OuterDataclass", ()),
    "pydantic-dataclass-root": ("PydanticDataclassHolder", ()),
    "dataclass-root": ("DataclassHolder", ()),
    "typeddict-root": ("TypedDictHolder", ()),
    "instance-of": ("InstanceOfOnly", ()),
    "hooked": ("HookedOnly", ()),
    "hooked-allowed": ("HookedAllowed", ()),
    "user-dict": ("UserDictHolder", ()),
    "extra-forbid": ("Forbid", ("--extra-fields", "forbid")),
    "custom-base": ("Custom", ("--base-class", f"{ARBITRARY_CLASSES_MODULE}.Base")),
    "type-override": ("Holder", ("--type-overrides", json.dumps({"Holder.thing": "typing.Any"}))),
    "type-override-whole-type": (
        "Holder",
        ("--type-overrides", json.dumps({"Holder.thing": "typing.Any"}), "--type-overrides-replace-whole-type"),
    ),
    "reuse-foreign": ("Outer", ("--input-model-ref-strategy", "reuse-foreign")),
    "reuse-all": (
        "OuterDataclass",
        ("--input-model-ref-strategy", "reuse-all", "--reuse-every-reached-input-model-type"),
    ),
    "subclass-of": ("SubclassOf", ()),
    "optional-subclass-of": ("OptionalSubclassOf", ()),
    "callable-of": ("CallableOf", ()),
    "callable-returning": ("CallableReturning", ()),
    "any-type": ("AnyType", ()),
    "root-optional": ("RootOptional", ()),
    "root-union": ("RootUnion", ()),
    "root-in-model": ("HoldsRoot", ()),
    "root-in-model-root-alias": ("HoldsRoot", _ROOT_MODEL_ALIAS),
    "root-alias": ("RootOptional", _ROOT_MODEL_ALIAS),
    "root-in-model-type-alias": ("HoldsRoot", _TYPE_ALIAS),
    "root-class": ("RootThing", ()),
    "root-instance-of": ("RootInstanceOf", ()),
    "root-hooked": ("RootHooked", ()),
    "root-of-root": ("RootOfRootThing", ()),
    "root-held": ("HoldsRootThing", ()),
    "root-held-hooked": ("HoldsRootHooked", ()),
    "root-field-list": ("ListsRootThing", ()),
    "root-held-reuse-model": ("HoldsRootThing", ("--reuse-model",)),
    "root-held-collapse": ("HoldsRootThing", ("--collapse-root-models",)),
    "root-held-preset": ("HoldsRootThing", ("--preset", "standard-py314-20261125")),
    "root-held-preset-20261127": ("HoldsRootThing", ("--preset", "standard-py314-20261127")),
    "root-class-root-alias": ("RootThing", _ROOT_MODEL_ALIAS),
    "root-held-type-alias": ("HoldsRootThing", _TYPE_ALIAS),
    "root-held-reuse-foreign": ("HoldsRootThing", ("--input-model-ref-strategy", "reuse-foreign")),
    "root-held-reuse-all": ("HoldsRootThing", ("--input-model-ref-strategy", "reuse-all")),
    "preserved-union": ("PreservedUnion", ()),
    "preserved-union-dataclass": ("PreservedUnion", _DATACLASS),
    "optional-preserved-union": ("OptionalPreservedUnion", ()),
    "list-beside-preserved": ("ListBesidePreserved", ()),
    "constrained-branch": ("ConstrainedBranch", ()),
    "preserved-union-root": ("PreservedUnionRoot", ()),
    "preserved-union-root-alias": ("PreservedUnionRoot", _ROOT_MODEL_ALIAS),
    "child": ("Child", ()),
    "child-only": ("ChildOnly", ()),
    "child-dataclass": ("Child", _DATACLASS),
    "child-only-dataclass": ("ChildOnly", _DATACLASS),
    "child-dataclass-extra-forbid": ("Child", (*_DATACLASS, "--extra-fields", "forbid")),
}


@pytest.mark.parametrize("case", ARBITRARY_CLASS_CASES)
def test_input_model_arbitrary_class_fields(case: str, tmp_path: Path) -> None:
    """Allow arbitrary types where a model builds a class Pydantic builds only with them, and import the module (#7562).

    A class with its own schema, a subclass (``type[...]``), a callable and a class the config of a base allows write
    as before.
    """
    model, extra_args = ARBITRARY_CLASS_CASES[case]
    output = tmp_path / "output.py"
    run_input_model_and_assert(output, f"{ARBITRARY_CLASSES_MODULE}:{model}", *_NO_TS_BUILTIN, *extra_args)
    with _generated_model(output, "_generated_arbitrary_classes", model) as generated:
        assert generated.__name__ == model


WRITTEN_PROPERTY_MODULE = "tests.data.python.input_model.wire_types"
WRITTEN_PROPERTY_CASES: dict[str, tuple[str, tuple[str, ...]]] = {
    "by-name": ("ByName", ()),
    "alias-generator": ("AliasGenerator", ()),
    "containers": ("Containers", ()),
    "arbitrary-class": ("ArbitraryClass", ()),
    "set-beside-callable": ("SetBesideCallable", ()),
    "nested-config": ("NestedConfig", ()),
    "inherited": ("Inherited", ()),
    "inherited-override": ("InheritedOverride", ()),
    "serialization-schema": ("SerializationSchema", ()),
    "alias-choices": ("AliasChoicesByName", ()),
    "alias-names-other-field": ("AliasNamesOtherField", ()),
    "duplicate-property": ("DuplicateProperty", ()),
    "omitted-field": ("OmittedField", ()),
    "pydantic-dataclass": ("HoldsByNameDataclass", ()),
    "pydantic-dataclass-by-alias": ("HoldsByNameDataclass", ("--read-input-model-dataclass-fields-by-alias",)),
    "stdlib-dataclass-typeddict": ("StdlibDataclassTypedDict", ()),
    "no-alias": ("NoAlias", ()),
    "both-modes": ("BothModes", ()),
    "by-name-reuse-all": ("ByName", _REUSE_ALL),
    "nested-config-reuse-all": ("NestedConfig", _REUSE_ALL),
    "by-name-dataclass": ("ByName", ("--output-model-type", "dataclasses.dataclass")),
    "by-name-msgspec": ("ByName", ("--output-model-type", "msgspec.Struct")),
}


@pytest.mark.parametrize("case", WRITTEN_PROPERTY_CASES)
def test_input_model_unserializable_field_of_written_property(case: str, tmp_path: Path) -> None:
    """A field JSON Schema cannot type keeps its Python type under the property name Pydantic writes for it (#7706).

    A model read by name, not by alias (``validate_by_alias=False``), writes its aliased field under the field name,
    where the output used to type a ``Callable`` ``str`` and an arbitrary class ``dict[str, Any]``, which no value of
    the field validates. Each field is paired with the property written for it, also in a class held by another, a
    child, a serialization schema, a Pydantic dataclass, a stdlib dataclass and a TypedDict. An aliased ``set`` keeps
    its schema's ``list[str]``, two fields of one property keep the last one's schema, and a field Pydantic omits
    writes nothing.
    """
    model, extra_args = WRITTEN_PROPERTY_CASES[case]
    run_input_model_and_assert(
        tmp_path / "output.py", f"{WRITTEN_PROPERTY_MODULE}:{model}", *_NO_TS_BUILTIN, *extra_args
    )


INPUT_MODEL_FIXTURES = "tests.data.python.input_model"
VALUE_DEFINITION_CASES: dict[str, tuple[str, tuple[str, ...]]] = {
    "issue": ("structured_annotations:RefHolder", ()),
    "twice": ("structured_annotations:Twice", ()),
    "containers": ("structured_annotations:RefContainers", ()),
    "nested": ("structured_annotations:RefOuter", ()),
    "others": ("structured_annotations:Others", ()),
    "type-aliases": ("structured_annotations:Aliases", ()),
    "held-root": ("structured_annotations:HoldsArbitraryRoot", ()),
    "stdlib-dataclass-root": ("structured_annotations:StdlibHolder", ()),
    "stdlib-dataclass-root-keep": (
        "structured_annotations:StdlibHolder",
        ("--keep-typed-input-model-root-python-types",),
    ),
    "pydantic-dataclass-root": ("structured_annotations:RefPydanticDataclassHolder", ()),
    "typeddict-root": ("structured_annotations:RefTypedDictHolder", ()),
    "issue-reuse-all": ("structured_annotations:RefHolder", _REUSE_ALL),
    "twice-reuse-all": ("structured_annotations:Twice", _REUSE_ALL),
    "issue-reuse-foreign": ("structured_annotations:RefHolder", ("--input-model-ref-strategy", "reuse-foreign")),
    "issue-pydantic-dataclass": ("structured_annotations:RefHolder", ("--output-model-type", "pydantic_v2.dataclass")),
    "issue-dataclass": ("structured_annotations:RefHolder", ("--output-model-type", "dataclasses.dataclass")),
    "issue-typeddict": ("structured_annotations:RefHolder", ("--output-model-type", "typing.TypedDict")),
    "issue-msgspec": ("structured_annotations:RefHolder", ("--output-model-type", "msgspec.Struct")),
    "container-shapes": ("structured_annotations:ContainerShapes", ()),
    "mutual-recursion": ("structured_annotations:MutualRoot", ()),
    "mutual-recursion-reuse-all": ("structured_annotations:MutualRoot", _REUSE_ALL),
    "two-modules": ("collision_b:HolderB", ()),
    "two-modules-exact-imports": ("collision_b:HolderB", ("--use-exact-imports",)),
    "two-modules-reuse-model": ("collision_b:HolderB", ("--reuse-model",)),
    "two-modules-reuse-all": ("collision_b:HolderB", _REUSE_ALL),
}


@pytest.mark.parametrize("case", VALUE_DEFINITION_CASES)
def test_input_model_value_definition_with_ref(case: str, tmp_path: Path) -> None:
    """A class whose core schema has a ``ref`` and no JSON Schema is imported, not written as an empty class (#7602).

    Pydantic writes such a schema (an instance check, a plain validator, a type alias of one) as a definition that the
    output wrote as a class no instance of the class validates. Each reference now reads as the same schema without a
    ``ref``, so the field takes the class it is annotated with, in a union, a container, a held class and each output
    type, whatever order the definitions referring to it are written in (models that refer to each other, in one
    module or two that each have a class of the name). A definition holding the class in a list (``ListRef``) and a
    referenced schema Pydantic writes stay definitions. In a container, each item and value of a class with no JSON
    Schema takes its class, with or without a ``ref`` (#7828).
    """
    model, extra_args = VALUE_DEFINITION_CASES[case]
    run_input_model_and_assert(tmp_path / "output.py", f"{INPUT_MODEL_FIXTURES}.{model}", *_NO_TS_BUILTIN, *extra_args)


@pytest.mark.parametrize(
    ("source", "valid", "invalid"),
    [
        pytest.param(
            wire_types.ByName,
            {"cb": str, "plain_cb": str},
            {"cb": "x", "plain_cb": str},
            id="by-name",
        ),
        pytest.param(
            wire_types.ArbitraryClass,
            {"p": wire_types.SchemalessClass()},
            {"p": {}},
            id="arbitrary-class",
        ),
        pytest.param(
            structured_annotations.RefHolder,
            {"a": structured_annotations.Arbitrary(), "b": structured_annotations.NoRef()},
            {"a": {}},
            id="issue",
        ),
        pytest.param(structured_annotations.Twice, {"a1": structured_annotations.Arbitrary()}, {"u": {}}, id="twice"),
        pytest.param(
            structured_annotations.RefContainers,
            {"la": [structured_annotations.Arbitrary()], "da": {"k": structured_annotations.Arbitrary()}},
            {"la": [{}], "da": {}},
            id="containers",
        ),
        pytest.param(
            structured_annotations.ListOnly,
            {"things": [structured_annotations.Thing()], "by_key": {"k": structured_annotations.Thing()}},
            {"things": [{}], "by_key": {}},
            id="containers-without-ref",
        ),
        pytest.param(
            structured_annotations.MutualRoot,
            {
                "pong": {"a": structured_annotations.Arbitrary(), "ping": {"a": structured_annotations.Arbitrary()}},
                "ping": {"a": structured_annotations.Arbitrary()},
            },
            {"pong": {"a": {}}, "ping": {"a": {}}},
            id="mutual-recursion",
        ),
        pytest.param(
            collision_b.HolderB,
            {"a": collision_b.Arb(), "holder": {"a": collision_a.Arb()}, "other": collision_a.Arb()},
            {"a": collision_a.Arb()},
            id="two-modules",
        ),
    ],
)
def test_input_model_unserializable_types_validate(
    source: type[BaseModel], valid: dict[str, object], invalid: dict[str, object], tmp_path: Path
) -> None:
    """The model generated where the output used to accept no value of a field validates as its source (#7602, #7706).

    A valid input gives the values the source model gives, the default included; an input the source rejects fails.
    """
    output = tmp_path / "output.py"
    run_input_model_and_assert(output, f"{source.__module__}:{source.__name__}", *_NO_TS_BUILTIN)
    model = source.__name__
    with _generated_model(output, f"_generated_unserializable_{model.lower()}", model) as generated:
        assert generated.model_validate(valid).model_dump() == source.model_validate(valid).model_dump()
        for validated in (generated, source):
            with pytest.raises(ValidationError):
                validated.model_validate(invalid)


@pytest.mark.parametrize("model", ["RootThing", "RootInstanceOf", "HoldsRootThing"])
def test_input_model_root_of_arbitrary_class_holds_its_value(model: str, tmp_path: Path) -> None:
    """Write a root of a class no schema can describe as a root that holds the class, not an empty model (#7581)."""
    output = tmp_path / "output.py"
    run_input_model_and_assert(output, f"{ARBITRARY_CLASSES_MODULE}:{model}", *_NO_TS_BUILTIN)
    thing = Thing()
    holds = model == "HoldsRootThing"
    with _generated_model(output, "_generated_root_arbitrary_class", model) as generated:
        assert generated.model_validate({"a": thing, "b": 1} if holds else thing).model_dump() == (
            {"a": thing, "b": 1} if holds else thing
        )
        with pytest.raises(ValidationError):
            generated.model_validate({"a": {}, "b": 1} if holds else {})


@pytest.mark.parametrize(
    "model", ["Holder", "PydanticDataclassHolder", "DataclassHolder", "TypedDictHolder", "HoldsRootThing"]
)
@pytest.mark.parametrize(
    "output_model_type",
    ["pydantic_v2.BaseModel", "pydantic_v2.dataclass", "dataclasses.dataclass", "typing.TypedDict", "msgspec.Struct"],
)
def test_input_model_arbitrary_class_fields_by_output_type(model: str, output_model_type: str, tmp_path: Path) -> None:
    output = tmp_path / "output.py"
    run_input_model_and_assert(
        output, f"{ARBITRARY_CLASSES_MODULE}:{model}", *_NO_TS_BUILTIN, "--output-model-type", output_model_type
    )
    with _generated_model(output, "_generated_arbitrary_classes", model) as generated:
        assert generated.__name__ == model


def test_input_model_union_callable(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py", "tests.data.python.input_model.pydantic_models:ModelWithUnionCallable"
    )


def test_input_model_custom_generic_type_import(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py", "tests.data.python.input_model.pydantic_models:ModelWithCustomGeneric"
    )


def test_input_model_default_put_dict_import(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py", "tests.data.python.input_model.pydantic_models:ModelWithDefaultPutDict"
    )


@pytest.mark.cli_doc(
    options=["--read-input-model-dataclass-fields-by-alias"],
    option_description="""Read the fields of a Pydantic dataclass by their aliases with --input-model.

`--input-model` gives each field the Python type of its model, such as `deque[int]`, where JSON Schema cannot spell
it. A Pydantic dataclass is read by its annotations, keyed by field name, so a field with an alias takes the type its
JSON Schema spells (`list[int]`) instead. With this option the fields of a Pydantic dataclass are read with their
aliases, as those of a model, so an aliased field keeps its Python type like one without.""",
    cli_args=["--input-model", "mymodule:Outer", "--read-input-model-dataclass-fields-by-alias"],
    input_model="mymodule:Outer",
    golden_output="input_model/read_dataclass_fields_by_alias[option].txt",
    comparison_output="input_model/read_dataclass_fields_by_alias[no-option].txt",
)
@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="released"),
        pytest.param(["--read-input-model-dataclass-fields-by-alias"], id="option"),
        pytest.param(
            ["--read-input-model-dataclass-fields-by-alias", "--no-read-input-model-dataclass-fields-by-alias"],
            id="no-option",
        ),
        pytest.param(["--preset", "standard-py310-20261104"], id="preset"),
    ],
)
def test_input_model_read_dataclass_fields_by_alias(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra_args: list[str]
) -> None:
    """Give an aliased field of a Pydantic dataclass its Python type under the option (#5541).

    Without it ``myItems`` is typed ``list[int]`` and ``other_items`` ``deque[int]``, as in 0.89.0. The input module,
    a Pydantic dataclass whose deque fields JSON Schema cannot spell, one of them under an alias, is written for the
    test, as tests/data/python holds no new modules.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "dataclass_field_aliases.py").write_text(
        "from collections import deque\n\n"
        "from pydantic import BaseModel, Field\n"
        "from pydantic.dataclasses import dataclass\n\n\n"
        "@dataclass\n"
        "class Inner:\n"
        "    my_items: deque[int] = Field(default_factory=deque, alias='myItems')\n"
        "    other_items: deque[int] = Field(default_factory=deque)\n\n\n"
        "class Outer(BaseModel):\n"
        "    inner: Inner\n",
        encoding="utf-8",
    )
    run_input_model_and_assert(tmp_path / "output.py", "dataclass_field_aliases:Outer", *(extra_args or ()))


@pytest.mark.parametrize(
    "extra_args",
    [pytest.param([], id="released"), pytest.param(["--read-input-model-dataclass-fields-by-alias"], id="option")],
)
def test_input_model_dataclass_fields_of_one_alias(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra_args: list[str]
) -> None:
    """Type the property two fields of a Pydantic dataclass share by the last of them, whose schema Pydantic writes.

    The input is the dataclass itself, whose schema marks no owner of a property, so ``shared`` is ``str`` under
    ``--read-input-model-dataclass-fields-by-alias`` as without it, not the ``deque[int]`` of the first field.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "dataclass_fields_of_one_alias.py").write_text(
        "from collections import deque\n\n"
        "from pydantic import Field\n"
        "from pydantic.dataclasses import dataclass\n\n\n"
        "@dataclass\n"
        "class Shared:\n"
        "    first: deque[int] = Field(alias='shared')\n"
        "    last: str = Field(alias='shared')\n",
        encoding="utf-8",
    )
    run_input_model_and_assert(tmp_path / "output.py", "dataclass_fields_of_one_alias:Shared", *(extra_args or ()))


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="released"),
        pytest.param(["--use-x-python-type-as-written"], id="option"),
        pytest.param(["--preset", "standard-py310-20261106"], id="preset"),
    ],
)
def test_input_model_abstract_containers_as_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra_args: list[str]
) -> None:
    """Write the container classes of a Pydantic model's fields as the model types them under the option (#6138).

    Without it ``MutableSequence`` is written as ``Sequence``, ``MutableSet`` as ``set``, ``AbstractSet`` as
    ``frozenset`` and ``MutableMapping`` as ``Mapping``, as in 0.90.0. With it each keeps its class around the schema's
    items: ``Pet`` stays the generated model, with no import of the input module, and the nicknames keep their length.
    The input module is written for the test, as tests/data/python holds no new modules.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "abstract_containers.py").write_text(
        "from collections.abc import MutableMapping, MutableSequence, MutableSet, Sequence\n"
        "from typing import AbstractSet, Annotated\n\n"
        "from pydantic import BaseModel, Field\n\n\n"
        "class Pet(BaseModel):\n"
        "    name: str\n\n\n"
        "class Owner(BaseModel):\n"
        "    pets: MutableSequence[Pet]\n"
        "    nicknames: MutableSequence[Annotated[str, Field(max_length=3)]]\n"
        "    ids: MutableSet[int]\n"
        "    frozen_ids: AbstractSet[int]\n"
        "    by_name: MutableMapping[str, Pet]\n"
        "    scores: Sequence[int]\n",
        encoding="utf-8",
    )
    run_input_model_and_assert(tmp_path / "output.py", "abstract_containers:Owner", *_NO_TS_BUILTIN, *extra_args)


def test_input_model_collection_classes_beside_the_preserved_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "collection_classes.py").write_text(
        "from collections import UserDict\n"
        "from typing import Deque\n\n"
        "from pydantic import BaseModel, ConfigDict\n\n\n"
        "class Owner(BaseModel):\n"
        "    model_config = ConfigDict(arbitrary_types_allowed=True)\n\n"
        "    nicknames: UserDict[str, int]\n"
        "    queue: Deque\n",
        encoding="utf-8",
    )
    run_input_model_and_assert(tmp_path / "output.py", "collection_classes:Owner", *_NO_TS_BUILTIN)


@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="released"),
        pytest.param(["--use-x-python-type-as-written"], id="option"),
    ],
)
def test_input_model_variadic_tuple_as_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra_args: list[str]
) -> None:
    """Write a variadic tuple field of a Pydantic model as a tuple under the option (#6458).

    Without it the field is a list, as in 0.90.0; a fixed-length tuple is a tuple either way, as its schema keeps the
    item types by position.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "variadic_tuples.py").write_text(
        "from typing import Annotated\n\n"
        "from pydantic import BaseModel, Field\n\n\n"
        "class Owner(BaseModel):\n"
        "    point: tuple[int, ...]\n"
        "    named: Annotated[tuple[int, ...], Field(min_length=1)]\n"
        "    pair: tuple[int, str]\n"
        "    maybe: tuple[str, ...] | None = None\n",
        encoding="utf-8",
    )
    run_input_model_and_assert(tmp_path / "output.py", "variadic_tuples:Owner", *_NO_TS_BUILTIN, *extra_args)


@pytest.mark.cli_doc(
    options=["--reuse-every-reached-input-model-type"],
    option_description="""Reach the types to reuse through every model kind and write no copy of an imported type.

With `--input-model-ref-strategy reuse-all` or `reuse-foreign` the types an input model reaches are imported from its
module instead of generated. Reuse follows the fields of Pydantic models only, so a type reached through a dataclass
field is still generated: `Color`, which only the dataclass `Box` uses, is written although `Box` is imported
(reuse-all), or written beside the imported `Size` (reuse-foreign). A field whose Python type the output keeps, such as
`Mapping[str, Item]`, imports `Item`, and a copy of `Item` (`ItemModel`) is written too. With this option reuse follows
the fields of dataclasses, TypedDicts and msgspec Structs too, and a type that the Python type of a field imports is
reused instead of copied, so references to it name the import.""",
    cli_args=[
        "--input-model",
        "mymodule:Order",
        "--input-model-ref-strategy",
        "reuse-foreign",
        "--reuse-every-reached-input-model-type",
    ],
    input_model="mymodule:Order",
    golden_output="input_model/reuse_every_reached_input_model_type[order-reuse-foreign-option].txt",
    comparison_output="input_model/reuse_every_reached_input_model_type[order-reuse-foreign].txt",
)
@pytest.mark.parametrize(
    ("input_models", "extra_args"),
    [
        pytest.param(["Order"], ["--input-model-ref-strategy", "reuse-all"], id="order-reuse-all"),
        pytest.param(
            ["Order"],
            ["--input-model-ref-strategy", "reuse-all", "--reuse-every-reached-input-model-type"],
            id="order-reuse-all-option",
        ),
        pytest.param(["Order"], ["--input-model-ref-strategy", "reuse-foreign"], id="order-reuse-foreign"),
        pytest.param(
            ["Order"],
            ["--input-model-ref-strategy", "reuse-foreign", "--reuse-every-reached-input-model-type"],
            id="order-reuse-foreign-option",
        ),
        pytest.param(
            ["Order"],
            [
                "--input-model-ref-strategy",
                "reuse-foreign",
                "--reuse-every-reached-input-model-type",
                "--no-reuse-every-reached-input-model-type",
            ],
            id="order-reuse-foreign-no-option",
        ),
        pytest.param(
            ["Order"],
            ["--input-model-ref-strategy", "reuse-foreign", "--preset", "standard-py310-20261106"],
            id="order-reuse-foreign-preset",
        ),
        pytest.param(
            ["Outer"],
            ["--input-model-ref-strategy", "reuse-foreign", "--output-model-type", "typing.TypedDict"],
            id="outer-reuse-foreign",
        ),
        pytest.param(
            ["Outer"],
            [
                "--input-model-ref-strategy",
                "reuse-foreign",
                "--output-model-type",
                "typing.TypedDict",
                "--reuse-every-reached-input-model-type",
            ],
            id="outer-reuse-foreign-option",
        ),
        pytest.param(
            ["Outer", "Plain"],
            ["--input-model-ref-strategy", "reuse-foreign", "--output-model-type", "typing.TypedDict"],
            id="outer-plain-reuse-foreign",
        ),
        pytest.param(
            ["Outer", "Plain"],
            [
                "--input-model-ref-strategy",
                "reuse-foreign",
                "--output-model-type",
                "typing.TypedDict",
                "--reuse-every-reached-input-model-type",
            ],
            id="outer-plain-reuse-foreign-option",
        ),
    ],
)
def test_input_model_reuse_every_reached_input_model_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, input_models: list[str], extra_args: list[str]
) -> None:
    """Reuse the types reached through a dataclass and import a type a field's Python type imports (#5949, #5542).

    Without the option ``Color``, reached only through the dataclass ``Box``, is generated (reuse-all), or generated
    beside the imported ``Size`` (reuse-foreign), and ``Outer`` writes ``ItemModel``, an unused copy of the ``Item`` its
    ``Mapping[str, Item]`` and ``Mapping[str, list[Item]]`` fields import, as in 0.89.0. With it ``Color`` is imported
    or left out, and ``Item`` is imported only, also where ``Plain`` names it by a reference. The input module is
    written for the test, as tests/data/python holds no new modules.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "reached_types.py").write_text(
        "from collections.abc import Mapping\n"
        "from dataclasses import dataclass\n"
        "from enum import Enum\n\n"
        "from pydantic import BaseModel\n\n\n"
        "class Color(Enum):\n"
        "    RED = 'red'\n"
        "    BLUE = 'blue'\n\n\n"
        "class Size(Enum):\n"
        "    S = 's'\n"
        "    L = 'l'\n\n\n"
        "@dataclass\n"
        "class Box:\n"
        "    color: Color\n\n\n"
        "class Order(BaseModel):\n"
        "    box: Box\n"
        "    size: Size\n\n\n"
        "class Item(BaseModel):\n"
        "    name: str\n\n\n"
        "class Outer(BaseModel):\n"
        "    items: Mapping[str, Item] | None = None\n"
        "    groups: Mapping[str, list[Item]] | None = None\n\n\n"
        "class Plain(BaseModel):\n"
        "    item: Item\n",
        encoding="utf-8",
    )
    first, *others = input_models
    run_input_model_and_assert(
        tmp_path / "output.py",
        f"reached_types:{first}",
        *(arg for other in others for arg in ("--input-model", f"reached_types:{other}")),
        *extra_args,
    )


@pytest.mark.parametrize(
    ("input_models", "strategy"),
    [
        pytest.param(["shop:Order"], "reuse-all", id="model-reuse-all"),
        pytest.param(["shop:Order"], "reuse-foreign", id="model-reuse-foreign"),
        pytest.param(["shop:Record"], "reuse-all", id="dataclass-reuse-all"),
        pytest.param(["shop:Record"], "reuse-foreign", id="dataclass-reuse-foreign"),
        pytest.param(["shop:Basket"], "reuse-all", id="nested-class-reuse-all"),
        pytest.param(["shop:Order", "shop:Basket"], "reuse-all", id="two-models-reuse-all"),
        pytest.param(["shop:Child"], "reuse-all", id="inherited-reuse-all"),
        pytest.param(["shop:Override"], "reuse-all", id="overridden-reuse-all"),
        pytest.param(["shop:Override"], "reuse-foreign", id="overridden-reuse-foreign"),
        pytest.param(["shop:Painting"], "reuse-all", id="merged-reuse-all"),
    ],
)
def test_input_model_reuse_same_named_classes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, input_models: list[str], strategy: str
) -> None:
    """Reuse imports the class a definition comes from, not another class of its name the model mentions (#6883).

    ``Order`` holds ``shop.Item`` and ``shop.Status`` and names ``legacy.Item`` and ``legacy.Status`` in ``type[...]``
    fields; ``Basket`` names the nested ``Basket.Legacy.Item``, and the parent ``Base`` of ``Child`` holds
    ``shop.Item`` where ``Child`` names ``legacy.Item``. ``Override`` redeclares the ``legacy.Item`` field of its parent
    ``LegacyBase`` as ``shop.Item``: the two classes get distinct definition names across the schemas of the model and
    its parent, so each field imports its own class. ``Child`` still redeclares the ``item`` of ``Base``, which the
    schema of ``Child`` names apart from ``legacy.Item``, so ``Item`` stays ``shop.Item`` as in 0.100.0. Up to 0.100.0
    the field of a Pydantic model or a dataclass input was typed by the class of that name the fields reach last, which
    rejects every valid value; the definitions of two input models were already read by identity. The ``Color`` of
    ``Painting`` and the ``legacy.Color`` of its ``Frame`` have one schema, which Pydantic merges into one definition,
    so the definition keeps the class of its name. The input modules are written for the test, as tests/data/python
    holds no new modules.
    """
    monkeypatch.chdir(tmp_path)
    (tmp_path / "legacy.py").write_text(
        "from enum import Enum\n\n"
        "from pydantic import BaseModel\n\n\n"
        "class Item(BaseModel):\n"
        "    name: str\n\n\n"
        "class Status(Enum):\n"
        "    OLD = 'old'\n\n\n"
        "class Color(Enum):\n"
        "    RED = 'red'\n",
        encoding="utf-8",
    )
    (tmp_path / "shop.py").write_text(
        "from dataclasses import dataclass\n"
        "from enum import Enum\n\n"
        "from pydantic import BaseModel\n\n"
        "import legacy\n\n\n"
        "class Item(BaseModel):\n"
        "    count: int\n\n\n"
        "class Status(Enum):\n"
        "    NEW = 'new'\n\n\n"
        "class Order(BaseModel):\n"
        "    item: Item\n"
        "    status: Status\n"
        "    legacy_item_type: type[legacy.Item] | None = None\n"
        "    legacy_status_type: type[legacy.Status] | None = None\n\n\n"
        "@dataclass\n"
        "class Record:\n"
        "    item: Item\n"
        "    status: Status\n"
        "    legacy_item_type: type[legacy.Item] | None = None\n\n\n"
        "class Basket(BaseModel):\n"
        "    class Legacy:\n"
        "        class Item(BaseModel):\n"
        "            name: str\n\n"
        "    item: Item\n"
        "    legacy_item_type: type[Legacy.Item] | None = None\n\n\n"
        "class Base(BaseModel):\n"
        "    item: Item\n\n\n"
        "class Child(Base):\n"
        "    legacy_item: legacy.Item\n\n\n"
        "class LegacyBase(BaseModel):\n"
        "    item: legacy.Item\n\n\n"
        "class Override(LegacyBase):\n"
        "    item: Item\n\n\n"
        "class Color(Enum):\n"
        "    RED = 'red'\n\n\n"
        "@dataclass\n"
        "class Frame:\n"
        "    color: legacy.Color\n\n\n"
        "@dataclass\n"
        "class Painting:\n"
        "    color: Color\n"
        "    frame: Frame\n",
        encoding="utf-8",
    )
    first, *others = input_models
    run_input_model_and_assert(
        tmp_path / "output.py",
        first,
        *(arg for other in others for arg in ("--input-model", other)),
        "--input-model-ref-strategy",
        strategy,
        *_NO_TS_BUILTIN,
    )


_IDENTITY_MODULES = {
    "identity_v1": """from enum import Enum
from typing import NamedTuple, Optional

from pydantic import BaseModel, field_validator


class Status(Enum):
    OPEN = "open"


class Item(BaseModel):
    name: str


class Customer(BaseModel):
    name: str


class Order(BaseModel):
    id: int
    customer: Customer
    status: Status

    @field_validator("id")
    @classmethod
    def from_one(cls, value: int) -> int:
        assert value > 0
        return value


class Comment(BaseModel):
    text: str
    parent: Optional["Comment"] = None

    @field_validator("text")
    @classmethod
    def not_empty(cls, value: str) -> str:
        assert value
        return value


class Employee(BaseModel):
    name: str
    team: Optional["Team"] = None


class Team(BaseModel):
    title: str
    members: list[Employee] = []


Employee.model_rebuild()


class Point(NamedTuple):
    x: int
""",
    "identity_vendored": """from pydantic import BaseModel


class Item(BaseModel):
    count: int
""",
    "identity_v2": """from dataclasses import dataclass
from enum import Enum
from typing import NamedTuple, Optional

from pydantic import BaseModel, field_validator
from typing_extensions import TypedDict

import identity_v1
import identity_vendored


class Status(Enum):
    OPEN = "open"
    REFUNDED = "refunded"


class Item(BaseModel):
    count: int


class Customer(BaseModel):
    name: str
    country: Optional[str] = None


class Order(identity_v1.Order):
    customer: Customer
    status: Status

    @field_validator("id")
    @classmethod
    def below_hundred(cls, value: int) -> int:
        assert value < 100
        return value


class Comment(identity_v1.Comment):
    votes: int
    parent: Optional["Comment"] = None

    @field_validator("votes")
    @classmethod
    def not_negative(cls, value: int) -> int:
        assert value >= 0
        return value


class Pinned(identity_v1.Comment):
    parent: Optional["Pinned"] = None


class Employee(identity_v1.Employee):
    team: Optional["Team"] = None
    age: int


class Team(identity_v1.Team):
    members: list[Employee] = []
    lead: str


Employee.model_rebuild()


class Point(NamedTuple):
    x: int
    y: int


class Track(BaseModel):
    item: Item
    start: Point
    end: identity_v1.Point


class Pair(BaseModel):
    item: Item
    other_item: identity_v1.Item


@dataclass
class DataPair:
    item: Item
    other_item: identity_v1.Item


class TypedPair(TypedDict):
    item: Item
    other_item: identity_v1.Item


class Copies(BaseModel):
    item: Item
    other_item: identity_vendored.Item


@dataclass
class DataCopies:
    item: Item
    other_item: identity_vendored.Item
""",
    "identity_v3": """from dataclasses import dataclass

import identity_v2


@dataclass
class Item:
    previous: identity_v2.Item
""",
    "identity_checked": """from dataclasses import dataclass
from typing import Annotated, Any, Optional

from pydantic import AfterValidator, BaseModel, ModelWrapValidatorHandler, field_validator, model_validator
from typing_extensions import TypeAliasType


def from_one(value: Any) -> Any:
    assert value.id > 0
    return value


class After(BaseModel):
    id: int

    checked = model_validator(mode="after")(from_one)


class Wrap(BaseModel):
    id: int

    @model_validator(mode="wrap")
    @classmethod
    def checked(cls, value: Any, handler: ModelWrapValidatorHandler) -> Any:
        return from_one(handler(value))


class AfterAndWrap(After):
    @model_validator(mode="wrap")
    @classmethod
    def around(cls, value: Any, handler: ModelWrapValidatorHandler) -> Any:
        return handler(value)


class Before(BaseModel):
    id: int

    @model_validator(mode="before")
    @classmethod
    def checked(cls, value: dict[str, int]) -> dict[str, int]:
        assert value["id"] > 0
        return value


class Field(BaseModel):
    id: int

    @field_validator("id")
    @classmethod
    def checked(cls, value: int) -> int:
        assert value > 0
        return value


class Tree(BaseModel):
    id: int
    children: list["Tree"] = []

    checked = model_validator(mode="after")(from_one)


class All(BaseModel):
    after: After
    wrap: Wrap
    after_and_wrap: AfterAndWrap
    before: Before
    field: Field
    tree: Tree


Kind = TypeAliasType("Kind", type[Field])
CheckedKind = TypeAliasType("CheckedKind", Annotated[type[Field], AfterValidator(lambda kind: kind)])


class Route(BaseModel):
    kind: Optional[Kind] = None
    checked_kind: Optional[CheckedKind] = None
    example: Field


@dataclass
class DataAll:
    after: After
    wrap: Wrap
    after_and_wrap: AfterAndWrap
    before: Before
    field: Field
    tree: Tree
""",
}
"""Two versions of some models under the same names, a copy of one of them, a class that holds one of its name, and
models with a validator of each kind."""


def _write_identity_modules(directory: Path) -> None:
    for name, text in _IDENTITY_MODULES.items():
        (directory / f"{name}.py").write_text(text, encoding="utf-8")


@pytest.mark.cli_doc(
    options=["--read-input-models-by-identity"],
    option_description="""Tell the classes --input-model reaches apart by the class, not by its name.

Two modules can define classes of one name, as the versions of an API do: `v2.Order` extends `v1.Order` and types its
fields with the `Customer` and `Status` of `v2`. Without this option the classes of `v1` take the place of those of
`v2`, so the output refuses a status that only `v2` knows and drops a field that only `v2.Customer` has. With it
`Order` is the class you asked for, with the types of its own fields, and the one it extends is written as `Order2`.

With `--input-model-ref-strategy reuse-all` or `reuse-foreign`, each class the strategy imports comes from its own
module, instead of a copy of each or one of them for both. That includes classes that only a dataclass or TypedDict
reaches, which are copied without this option or `--reuse-every-reached-input-model-type`. Where the strategy imports
Pydantic models, one that extends a model of its own name is imported too: the output is `class OrderModel(Order)` on
`v2.Order`, which keeps the validators of `v1` and `v2`. `pydantic_v2.dataclass` output cannot extend a model and
writes an alias of `v2.Order`. No copy of it is written. A root that is a `RootModel` is written out, with this option
as without it. With several `--input-model` roots, a model with a `model_validator` of mode `after` or `wrap` is still
copied, as without this option.

Without a reuse strategy, a class that types a field with a class equal to the one of the model it extends can get a
second, equal class (`Item2`). It accepts the same values. A root that holds itself, as `class Section(Base)` with
`parts: list[Section]`, is written as `Section` and a class `Model` that wraps it, as is one that extends no class.

Class names, import names and the values the models accept can change with this option. The `20261225` presets turn it
on.""",
    cli_args=["--input-model", "v2:Order", "--read-input-models-by-identity"],
    input_model="v2:Order",
    golden_output="input_model/read_input_models_by_identity[option].txt",
    comparison_output="input_model/read_input_models_by_identity[released].txt",
)
@pytest.mark.parametrize(
    "extra_args",
    [
        pytest.param([], id="released"),
        pytest.param(["--read-input-models-by-identity"], id="option"),
        pytest.param(["--read-input-models-by-identity", "--no-read-input-models-by-identity"], id="no-option"),
        pytest.param(["--preset", "standard-py310-20261225"], id="preset"),
    ],
)
def test_input_model_read_input_models_by_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extra_args: list[str]
) -> None:
    """Write a class that extends an earlier one of its own name with its own fields under the option (#7403)."""
    monkeypatch.chdir(tmp_path)
    _write_identity_modules(tmp_path)
    run_input_model_and_assert(tmp_path / "output.py", "identity_v2:Order", *extra_args, *_NO_TS_BUILTIN)


def _read_by_identity(
    directory: Path, root: str, outputs: tuple[str, ...], payloads: dict[str, dict[str, object]]
) -> str:
    """Return what a class of the identity modules and each output of it in the directory read from the payloads.

    ``held`` is the first payload with the values the class read from it, instances of the real classes.
    """

    def read(adapter: TypeAdapter[object], value: object) -> object:
        try:
            return adapter.dump_python(adapter.validate_python(value), mode="json")
        except ValidationError:
            return "rejected"

    module_name, class_name = root.split(":")
    with ExitStack() as modules:
        for name in _IDENTITY_MODULES:
            modules.enter_context(_without_sys_module(name))
        source = _generated_model(directory / f"identity_{module_name}.py", f"identity_{module_name}", class_name)
        adapters = {"source": TypeAdapter(modules.enter_context(source))}
        for name in outputs:
            generated = _generated_model(directory / f"{name}.py", f"_generated_by_identity_{name}", "__dict__")
            namespace = modules.enter_context(generated)
            root_names = (f"{class_name}Model", "Model", class_name)
            adapters[name] = TypeAdapter(next(namespace[model] for model in root_names if model in namespace))
        native = adapters["source"].validate_python(next(iter(payloads.values())))
        values = {**payloads, "held": native if isinstance(native, dict) else vars(native)}
        return "".join(
            f"{name}, {kind}: {json.dumps(read(adapter, value))}\n"
            for name, adapter in adapters.items()
            for kind, value in values.items()
        )


_REUSE_FOREIGN = ("--input-model-ref-strategy", "reuse-foreign")
_ORDER = {"id": 1, "customer": {"name": "Ann", "country": "JP"}, "status": "refunded"}
_PAIR = {"item": {"count": 1}, "other_item": {"name": "x"}}
_COPIES = {"item": {"count": 1}, "other_item": {"count": 2}}
_TRACK = {"item": {"count": 1}, "start": [1, 2], "end": [3]}
_DATACLASS = ("--output-model-type", "dataclasses.dataclass")


@pytest.mark.parametrize(
    ("root", "extra_args", "payload"),
    [
        pytest.param("v2:Order", (), _ORDER, id="child"),
        pytest.param("v2:Order", _REUSE_ALL, _ORDER, id="child-reuse-all"),
        pytest.param("v2:Order", _DATACLASS, _ORDER, id="child-dataclass"),
        pytest.param("v2:Pair", _REUSE_ALL, _PAIR, id="model-reuse-all"),
        pytest.param("v2:Pair", _REUSE_FOREIGN, _PAIR, id="model-reuse-foreign"),
        pytest.param("v2:DataPair", _REUSE_ALL, _PAIR, id="dataclass-reuse-all"),
        pytest.param("v2:DataPair", _REUSE_FOREIGN, _PAIR, id="dataclass-reuse-foreign"),
        pytest.param("v2:TypedPair", _REUSE_ALL, _PAIR, id="typeddict-reuse-all"),
        pytest.param("v2:TypedPair", _REUSE_FOREIGN, _PAIR, id="typeddict-reuse-foreign"),
        pytest.param("v2:Copies", (), _COPIES, id="copies"),
        pytest.param("v2:Copies", _REUSE_ALL, _COPIES, id="copies-reuse-all"),
        pytest.param("v2:Copies", _REUSE_FOREIGN, _COPIES, id="copies-reuse-foreign"),
        pytest.param(
            "v2:Copies",
            (*_REUSE_FOREIGN, "--input-model", "identity_v1:Customer"),
            _COPIES,
            id="copies-of-two-roots-reuse-foreign",
        ),
        pytest.param("v2:Copies", (*_REUSE_FOREIGN, *_DATACLASS), _COPIES, id="generated-copies-reuse-foreign"),
        pytest.param("v2:DataCopies", _REUSE_ALL, _COPIES, id="dataclass-copies-reuse-all"),
        pytest.param("v2:DataCopies", _REUSE_FOREIGN, _COPIES, id="dataclass-copies-reuse-foreign"),
        pytest.param("v2:Track", _REUSE_ALL, _TRACK, id="named-tuples-reuse-all"),
        pytest.param("v3:Item", (), {"previous": {"count": 1}}, id="own-name"),
        pytest.param("v3:Item", _REUSE_ALL, {"previous": {"count": 1}}, id="own-name-reuse-all"),
    ],
)
def test_input_model_same_named_classes_by_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, root: str, extra_args: tuple[str, ...], payload: dict[str, object]
) -> None:
    """Keep each class of an input model apart from another class of its name under the option (#7402, #7403).

    A root holds the ``Item`` of two modules (``Pair``), or an ``Item`` and its copy of equal fields in another module
    (``Copies``), and a reuse strategy imports both, but writes one class where the output is of another kind;
    ``v3.Item`` holds the ``Item`` of the version before. Each case writes its output with the option and without it.
    ``runtime`` holds what the source class and each output read (``_read_by_identity``).
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    _write_identity_modules(tmp_path)
    for name, option in (("released", ()), ("option", ("--read-input-models-by-identity",))):
        assert_output(
            _run_input_model(
                input_model=f"identity_{root}",
                output_path=tmp_path / f"{name}.py",
                extra_args=[*extra_args, *option, *_NO_TS_BUILTIN],
            ),
            name=name,
        )
    assert_output(_read_by_identity(tmp_path, root, ("released", "option"), {"payload": payload}), name="runtime")


_BOTH = ("released", "option")
_ORDERS = {
    "payload": _ORDER,
    "refused by v1": {**_ORDER, "id": 0},
    "refused by v2": {**_ORDER, "id": 100},
}
_COMMENTS = {
    "payload": {"text": "a", "votes": 3, "parent": {"text": "b", "votes": 1}},
    "without votes": {"text": "a"},
    "refused by v1": {"text": "", "votes": 3},
    "refused by v2": {"text": "a", "votes": -1},
}
_PINNED = {"payload": {"text": "a", "parent": {"text": "b"}}, "refused by v1": {"text": ""}}
_TEAMS = {
    "payload": {"title": "a", "lead": "b", "members": [{"name": "c", "age": 1, "team": None}]},
    "without lead": {"title": "a"},
}
_VALID = {name: {"id": 1} for name in ("after", "wrap", "after_and_wrap", "before", "field", "tree")}
_CHECKED = {"payload": _VALID, **{f"refused by {name}": {**_VALID, name: {"id": 0}} for name in _VALID}}
_TREES = {
    "payload": {"id": 1, "children": [{"id": 2, "children": []}]},
    "refused": {"id": 0},
    "refused child": {"id": 1, "children": [{"id": 0}]},
}
_ROUTES = {"payload": {"example": {"id": 1}}, "refused": {"example": {"id": "a"}}}
_EMPLOYEES = {
    "payload": {"name": "a", "age": 1, "team": {"title": "b", "lead": "c", "members": []}},
    "without age": {"name": "a"},
}


@pytest.mark.parametrize(
    ("root", "extra_args", "outputs", "payloads"),
    [
        *(
            pytest.param(
                "v2:Order",
                ("--input-model-ref-strategy", strategy, "--output-model-type", output),
                # The released output of a Pydantic dataclass cannot be imported: it extends a model.
                ("option",) if output == "pydantic_v2.dataclass" else _BOTH,
                _ORDERS,
                id=f"order-{strategy}-{output}",
            )
            for strategy, types in (
                ("reuse-all", _OUTPUT_MODEL_TYPES),
                ("reuse-foreign", ("pydantic_v2.BaseModel", "pydantic_v2.dataclass")),
            )
            for output in types
        ),
        *(
            pytest.param(root, extra_args, outputs, payloads, id=f"{name}-{strategy}")
            for name, root, payloads in (
                ("comment", "v2:Comment", _COMMENTS),
                ("team", "v2:Team", _TEAMS),
                ("employee", "v2:Employee", _EMPLOYEES),
            )
            for strategy, extra_args, outputs in (
                # The release stops at the definition that names itself.
                ("no-strategy", (), ("option",)),
                ("reuse-all", _REUSE_ALL, _BOTH),
                ("reuse-foreign", _REUSE_FOREIGN, _BOTH),
            )
        ),
        pytest.param(
            "v2:Comment",
            (*_REUSE_ALL, "--output-model-type", "pydantic_v2.dataclass"),
            ("option",),
            _COMMENTS,
            id="comment-reuse-all-pydantic_v2.dataclass",
        ),
        *(
            pytest.param(f"checked:{root}", extra_args, _BOTH, payloads, id=f"{name}-{strategy}")
            for name, root, payloads in (
                ("validators", "All", _CHECKED),
                ("validators-of-dataclass", "DataAll", _CHECKED),
                ("validated-tree", "Tree", _TREES),
                ("alias-of-a-type", "Route", _ROUTES),
            )
            for strategy, extra_args in (
                ("no-strategy", ()),
                ("reuse-all", _REUSE_ALL),
                ("reuse-foreign", _REUSE_FOREIGN),
            )
        ),
        pytest.param("v2:Pinned", (), _BOTH, _PINNED, id="pinned-no-strategy"),
        pytest.param("v2:Pinned", _REUSE_ALL, ("option",), _PINNED, id="pinned-reuse-all"),
    ],
)
def test_input_model_extended_class_by_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    root: str,
    extra_args: tuple[str, ...],
    outputs: tuple[str, ...],
    payloads: dict[str, dict[str, object]],
) -> None:
    """Write a class that extends an earlier class, of its own name or holding itself, as the class asked for.

    A reuse strategy imports the class itself, so the validators of both versions run; the earlier class takes its
    place in none of the cases. A class is itself also under a model validator, whose schema Pydantic puts around the
    schema of the class (``validators``, ``validated-tree``): reuse imports it, and it keeps its name without a
    strategy, where no validator is written. An alias of ``type[Field]`` is not ``Field``. ``outputs`` names the
    outputs the case writes: with the option and, where the module can be generated and imported without it,
    ``released``. ``runtime`` holds what the source class and each output read (``_read_by_identity``).
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    _write_identity_modules(tmp_path)
    for name in outputs:
        option = ("--read-input-models-by-identity",) if name == "option" else ()
        assert_output(
            _run_input_model(
                input_model=f"identity_{root}",
                output_path=tmp_path / f"{name}.py",
                extra_args=[*extra_args, *option, *_NO_TS_BUILTIN],
            ),
            name=name,
        )
    assert_output(_read_by_identity(tmp_path, root, outputs, payloads), name="runtime")


def test_input_model_reuse_same_named_discriminator_mapping(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A discriminator mapping names the definition its union branch names after a same-named class is renamed.

    ``Kennel.pet`` is a discriminated union of ``legacy_pets.Cat`` and ``Dog``, and ``Pound`` redeclares it with
    ``pets.Cat``, so reuse names the parent's ``Cat`` definition ``Cat_2``. The mapping of the parent's union names
    ``Cat_2`` as its ``oneOf`` branch does; it named the child's ``Cat`` before. The generated module is the same
    either way, as each variant carries its tag, so the loaded schema is compared.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    (tmp_path / "legacy_pets.py").write_text(
        "from typing import Literal\n\n"
        "from pydantic import BaseModel\n\n\n"
        "class Cat(BaseModel):\n"
        "    kind: Literal['cat']\n"
        "    name: str\n",
        encoding="utf-8",
    )
    (tmp_path / "pets.py").write_text(
        "from typing import Annotated, Literal\n\n"
        "from pydantic import BaseModel, Field\n\n"
        "import legacy_pets\n\n\n"
        "class Cat(BaseModel):\n"
        "    kind: Literal['kitten']\n\n\n"
        "class Dog(BaseModel):\n"
        "    kind: Literal['dog']\n\n\n"
        "class Kennel(BaseModel):\n"
        "    pet: Annotated[legacy_pets.Cat | Dog, Field(discriminator='kind')]\n\n\n"
        "class Pound(Kennel):\n"
        "    pet: Annotated[Cat | Dog, Field(discriminator='kind')]\n",
        encoding="utf-8",
    )
    schema = load_model_schema(["pets:Pound"], InputFileType.JsonSchema, InputModelRefStrategy.ReuseAll)
    assert_output(json.dumps(schema, indent=2))


@pytest.mark.parametrize("schema_form", ["loaded", "json-round-trip"])
def test_input_model_reused_imports_after_json_round_trip(schema_form: str, tmp_path: Path) -> None:
    """Allow arbitrary types for the reused imports only once a JSON round trip leaves them plain (#7871).

    The loader writes the x-python-import of each reused class, whose JSON Schema Pydantic built, so a model holding it
    needs no ``arbitrary_types_allowed`` while the schema is the loader's. After ``json.dumps`` the import is a plain
    one, which names a class the generator does not know, as one a user writes: ``User`` allows arbitrary types.
    """
    schema = load_model_schema(
        ["tests.data.python.input_model.nested_models:User"],
        InputFileType.JsonSchema,
        InputModelRefStrategy.ReuseAll,
        DataModelType.PydanticV2BaseModel,
    )
    run_generate_and_assert(
        json.loads(json.dumps(schema)) if schema_form == "json-round-trip" else schema,
        config=GenerateConfig(
            input_file_type=InputFileType.JsonSchema,
            input_filename="<stdin>",
            output_model_type=DataModelType.PydanticV2BaseModel,
            disable_timestamp=True,
            output=tmp_path / "output.py",
            formatters=[Formatter.BUILTIN],
        ),
    )


# ============================================================================
# --input-model-ref-strategy tests
# ============================================================================


@pytest.mark.cli_doc(
    options=["--input-model-ref-strategy"],
    option_description="""Strategy for referenced types when using --input-model.

The `--input-model-ref-strategy` option determines whether to regenerate or import
referenced types. Use `regenerate-all` (default) to regenerate all types,
`reuse-foreign` to import types from different families (like enums when generating
dataclasses) while regenerating same-family types, or `reuse-all` to import all
referenced types directly.""",
    cli_args=["--input-model-ref-strategy", "reuse-foreign"],
    input_model="mymodule:MyModel",
    expected_stdout="",
)
def test_input_model_ref_strategy_regenerate_all_default(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.nested_models:User",
        "--output-model-type",
        "typing.TypedDict",
    )


def test_input_model_ref_strategy_regenerate_all_explicit(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.nested_models:User",
        "--output-model-type",
        "typing.TypedDict",
        "--input-model-ref-strategy",
        "regenerate-all",
    )


def test_input_model_ref_strategy_reuse_foreign(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.nested_models:User",
        "--output-model-type",
        "typing.TypedDict",
        "--input-model-ref-strategy",
        "reuse-foreign",
    )


def test_input_model_ref_strategy_reuse_foreign_no_regeneration(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.nested_models:User",
        "--output-model-type",
        "typing.TypedDict",
        "--input-model-ref-strategy",
        "reuse-foreign",
    )


def test_input_model_ref_strategy_reuse_all(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.nested_models:User",
        "--output-model-type",
        "typing.TypedDict",
        "--input-model-ref-strategy",
        "reuse-all",
    )


def test_input_model_path_ref_strategy_reuse_all_keeps_stem_imports(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests/data/python/input_model/nested_models.py:User",
        "--output-model-type",
        "typing.TypedDict",
        "--input-model-ref-strategy",
        "reuse-all",
    )


def test_input_model_ref_strategy_reuse_all_no_regeneration(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.nested_models:User",
        "--output-model-type",
        "typing.TypedDict",
        "--input-model-ref-strategy",
        "reuse-all",
    )


def test_input_model_ref_strategy_without_input_model(tmp_path: Path) -> None:
    schema_file = tmp_path / "schema.json"
    schema_file.write_text('{"type": "object", "properties": {"name": {"type": "string"}}}')

    args = [
        "--input",
        str(schema_file),
        "--output",
        str(tmp_path / "output.py"),
        "--input-model-ref-strategy",
        "reuse-all",
    ]
    run_main_with_args(
        args,
        use_parsed_source_cache=False,
        use_builtin_default_formatter=False,
        isolate_model_template_cache=True,
    )


def test_input_model_ref_strategy_no_nested_types(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.pydantic_models:User",
        "--output-model-type",
        "dataclasses.dataclass",
        "--input-model-ref-strategy",
        "reuse-all",
    )


def test_input_model_ref_strategy_dataclass_reuse_foreign(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.dataclass_nested:Task",
        "--output-model-type",
        "typing.TypedDict",
        "--input-model-ref-strategy",
        "reuse-foreign",
    )


def test_input_model_ref_strategy_typeddict_reuse_all(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.typeddict_nested:Member",
        "--output-model-type",
        "dataclasses.dataclass",
        "--input-model-ref-strategy",
        "reuse-all",
    )


def test_input_model_ref_strategy_typeddict_reuse_foreign(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.typeddict_nested:Member",
        "--output-model-type",
        "dataclasses.dataclass",
        "--input-model-ref-strategy",
        "reuse-foreign",
    )


def test_input_model_ref_strategy_reuse_foreign_same_family_typeddict(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.mixed_nested:ModelWithTypedDict",
        "--output-model-type",
        "typing.TypedDict",
        "--input-model-ref-strategy",
        "reuse-foreign",
    )


def test_input_model_ref_strategy_reuse_foreign_different_family_regenerate(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.mixed_nested:ModelWithPydantic",
        "--output-model-type",
        "typing.TypedDict",
        "--input-model-ref-strategy",
        "reuse-foreign",
    )


def test_input_model_ref_strategy_reuse_foreign_same_family_dataclass(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.mixed_nested:ModelWithDataclass",
        "--output-model-type",
        "dataclasses.dataclass",
        "--input-model-ref-strategy",
        "reuse-foreign",
    )


def test_input_model_ref_strategy_reuse_foreign_mixed_types(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.mixed_nested:ModelWithMixed",
        "--output-model-type",
        "typing.TypedDict",
        "--input-model-ref-strategy",
        "reuse-foreign",
    )


def test_input_model_ref_strategy_reuse_foreign_pydantic_output(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.mixed_nested:ModelWithPydantic",
        *_PYDANTIC_V2,
        "--input-model-ref-strategy",
        "reuse-foreign",
    )


def test_input_model_ref_strategy_reuse_foreign_msgspec_output(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.mixed_nested:ModelWithPydantic",
        "--output-model-type",
        "msgspec.Struct",
        "--input-model-ref-strategy",
        "reuse-foreign",
    )


def test_input_model_ref_strategy_reuse_foreign_msgspec_struct_field(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.mixed_nested:ModelWithStruct",
        "--output-model-type",
        "msgspec.Struct",
        "--input-model-ref-strategy",
        "reuse-foreign",
    )


def test_input_model_dataclass_field_named_model_fields(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py", "tests.data.python.input_model.mixed_nested:ModelWithExportOptions"
    )


def test_input_model_config_class(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "datamodel_code_generator.config:GenerateConfig",
        "--output-model-type",
        "typing.TypedDict",
    )


# ============================================================================
# Inheritance support tests (single and multiple --input-model)
# ============================================================================


def run_multiple_input_models_and_assert(
    *,
    input_models: Sequence[str],
    output_path: Path,
    extra_args: Sequence[str] | None = None,
) -> None:
    """Run main with multiple --input-model and assert results."""
    __tracebackhide__ = True
    with freeze_time(TIMESTAMP):
        run_main_with_args(
            _input_model_args(input_models, output_path=output_path, extra_args=extra_args),
            use_parsed_source_cache=False,
            use_builtin_default_formatter=False,
            isolate_model_template_cache=True,
        )
    assert_output(output_path.read_text(encoding="utf-8"))


def run_multiple_input_models_error_and_assert(
    *,
    input_models: Sequence[str],
    extra_args: Sequence[str] | None = None,
    capsys: pytest.CaptureFixture[str],
    expected_stderr_contains: str,
) -> None:
    """Run main with multiple --input-model expecting error and assert stderr."""
    __tracebackhide__ = True
    run_main_with_args(
        _input_model_args(input_models, extra_args=extra_args),
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=expected_stderr_contains,
        use_parsed_source_cache=False,
        use_builtin_default_formatter=False,
        isolate_model_template_cache=True,
    )


def test_input_model_single_with_inheritance(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.inheritance_models:ChildA",
        "--output-model-type",
        "typing.TypedDict",
    )


def test_input_model_single_multi_level_inheritance(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.inheritance_models:GrandChild",
        "--output-model-type",
        "typing.TypedDict",
    )


def test_input_model_single_no_inheritance(tmp_path: Path) -> None:
    run_input_model_and_assert(
        tmp_path / "output.py",
        "tests.data.python.input_model.inheritance_models:NoInheritance",
        "--output-model-type",
        "typing.TypedDict",
    )


def test_input_model_multiple_forked_inheritance(tmp_path: Path) -> None:
    run_multiple_input_models_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "tests.data.python.input_model.inheritance_models:ChildB",
        ],
        output_path=tmp_path / "output.py",
        extra_args=["--output-model-type", "typing.TypedDict"],
    )


def test_input_model_multiple_mixed_inheritance(tmp_path: Path) -> None:
    run_multiple_input_models_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "tests.data.python.input_model.inheritance_models:GrandChild",
        ],
        output_path=tmp_path / "output.py",
        extra_args=["--output-model-type", "typing.TypedDict"],
    )


def test_input_model_multiple_with_pydantic_output(tmp_path: Path) -> None:
    run_multiple_input_models_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "tests.data.python.input_model.inheritance_models:ChildB",
        ],
        output_path=tmp_path / "output.py",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )


def test_input_model_multiple_with_dataclass_output(tmp_path: Path) -> None:
    run_multiple_input_models_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "tests.data.python.input_model.inheritance_models:ChildB",
        ],
        output_path=tmp_path / "output.py",
        extra_args=["--output-model-type", "dataclasses.dataclass"],
    )


def test_input_model_multiple_non_basemodel_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_multiple_input_models_error_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "tests.data.python.input_model.dict_schemas:USER_SCHEMA",
        ],
        extra_args=["--output", str(tmp_path / "output.py")],
        capsys=capsys,
        expected_stderr_contains="Multiple --input-model only supports Pydantic v2 BaseModel",
    )


def test_input_model_multiple_invalid_format_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_multiple_input_models_error_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "invalid_format_no_colon",
        ],
        capsys=capsys,
        expected_stderr_contains="Invalid --input-model format",
    )


def test_input_model_multiple_file_not_found_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_multiple_input_models_error_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "./nonexistent_file.py:Model",
        ],
        capsys=capsys,
        expected_stderr_contains="File not found",
    )


def test_input_model_multiple_module_not_found_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_multiple_input_models_error_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "nonexistent_module_xyz:Model",
        ],
        capsys=capsys,
        expected_stderr_contains="Cannot find module",
    )


def test_input_model_multiple_attribute_not_found_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_multiple_input_models_error_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "tests.data.python.input_model.inheritance_models:NonexistentModel",
        ],
        capsys=capsys,
        expected_stderr_contains="has no attribute",
    )


def test_input_model_multiple_non_jsonschema_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_multiple_input_models_error_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "tests.data.python.input_model.inheritance_models:ChildB",
        ],
        extra_args=["--input-file-type", "openapi", "--output", str(tmp_path / "output.py")],
        capsys=capsys,
        expected_stderr_contains="--input-file-type must be 'jsonschema'",
    )


def test_input_model_multiple_same_module(tmp_path: Path) -> None:
    run_multiple_input_models_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "tests.data.python.input_model.inheritance_models:ChildB",
            "tests.data.python.input_model.inheritance_models:GrandChild",
        ],
        output_path=tmp_path / "output.py",
        extra_args=["--output-model-type", "typing.TypedDict"],
    )


def test_input_model_multiple_file_path_format(tmp_path: Path) -> None:
    run_multiple_input_models_and_assert(
        input_models=[
            "tests/data/python/input_model/inheritance_models.py:ChildA",
            "tests/data/python/input_model/inheritance_models.py:ChildB",
        ],
        output_path=tmp_path / "output.py",
        extra_args=["--output-model-type", "typing.TypedDict"],
    )


def test_input_model_multiple_file_path_same_basename_forward_refs(tmp_path: Path) -> None:
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first_dir.mkdir()
    second_dir.mkdir()
    first_model_path = first_dir / "models.py"
    second_model_path = second_dir / "models.py"
    first_model_path.write_text(
        "from __future__ import annotations\n\n"
        "from pydantic import BaseModel\n\n"
        "class UserA(BaseModel):\n"
        "    friend: FriendA\n\n"
        "class FriendA(BaseModel):\n"
        "    alpha: str\n",
        encoding="utf-8",
    )
    second_model_path.write_text(
        "from __future__ import annotations\n\n"
        "from pydantic import BaseModel\n\n"
        "class UserB(BaseModel):\n"
        "    friend: FriendB\n\n"
        "class FriendB(BaseModel):\n"
        "    beta: int\n",
        encoding="utf-8",
    )
    module_name = first_model_path.stem
    temporary_module_prefix = "_datamodel_code_generator_input_model_"
    existing_temporary_modules = {
        module_name for module_name in sys.modules if module_name.startswith(temporary_module_prefix)
    }

    with _without_sys_module(module_name):
        run_multiple_input_models_and_assert(
            input_models=[
                f"{first_model_path}:UserA",
                f"{second_model_path}:UserB",
            ],
            output_path=tmp_path / "output.py",
        )

        _assert_sys_module_missing(module_name)
        _assert_sys_modules_with_prefix(temporary_module_prefix, existing_temporary_modules)


def test_input_model_multiple_file_path_format_restores_sys_modules(tmp_path: Path) -> None:
    model_path = tmp_path / "multiple_input_model.py"
    model_path.write_text(
        "from pydantic import BaseModel\n\n"
        "class GrandParent(BaseModel):\n"
        "    grand_field: str\n\n"
        "class Parent(GrandParent):\n"
        "    parent_field: int\n\n"
        "class ChildA(Parent):\n"
        "    child_a_field: float\n\n"
        "class ChildB(Parent):\n"
        "    child_b_field: bool\n",
        encoding="utf-8",
    )
    module_name = model_path.stem

    with _without_sys_module(module_name):
        run_multiple_input_models_and_assert(
            input_models=[
                f"{model_path}:ChildA",
                f"{model_path}:ChildB",
            ],
            output_path=tmp_path / "output.py",
            extra_args=["--output-model-type", "typing.TypedDict"],
        )

        _assert_sys_module_missing(module_name)


def test_input_model_multiple_with_ref_strategy(tmp_path: Path) -> None:
    run_multiple_input_models_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "tests.data.python.input_model.inheritance_models:ChildB",
        ],
        output_path=tmp_path / "output.py",
        extra_args=[
            "--output-model-type",
            "typing.TypedDict",
            "--input-model-ref-strategy",
            "reuse-foreign",
        ],
    )


def test_input_model_multiple_cannot_load_module_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib.util

    test_file = tmp_path / "test_model.py"
    test_file.write_text("from pydantic import BaseModel\nclass Model(BaseModel): pass")

    original_spec_from_file_location = importlib.util.spec_from_file_location

    def mock_spec(*args: object, **kwargs: object) -> None:
        if hasattr(mock_spec, "called"):
            return None
        mock_spec.called = True  # type: ignore[attr-defined]
        return original_spec_from_file_location(*args, **kwargs)

    monkeypatch.setattr(importlib.util, "spec_from_file_location", mock_spec)

    run_multiple_input_models_error_and_assert(
        input_models=[
            "tests/data/python/input_model/inheritance_models.py:ChildA",
            f"{test_file}:Model",
        ],
        extra_args=["--output", str(tmp_path / "output.py")],
        capsys=capsys,
        expected_stderr_contains="Cannot load module",
    )


def test_input_model_multiple_import_error(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import importlib
    import importlib.util

    class FakeSpec:
        name = "fake_module"

    original_find_spec = importlib.util.find_spec
    original_import_module = importlib.import_module
    call_count = 0

    def fake_find_spec(name: str, *args: object, **kwargs: object) -> FakeSpec | None:
        nonlocal call_count
        call_count += 1
        if "nonexistent_import_module" in name:
            return FakeSpec()
        return original_find_spec(name, *args, **kwargs)

    def fake_import_module(name: str, *args: object, **kwargs: object) -> object:
        if "nonexistent_import_module" in name:
            msg = "fake import error"
            raise ImportError(msg)
        return original_import_module(name, *args, **kwargs)

    monkeypatch.setattr(importlib.util, "find_spec", fake_find_spec)
    monkeypatch.setattr(importlib, "import_module", fake_import_module)

    run_multiple_input_models_error_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "nonexistent_import_module:Model",
        ],
        capsys=capsys,
        expected_stderr_contains="Cannot import module",
    )


def test_input_model_empty_child_no_properties(
    tmp_path: Path,
) -> None:
    run_multiple_input_models_and_assert(
        input_models=["tests.data.python.input_model.inheritance_models:EmptyChild"],
        output_path=tmp_path / "output.py",
    )


def test_input_model_optional_only_child_no_required(
    tmp_path: Path,
) -> None:
    run_multiple_input_models_and_assert(
        input_models=["tests.data.python.input_model.inheritance_models:OptionalOnlyChild"],
        output_path=tmp_path / "output.py",
    )


def test_input_model_cwd_already_in_path(
    tmp_path: Path,
) -> None:
    from pathlib import Path as _Path

    cwd = str(_Path.cwd())
    initial_count = sys.path.count(cwd)

    run_multiple_input_models_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "tests.data.python.input_model.inheritance_models:ChildB",
        ],
        output_path=tmp_path / "output.py",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )
    final_count = sys.path.count(cwd)
    assert final_count <= initial_count + 1


def test_input_model_multiple_py_file_without_path_separator(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_content = """
from pydantic import BaseModel

class TempModel(BaseModel):
    value: str
"""
    temp_file = tmp_path / "temp_model.py"
    temp_file.write_text(model_content)

    monkeypatch.chdir(tmp_path)

    run_multiple_input_models_and_assert(
        input_models=[
            "tests.data.python.input_model.inheritance_models:ChildA",
            "temp_model.py:TempModel",
        ],
        output_path=tmp_path / "output.py",
    )


def test_input_model_config_string_coercion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_content = """\
[tool.datamodel-codegen]
input-model = "tests.data.python.input_model.inheritance_models:NoInheritance"
output-model-type = "typing.TypedDict"
"""
    config_file = tmp_path / "pyproject.toml"
    config_file.write_text(config_content)
    monkeypatch.chdir(tmp_path)

    output_path = tmp_path / "output.py"
    with freeze_time(TIMESTAMP):
        run_main_with_args(
            ["--output", str(output_path)],
            use_parsed_source_cache=False,
            use_builtin_default_formatter=False,
            isolate_model_template_cache=True,
        )
    assert_output(output_path.read_text(encoding="utf-8"))


def test_input_model_output_model_type_default() -> None:
    from datamodel_code_generator import InputFileType
    from datamodel_code_generator.input_model import load_model_schema

    schema = load_model_schema(
        ["tests.data.python.input_model.inheritance_models:NoInheritance"],
        InputFileType.JsonSchema,
        None,
        None,
    )
    assert schema.get("title") == "NoInheritance"
    assert "properties" in schema


# ============================================================================
# Unit tests for helper functions (coverage)
# ============================================================================


def test_simple_type_name_none_type() -> None:
    from datamodel_code_generator.input_model import _simple_type_name

    result = _simple_type_name(type(None))
    assert result == "None"


def test_simple_type_name_generic_type() -> None:
    from datamodel_code_generator.input_model import _simple_type_name

    result = _simple_type_name(list[str])
    assert result == "list[str]"


def test_full_type_name_string_annotation() -> None:
    from datamodel_code_generator.input_model import _full_type_name

    result = _full_type_name("SomeType")
    assert result == "SomeType"


def test_full_type_name_forward_ref() -> None:
    from typing import ForwardRef

    from datamodel_code_generator.input_model import _full_type_name

    ref = ForwardRef("MyClass")
    result = _full_type_name(ref)
    assert result == "MyClass"


def test_full_type_name_generic_no_args() -> None:
    from datamodel_code_generator.input_model import _full_type_name

    # Create a GenericAlias with origin=list but args=() - hits line 365
    # list.__class_getitem__(()) creates list[()] which has origin but no args
    generic_with_no_args = list.__class_getitem__(())
    result = _full_type_name(generic_with_no_args)
    assert result == "list"


def test_full_type_name_typing_special() -> None:
    from typing import Any

    from datamodel_code_generator.input_model import _full_type_name

    result = _full_type_name(Any)
    assert result == "Any"


def test_serialize_python_type_full_annotated() -> None:
    from typing import Annotated

    from datamodel_code_generator.input_model import _serialize_python_type_full

    # Annotated with a custom type
    result = _serialize_python_type_full(Annotated[int, "some_metadata"])
    assert result == "int"


def test_serialize_python_type_full_wraps_invalid_runtime_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datamodel_code_generator import input_model as input_model_module

    def raise_invalid_runtime_type(_tp: object, *, full_name: bool = False) -> None:
        del full_name
        msg = "invalid runtime type"
        raise ValueError(msg)

    monkeypatch.setattr(input_model_module, "_runtime_python_type_expr", raise_invalid_runtime_type)

    with pytest.raises(input_model_module.Error, match="invalid runtime type"):
        input_model_module._serialize_python_type_full(object())


def test_full_type_name_builtin_type() -> None:
    from datamodel_code_generator.input_model import _full_type_name

    # int is a builtin type with module='builtins'
    result = _full_type_name(int)
    assert result == "int"


def test_full_type_name_collections_abc_type() -> None:
    from collections.abc import Iterable

    from datamodel_code_generator.input_model import _full_type_name

    # Iterable is from collections.abc
    result = _full_type_name(Iterable)
    assert result == "Iterable"


INPUT_UNION_INPUT_MODULE = "tests.data.python.input_model.union_annotations"


@pytest.mark.parametrize("model_name", CASES)
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("formatter", ["external", "builtin"])
def test_input_model_union_branch_provenance(model_name: str, entrypoint: str, formatter: str, tmp_path: Path) -> None:
    source = f"{INPUT_UNION_INPUT_MODULE}:{model_name}"
    output = tmp_path / "output.py"
    formatters = ["builtin"] if formatter == "builtin" else ["black", "isort"]
    base_class = f"{INPUT_UNION_INPUT_MODULE}.ArbitraryBase" if model_name == "MultipleUnsupported" else None
    extra_args = ["--base-class", base_class] if base_class else []
    if entrypoint == "cli":
        run_input_model_and_assert(output, source, "--disable-timestamp", "--formatters", *formatters, *extra_args)
    else:
        run_generate_and_assert(
            load_model_schema([source], InputFileType.JsonSchema),
            config=GenerateConfig(
                base_class=base_class or "",
                input_file_type=InputFileType.JsonSchema,
                input_filename="<stdin>",
                output_model_type=DataModelType.PydanticV2BaseModel,
                disable_timestamp=True,
                output=output,
                formatters=[Formatter(value) for value in formatters],
            ),
        )
    schema = load_model_schema([source], InputFileType.JsonSchema)
    assert_output(json.dumps(schema, indent=2), name="schema")
    records = {}
    with _generated_model(output, "_generated_union_annotations", model_name) as generated:
        for label in CASES[model_name]:
            payload = {"value": VALUES[label]}
            observations = {}
            for name, model in (("source", getattr(union_annotations, model_name)), ("generated", generated)):
                with assert_inputs_not_mutated(payload):
                    try:
                        result = model.model_validate(payload)
                    except ValidationError:
                        observations[name] = "rejected"
                    else:
                        observations[name] = describe(result.model_dump())
            records[label] = observations
    assert_output(json.dumps(records, indent=2), name="runtime")


@pytest.mark.parametrize("model_name", ["Serializable", "Mixed", "Container", "Nested"])
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("formatter", ["external", "builtin"])
def test_input_model_union_caller_extensions(model_name: str, entrypoint: str, formatter: str, tmp_path: Path) -> None:
    from tests.data.python.input_model import union_extensions

    source = f"tests.data.python.input_model.union_extensions:{model_name}"
    output = tmp_path / "output.py"
    formatters = ["builtin"] if formatter == "builtin" else ["black", "isort"]
    if entrypoint == "cli":
        run_input_model_and_assert(output, source, "--disable-timestamp", "--formatters", *formatters)
    else:
        run_generate_and_assert(
            load_model_schema([source], InputFileType.JsonSchema),
            config=GenerateConfig(
                input_file_type=InputFileType.JsonSchema,
                input_filename="<stdin>",
                disable_timestamp=True,
                output=output,
                formatters=[Formatter(value) for value in formatters],
            ),
        )
    schema = load_model_schema([source], InputFileType.JsonSchema)
    assert_output(json.dumps(schema, indent=2), name="schema")
    if model_name == "Serializable":
        assert_output(json.dumps(union_extensions.Serializable.model_json_schema(), indent=2), name="schema")
    with _generated_model(output, "_generated_union_extensions", model_name) as generated:
        for model in (getattr(union_extensions, model_name), generated):
            observations = []
            for value in (1, "text", int, None, [int]):
                payload = {"value": value}
                with assert_inputs_not_mutated(payload):
                    try:
                        result = model.model_validate(payload)
                    except ValidationError:
                        observations.append("rejected")
                    else:
                        observations.append(describe(result.model_dump()))
            assert_output(json.dumps(observations, indent=2), name="runtime")


INPUT_OVERRIDE_INPUT_MODULE = "tests.data.python.input_model.inherited_overrides"


@pytest.mark.parametrize("model_name", INHERITED_OVERRIDE_CASES)
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_input_model_inherited_overrides(model_name: str, entrypoint: str, tmp_path: Path) -> None:
    source = f"{INPUT_OVERRIDE_INPUT_MODULE}:{model_name}"
    output = tmp_path / "output.py"
    use_builtin = os.environ.get(TEST_DEFAULT_FORMATTER_ENV) == BUILTIN_FORMATTER_VALUE
    formatters = [Formatter.BUILTIN] if use_builtin else [Formatter.ISORT, Formatter.BLACK]
    schema_path = (
        Path(__file__).parent / "data" / "jsonschema" / "input_model_caller_override_extension.json"
        if model_name == "RawSchemaIntersection"
        else None
    )
    extra_args = [
        "--disable-timestamp",
        "--strict-nullable",
        "--generate-schema-validators",
        *(["--intersect-allof-keywords"] if schema_path else []),
        "--formatters",
        *(formatter.value for formatter in formatters),
    ]
    if entrypoint == "cli":
        if schema_path:
            run_main_case(output, schema_path, "jsonschema", extra_args)
        else:
            run_input_model_and_assert(output, source, *(extra_args or ()))
    else:
        schema = (
            json.loads(schema_path.read_text())
            if schema_path
            else load_model_schema([source], InputFileType.JsonSchema)
        )
        with assert_inputs_not_mutated(schema):
            run_generate_and_assert(
                schema,
                config=GenerateConfig(
                    input_file_type=InputFileType.JsonSchema,
                    input_filename=schema_path.name if schema_path else "<stdin>",
                    output_model_type=DataModelType.PydanticV2BaseModel,
                    disable_timestamp=True,
                    strict_nullable=True,
                    generate_schema_validators=True,
                    intersect_allof_keywords=schema_path is not None,
                    formatters=formatters,
                    output=output,
                ),
            )
    schema = (
        json.loads(schema_path.read_text()) if schema_path else load_model_schema([source], InputFileType.JsonSchema)
    )
    assert_output(json.dumps(schema, indent=2), name="schema")
    records = []
    with _generated_model(output, "_generated_inherited_overrides", model_name) as generated:
        records.append({
            "bases": [base.__name__ for base in generated.__bases__],
            "fields": list(generated.model_fields),
        })
        for payload in INHERITED_OVERRIDE_CASES[model_name]:
            observations = {"payload": payload}
            for name, model in (("source", getattr(inherited_overrides, model_name)), ("generated", generated)):
                with assert_inputs_not_mutated(payload):
                    try:
                        result = model.model_validate(payload)
                    except ValidationError as error:
                        observations[name] = {"errors": [item["type"] for item in error.errors()]}
                    else:
                        observations[name] = result.model_dump(mode="json", by_alias=True)
            records.append(observations)
    assert_output(json.dumps(records, indent=2), name="runtime")


def test_input_model_caller_override_extension_without_option(tmp_path: Path) -> None:
    run_main_case(
        tmp_path / "output.py",
        Path(__file__).parent / "data" / "jsonschema" / "input_model_caller_override_extension.json",
        "jsonschema",
        [
            "--disable-timestamp",
            "--strict-nullable",
            "--generate-schema-validators",
            *("--formatters", "builtin"),
        ],
    )


@pytest.mark.parametrize("formatter", ["builtin", "external"])
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("strategy", ["regenerate-all", "reuse-all", "reuse-foreign"])
@pytest.mark.parametrize(
    "case",
    ["nested", "roots", "shared", "plain", "identical", "metadata", "recursive", "generic", "suffixes", "suffix_roots"],
)
def test_input_model_definition_collisions(
    tmp_path: Path,
    entrypoint: str,
    reverse: bool,
    strategy: str,
    case: str,
    formatter: str,
) -> None:
    from datamodel_code_generator import GenerateConfig, InputFileType
    from datamodel_code_generator.enums import InputModelRefStrategy
    from datamodel_code_generator.format import Formatter
    from datamodel_code_generator.input_model import load_model_schema

    collision_case = json.loads((DATA_PATH / "python/input_model/equal_identity.json").read_text())[
        "definition_collisions"
    ][case]
    roots = collision_case["roots"]
    sides = "abc"[: len(roots)]
    paths = [f"tests.data.python.input_model.collision_{side}:{root}" for side, root in zip(sides, roots, strict=True)]
    if reverse:
        paths.reverse()
    settings = Path(__file__).parent / "data/python/input_model/collision_settings"
    (tmp_path / "pyproject.toml").write_text((settings / "pyproject.toml").read_text())
    formatters = ["builtin"] if formatter == "builtin" else ["black", "isort"]
    output = tmp_path / "output.py"
    if entrypoint == "cli":
        run_main_with_args(
            _input_model_args(
                paths,
                output_path=output,
                extra_args=[
                    "--disable-timestamp",
                    "--input-model-ref-strategy",
                    strategy,
                    "--formatters",
                    *formatters,
                ],
            ),
        )
    else:
        config = GenerateConfig(
            input_file_type=InputFileType.JsonSchema,
            disable_timestamp=True,
            input_filename="<stdin>",
            output=output,
            settings_path=tmp_path,
            formatters=[Formatter(value) for value in formatters],
        )
        schema = load_model_schema(paths, InputFileType.JsonSchema, InputModelRefStrategy(strategy))
        run_generate_and_assert(schema, config=config)
    if entrypoint == "cli":
        assert_output(output.read_text())
    payloads = collision_case["payloads"]
    with _generated_model(output, "collision_output", "Model") as generated:
        module = sys.modules[generated.__module__]
        for side, root, payload in zip(sides, roots, payloads, strict=True):
            source_model = getattr(importlib.import_module(f"tests.data.python.input_model.collision_{side}"), root)
            assert source_model.model_validate(payload).model_dump(mode="json", exclude_unset=True) == payload
            result = module.Model.model_validate(payload).root.model_dump(mode="json", exclude_unset=True)
            assert result == payload
        if case == "identical":
            assert (
                module.SameRootA.model_fields["data"].annotation is not module.SameRootB.model_fields["data"].annotation
            )
        elif case == "shared":
            assert module.RootA.model_fields["data"].annotation is module.SharedRoot.model_fields["shared"].annotation


@pytest.mark.parametrize(
    "case", ["Both", "Reversed", "Shared", "Child", "UnionRoot", "RecursiveRoot", "EnumRoot", "AliasRoot"]
)
@pytest.mark.parametrize("multiple", [False, True])
@pytest.mark.parametrize("strategy", ["regenerate-all", "reuse-all"])
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("formatter", ["external", "builtin"])
def test_input_model_equal_schema_identity(
    tmp_path: Path, case: str, multiple: bool, strategy: str, entrypoint: str, formatter: str
) -> None:
    from pydantic import ValidationError

    from datamodel_code_generator import GenerateConfig, InputFileType
    from datamodel_code_generator.enums import InputModelRefStrategy
    from datamodel_code_generator.format import Formatter
    from datamodel_code_generator.input_model import load_model_schema
    from tests.main.conftest import _generated_model

    source = "tests.data.python.input_model.same_schema_roots"
    paths = [f"{source}:{case}", f"{source}:Shared"] if multiple else [f"{source}:{case}"]
    settings = Path(__file__).parent / "data/python/input_model/collision_settings"
    (tmp_path / "pyproject.toml").write_text((settings / "pyproject.toml").read_text())
    output = tmp_path / "model.py"
    formatters = ["builtin"] if formatter == "builtin" else ["black", "isort"]
    if entrypoint == "cli":
        run_main_with_args(
            _input_model_args(
                paths,
                output_path=output,
                extra_args=["--disable-timestamp", "--input-model-ref-strategy", strategy, "--formatters", *formatters],
            )
        )
    else:
        config = GenerateConfig(
            input_file_type=InputFileType.JsonSchema,
            disable_timestamp=True,
            input_filename="<stdin>",
            output=output,
            settings_path=tmp_path,
            formatters=[Formatter(value) for value in formatters],
        )
        run_generate_and_assert(
            load_model_schema(paths, InputFileType.JsonSchema, InputModelRefStrategy(strategy)), config=config
        )
    if entrypoint == "cli":
        assert_output(output.read_text())
    settings = json.loads((DATA_PATH / "python/input_model/equal_identity.json").read_text())
    options = settings[case]
    native = getattr(importlib.import_module(source), case)
    with _generated_model(output, f"generated_equal_identity_{case}", case) as model:
        original = native.model_validate(options["valid"])
        generated = model.model_validate(options["valid"])
        observed = {
            "values": generated.model_dump(mode="json"),
            "identities": {
                name: type(getattr(generated, name)) is type(getattr(original, name)) for name in options["fields"]
            },
        }
        assert_output(json.dumps(observed, indent=2), name="runtime")
        if strategy == "reuse-all" and "invalid" in options:
            for candidate in (native, model):
                with pytest.raises(ValidationError):
                    candidate.model_validate(options["invalid"])


def test_input_model_equal_native_schemas() -> None:
    from pydantic import TypeAdapter

    from tests.data.python.input_model.same_schema_roots import TYPE_PAIRS

    assert_output(
        json.dumps([TypeAdapter(left).json_schema() == TypeAdapter(right).json_schema() for left, right in TYPE_PAIRS])
    )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("formatter", ["external", "builtin"])
@pytest.mark.parametrize(
    "case", ["Plain", "Aliased", "Validation", "Choices", "Paths", "Serialization", "Swapped", "Nested", "Hidden"]
)
def test_input_model_wire_types(tmp_path: Path, entrypoint: str, formatter: str, case: str) -> None:
    from pydantic import ValidationError

    from datamodel_code_generator import GenerateConfig, InputFileType
    from datamodel_code_generator.format import Formatter
    from datamodel_code_generator.input_model import load_model_schema

    paths = [f"tests.data.python.input_model.wire_types:{case}"]
    (tmp_path / "pyproject.toml").write_text(
        (Path(__file__).parent / "data/python/input_model/collision_settings/pyproject.toml").read_text()
    )
    formatters = ["builtin"] if formatter == "builtin" else ["black", "isort"]
    output = tmp_path / "output.py"
    if entrypoint == "cli":
        run_main_with_args(
            _input_model_args(
                paths, output_path=output, extra_args=["--disable-timestamp", "--formatters", *formatters]
            )
        )
    else:
        config = GenerateConfig(
            input_file_type=InputFileType.JsonSchema,
            disable_timestamp=True,
            input_filename="<stdin>",
            output=output,
            settings_path=tmp_path,
            formatters=[Formatter(value) for value in formatters],
        )
        schema = load_model_schema(paths, InputFileType.JsonSchema)
        run_generate_and_assert(schema, config=config)
    if entrypoint == "cli":
        assert_output(output.read_text())
    with _generated_model(output, "wire_types_output", case) as model:
        values_name, callback_name = (
            ("wire_values", "wire_callback")
            if case in {"Aliased", "Validation", "Choices", "Nested"}
            else ("callback", "values")
            if case == "Swapped"
            else ("values", "callback")
        )
        payload = {"first": 1, values_name: 1 if case == "Nested" else [1, 2, 1], callback_name: int, "last": "end"}
        source_payload = dict(payload)
        if case == "Paths":
            source_payload["data"] = {"values": source_payload.pop("values")}
        source_model = getattr(importlib.import_module("tests.data.python.input_model.wire_types"), case)
        source = source_model.model_validate({"item": source_payload} if case == "Nested" else source_payload)
        result = model.model_validate({"item": payload} if case == "Nested" else payload)
        if case == "Nested":
            source, result = source.item, result.item
        assert getattr(result, values_name) == source.values
        assert type(getattr(result, values_name)) is type(source.values)
        if case != "Nested":
            assert source.values == frozenset({1, 2})
        assert getattr(result, callback_name) is source.callback is int
        assert list(type(result).model_fields) == ["first", values_name, callback_name, "last"]
        for invalid in ("not callable", 3):
            payload[callback_name] = invalid
            source_payload[callback_name] = invalid
            with pytest.raises(ValidationError):
                model.model_validate({"item": payload} if case == "Nested" else payload)
            with pytest.raises(ValidationError):
                source_model.model_validate({"item": source_payload} if case == "Nested" else source_payload)


INPUT_WIRE_SOURCE_MODULE = "tests.data.python.input_model.wire_winners"


INPUT_WIRE_CASES = json.loads((DATA_PATH / "python/input_model/wire_winners.json").read_text())


@pytest.mark.parametrize("case", INPUT_WIRE_CASES)
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("formatter", ["external", "builtin"])
def test_input_model_validation_property_winners(tmp_path: Path, case: str, entrypoint: str, formatter: str) -> None:
    options = INPUT_WIRE_CASES[case]
    formatters = ["builtin"] if formatter == "builtin" else ["black", "isort"]
    output = tmp_path / "model.py"
    paths = [f"{INPUT_WIRE_SOURCE_MODULE}:{name}" for name in options.get("models", [case])]
    model_name = options.get("model", case)
    if entrypoint == "cli":
        run_main_with_args(
            _input_model_args(
                paths, output_path=output, extra_args=["--disable-timestamp", "--formatters", *formatters]
            )
        )
    else:
        schema = load_model_schema(paths, InputFileType.JsonSchema)
        if case == "InlinedWins":
            assert_output(json.dumps(schema["examples"]), name="examples")
        assert_output(json.dumps(schema, indent=2), name="schema")
        run_generate_and_assert(
            schema,
            config=GenerateConfig(
                input_file_type=InputFileType.JsonSchema,
                output=output,
                disable_timestamp=True,
                input_filename="<stdin>",
                formatters=[Formatter(value) for value in formatters],
            ),
        )
    if entrypoint == "cli":
        assert_output(output.read_text())
    payload: dict[str, Any] = {"first": 1, "shared": int if options.get("callable") else [1, 1, 2], "last": "end"}
    if case == "PathWins":
        payload["values"] = payload.pop("shared")
        payload["data"] = {"values": [7, 7]}
    elif case in {"Serialization", "PlainData", "PlainTyped"}:
        payload["values"] = payload.pop("shared")
        if case == "Serialization":
            payload["items"] = [3, 3, 4]
    elif case == "Populated":
        payload.update(values=[7, 7], items=[8, 8])
    source_type = getattr(importlib.import_module(INPUT_WIRE_SOURCE_MODULE), model_name)
    native = TypeAdapter(source_type).validate_python({"item": payload} if options.get("nested") else payload)
    with _generated_model(output, f"generated_winner_{case}", model_name) as model:
        generated = model.model_validate({"item": payload} if options.get("nested") else payload)
        if options.get("nested"):
            native, generated = native.item, generated.item
        for instance, fields, order in (
            (native, options["fields"], options["order"]),
            (generated, {name: name for name in options["fields"]}, list(type(generated).model_fields)),
        ):
            values = {}
            for wire_name, attribute_name in fields.items():
                value = instance[attribute_name] if isinstance(instance, dict) else getattr(instance, attribute_name)
                values[wire_name] = {
                    "type": type(value).__name__,
                    "value": value(7) if callable(value) else sorted(value) if isinstance(value, frozenset) else value,
                }
            assert_output(json.dumps({"order": order, "values": values}, indent=2), name="runtime")
        if options.get("reject_noncallable"):
            payload["shared"] = "not callable"
            with pytest.raises(ValidationError):
                TypeAdapter(source_type).validate_python(payload)
            with pytest.raises(ValidationError):
                model.model_validate(payload)


@pytest.mark.parametrize("case", ["UserExtensions", "CollisionExtensions", "ExtensionContainer"])
def test_validation_property_user_extensions(case: str) -> None:
    source_type = getattr(importlib.import_module(INPUT_WIRE_SOURCE_MODULE), case)
    native_schema = TypeAdapter(source_type).json_schema()
    schema = load_model_schema([f"{INPUT_WIRE_SOURCE_MODULE}:{case}"], InputFileType.JsonSchema)
    observed = schema["$defs"]["CollisionExtensions"] if case == "ExtensionContainer" else schema
    expected = native_schema["$defs"]["CollisionExtensions"] if case == "ExtensionContainer" else native_schema
    for candidate in (observed, expected):
        keys = ("x-datamodel-code-generator-field-name", "x-datamodel-code-generator-field-names")
        records = {
            "root": {key: candidate[key] for key in (*keys, "examples")},
            "property": {key: candidate["properties"]["shared"][key] for key in keys},
            "default": candidate["properties"]["metadata"]["default"],
        }
        assert_output(json.dumps(records, indent=2), name="extensions")


@pytest.mark.parametrize("roots", ["ordinary", "before", "after", "nested", "nested_duplicate", "inline_duplicate"])
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("formatter", ["external", "builtin"])
def test_validation_property_owner_scope(tmp_path: Path, roots: str, entrypoint: str, formatter: str) -> None:
    import sys

    module_name = "tests.data.python.input_model.wire_owner_scope"
    names = {
        "ordinary": ["Plain"],
        "before": ["Plain", "Duplicate"],
        "after": ["Duplicate", "Plain"],
        "nested": ["Container", "Plain"],
        "nested_duplicate": ["NestedDuplicate", "Plain"],
        "inline_duplicate": ["InlineDuplicate", "Plain"],
    }[roots]
    paths = [f"{module_name}:{name}" for name in names]
    source_module = importlib.import_module(module_name)
    source_module.owner_calls.clear()

    formatters = ["builtin"] if formatter == "builtin" else ["black", "isort"]
    output = tmp_path / "model.py"
    previous = sys.getprofile()
    sys.setprofile(source_module.record_owner_calls)
    try:
        if entrypoint == "cli":
            run_main_with_args(
                _input_model_args(
                    paths, output_path=output, extra_args=["--disable-timestamp", "--formatters", *formatters]
                )
            )
        else:
            run_generate_and_assert(
                load_model_schema(paths, InputFileType.JsonSchema),
                config=GenerateConfig(
                    input_file_type=InputFileType.JsonSchema,
                    output=output,
                    disable_timestamp=True,
                    input_filename="<stdin>",
                    formatters=[Formatter(value) for value in formatters],
                ),
            )
    finally:
        sys.setprofile(previous)
    if entrypoint == "cli":
        assert_output(output.read_text())
    assert_output(json.dumps(dict(source_module.owner_calls), indent=2), name="counts")
    with _generated_model(output, f"owner_scope_{roots}", names[0]) as generated:
        module = sys.modules[generated.__module__]
        for name in names:
            payload = {"first": 1, "second": 2, "third": 3} if name == "Plain" else {"wire": [1, 1, 2]}
            if name in {"Container", "NestedDuplicate", "InlineDuplicate"}:
                payload = {"item": payload}
            for model in (getattr(source_module, name), getattr(module, name)):
                instance = model.model_validate(payload)
                dumped = json.dumps(instance.model_dump(mode="json", by_alias=True), separators=(",", ":"))
                for expected_name, role in (
                    ("Plain", "plain_runtime"),
                    ("Duplicate", "duplicate_runtime"),
                    ("Container", "container_runtime"),
                    ("NestedDuplicate", "nestedduplicate_runtime"),
                    ("InlineDuplicate", "inlineduplicate_runtime"),
                ):
                    if name == expected_name:
                        assert_output(dumped, name=role)


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("formatter", ["builtin", "external"])
@pytest.mark.parametrize("strategy", ["regenerate-all", "reuse-all", "reuse-foreign"])
@pytest.mark.parametrize("case", ["nested", "direct", "export", "alias", "multiple", "reverse"])
def test_input_model_nested_reuse(tmp_path: Path, entrypoint: str, formatter: str, strategy: str, case: str) -> None:
    from pydantic import ValidationError

    from datamodel_code_generator import DataModelType, GenerateConfig, InputFileType
    from datamodel_code_generator.enums import InputModelRefStrategy
    from datamodel_code_generator.format import Formatter
    from datamodel_code_generator.input_model import load_model_schema

    fixture_dir = Path(__file__).parent / "data/python/input_model"
    record = next(
        item for item in json.loads((fixture_dir / "nested_reuse_cases.json").read_text()) if item["name"] == case
    )
    paths = [f"tests.data.python.input_model.{source}" for source in record["sources"]]
    (tmp_path / "pyproject.toml").write_text((fixture_dir / "collision_settings/pyproject.toml").read_text())
    formatters = ["builtin"] if formatter == "builtin" else ["black", "isort"]
    output = tmp_path / "output.py"
    if entrypoint == "cli":
        run_main_with_args(
            _input_model_args(
                paths,
                output_path=output,
                extra_args=["--disable-timestamp", "--input-model-ref-strategy", strategy, "--formatters", *formatters],
            )
        )
    else:
        config = GenerateConfig(
            input_file_type=InputFileType.JsonSchema,
            disable_timestamp=True,
            input_filename="<stdin>",
            output=output,
            settings_path=tmp_path,
            formatters=[Formatter(value) for value in formatters],
        )
        schema = load_model_schema(
            paths, InputFileType.JsonSchema, InputModelRefStrategy(strategy), DataModelType.PydanticV2BaseModel
        )
        run_generate_and_assert(schema, config=config)
    if entrypoint == "cli":
        assert_output(output.read_text())
    with _generated_model(output, "nested_reuse_output", paths[0].split(":")[1]):
        module = sys.modules["nested_reuse_output"]
        for path, payload in zip(paths, record["payloads"], strict=True):
            module_name, model_name = path.split(":")
            native_model = getattr(importlib.import_module(module_name), model_name)
            native = native_model.model_validate(payload)
            generated_model = getattr(module, model_name)
            generated = generated_model.model_validate(payload)
            assert generated.model_dump(mode="json", exclude_unset=True) == native.model_dump(
                mode="json", exclude_unset=True
            )
            assert list(generated_model.model_fields) == list(native_model.model_fields)
            if len(paths) > 1:
                assert module.Model.model_validate(payload).root.model_dump(
                    mode="json", exclude_unset=True
                ) == native.model_dump(mode="json", exclude_unset=True)
            with pytest.raises(ValidationError):
                generated_model.model_validate({"child": {}})
            with pytest.raises(ValidationError):
                native_model.model_validate({"child": {}})
            if strategy != "regenerate-all":
                assert type(generated.child) is type(native.child)
            if model_name == "NestedRoot" and strategy != "regenerate-all":
                assert type(generated.leaf) is type(native.leaf)
                assert type(generated.kind) is type(native.kind)
                assert type(generated.node.child) is type(native.node.child)
                if strategy == "reuse-all":
                    assert type(generated.record) is type(native.record)


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("formatter", ["builtin", "external"])
def test_input_model_nested_reuse_type_binding(tmp_path: Path, entrypoint: str, formatter: str) -> None:
    from pydantic import ValidationError

    from datamodel_code_generator import GenerateConfig, InputFileType
    from datamodel_code_generator.format import Formatter
    from tests.data.python.input_model.nested_reuse import ContainerRoot, Outer

    fixture = Path(__file__).parent / "data/jsonschema/nested_reuse_type.json"
    output = tmp_path / "output.py"
    (tmp_path / "pyproject.toml").write_text(
        (Path(__file__).parent / "data/python/input_model/collision_settings/pyproject.toml").read_text()
    )
    formatters = ["builtin"] if formatter == "builtin" else ["black", "isort"]
    if entrypoint == "cli":
        run_main_with_args([
            "--input",
            str(fixture),
            "--output",
            str(output),
            "--input-file-type",
            "jsonschema",
            "--disable-timestamp",
            "--formatters",
            *formatters,
        ])
    else:
        run_generate_and_assert(
            fixture,
            config=GenerateConfig(
                input_file_type=InputFileType.JsonSchema,
                output=output,
                disable_timestamp=True,
                settings_path=tmp_path,
                formatters=[Formatter(value) for value in formatters],
            ),
        )
    if entrypoint == "cli":
        assert_output(output.read_text())
    with _generated_model(output, "nested_reuse_type_output", "ContainerRoot") as model:
        payload = {"items": [{"value": 1}]}
        native = ContainerRoot.model_validate(payload)
        generated = model.model_validate(payload)
        assert type(generated.items) is type(native.items)
        assert type(generated.items[0]) is Outer.Inner
        assert generated.model_dump(mode="json", exclude_unset=True) == native.model_dump(
            mode="json", exclude_unset=True
        )
        with pytest.raises(ValidationError):
            model.model_validate({"items": [{"value": "bad"}]})


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("formatter", ["builtin", "external"])
@pytest.mark.parametrize("strategy", ["regenerate-all", "reuse-all", "reuse-foreign"])
@pytest.mark.parametrize(
    "case",
    [
        "Deleted",
        "Scalar",
        "Changed",
        "Descriptor",
        "Live",
        "Lazy",
        "Redirected",
        "Raising",
        "Chained",
        "ModuleRedirected",
        "Proxy",
    ],
)
def test_input_model_dynamic_nested_exports(
    tmp_path: Path, entrypoint: str, formatter: str, strategy: str, case: str
) -> None:
    from pydantic import ValidationError

    from datamodel_code_generator import DataModelType, GenerateConfig, InputFileType
    from datamodel_code_generator.enums import InputModelRefStrategy
    from datamodel_code_generator.format import Formatter
    from datamodel_code_generator.input_model import load_model_schema
    from tests.data.python.input_model import nested_dynamic_exports

    output = tmp_path / "output.py"
    (tmp_path / "pyproject.toml").write_text(
        (Path(__file__).parent / "data/python/input_model/collision_settings/pyproject.toml").read_text()
    )
    paths = [f"tests.data.python.input_model.nested_dynamic_exports:{case}Root"]
    formatters = ["builtin"] if formatter == "builtin" else ["black", "isort"]
    nested_dynamic_exports.calls.clear()
    if entrypoint == "cli":
        run_main_with_args(
            _input_model_args(
                paths,
                output_path=output,
                extra_args=["--disable-timestamp", "--input-model-ref-strategy", strategy, "--formatters", *formatters],
            )
        )
    else:
        config = GenerateConfig(
            input_file_type=InputFileType.JsonSchema,
            disable_timestamp=True,
            input_filename="<stdin>",
            output=output,
            settings_path=tmp_path,
            formatters=[Formatter(value) for value in formatters],
        )
        schema = load_model_schema(
            paths, InputFileType.JsonSchema, InputModelRefStrategy(strategy), DataModelType.PydanticV2BaseModel
        )
        if case == "Deleted":
            assert schema["x-caller-root"] == "kept"
        run_generate_and_assert(schema, config=config)
    assert nested_dynamic_exports.calls == []
    if entrypoint == "cli":
        assert_output(output.read_text())
    with _generated_model(output, "dynamic_nested_output", f"{case}Root") as model:
        native = getattr(nested_dynamic_exports, f"{case}Root")(child={"value": 1})
        generated = model(child={"value": 1})
        assert generated.model_dump() == native.model_dump() == {"child": {"value": 1}}
        assert list(type(generated).model_fields) == ["child"]
        with pytest.raises(ValidationError):
            type(native).model_validate({"child": {"value": "invalid"}})
        with pytest.raises(ValidationError):
            type(generated).model_validate({"child": {"value": "invalid"}})
        if strategy != "regenerate-all":
            assert type(generated.child) is type(native.child) is nested_dynamic_exports.exports[case]
        assert nested_dynamic_exports.calls == (
            ["__path__", case] if strategy != "regenerate-all" and case not in {"Live", "Lazy", "Proxy"} else []
        )


INPUT_GENERIC_FIXTURES = DATA_PATH / "python/input_model"


INPUT_GENERIC_CASES = json.loads((INPUT_GENERIC_FIXTURES / "generic_reuse_cases.json").read_text())


@pytest.mark.parametrize(
    ("record", "strategy", "output_model", "preserved"),
    [
        *(
            pytest.param(record, strategy, output_model, False, id=f"{strategy}-{record['name']}-{output_model}")
            for record in INPUT_GENERIC_CASES
            for strategy in record.get("strategies", ["regenerate-all", "reuse-all", "reuse-foreign"])
            for output_model in record.get("output_models", ["pydantic_v2.BaseModel"])
        ),
        pytest.param(INPUT_GENERIC_CASES[0], "reuse-all", "pydantic_v2.BaseModel", True, id="preserved"),
    ],
)
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("formatter", ["builtin", "external"])
def test_python_generic_reuse(  # noqa: PLR0912, PLR0914
    record: dict, strategy: str, output_model: str, entrypoint: str, formatter: str, tmp_path: Path, *, preserved: bool
) -> None:
    paths = ["tests.data.python.input_model." + source for source in record["sources"]]
    (tmp_path / "pyproject.toml").write_text((INPUT_GENERIC_FIXTURES / "collision_settings/pyproject.toml").read_text())
    formatters = ["builtin"] if formatter == "builtin" else ["black", "isort"]
    varies_with = () if formatter == "builtin" else ("black-before-24",)
    output = tmp_path / "output.py"
    if entrypoint == "cli":
        extra_args = [
            "--disable-timestamp",
            "--output-model-type",
            output_model,
            *([] if preserved else ["--input-model-ref-strategy", strategy]),
            "--formatters",
            *formatters,
        ]
        if preserved:
            run_main_case(
                output,
                DATA_PATH / "jsonschema/generic_reuse_type.json",
                "jsonschema",
                extra_args,
                varies_with=varies_with,
            )
        else:
            run_input_model_and_assert(
                output, paths[0], *_input_model_args(paths[1:]), *extra_args, varies_with=varies_with
            )
    else:
        schema = (
            DATA_PATH / "jsonschema/generic_reuse_type.json"
            if preserved
            else json.loads(
                json.dumps(
                    load_model_schema(
                        paths,
                        InputFileType.JsonSchema,
                        InputModelRefStrategy(strategy),
                        DataModelType(output_model),
                    )
                )
            )
        )
        run_generate_and_assert(
            schema,
            config=GenerateConfig(
                input_file_type=InputFileType.JsonSchema,
                output_model_type=DataModelType(output_model),
                disable_timestamp=True,
                input_filename=None if preserved else "<stdin>",
                output=output,
                settings_path=tmp_path,
                formatters=[Formatter(value) for value in formatters],
            ),
            varies_with=varies_with,
        )
    with _generated_model(output, "generic_output", record["sources"][0].split(":")[1]):  # noqa: PLR1702
        rows = []
        for source, payload, invalid in zip(record["sources"], record["payloads"], record["invalid"], strict=True):
            module_name, name = source.split(":")
            native = getattr(importlib.import_module("tests.data.python.input_model." + module_name), name)
            generated = getattr(sys.modules["generic_output"], name)
            if output_model == "dataclasses.dataclass":
                _model_json_validator(generated)
            native_fields = getattr(native, "model_fields", None)
            native_annotations = (
                {field: info.annotation for field, info in native_fields.items()}
                if native_fields is not None
                else get_type_hints(native)
            )
            generated_annotations = (
                {field: info.annotation for field, info in generated.model_fields.items()}
                if hasattr(generated, "model_fields")
                else get_type_hints(generated)
            )
            row = {
                "name": name,
                "fields": list(generated_annotations),
                "annotations_equal": {
                    field: generated_annotations[field] == annotation
                    for field, annotation in native_annotations.items()
                },
                "type_identity": {
                    field: generated_annotations[field] is annotation
                    for field, annotation in native_annotations.items()
                    if get_origin(annotation) is None and isinstance(annotation, type)
                },
                "results": {},
            }
            leaf_ids = {}
            for label, field_annotations in [
                ("native", native_annotations),
                ("generated", generated_annotations),
            ]:
                leaf_ids[label] = {}
                for field, annotation in field_annotations.items():
                    pending = [annotation]
                    leaves = []
                    while pending:
                        item = pending.pop()
                        if get_origin(item) is None and isinstance(item, type):
                            leaves.append(id(item))
                        else:
                            pending.extend(get_args(item))
                    leaf_ids[label][field] = leaves
            row["type_leaf_identity"] = {
                field: leaves == leaf_ids["generated"][field] for field, leaves in leaf_ids["native"].items()
            }
            for label, model in [("native", native), ("generated", generated)]:
                adapter = TypeAdapter(model)
                try:
                    row["results"][label] = {
                        "valid": adapter.dump_python(adapter.validate_python(payload), mode="json")
                    }
                except ValidationError as error:
                    row["results"][label] = {
                        "valid_error": [(list(item["loc"]), item["type"]) for item in error.errors()]
                    }
                try:
                    adapter.validate_python(invalid)
                except ValidationError as error:
                    row["results"][label]["invalid"] = [(list(item["loc"]), item["type"]) for item in error.errors()]
                else:
                    row["results"][label]["invalid"] = None
                if record.get("extra_invalid"):
                    extra_invalid = []
                    for extra in record["extra_invalid"]:
                        try:
                            adapter.validate_python(extra)
                        except ValidationError as error:  # noqa: PERF203
                            extra_invalid.append([(list(item["loc"]), item["type"]) for item in error.errors()])
                        else:
                            extra_invalid.append(None)
                    row["results"][label]["extra_invalid"] = extra_invalid
            if record.get("instance_fields"):
                native_instance = TypeAdapter(native).validate_python(payload)
                generated_instance = TypeAdapter(generated).validate_python(payload)
                row["instances"] = {}
                for field in record["instance_fields"]:
                    native_value = (
                        native_instance[field] if isinstance(native_instance, dict) else getattr(native_instance, field)
                    )
                    generated_value = getattr(generated_instance, field)
                    row["instances"][field] = {
                        "type_identity": type(generated_value) is type(native_value),
                        "value_identity": generated_value.value is native_value.value,
                    }
            rows.append(row)
    assert_output(json.dumps(rows, indent=2) + "\n", name="runtime")


@pytest.mark.parametrize("case", ["name", "family", "index_type", "index_negative"])
def test_python_native_field_invalid_path(case: str, tmp_path: Path) -> None:
    record = json.loads((DATA_PATH / "payloads/generic_native_fields" / (case + ".json")).read_text())
    with pytest.raises((TypeError, ValueError), match=record["message"]):
        run_generate_and_assert(
            record["schema"],
            config=GenerateConfig(input_file_type=InputFileType.JsonSchema, output=tmp_path / "output.py"),
        )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("formatter", ["builtin", "external"])
@pytest.mark.parametrize("strategy", ["regenerate-all", "reuse-all", "reuse-foreign"])
@pytest.mark.parametrize(
    "case",
    [
        "DataInner",
        "TypedInner",
        "ModelInner",
        "DataRoot",
        "TypedRoot",
        "ModelRoot",
        "DeepRoot",
        "Recursive",
        "SameNames",
    ],
)
def test_nested_family_python_types(tmp_path: Path, entrypoint: str, formatter: str, strategy: str, case: str) -> None:
    from tests.data.python.input_model import nested_family_types

    output = tmp_path / "output.py"
    (tmp_path / "pyproject.toml").write_text(
        (Path(__file__).parent / "data/python/input_model/collision_settings/pyproject.toml").read_text()
    )
    paths = [f"tests.data.python.input_model.nested_family_types:{case}"]
    formatters = ["builtin"] if formatter == "builtin" else ["black", "isort"]
    if entrypoint == "cli":
        run_main_with_args(
            _input_model_args(
                paths,
                output_path=output,
                extra_args=["--disable-timestamp", "--input-model-ref-strategy", strategy, "--formatters", *formatters],
            )
        )
        assert_output(output.read_text())
    else:
        schema = load_model_schema(
            paths, InputFileType.JsonSchema, InputModelRefStrategy(strategy), DataModelType.PydanticV2BaseModel
        )
        run_generate_and_assert(
            schema,
            config=GenerateConfig(
                input_file_type=InputFileType.JsonSchema,
                output=output,
                input_filename="<stdin>",
                disable_timestamp=True,
                settings_path=tmp_path,
                formatters=[Formatter(value) for value in formatters],
            ),
        )
    cases = json.loads((Path(__file__).parent / "data/payloads/nested_family_types.json").read_text())
    fixture = next(item for item in cases if item["name"] == case)
    with _generated_model(output, "nested_family_output", case) as model:
        source_type = getattr(nested_family_types, case)
        native = TypeAdapter(source_type).validate_python(fixture["payload"])
        generated = model.model_validate(fixture["payload"])
        for path in fixture["paths"]:
            original, result = native, generated
            for name in path:
                original = original[name] if isinstance(original, dict) else getattr(original, name)
                result = result[name] if isinstance(result, dict) else getattr(result, name)
            original = original["values"] if isinstance(original, dict) else original.values
            result = result["values"] if isinstance(result, dict) else result.values
            assert type(result) is type(original) is frozenset
            assert result == original
            assert hash(result) == hash(original)
        if case == "DeepRoot":
            for name in ("DataInner", "TypedInner", "ModelInner"):
                result = getattr(sys.modules["nested_family_output"], name).model_validate({"values": [1, 2]})
                assert result.values == frozenset({1, 2})
                assert isinstance(result.values, frozenset)


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize("input_format", ["module", "file"])
@pytest.mark.parametrize(
    "case",
    json.loads((DATA_PATH / "payloads/input_model_roots.json").read_text()),
    ids=lambda case: f"{case['name']}-{case['strategy']}",
)
def test_python_root_model_inputs(
    tmp_path: Path, entrypoint: str, input_format: str, case: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    output_file = tmp_path / "output.py"
    from datamodel_code_generator.format import Formatter

    (output_file.parent / "pyproject.toml").write_bytes(
        (DATA_PATH / "python/validator_formatters/pyproject.toml").read_bytes()
    )
    formatters = [Formatter.BLACK, Formatter.ISORT] if _uses_external_test_default_formatter() else [Formatter.BUILTIN]
    name = case["name"]
    strategy = case["strategy"]
    source = (
        f"tests.data.python.input_model.root_models:{name}"
        if input_format == "module"
        else f"tests/data/python/input_model/root_models.py:{name}"
    )
    if entrypoint == "cli":
        run_main_with_args(
            [
                "--output",
                str(output_file),
                "--input-file-type",
                "jsonschema",
                "--input-model",
                source,
                "--input-model-ref-strategy",
                strategy,
                *_PYDANTIC_V2,
                "--target-python-version",
                "3.10",
                "--custom-file-header",
                "# RootModel input control",
                "--field-constraints",
                "--formatters",
                *(formatter.value for formatter in formatters),
            ],
        )
        assert_output(output_file.read_text(encoding="utf-8"))
    else:
        schema = load_model_schema(
            [source],
            InputFileType.JsonSchema,
            ref_strategy=InputModelRefStrategy(strategy),
            output_model_type=DataModelType.PydanticV2BaseModel,
        )
        run_generate_and_assert(
            schema,
            input_file_type=InputFileType.JsonSchema,
            output_model_type=DataModelType.PydanticV2BaseModel,
            target_python_version=PythonVersion.PY_310,
            field_constraints=True,
            custom_file_header="# RootModel input control",
            formatters=formatters,
            output=output_file,
        )
    if input_format == "file":
        monkeypatch.syspath_prepend(str(DATA_PATH / "python/input_model"))
    native = getattr(importlib.import_module("tests.data.python.input_model.root_models"), name)
    with _generated_model(output_file, "generated_python_root_input", name) as model:
        value = model.model_validate_json(json.dumps(case["valid"]))
        native_value = native.model_validate_json(json.dumps(case["valid"]))
        result = {"dump": value.model_dump(mode="json"), "rejects_invalid": True}
        with pytest.raises(ValidationError):
            model.model_validate_json(json.dumps(case["invalid"]))
        with pytest.raises(ValidationError):
            native.model_validate_json(json.dumps(case["invalid"]))
        if "default" in case:
            result["default"] = model().model_dump(mode="json")
        result["root_model"] = model.__pydantic_root_model__
        if native.__pydantic_root_model__:
            with pytest.raises(ValidationError):
                model.model_validate({})
            with pytest.raises(ValidationError):
                native.model_validate({})
            result["rejects_object"] = True
        assert_output(json.dumps(result, indent=2) + "\n", name="runtime")
        result["dump"] = native_value.model_dump(mode="json")
        result["root_model"] = native.__pydantic_root_model__
        if "default" in case:
            result["default"] = native().model_dump(mode="json")
        assert_output(json.dumps(result, indent=2) + "\n", name="runtime")
