"""General integration tests for main code generation functionality."""

from __future__ import annotations

import ast
import datetime as dt
import importlib.util
import inspect
import json
import os
import re
import shutil
import sys
import tokenize
import warnings
from argparse import BooleanOptionalAction, Namespace
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import StringIO
from pathlib import Path
from threading import Event, Thread
from typing import TYPE_CHECKING, Any, ClassVar, NamedTuple, cast

import black
import pytest
from inline_snapshot import snapshot
from packaging import version
from pydantic import ValidationError

import datamodel_code_generator
from datamodel_code_generator import (
    _COMMENT_ONLY_HEADER_FAST_PATH_LIMIT,
    AllExportsScope,
    CollapseRootModelsNameStrategy,
    CustomFileHeaderMode,
    DanglingRefWarning,
    DataModelType,
    Error,
    FieldTypeCollisionStrategy,
    GeneratedModules,
    HTTPBackend,
    InputFileType,
    SchemaParseError,
    _create_parser_config,
    _create_typed_parser_config,
    _find_future_import_insertion_point,
    _generate_config_values,
    chdir,
    generate,
    load_pyproject_config,
    snooper_to_methods,
)
from datamodel_code_generator.__main__ import (
    Config,
    Exit,
    _create_config,
    _generation_config,
    run_generate_from_config,
)
from datamodel_code_generator.arguments import arg_parser
from datamodel_code_generator.config import GenerateConfig
from datamodel_code_generator.deprecations import DEPRECATIONS, Deprecation
from datamodel_code_generator.format import CodeFormatter, Formatter, PythonVersion
from datamodel_code_generator.json_config import JsonConfigError, load_json_config_field
from datamodel_code_generator.model.pydantic_v2 import UnionMode
from datamodel_code_generator.parser import LiteralType
from datamodel_code_generator.parser.mcp import convert_mcp_tools_to_jsonschema
from datamodel_code_generator.parser.openapi import OpenAPIParser
from tests.capabilities import needs
from tests.checks.areas import CheckFailure
from tests.conftest import (
    CHECK_FACT_FINALITY_ENV,
    CHECK_MODEL_GRAPH_ENV,
    CHECK_MODULE_IMPORTS_ENV,
    CHECK_RENDER_MEMOS_ENV,
    CHECK_RENDER_PLANS_ENV,
    CHECK_SCHEMA_LOCATIONS_ENV,
    CHECK_TEMPLATE_ASSIGNMENTS_ENV,
    HttpxGetMockFactory,
    MockHttpxResponse,
    assert_directory_content,
    assert_generate_wrote_file,
    assert_generated_file_matches_output,
    assert_generated_modules_output,
    assert_httpx_get_kwargs,
    assert_inputs_not_mutated,
    assert_mutable_copy_is_isolated,
    assert_no_uncommented_generated_code,
    assert_output,
    assert_runtime_import_package,
    assert_warnings_contain,
    assert_warnings_do_not_contain,
    freeze_time,
    validate_generated_code,
)
from tests.main.conftest import (
    AVRO_DATA_PATH,
    DATA_PATH,
    DEFAULT_VALUES_DATA_PATH,
    GRAPHQL_DATA_PATH,
    JSON_DATA_PATH,
    JSON_SCHEMA_DATA_PATH,
    OPEN_API_DATA_PATH,
    PROTOBUF_DATA_PATH,
    PYTHON_DATA_PATH,
    TIMESTAMP,
    _generated_package_module,
    _optional_test_parsed_source_cache,
    assert_generated_model_json_validation,
    run_generate_and_assert,
    run_generate_file_and_assert,
    run_main_and_assert,
    run_main_with_args,
    run_main_with_system_exit,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from pytest_mock import MockerFixture

    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser
    from tests.main.conftest import InputFileTypeLiteral

BLACK_VERSION = version.parse(black.__version__)
BLACK_LT_233 = version.parse("23.3.0") > BLACK_VERSION


class _GenerateParseAbort(BaseException):
    """Test-only parse abort that is not an Exception subclass."""


@pytest.mark.allow_direct_assert
def test_collapse_root_models_retry_reraises_second_recursion_error(mocker: MockerFixture) -> None:
    """Retry root-model collapsing exactly once and expose the second recursion error."""
    assert datamodel_code_generator._CollapseRootModelsRecursionError.__module__ == "datamodel_code_generator"
    retry_error = RecursionError("retry parse recursion")

    def raise_collapse_recursion(*_: Any, **__: Any) -> None:
        try:
            raise retry_error
        except RecursionError as exc:
            raise datamodel_code_generator._CollapseRootModelsRecursionError from exc

    parse_with_disposal = mocker.patch(
        "datamodel_code_generator._generation._parse_with_disposal",
        side_effect=raise_collapse_recursion,
    )

    with pytest.raises(RecursionError, match="retry parse recursion") as exc_info:
        generate(
            {"type": "object"},
            input_file_type=InputFileType.JsonSchema,
            collapse_root_models=True,
        )

    assert exc_info.value is retry_error
    assert parse_with_disposal.call_count == 2


@pytest.mark.allow_direct_assert
def test_collapse_root_models_retry_normalizes_sentinel_without_cause(mocker: MockerFixture) -> None:
    """Never expose the private retry sentinel when an abnormal retry loses its cause."""
    initial_error = datamodel_code_generator._CollapseRootModelsRecursionError()
    initial_error.__cause__ = RecursionError("initial parse recursion")
    parse_with_disposal = mocker.patch(
        "datamodel_code_generator._generation._parse_with_disposal",
        side_effect=[initial_error, datamodel_code_generator._CollapseRootModelsRecursionError("retry recursion")],
    )

    with pytest.raises(RecursionError, match="retry recursion") as exc_info:
        generate(
            {"type": "object"},
            input_file_type=InputFileType.JsonSchema,
            collapse_root_models=True,
        )

    assert type(exc_info.value) is RecursionError
    assert parse_with_disposal.call_count == 2


@pytest.mark.abnormal_path("injects a failure no input can cause into the untyped parse of nullable map values")
@pytest.mark.allow_direct_assert("counts the parser disposals that no generated output shows")
def test_failed_untyped_nullable_map_parse_disposes_the_typed_parser(mocker: MockerFixture) -> None:
    """Release the typed parser when parsing the nullable map values again untyped fails."""
    mocker.patch("datamodel_code_generator._generation._parse_again", side_effect=_GenerateParseAbort)
    dispose = mocker.spy(OpenAPIParser, "dispose")

    with pytest.raises(_GenerateParseAbort):
        generate(
            OPEN_API_DATA_PATH / "nullable_map_value_cycle.yaml",
            input_file_type=InputFileType.OpenAPI,
            output_model_type=DataModelType.PydanticV2Dataclass,
            use_typed_nullable_map_values=True,
        )

    assert dispose.call_count == 1


class _InterpreterVersion(NamedTuple):
    major: int
    minor: int
    micro: int
    releaselevel: str
    serial: int


@pytest.mark.abnormal_path("no interpreter newer than every supported target exists to import the package on")
def test_default_target_python_version_follows_the_interpreter(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default to the interpreter's version, or to the newest target on an interpreter newer than every target."""
    model_path = Path(datamodel_code_generator.__file__).parent / "model" / "__init__.py"
    defaults = []
    for interpreter in (_InterpreterVersion(3, 12, 0, "final", 0), _InterpreterVersion(3, 99, 0, "final", 0)):
        spec = importlib.util.spec_from_file_location(
            "datamodel_code_generator.model", model_path, submodule_search_locations=[str(model_path.parent)]
        )
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setattr(sys, "version_info", interpreter)
        spec.loader.exec_module(module)
        defaults.append(f"{interpreter.major}.{interpreter.minor} -> {module.DEFAULT_TARGET_PYTHON_VERSION.value}")
    monkeypatch.undo()

    assert_output("\n".join(defaults) + "\n")


@freeze_time("2019-07-26")
def test_collapse_root_models_retry_preserves_circular_schema_output(mocker: MockerFixture) -> None:
    """Retry a real circular-root schema without changing its generated output."""
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    original_parse = JsonSchemaParser.parse
    fail_initial_parse = True
    initial_error = RecursionError()

    def parse_after_initial_recursion(parser: JsonSchemaParser, *args: Any, **kwargs: Any) -> Any:
        nonlocal fail_initial_parse
        if fail_initial_parse:
            fail_initial_parse = False
            raise datamodel_code_generator._CollapseRootModelsRecursionError from initial_error
        return original_parse(parser, *args, **kwargs)

    mocker.patch.object(JsonSchemaParser, "parse", autospec=True, side_effect=parse_after_initial_recursion)

    result = generate(
        JSON_SCHEMA_DATA_PATH / "collapse_root_models_self_reference.json",
        input_file_type=InputFileType.JsonSchema,
        collapse_root_models=True,
    )

    assert_output(f"{cast('str', result)}\n", suffix=".py")


@pytest.mark.abnormal_path(
    "only inputs whose inlined types nest deeper than the recursion limit reach it (a ring of ~500 root models): "
    "too slow and stack-dependent for a stored-output test"
)
@pytest.mark.parametrize("flag", ["check", "report", "off", "off_every_parse"])
def test_collapse_root_models_recursion_limit_is_a_model_graph_violation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str
) -> None:
    """Retry a collapse that reaches the recursion limit, which the model graph check reports.

    The check (`1`, as the test suite sets it) raises; `report:<path>` appends the violation to the file as a JSON line
    and retries, as the check off (`0`) does. When the retry reaches the limit too, its RecursionError is the error.
    """
    from datamodel_code_generator.parser.base import modules

    collapse = modules.collapse_root_models
    reached_limit = False

    def collapse_past_the_recursion_limit(parser: JsonSchemaParser, *args: Any, **kwargs: Any) -> None:
        nonlocal reached_limit
        if not reached_limit or flag == "off_every_parse":
            reached_limit = True
            message = "collapse recursed too deep"
            raise RecursionError(message)
        collapse(parser, *args, **kwargs)

    monkeypatch.setattr(modules, "collapse_root_models", collapse_past_the_recursion_limit)
    report_path = tmp_path / "checks.jsonl"
    check_values = {"check": "1", "report": f"report:{report_path}", "off": "0", "off_every_parse": "0"}
    monkeypatch.setenv(CHECK_MODEL_GRAPH_ENV, check_values[flag])
    source = JSON_SCHEMA_DATA_PATH / "collapse_root_models_self_reference.json"
    options: dict[str, Any] = {
        "collapse_root_models": True,
        "disable_timestamp": True,
        "formatters": [Formatter.BUILTIN],
    }
    if flag == "check":
        with pytest.raises(
            CheckFailure, match=rf"^{CHECK_MODEL_GRAPH_ENV}: collapsing root models reached the recursion limit"
        ):
            generate(source, input_file_type=InputFileType.JsonSchema, **options)
        return
    if flag == "off_every_parse":
        with pytest.raises(RecursionError, match=r"^collapse recursed too deep$"):
            generate(source, input_file_type=InputFileType.JsonSchema, **options)
        return
    assert_output(cast("str", generate(source, input_file_type=InputFileType.JsonSchema, **options)))
    if flag == "report":
        assert_output(report_path.read_text(encoding="utf-8"), name="report")


def test_parser_collects_empty_model_metadata() -> None:
    """Collect an empty metadata payload when parsing emits no models."""
    from datamodel_code_generator.model_metadata import dump_model_metadata
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    parser = JsonSchemaParser(
        JSON_SCHEMA_DATA_PATH / "const_null.json",
        formatters=[],
        skip_root_model=True,
    )
    try:
        assert_output(
            f"{parser.parse(collect_model_metadata=True, format_=False)!r}\n",
            name="empty_model_metadata_modules",
        )
        assert_output(
            f"{dump_model_metadata(parser.model_metadata)}\n",
            name="empty_model_metadata_map",
        )
    finally:
        parser._dispose()


def test_parser_run_context_preserves_subclass_lifecycle_hooks(tmp_path: Path) -> None:
    """Keep custom parser hooks and output stable under facade-managed run settings."""
    from datamodel_code_generator.parser.base import ParserRunContext
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class RunContextJsonSchemaParser(JsonSchemaParser):
        events: list[str]

        def parse_raw(self) -> None:
            self.events.append(f"parse:{self._source_path_for_diagnostics()}")
            warnings.warn("custom parse warning", stacklevel=1)
            super().parse_raw()

        def _report_parse_diagnostics(self) -> None:
            self.events.append(f"diagnostics:{self._source_path_for_diagnostics()}")
            warnings.warn("custom diagnostic warning", stacklevel=1)
            super()._report_parse_diagnostics()

        def _build_code_formatter(
            self,
            settings_path: Path | None,
            *,
            is_multi_module_output: bool,
        ) -> CodeFormatter:
            formatter_cwd = self.run_context.formatter_cwd
            self.events.append(f"formatter:{formatter_cwd.name if formatter_cwd is not None else None}")
            return super()._build_code_formatter(
                settings_path,
                is_multi_module_output=is_multi_module_output,
            )

        def _dispose(self) -> None:
            self.events.append("dispose")
            super()._dispose()

    input_path = JSON_SCHEMA_DATA_PATH / "person.json"
    formatter_cwd = tmp_path / "formatter-root"
    formatter_cwd.mkdir()
    parser = RunContextJsonSchemaParser(
        input_path,
        base_path=input_path.parent,
        builtin_format_line_length=88,
        formatters=[Formatter.BUILTIN],
        use_standard_collections=True,
        use_union_operator=True,
    )
    parser.events = []
    parser.configure_run_context(
        diagnostic_source_path=Path("diagnostic-person.json"),
        formatter_cwd=formatter_cwd,
        preserve_circular_root_models=True,
        suppress_parse_warnings=True,
    )
    parser.events.append(f"preserve:{parser.run_context.preserve_circular_root_models}")
    with warnings.catch_warnings(record=True) as warning_records:
        warnings.simplefilter("always")
        generated = parser.parse()
    parser.dispose()
    parser.configure_run_context()
    parser.events.append(f"default:{parser.run_context == ParserRunContext()}")

    assert_output(
        "# generated by datamodel-codegen:\n#   filename:  person.json\n\n" + generated,
        name="person",
    )
    assert_output(
        "\n".join(parser.events) + "\n",
        name="parser_run_context_lifecycle",
    )
    assert_warnings_do_not_contain(
        warning_records,
        "custom parse warning",
        "custom diagnostic warning",
    )


def test_parser_never_calls_the_deprecated_imports_cache_hook() -> None:
    """Models keep no imports cache: the parser never calls ``clear_imports_cache``, which subclasses may override."""
    from datamodel_code_generator.model import DataModel, get_data_model_types
    from datamodel_code_generator.model.pydantic_v2 import BaseModel
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class CacheProbeJsonSchemaParser(JsonSchemaParser):
        module_processing_calls: int = 0

        def _process_single_module(self, module_: Any, models: list[Any], *args: Any, **kwargs: Any) -> Any:
            self.module_processing_calls += 1
            return super()._process_single_module(module_, models, *args, **kwargs)

    class CacheAwareBaseModel(BaseModel):
        def clear_imports_cache(self) -> None:
            """Override the deprecated hook; the parser never calls it."""

    class InjectingJsonSchemaParser(JsonSchemaParser):
        def _create_data_model(
            self,
            model_type: type[DataModel] | None = None,
            **kwargs: Any,
        ) -> DataModel:
            model_type = {
                None: CacheAwareBaseModel,
                self.data_model_type: CacheAwareBaseModel,
            }.get(model_type, model_type)
            return super()._create_data_model(model_type, **kwargs)

    model_types = get_data_model_types(
        DataModelType.PydanticV2BaseModel,
        target_python_version=PythonVersion.PY_311,
    )
    input_path = JSON_SCHEMA_DATA_PATH / "field_has_same_name.json"
    parser_options = {
        "base_path": input_path.parent,
        "data_model_root_type": model_types.root_model,
        "data_model_field_type": model_types.field_model,
        "data_type_manager_type": model_types.data_type_manager,
        "dump_resolve_reference_action": model_types.dump_resolve_reference_action,
        "formatters": [Formatter.BUILTIN],
        "target_python_version": PythonVersion.PY_311,
    }
    parser = CacheProbeJsonSchemaParser(input_path, **parser_options)
    assert_output(parser.parse(), name="retention", suffix=".py")
    assert_output(f"{parser.module_processing_calls}\n", name="single_calls")

    input_path = JSON_SCHEMA_DATA_PATH / "unique_items_unhashable_default.json"
    unhashable_default_parser = CacheProbeJsonSchemaParser(
        input_path,
        **{
            **parser_options,
            "collapse_reuse_models": True,
            "reuse_model": True,
            "use_unique_items_as_set": True,
        },
    )
    assert_output(unhashable_default_parser.parse(), name="unhashable", suffix=".py")
    assert_output(f"{unhashable_default_parser.module_processing_calls}\n", name="single_calls")

    input_path = DATA_PATH / "performance" / "large_models.json"
    parser = CacheProbeJsonSchemaParser(
        input_path,
        **{**parser_options, "base_path": input_path.parent},
    )
    large_models = cast(
        "dict[tuple[str, ...], Any]",
        parser.parse(module_split_mode=datamodel_code_generator.ModuleSplitMode.Single),
    )

    assert_output(large_models["model499.py",].body, name="model499", suffix=".py")
    assert_output(f"{type(large_models).__name__}\n{len(large_models)}\nmodel499.py\n", name="manifest")
    assert_output(f"{parser.module_processing_calls}\n", name="large_calls")

    input_path = JSON_SCHEMA_DATA_PATH / "person.json"
    custom_parser = JsonSchemaParser(
        input_path,
        data_model_type=CacheAwareBaseModel,
        **parser_options,
    )
    assert_output(custom_parser.parse(), name="invalidation", suffix=".py")

    injected_parser = InjectingJsonSchemaParser(input_path, **parser_options)
    assert_output(injected_parser.parse(), name="invalidation", suffix=".py")

    input_path = JSON_SCHEMA_DATA_PATH / "unique_items_enum_set.json"
    unique_items_parser = JsonSchemaParser(
        input_path,
        data_model_type=CacheAwareBaseModel,
        **{**parser_options, "use_unique_items_as_set": True},
    )
    assert_output(unique_items_parser.parse(), name="unique_items", suffix=".py")

    alias_input_path = JSON_SCHEMA_DATA_PATH / "alias_import_alias" / "date.schema.json"
    alias_parser = JsonSchemaParser(
        alias_input_path,
        data_model_type=CacheAwareBaseModel,
        **{**parser_options, "base_path": alias_input_path.parent},
    )
    assert_output(alias_parser.parse(), name="alias", suffix=".py")

    generic_input_path = JSON_SCHEMA_DATA_PATH / "extra_fields.json"
    generic_parser = JsonSchemaParser(
        generic_input_path,
        data_model_type=CacheAwareBaseModel,
        extra_fields="forbid",
        use_generic_base_class=True,
        **{**parser_options, "base_path": generic_input_path.parent},
    )
    assert_output(generic_parser.parse(), name="generic_base", suffix=".py")


def test_parser_preserves_cross_module_external_import_cache_hook() -> None:
    """Generate with an external model that overrides the deprecated imports cache hook, which is never called."""
    from datamodel_code_generator.model import DataModel, get_data_model_types
    from datamodel_code_generator.model.msgspec import Struct
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class ProbeStruct(Struct):
        clear_history: ClassVar[list[str]] = []

        def clear_imports_cache(self) -> None:
            """Override the deprecated hook; the parser never calls it."""

    class SelectiveExternalStructParser(JsonSchemaParser):
        def _create_data_model(
            self,
            model_type: type[DataModel] | None = None,
            **kwargs: Any,
        ) -> DataModel:
            reference = kwargs.get("reference")
            if (
                reference is not None
                and reference.name == "Type1"
                and (model_type is None or model_type is self.data_model_type)
            ):
                model_type = ProbeStruct
            return super()._create_data_model(model_type, **kwargs)

    model_types = get_data_model_types(
        DataModelType.MsgspecStruct,
        target_python_version=PythonVersion.PY_311,
    )
    input_path = JSON_SCHEMA_DATA_PATH / "discriminator_with_external_reference"
    parser = SelectiveExternalStructParser(
        input_path,
        base_path=input_path,
        data_model_type=model_types.data_model,
        data_model_root_type=model_types.root_model,
        data_model_field_type=model_types.field_model,
        data_type_manager_type=model_types.data_type_manager,
        dump_resolve_reference_action=model_types.dump_resolve_reference_action,
        formatters=[Formatter.BUILTIN],
        target_python_version=PythonVersion.PY_311,
    )
    modules = cast("dict[tuple[str, ...], Any]", parser.parse())

    assert_generated_modules_output(modules)
    assert_output(
        "\n".join(ProbeStruct.clear_history) + "\n",
        name="custom_import_cache_cross_module_history",
    )
    assert_output(
        "\n".join("/".join(module) for module in modules) + "\n",
        name="custom_import_cache_cross_module_order",
    )


def test_parser_rechecks_external_enum_after_module_materialization() -> None:
    """Generate with an external enum that overrides the deprecated imports cache hook, which is never called."""
    from datamodel_code_generator import ModuleSplitMode
    from datamodel_code_generator.model import get_data_model_types
    from datamodel_code_generator.model.enum import Enum
    from datamodel_code_generator.parser.openapi import OpenAPIParser, OpenAPIScope

    class ProbeEnum(Enum):
        clear_history: ClassVar[list[str]] = []

        def clear_imports_cache(self) -> None:
            """Override the deprecated hook; the parser never calls it."""

    class SelectiveExternalEnumParser(OpenAPIParser):
        def _get_enum_model_class(self, type_: Any, enum_values: list[Any]) -> tuple[type[Enum], Any]:
            _, remaining_type = super()._get_enum_model_class(type_, enum_values)
            return ProbeEnum, remaining_type

    model_types = get_data_model_types(
        DataModelType.PydanticV2BaseModel,
        target_python_version=PythonVersion.PY_311,
    )
    input_path = OPEN_API_DATA_PATH / "nested_enum.json"
    parser = SelectiveExternalEnumParser(
        input_path,
        base_path=input_path.parent,
        data_model_type=model_types.data_model,
        data_model_root_type=model_types.root_model,
        data_model_field_type=model_types.field_model,
        data_type_manager_type=model_types.data_type_manager,
        dump_resolve_reference_action=model_types.dump_resolve_reference_action,
        formatters=[Formatter.BUILTIN],
        openapi_scopes=[OpenAPIScope.Schemas],
        target_python_version=PythonVersion.PY_311,
    )
    modules = cast(
        "dict[tuple[str, ...], Any]",
        parser.parse(module_split_mode=ModuleSplitMode.Single),
    )

    assert_generated_modules_output(modules)
    assert_output(
        "\n".join(ProbeEnum.clear_history) + "\n",
        name="custom_import_cache_inherited_enum_history",
    )
    assert_output(
        "\n".join("/".join(module) for module in modules) + "\n",
        name="custom_import_cache_inherited_enum_order",
    )


CLI_E2E_COVERED_GENERATE_KWARGS = {
    "emit_model_metadata",
    "infer_union_variant_names",
    "model_name_map",
}


def _generate_call_keyword_source(value: ast.expr) -> str:
    return ast.unparse(value)


def _run_generate_from_config_generate_kwargs() -> list[tuple[str, str]]:
    source = inspect.getsource(run_generate_from_config)
    module = ast.parse(source)
    function = module.body[0]
    if not isinstance(function, ast.FunctionDef):  # pragma: no cover
        msg = "run_generate_from_config source did not parse to a function"
        raise TypeError(msg)

    calls = [
        node
        for node in ast.walk(function)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "generate"
    ]
    if len(calls) != 1:  # pragma: no cover
        msg = f"Expected one generate() call, found {len(calls)}"
        raise AssertionError(msg)

    return [
        (keyword.arg, _generate_call_keyword_source(keyword.value))
        for keyword in calls[0].keywords
        if keyword.arg is not None and keyword.arg not in CLI_E2E_COVERED_GENERATE_KWARGS
    ]


def _run_generate_from_config_model_copy_updates() -> list[tuple[str, str]]:
    source = inspect.getsource(_generation_config)
    module = ast.parse(source)
    function = module.body[0]
    if not isinstance(function, ast.FunctionDef):  # pragma: no cover
        msg = "_generation_config source did not parse to a function"
        raise TypeError(msg)

    calls = [
        node
        for node in ast.walk(function)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "model_copy"
    ]
    if len(calls) != 1:  # pragma: no cover
        msg = f"Expected one model_copy() call, found {len(calls)}"
        raise AssertionError(msg)

    update_keyword = next((keyword for keyword in calls[0].keywords if keyword.arg == "update"), None)
    if update_keyword is None or not isinstance(update_keyword.value, ast.Dict):  # pragma: no cover
        msg = "model_copy(update=...) did not use a dict literal"
        raise AssertionError(msg)

    updates: list[tuple[str, str]] = []
    for key, value in zip(update_keyword.value.keys, update_keyword.value.values, strict=True):
        if key is None:
            updates.append(("**", _generate_call_keyword_source(value)))
        elif isinstance(key, ast.Constant) and isinstance(key.value, str):
            updates.append((key.value, _generate_call_keyword_source(value)))
        else:  # pragma: no cover
            msg = f"Unexpected model_copy update key: {ast.unparse(key)}"
            raise TypeError(msg)
    return updates


@pytest.mark.parametrize("flag", ["check", "report", "off"])
def test_model_graph_check_reports_a_copied_reference(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str
) -> None:
    """A custom parser that types a field with a deep copy of its type puts a copy of a Reference beside the original.

    The copy keeps the model key of its original, so the generation store would take both for one model. The check
    (`1`, as the test suite sets it) raises when the store meets the copy; `report:<path>` appends it to the file as one
    JSON line; with the check off (`0`) the copy is generated like its original.
    """
    from copy import deepcopy

    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class CopyingParser(JsonSchemaParser):
        def parse_raw(self) -> None:
            super().parse_raw()
            field = next(field for model in self.results for field in model.fields if field.data_type.reference)
            self.generation_store.replace_field_type(field, deepcopy(field.data_type))

    report_path = tmp_path / "checks.jsonl"
    monkeypatch.setenv(CHECK_MODEL_GRAPH_ENV, {"check": "1", "report": f"report:{report_path}", "off": "0"}[flag])
    parser = CopyingParser(
        JSON_SCHEMA_DATA_PATH / "annotated_forward_reference_required_order.json", formatters=[Formatter.BUILTIN]
    )
    if flag == "check":
        with pytest.raises(CheckFailure, match=rf"^{CHECK_MODEL_GRAPH_ENV}: a copy of the Reference of Child "):
            parser.parse()
        return
    assert_output(cast("str", parser.parse()))
    if flag == "report":
        assert_output(report_path.read_text(encoding="utf-8"), name="report")


@pytest.mark.parametrize(
    ("input_path", "options"),
    [
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "ref_type_has_null.json", {"omit_redundant_reference_null": True}, id="null"
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "numeric_constraint_precision/non_finite_multiple_of.json",
            {},
            id="dropped-multiple-of",
        ),
        pytest.param(OPEN_API_DATA_PATH / "redundant_reference_null.yaml", {}, id="no-default"),
    ],
)
def test_a_deep_copied_type_keeps_what_its_site_recorded(
    monkeypatch: pytest.MonkeyPatch, recwarn: pytest.WarningsRecorder, input_path: Path, options: dict[str, bool]
) -> None:
    """A custom parser that types a field with a deep copy of its type keeps what the site recorded on the type.

    ``--omit-redundant-reference-null`` marks the None of ``nullOnlyRef`` as the one the schema it references admits,
    and a ``multipleOf`` of 1e400 that Pydantic refuses is recorded on its type for the warning of the field; the copy
    carries those records, so the output and the warnings are the ones without the copy. A copied root model that
    declares no default keeps declaring none: up to 0.88.0 the copy of its default marker was written as the default of
    ``Use.name_d`` (``Field(<object object at 0x...>)``).
    """
    from copy import deepcopy

    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class CopyingParser(OpenAPIParser if input_path.is_relative_to(OPEN_API_DATA_PATH) else JsonSchemaParser):
        def parse_raw(self) -> None:
            super().parse_raw()
            for model in self.results:
                for field in model.fields:
                    self.generation_store.replace_field_type(field, deepcopy(field.data_type))

    monkeypatch.setenv(CHECK_MODEL_GRAPH_ENV, "0")
    parser = CopyingParser(input_path, formatters=[Formatter.BUILTIN], **options)
    assert_output(cast("str", parser.parse()))
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(warning.message) for warning in recwarn if warning.category is UserWarning)
        ),
        name="warnings",
    )


def test_a_deep_copied_union_leaves_out_what_its_members_hold(monkeypatch: pytest.MonkeyPatch) -> None:
    """A custom parser that types a field with a deep copy of its union leaves out the keywords its members hold.

    The copy names the root models of the branches by their model keys, so ``--field-constraints`` leaves the
    keywords beside the union out of the field as it does without the copy (#5824).
    """
    from copy import deepcopy

    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class CopyingParser(JsonSchemaParser):
        def parse_raw(self) -> None:
            super().parse_raw()
            for model in self.results:
                for field in model.fields:
                    if field.required:
                        self.generation_store.replace_field_type(field, deepcopy(field.data_type))

    monkeypatch.setenv(CHECK_MODEL_GRAPH_ENV, "0")
    parser = CopyingParser(
        JSON_SCHEMA_DATA_PATH / "field_constraint_sites" / "union_root_keywords.json",
        formatters=[Formatter.BUILTIN],
        field_constraints=True,
    )
    assert_output(cast("str", parser.parse()))


def test_a_deep_copied_type_keeps_the_msgspec_union_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    """A custom parser that types a field with a deep copy of its type keeps the hint of the msgspec union warning.

    The copy names the enums its original names by their model keys, so the warnings about the unions msgspec refuses
    still recommend ``--enum-field-as-literal all``, which writes those enums as Literal values (#5824).
    """
    from copy import deepcopy

    from datamodel_code_generator.model import get_data_model_types

    class CopyingParser(OpenAPIParser):
        def parse_raw(self) -> None:
            super().parse_raw()
            for model in self.results:
                for field in model.fields:
                    self.generation_store.replace_field_type(field, deepcopy(field.data_type))

    monkeypatch.setenv(CHECK_MODEL_GRAPH_ENV, "0")
    model_types = get_data_model_types(DataModelType.MsgspecStruct, PythonVersion.PY_310)
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        CopyingParser(
            OPEN_API_DATA_PATH / "msgspec_enum_unions.yaml",
            formatters=[Formatter.BUILTIN],
            data_model_type=model_types.data_model,
            data_model_root_type=model_types.root_model,
            data_model_field_type=model_types.field_model,
            data_type_manager_type=model_types.data_type_manager,
            dump_resolve_reference_action=model_types.dump_resolve_reference_action,
            reuse_model=True,
        ).parse()
    assert_output("".join(f"{message}\n" for message in dict.fromkeys(str(warning.message) for warning in recorded)))


@pytest.mark.parametrize("flag", ["check", "report", "off"])
def test_model_graph_check_reports_a_written_model_that_the_store_retired(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str
) -> None:
    """A custom parser that retires a model it still writes leaves the written models and the emitted ones apart.

    The check (`1`, as the test suite sets it) raises once the modules are final; `report:<path>` appends it to the
    file as one JSON line; with the check off (`0`) the model is generated as usual.
    """
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class RetiringParser(JsonSchemaParser):
        def parse_raw(self) -> None:
            super().parse_raw()
            self.generation_store.retire_model(next(model for model in self.results if model.class_name == "Model"))

    report_path = tmp_path / "checks.jsonl"
    monkeypatch.setenv(CHECK_MODEL_GRAPH_ENV, {"check": "1", "report": f"report:{report_path}", "off": "0"}[flag])
    parser = RetiringParser(
        JSON_SCHEMA_DATA_PATH / "collapse_root_models_shared_reference.json",
        collapse_root_models=True,
        formatters=[Formatter.BUILTIN],
    )
    if flag == "check":
        with pytest.raises(
            CheckFailure, match=rf"^{CHECK_MODEL_GRAPH_ENV}: the model Model \(.*\) is written but is not an"
        ):
            parser.parse()
        return
    assert_output(cast("str", parser.parse()))
    if flag == "report":
        assert_output(report_path.read_text(encoding="utf-8"), name="report")


@pytest.mark.value_checks
def test_model_graph_check_reports_an_emitted_model_that_is_not_written() -> None:
    """A custom parser that drops a model from its module without retiring it leaves it among the emitted models."""
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class DroppingParser(JsonSchemaParser):
        def _finalize_modules(self, contexts: Any, *args: Any, **kwargs: object) -> None:
            contexts[0].models.pop()
            super()._finalize_modules(contexts, *args, **kwargs)

    parser = DroppingParser(
        JSON_SCHEMA_DATA_PATH / "reuse_model_inline_definitions.json", formatters=[Formatter.BUILTIN]
    )
    with pytest.raises(
        CheckFailure, match=rf"^{CHECK_MODEL_GRAPH_ENV}: the model Model \(.*\) is an emitted model but is not"
    ):
        parser.parse()


def test_process_single_module_override_lists_a_model_for_the_reference_update_action() -> None:
    """A custom parser whose ``_process_single_module`` lists one more model path gives that model the update action.

    The model takes the call as the models on reference cycles do, though it references no model.
    """
    from typing_extensions import override

    from datamodel_code_generator.model import get_data_model_types
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class ListingParser(JsonSchemaParser):
        @override
        def _process_single_module(self, *args: Any) -> Any:
            *_, require_update_action_models, _ = args
            require_update_action_models.append(args[1][0].path)
            return super()._process_single_module(*args)

    model_types = get_data_model_types(DataModelType.PydanticV2BaseModel)
    parser = ListingParser(
        JSON_SCHEMA_DATA_PATH / "person.json",
        data_model_type=model_types.data_model,
        data_model_root_type=model_types.root_model,
        data_model_field_type=model_types.field_model,
        data_type_manager_type=model_types.data_type_manager,
        dump_resolve_reference_action=model_types.dump_resolve_reference_action,
        formatters=[Formatter.BUILTIN],
    )
    assert_output(cast("str", parser.parse(disable_future_imports=True)))


def test_process_single_module_override_gives_module_names_by_path() -> None:
    """A custom parser whose ``_process_single_module`` gives the module's models another module name by path.

    A module name written by path after the parser gave it wins over the one by model key, so a later module imports
    the models from the module it names, which its import plan, made from the modules that write the models, does
    not hold; the import check reports it.
    """
    from typing_extensions import override

    from datamodel_code_generator.parser.openapi import OpenAPIParser

    class RelabelingParser(OpenAPIParser):
        @override
        def _process_single_module(self, *args: Any) -> Any:
            context = super()._process_single_module(*args)
            model_path_to_module_name = args[5]
            for model in args[1]:
                model_path_to_module_name[model.path] = "elsewhere"
            return context

    parser = RelabelingParser(OPEN_API_DATA_PATH / "modular.yaml", formatters=[Formatter.BUILTIN])
    with pytest.raises(CheckFailure, match=f"^{CHECK_MODULE_IMPORTS_ENV}: ") as exc_info:
        parser.parse()
    assert_output(str(exc_info.value))


def test_reference_built_outside_the_resolver_names_the_model_at_its_path() -> None:
    """A custom parser that types a field with a Reference it builds itself, which carries no model key.

    The reference names the model at its path, as references did when models were told apart by path.
    """
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser
    from datamodel_code_generator.reference import Reference
    from datamodel_code_generator.types import DataType

    class KeylessParser(JsonSchemaParser):
        def parse_raw(self) -> None:
            super().parse_raw()
            top, child = self.results
            keyless = Reference(path=top.path, name=top.reference.name)
            self.generation_store.replace_field_type(child.fields[0], DataType(reference=keyless))

    parser = KeylessParser(
        JSON_SCHEMA_DATA_PATH / "annotated_forward_reference_required_order.json", formatters=[Formatter.BUILTIN]
    )
    assert_output(cast("str", parser.parse()))


@pytest.mark.parametrize(
    "output_model_type",
    [DataModelType.PydanticV2BaseModel, DataModelType.PydanticV2Dataclass],
    ids=["model", "dataclass"],
)
@pytest.mark.parametrize("keyless_fields", [None, {"bars"}], ids=["all", "some"])
def test_reference_built_outside_the_resolver_renames_the_model_at_its_path(
    output_model_type: DataModelType, keyless_fields: set[str] | None
) -> None:
    """A custom parser that types fields with a Reference it builds itself, under ``rename-type``.

    A field named like its type hides it. The model at the path of the references is renamed once, and the fields
    that name it by a reference of their own use the new name, as they do for the references the resolver builds.
    The parser types every field this way, or only the fields it names, so that a class holds the model by both
    kinds of reference.
    """
    from datamodel_code_generator.model import get_data_model_types
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser
    from datamodel_code_generator.reference import Reference

    class KeylessParser(JsonSchemaParser):
        def parse_raw(self) -> None:
            super().parse_raw()
            for model in self.results:
                for field in model.fields:
                    if keyless_fields is not None and field.name not in keyless_fields:
                        continue
                    for data_type in field.data_type.all_data_types:
                        if (reference := data_type.reference) is not None and reference.source is not None:
                            keyless = Reference(path=reference.path, name=reference.name)
                            self.generation_store.replace_data_type_ref(data_type, keyless)

    model_types = get_data_model_types(output_model_type)
    parser = KeylessParser(
        JSON_SCHEMA_DATA_PATH / "same_name_reference_fields" / "shared.json",
        data_model_type=model_types.data_model,
        data_model_root_type=model_types.root_model,
        data_model_field_type=model_types.field_model,
        data_type_manager_type=model_types.data_type_manager,
        dump_resolve_reference_action=model_types.dump_resolve_reference_action,
        field_type_collision_strategy=FieldTypeCollisionStrategy("rename-type"),
        formatters=[Formatter.BUILTIN],
    )
    assert_output(cast("str", parser.parse()))


def test_reference_built_outside_the_resolver_renames_the_model_that_replaced_a_root_model() -> None:
    """A custom parser that types one field with a Reference it builds itself, under ``rename-type`` and collapse.

    The ``parent`` strategy gives the inner model the path and the name of the root model it replaces, which stays
    among the parsed models, after the inner model, at that path. The reference names the model that is emitted
    there: it and the field that names the model by a reference of the resolver use one new name, and the class is
    written, where the root model that collapse left is no class.
    """
    from datamodel_code_generator.model import get_data_model_types
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser
    from datamodel_code_generator.reference import Reference

    class KeylessParser(JsonSchemaParser):
        def parse_raw(self) -> None:
            super().parse_raw()
            for model in self.results:
                for field in model.fields:
                    if field.name != "bars":
                        continue
                    for data_type in field.data_type.all_data_types:
                        if (reference := data_type.reference) is not None and reference.source is not None:
                            keyless = Reference(path=reference.path, name=reference.name)
                            self.generation_store.replace_data_type_ref(data_type, keyless)

    model_types = get_data_model_types(DataModelType.PydanticV2BaseModel)
    parser = KeylessParser(
        JSON_SCHEMA_DATA_PATH / "same_name_reference_fields" / "collapsed_root.json",
        data_model_type=model_types.data_model,
        data_model_root_type=model_types.root_model,
        data_model_field_type=model_types.field_model,
        data_type_manager_type=model_types.data_type_manager,
        dump_resolve_reference_action=model_types.dump_resolve_reference_action,
        field_type_collision_strategy=FieldTypeCollisionStrategy("rename-type"),
        collapse_root_models=True,
        collapse_root_models_name_strategy=CollapseRootModelsNameStrategy.Parent,
        formatters=[Formatter.BUILTIN],
    )
    assert_output(cast("str", parser.parse()))


def test_reference_built_outside_the_resolver_names_no_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """A custom parser that types a field named like its type with a Reference to a path where no model is.

    ``rename-type`` has no model to rename, so the field keeps the type it names. The parser retypes the field in
    its ``_process_single_module``, outside the passes, so the finality check (`0` here) does not report the write.
    """
    from typing_extensions import override

    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser
    from datamodel_code_generator.reference import Reference
    from datamodel_code_generator.types import DataType

    class NowhereParser(JsonSchemaParser):
        @override
        def _process_single_module(self, *args: Any) -> Any:
            leaf = next(model for model in args[1] if model.class_name == "Leaf")
            self.generation_store.replace_field_type(
                leaf.fields[0], DataType(reference=Reference(path="#/Nowhere", name="Bar"))
            )
            return super()._process_single_module(*args)

    monkeypatch.setenv(CHECK_FACT_FINALITY_ENV, "0")
    parser = NowhereParser(
        JSON_SCHEMA_DATA_PATH / "same_name_reference_fields" / "speed.json",
        field_type_collision_strategy=FieldTypeCollisionStrategy("rename-type"),
        formatters=[Formatter.BUILTIN],
    )
    assert_output(cast("str", parser.parse()))


def test_process_single_module_override_passes_a_module_name_map_of_its_own() -> None:
    """A custom parser whose ``_process_single_module`` hands the base implementation a copy of the module names.

    The module names that the module's processing and root-model collapse write go to that copy, by path only.
    """
    from typing_extensions import override

    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class CopyingParser(JsonSchemaParser):
        @override
        def _process_single_module(self, *args: Any) -> Any:
            *leading, model_path_to_module_name, require_update_action_models, unused_models = args
            return super()._process_single_module(
                *leading, dict(model_path_to_module_name), require_update_action_models, unused_models
            )

    parser = CopyingParser(
        JSON_SCHEMA_DATA_PATH / "collapse_root_models_name_strategy_reuse",
        collapse_root_models=True,
        collapse_root_models_name_strategy=CollapseRootModelsNameStrategy.Parent,
        reuse_model=True,
        formatters=[Formatter.BUILTIN],
    )
    modules = cast("dict[tuple[str, ...], Any]", parser.parse())
    assert_output("".join(f"# {'/'.join(module)}\n{modules[module].body}\n" for module in sorted(modules)))


@pytest.mark.value_checks
def test_model_graph_check_reports_a_model_without_an_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    """A custom parser that registers a model no model builder built leaves it without an owner and not a root.

    The model graph check (`1`, as the test suite sets it) raises for it at the end of parsing. The location check,
    which reports the same model, is off here.
    """
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class AddingParser(JsonSchemaParser):
        def parse_raw(self) -> None:
            super().parse_raw()
            reference = self.model_resolver.add(["#/added"], "Added", class_name=True, loaded=True)
            self.generation_store.register_model(self.data_model_type(reference=reference, fields=[]))

    monkeypatch.setenv(CHECK_SCHEMA_LOCATIONS_ENV, "0")
    parser = AddingParser(
        JSON_SCHEMA_DATA_PATH / "annotated_forward_reference_required_order.json", formatters=[Formatter.BUILTIN]
    )
    with pytest.raises(
        CheckFailure, match=rf"^{CHECK_MODEL_GRAPH_ENV}: models without an owner that are not roots: Added "
    ):
        parser.parse()


def test_debug(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test debug flag functionality."""
    with pytest.raises(expected_exception=SystemExit):
        run_main_with_args(["--debug", "--help"])

    # Simulate pysnooper not being installed by making import fail
    monkeypatch.setitem(sys.modules, "pysnooper", None)
    with pytest.raises(expected_exception=SystemExit):
        run_main_with_args(["--debug", "--help"])


@pytest.mark.allow_direct_assert
def test_snooper_to_methods_without_pysnooper(mocker: MockerFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    # Simulate pysnooper not being installed by making import fail
    monkeypatch.setitem(sys.modules, "pysnooper", None)
    mock = mocker.Mock()
    assert snooper_to_methods()(mock) == mock


def test_debug_without_pysnooper_names_a_command_a_shell_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Write the pip command that installs the debug extra as a shell runs it, with no prompt glued to it.

    Up to 0.88.0 the hint wrote ``$pip install ...``, which a shell runs as the command ``$pip``, expanded to nothing.
    """
    monkeypatch.setitem(sys.modules, "pysnooper", None)
    with pytest.raises(Exception, match=re.escape("Please run `pip install 'datamodel-code-generator[debug]'` to use")):
        run_main_with_args(["--debug", "--input", str(JSON_SCHEMA_DATA_PATH / "person.json")])


def test_protobuf_without_grpc_tools_names_the_command_that_installs_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Tell the pip command that installs the protobuf extra, where up to 0.88.0 the hint named only its requirement."""
    monkeypatch.setitem(sys.modules, "grpc_tools", None)
    run_main_with_args(
        ["--input", str(PROTOBUF_DATA_PATH / "proto3_optional.proto"), "--input-file-type", "protobuf"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=(
            "protobuf input requires grpcio-tools. Please run `pip install 'datamodel-code-generator[protobuf]'`."
        ),
    )


@pytest.mark.parametrize(argnames="no_color", argvalues=[False, True])
def test_show_help(no_color: bool, capsys: pytest.CaptureFixture[str]) -> None:
    args = ["--no-color"] if no_color else []
    args += ["--help"]

    run_main_with_system_exit(args, expected_code=Exit.OK)
    assert_output(capsys.readouterr().out)


@pytest.mark.parametrize(
    ("args"),
    [
        (["--output-model-tipe"]),
        (["--output-model-tipe=pydantic_v2.BaseModel"]),
        (["--output-model-tipe", "--input-file-tipe"]),
        (["--output-model-tipe", "--output-model-tipe"]),
        (["--not-a-valid-option"]),
        (["not-an-option"]),
        (["--", "--output-model-tipe"]),
        (["--output-model-type"]),
    ],
    ids=[
        "close-match",
        "close-match-with-value",
        "multiple-options",
        "deduplicated-option",
        "no-match",
        "positional",
        "option-terminator",
        "missing-value",
    ],
)
def test_invalid_cli_option_suggestions(args: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    """Suggest close option names without changing unrelated parser errors."""
    run_main_with_system_exit(args, expected_code=Exit.ERROR)
    assert_output(
        capsys
        .readouterr()
        .err.replace("usage: \n", "usage:\n")
        .replace(f"{arg_parser.prog}: error:", "pytest: error:"),
    )


def test_show_help_when_no_input(mocker: MockerFixture) -> None:
    print_help_mock = mocker.patch("datamodel_code_generator.__main__.arg_parser.print_help")
    isatty_mock = mocker.patch("sys.stdin.isatty", return_value=True)
    run_main_with_args([], expected_exit=Exit.ERROR)
    isatty_mock.assert_called()
    print_help_mock.assert_called()


@pytest.mark.cli_doc(
    options=["--preset"],
    option_description="""Apply an immutable built-in option preset.

The `standard-py312-20260619` preset enables the recommended modern Python output style for
new projects. The preset name pins generated Python syntax and backports.""",
    input_schema="jsonschema/person.json",
    cli_args=["--preset", "standard-py312-20260619"],
    golden_output="main/standard_preset_pydantic_v2.py",
    related_options=["--target-python-version"],
    primary=True,
)
@pytest.mark.skipif(BLACK_LT_233, reason="Installed black doesn't support Python 3.12 target version")
@freeze_time(TIMESTAMP)
def test_standard_preset_pydantic_v2(output_file: Path) -> None:
    """Generate Pydantic v2 output using the standard preset."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--preset", "standard-py312-20260619"],
    )


@pytest.mark.skipif(BLACK_LT_233, reason="Installed black doesn't support Python 3.12 target version")
@freeze_time(TIMESTAMP)
def test_generate_standard_preset_public_api_kwargs(output_file: Path) -> None:
    """Generate Pydantic v2 output using preset through public generate() kwargs."""
    run_generate_file_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type=InputFileType.JsonSchema,
        preset="standard-py312-20260619",
    )


@pytest.mark.skipif(BLACK_LT_233, reason="Installed black doesn't support Python 3.12 target version")
@freeze_time(TIMESTAMP)
def test_generate_standard_preset_public_api_config(output_file: Path) -> None:
    """Generate Pydantic v2 output using preset through GenerateConfig."""
    config = GenerateConfig(
        input_file_type=InputFileType.JsonSchema,
        output=output_file,
        output_model_type=DataModelType.PydanticV2BaseModel,
        preset="standard-py312-20260619",
        formatters=[Formatter.BUILTIN],
        builtin_format_line_length=88,
    )
    generate(input_=JSON_SCHEMA_DATA_PATH / "person.json", config=config)
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


def test_run_generate_from_config_json_mapping_file_like(output_file: Path) -> None:
    """Generate from Config when JSON mapping options are file-like objects."""
    config = Config(
        input_file_type=InputFileType.JsonSchema,
        base_class_map=cast(
            "Any",
            StringIO(json.dumps({"Person": "custom.bases.PersonBase", "Animal": "custom.bases.AnimalBase"})),
        ),
    )
    run_generate_from_config(
        config=config,
        input_=JSON_SCHEMA_DATA_PATH / "base_class_map.json",
        output=output_file,
        extra_template_data=None,
        aliases=None,
        serialization_aliases=None,
        command_line=None,
        custom_formatters_kwargs=None,
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


@freeze_time(TIMESTAMP)
def test_generate_standard_preset_public_api_explicit_options(output_file: Path) -> None:
    """Generate output when every preset option is already explicit."""
    run_generate_file_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type=InputFileType.JsonSchema,
        preset="standard-py310-20260619",
        target_python_version=PythonVersion.PY_310,
        use_standard_collections=True,
        use_union_operator=True,
        use_annotated=False,
        enum_field_as_literal=LiteralType.One,
        use_subclass_enum=True,
        collapse_root_models=True,
        strict_nullable=True,
        set_default_enum_member=True,
        disable_timestamp=True,
        snake_case_field=True,
        allow_population_by_field_name=True,
        use_frozen_field=True,
    )


def test_generate_standard_preset_public_api_reports_unknown_preset() -> None:
    """Unknown public API presets raise the same user-facing error type as CLI presets."""
    with pytest.raises(Error, match="Unknown preset: 'unknown-preset'"):
        generate(
            input_=JSON_SCHEMA_DATA_PATH / "person.json",
            input_file_type=InputFileType.JsonSchema,
            preset="unknown-preset",
        )


@freeze_time(TIMESTAMP)
def test_standard_preset_uses_literal_for_single_value_enum(output_file: Path) -> None:
    """The standard preset renders single-value enum fields as Literal."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "enum_literal_typed_dict.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--preset", "standard-py310-20260619"],
    )


@freeze_time(TIMESTAMP)
def test_standard_preset_no_snake_case_cli_override(output_file: Path) -> None:
    """CLI --no-* flags override preset-supplied options."""
    run_main_and_assert(
        varies_with=("black-before-24",),
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--preset",
            "standard-py310-20260619",
            "--no-snake-case-field",
        ],
    )


@freeze_time(TIMESTAMP)
def test_standard_preset_no_use_annotated_cli_override(output_file: Path) -> None:
    """CLI --no-use-annotated overrides the preset and keeps field constraints off."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--preset",
            "standard-py310-20260619",
            "--no-use-annotated",
        ],
    )


@freeze_time(TIMESTAMP)
def test_standard_preset_allows_original_field_name_delimiter_after_merge(output_file: Path) -> None:
    """Preset-supplied snake-case conversion is visible to final validation."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--preset",
            "standard-py310-20260619",
            "--original-field-name-delimiter",
            "-",
        ],
    )


@freeze_time(TIMESTAMP)
def test_standard_preset_cli_overrides_pyproject_option(output_file: Path, tmp_path: Path) -> None:
    """CLI --preset overrides pyproject values unless the same option is explicit on CLI."""
    with chdir(tmp_path):
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "person.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=["--preset", "standard-py310-20260619"],
            copy_files=[
                (DATA_PATH / "config" / "pyproject_standard_preset_cli_override.toml", tmp_path / "pyproject.toml")
            ],
        )


@freeze_time(TIMESTAMP)
def test_standard_preset_pyproject_uses_final_output_model_type(output_file: Path, tmp_path: Path) -> None:
    """Pyproject preset adapters resolve after CLI output-model-type overrides."""
    with chdir(tmp_path):
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "person.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=["--output-model-type", "dataclasses.dataclass"],
            copy_files=[(DATA_PATH / "config" / "pyproject_standard_preset.toml", tmp_path / "pyproject.toml")],
        )


@freeze_time(TIMESTAMP)
@pytest.mark.skipif(BLACK_LT_233, reason="Installed black doesn't support Python 3.12 target version")
def test_standard_preset_msgspec_struct(output_file: Path) -> None:
    """Generate msgspec.Struct output using the standard preset."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--preset",
            "standard-py312-20260619",
            "--output-model-type",
            "msgspec.Struct",
        ],
    )


@freeze_time(TIMESTAMP)
@pytest.mark.skipif(BLACK_LT_233, reason="Installed black doesn't support Python 3.12 target version")
def test_standard_preset_typed_dict(output_file: Path) -> None:
    """Generate TypedDict output using the standard preset."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--preset",
            "standard-py312-20260619",
            "--output-model-type",
            "typing.TypedDict",
        ],
    )


@pytest.mark.parametrize(
    ("output_model_type", "date"),
    [
        ("typing.TypedDict", "20261015"),
        ("typing.TypedDict", "20261017"),
        ("dataclasses.dataclass", "20261015"),
        ("dataclasses.dataclass", "20261017"),
        ("pydantic_v2.BaseModel", "20261015"),
        ("pydantic_v2.BaseModel", "20261017"),
        ("pydantic_v2.dataclass", "20261015"),
        ("pydantic_v2.dataclass", "20261017"),
    ],
)
def test_standard_preset_enum_shapes(output_model_type: str, date: str, output_file: Path) -> None:
    """The 20261017 presets render raw-value enums as Literal only for stdlib dataclass and TypedDict output."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "preset_enum_shapes.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--preset", f"standard-py314-{date}", "--output-model-type", output_model_type],
    )


@needs("type-statements")
@pytest.mark.parametrize("date", ["20261017", "20261027"])
@pytest.mark.parametrize("output_model_type", ["pydantic_v2.BaseModel", "msgspec.Struct"])
def test_standard_preset_enums_read_as_their_const(output_model_type: str, date: str, output_file: Path) -> None:
    """The 20261027 presets read an enum of one value, and an enum that admits its const, as that const.

    The 20261017 presets keep each enum class, as in 0.86.0.
    """
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", UserWarning)
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "enum_const_positions.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[
                "--preset",
                f"standard-py314-{date}",
                "--output-model-type",
                output_model_type,
            ],
            force_exec_validation=True,
        )
    assert_output(
        "".join(
            f"{message}\n"
            for message in dict.fromkeys(str(record.message) for record in recorded if record.category is UserWarning)
        ),
        name="warnings",
    )


@freeze_time(TIMESTAMP)
def test_standard_preset_target_py310_does_not_force_specialized_enum(output_file: Path) -> None:
    """The standard preset does not force StrEnum when target Python is 3.10."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "string_enum.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--preset", "standard-py310-20260619"],
    )


@freeze_time(TIMESTAMP)
def test_standard_preset_accepts_matching_target_python_version(output_file: Path) -> None:
    """Explicit target Python version is accepted when it matches the preset name."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--preset", "standard-py310-20260619", "--target-python-version", "3.10"],
    )


@freeze_time(TIMESTAMP)
def test_practical_preset_pydantic_v2(output_file: Path) -> None:
    """Generate Pydantic v2 output using the practical preset."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "practical_preset.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--preset", "practical-py310-20260619"],
    )


@freeze_time(TIMESTAMP)
def test_practical_preset_keeps_homogeneous_fixed_length_arrays_as_lists(output_file: Path) -> None:
    """Keep existing practical presets independent from the new tuple option."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "fixed_length_array_tuples.yaml",
        output_path=output_file,
        input_file_type="openapi",
        extra_args=["--preset", "practical-py310-20260619"],
        force_exec_validation=True,
    )


def test_standard_preset_requires_matching_target_python_version(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Preset Python target must match the explicit target Python version."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--preset", "standard-py312-20260619", "--target-python-version", "3.10"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=(
            "--preset standard-py312-20260619 targets Python 3.12; current --target-python-version is 3.10."
        ),
        file_should_not_exist=output_file,
    )


def test_standard_preset_reports_unknown_pyproject_preset(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    """Unknown pyproject presets fail with a CLI error instead of leaking resolver exceptions."""
    with chdir(tmp_path):
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "person.json",
            output_path=output_file,
            input_file_type="jsonschema",
            expected_exit=Exit.ERROR,
            capsys=capsys,
            expected_stderr_contains=(
                "Unknown preset: 'unknown-preset'. Available presets: "
                "standard-py310-20260619, standard-py311-20260619, standard-py312-20260619, "
                "standard-py313-20260619, standard-py314-20260619, practical-py310-20260619, "
                "practical-py311-20260619, practical-py312-20260619, practical-py313-20260619, "
                "practical-py314-20260619"
            ),
            file_should_not_exist=output_file,
            copy_files=[(DATA_PATH / "config" / "pyproject_unknown_preset.toml", tmp_path / "pyproject.toml")],
        )


def test_generated_pydantic_v2_model_accepts_runtime_value(output_file: Path) -> None:
    """Generated Pydantic v2 model validates a schema-valid payload at runtime."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "pydantic_v2_runtime_value.json",
        output_path=output_file,
        input_file_type=InputFileType.JsonSchema.value,
        extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="generated_person",
        model_name="Person",
        valid_json='{"name": "Alice", "age": 30}',
        invalid_json='{"name": "Alice", "age": -1}',
        expected_error_type="greater_than_equal",
        expected_attribute_path=("name",),
        expected_attribute_value="Alice",
    )


def test_list_deprecations(capsys: pytest.CaptureFixture[str]) -> None:
    """List registered deprecations without requiring an input schema."""
    run_main_with_args(["--list-deprecations"], capsys=capsys, derived_stdout=True, assert_no_stderr=True)


def test_list_deprecations_json(capsys: pytest.CaptureFixture[str]) -> None:
    run_main_with_args(["--list-deprecations", "json"], capsys=capsys, derived_stdout=True, assert_no_stderr=True)


@pytest.mark.parametrize("format_", ["table", "json", "markdown"])
def test_list_scheduled_deprecations(
    format_: str,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """List scheduled entries with their status through every CLI format."""
    scheduled = Deprecation(
        id="test.scheduled-change",
        kind="cli-option",
        target="--scheduled-change",
        message="--scheduled-change will be deprecated.",
        warning_since="8.0.0",
        removal_version=None,
        replacement="--replacement",
        status="scheduled",
    )
    monkeypatch.setitem(DEPRECATIONS, scheduled.id, scheduled)

    run_main_with_args(["--list-deprecations", format_], capsys=capsys, derived_stdout=True, assert_no_stderr=True)


def test_list_experimental(capsys: pytest.CaptureFixture[str]) -> None:
    """List registered experimental features without requiring an input schema."""
    run_main_with_args(["--list-experimental"], capsys=capsys, derived_stdout=True, assert_no_stderr=True)


def test_list_experimental_json(capsys: pytest.CaptureFixture[str]) -> None:
    """List registered experimental features as JSON."""
    run_main_with_args(["--list-experimental", "json"], capsys=capsys, derived_stdout=True, assert_no_stderr=True)


@pytest.mark.allow_direct_assert
def test_no_args_has_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """No argument should have a default value set because it would override pyproject.toml values.

    Default values are set in __main__.Config class.
    """
    namespace = Namespace()
    monkeypatch.setattr("datamodel_code_generator.__main__.namespace", namespace)
    run_main_with_args([], expected_exit=Exit.ERROR)
    for field in Config.get_fields():
        assert getattr(namespace, field, None) is None


def test_cli_pyproject_ignores_generate_only_options(output_file: Path, tmp_path: Path) -> None:
    """CLI pyproject config should keep ignoring API-only generate() options."""
    with chdir(tmp_path):
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "force_optional_required.json",
            output_path=output_file,
            copy_files=[(DATA_PATH / "config" / "pyproject_generate_only_options.toml", tmp_path / "pyproject.toml")],
        )


@pytest.mark.allow_direct_assert
def test_create_config_empty_pyproject_uses_single_validated_cli_config() -> None:
    """An empty pyproject config can validate the final CLI config directly."""
    config = _create_config(
        {},
        {
            "input": str(JSON_SCHEMA_DATA_PATH / "force_optional_required.json"),
            "use_annotated": True,
        },
    )

    assert config.input == (JSON_SCHEMA_DATA_PATH / "force_optional_required.json").resolve()
    assert config.field_constraints is True


@pytest.mark.allow_direct_assert
def test_create_config_http_backend_uses_auto_and_allows_explicit_overrides() -> None:
    """HTTP backend policy is shared by defaults, pyproject, and CLI overrides."""
    assert _create_config({}, {}).http_backend is HTTPBackend.AUTO
    assert _create_config({"http_backend": "httpx2"}, {}).http_backend is HTTPBackend.HTTPX2
    assert _create_config({"http_backend": "httpx2"}, {"http_backend": "httpx"}).http_backend is HTTPBackend.HTTPX


@pytest.mark.allow_direct_assert
def test_create_config_pyproject_branch_keeps_input_source_override() -> None:
    """Non-empty pyproject config keeps the existing Config.merge_args ordering."""
    config = _create_config(
        {"input": str(JSON_SCHEMA_DATA_PATH / "force_optional_required.json"), "validation": True},
        {"url": "https://example.com/schema.json"},
    )

    assert config.input is None
    assert config.url is not None
    assert config.url.geturl() == "https://example.com/schema.json"
    assert config.validation is True


@pytest.mark.parametrize(
    ("config_name", "args"),
    [
        pytest.param("pyproject_msgspec_implicit.toml", (), id="single"),
        pytest.param("pyproject_msgspec_implicit_job.toml", ("--all-jobs",), id="batch"),
    ],
)
def test_pyproject_msgspec_derives_constraints_from_final_config(
    config_name: str,
    args: tuple[str, ...],
    tmp_path: Path,
) -> None:
    """Pyproject and batch msgspec settings preserve constraints from a nested working directory."""
    project_path = tmp_path / "project"
    nested_path = project_path / "nested"
    nested_path.mkdir(parents=True)
    shutil.copyfile(
        JSON_SCHEMA_DATA_PATH / "msgspec_array_length_constraints.json",
        project_path / "msgspec_array_length_constraints.json",
    )
    shutil.copyfile(DATA_PATH / "config" / config_name, project_path / "pyproject.toml")

    with chdir(nested_path):
        run_main_with_args(args)

    assert_output((project_path / "model.py").read_text(encoding="utf-8"), suffix=".py")


def test_cli_output_model_override_does_not_keep_pyproject_msgspec_defaults(tmp_path: Path) -> None:
    """A CLI backend override does not retain implicit msgspec Annotated output."""
    project_path = tmp_path / "project"
    nested_path = project_path / "nested"
    nested_path.mkdir(parents=True)
    shutil.copyfile(
        JSON_SCHEMA_DATA_PATH / "msgspec_array_length_constraints.json",
        project_path / "msgspec_array_length_constraints.json",
    )
    shutil.copyfile(DATA_PATH / "config" / "pyproject_msgspec_implicit.toml", project_path / "pyproject.toml")

    with chdir(nested_path):
        run_main_with_args(["--output-model-type", "pydantic_v2.BaseModel"])

    assert_output((project_path / "model.py").read_text(encoding="utf-8"), suffix=".py")


@pytest.mark.parametrize(
    "config_name",
    [
        "pyproject_msgspec_use_annotated.toml",
        "pyproject_msgspec_use_annotated_field_constraints.toml",
    ],
)
def test_cli_no_use_annotated_clears_only_implicit_field_constraints(config_name: str, tmp_path: Path) -> None:
    """An explicit CLI opt-out preserves only explicitly configured constraints."""
    project_path = tmp_path / "project"
    nested_path = project_path / "nested"
    nested_path.mkdir(parents=True)
    shutil.copyfile(
        JSON_SCHEMA_DATA_PATH / "msgspec_array_length_constraints.json",
        project_path / "msgspec_array_length_constraints.json",
    )
    shutil.copyfile(DATA_PATH / "config" / config_name, project_path / "pyproject.toml")

    with chdir(nested_path):
        run_main_with_args(["--no-use-annotated"])

    assert_output((project_path / "model.py").read_text(encoding="utf-8"), suffix=".py")


def test_cli_relative_output_remains_relative_to_the_invocation_directory(tmp_path: Path) -> None:
    """Only pyproject-origin paths use the pyproject directory as their base."""
    project_path = tmp_path / "project"
    nested_path = project_path / "nested"
    nested_path.mkdir(parents=True)
    shutil.copyfile(
        JSON_SCHEMA_DATA_PATH / "msgspec_array_length_constraints.json",
        project_path / "msgspec_array_length_constraints.json",
    )
    shutil.copyfile(DATA_PATH / "config" / "pyproject_msgspec_implicit.toml", project_path / "pyproject.toml")

    with chdir(nested_path):
        run_main_with_args(["--output", "cli-model.py"])

    assert_output((nested_path / "cli-model.py").read_text(encoding="utf-8"), suffix=".py")


def test_cli_without_pyproject_keeps_absolute_input_and_output_paths(
    monkeypatch: pytest.MonkeyPatch, output_file: Path
) -> None:
    """A CLI invocation outside a pyproject continues to use its supplied paths."""
    monkeypatch.chdir(output_file.parent)

    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp"],
    )


@pytest.mark.allow_direct_assert
def test_generate_config_values_supports_non_pydantic_config() -> None:
    """Non-Pydantic config-like objects keep the public generate(config=...) fallback."""

    class ConfigLike:
        pass

    config_like = ConfigLike()
    config_like.dynamic = "value"

    assert _generate_config_values(cast("Any", config_like)) == {"dynamic": "value"}


@pytest.mark.allow_direct_assert
def test_internal_parser_config_model_copy_supports_deep_update() -> None:
    """The private compatibility config keeps its model-copy contract."""
    nested = {"items": [1]}
    config = _create_parser_config(
        GenerateConfig(),
        cast("Any", {"name": "before", "nested": nested}),
    )
    plain_copy = config.model_copy()
    copied = config.model_copy(update={"name": "after"}, deep=True)
    retry_copy = config.model_copy(
        update={
            "repair_invalid_dotted_stdout": False,
            "forced_invalid_dotted_stdout_repair_modules": (("models",),),
        }
    )
    nested["items"].append(2)

    assert plain_copy.name == "before"
    assert copied.name == "after"
    assert copied.nested == {"items": [1]}
    assert retry_copy.repair_invalid_dotted_stdout is False
    assert retry_copy.forced_invalid_dotted_stdout_repair_modules == (("models",),)
    assert config._source_context is not None
    assert config._source_context.encoding == "utf-8"


@pytest.mark.allow_direct_assert
def test_create_parser_config_filters_generation_fields_and_freezes_source_context() -> None:
    """Parser config owns declared fields while source policy stays in a typed context."""
    from dataclasses import FrozenInstanceError

    from datamodel_code_generator._parser_context import ParserSourceContext
    from datamodel_code_generator.config import JSONSchemaParserConfig

    config = GenerateConfig(output=Path("generated.py"), encoding="utf-16", http_timeout=3.5)
    parser_config = _create_typed_parser_config(
        config,
        JSONSchemaParserConfig,
        cast("Any", {"schema_version_mode": None}),
    )
    source_context = parser_config._source_context

    assert isinstance(source_context, ParserSourceContext)
    assert parser_config.http_timeout == pytest.approx(3.5)
    assert not hasattr(parser_config, "output")
    assert source_context.encoding == "utf-16"
    assert not hasattr(source_context, "__dict__")
    attribute = "encoding"
    with pytest.raises(FrozenInstanceError):
        setattr(source_context, attribute, "utf-8")


@pytest.mark.allow_direct_assert
def test_boolean_optional_option_sets_are_pinned() -> None:
    """Pin BooleanOptionalAction destinations used by CLI command generation."""
    boolean_optional_dests = [
        action.dest for action in arg_parser._actions if isinstance(action, BooleanOptionalAction)
    ]

    assert boolean_optional_dests == snapshot([
        "allow_remote_refs",
        "untrusted_input",
        "allow_private_network",
        "read_input_model_dataclass_fields_by_alias",
        "reuse_every_reached_input_model_type",
        "keep_typed_input_model_root_python_types",
        "allow_population_by_field_name",
        "collapse_root_models",
        "collapse_shared_parent_wrappers",
        "keep_constrained_root_models_in_every_container",
        "keep_enum_literal_aliases",
        "keep_reference_null_on_collapsed_root_models",
        "keep_shared_members_on_collapsed_root_models",
        "keep_discriminators_on_collapsed_root_models",
        "collapse_constrained_root_models_as_annotated",
        "remove_unused_models_beside_type_overrides",
        "keep_self_referencing_array_items",
        "keep_root_model_bases_of_fieldless_children",
        "collapse_reuse_models",
        "use_root_model_any_for_custom_type_path",
        "singularize_last_word_of_item_names",
        "keep_singular_words_in_item_names",
        "disable_timestamp",
        "keep_false_dataclass_arguments",
        "tag_msgspec_by_payload_name",
        "use_msgspec_meta_for_map_keys",
        "use_msgspec_forbid_unknown_fields",
        "merge_msgspec_str_like_union_members",
        "order_bool_before_float_union_members",
        "reuse_model",
        "pin_aliases_with_alias_generator",
        "treat_dot_as_module",
        "strict_dotted_module_names",
        "rename_submodules_hidden_by_classes",
        "keep_bases_beside_generic_base_class",
        "keep_bases_of_typed_dicts_listed_before_their_parents",
        "keep_inherited_dataclass_config",
        "merge_config_of_generated_bases",
        "use_schema_description",
        "use_title_as_name",
        "infer_union_discriminators",
        "name_allof_union_members_after_branches",
        "use_standard_primitive_types",
        "use_str_for_formats_msgspec_cannot_decode",
        "use_duplicate_name_suffix_for_every_collision",
        "name_converted_payloads_by_message",
        "merge_message_trait_headers",
        "use_single_value_enum_as_const",
        "read_const_beside_enum",
        "read_const_at_roots",
        "filter_literal_values",
        "intersect_allof_keywords",
        "intersect_combined_schema_keywords",
        "distribute_allof_over_unions",
        "distribute_allof_over_object_branches",
        "intersect_merged_allof_members",
        "read_allof_parents_as_their_models",
        "read_allof_parents_in_mro_order",
        "read_inherited_property_schemas_in_mro_order",
        "omit_redundant_constraints",
        "read_length_keywords_by_type",
        "keep_string_keywords_beside_formats",
        "read_object_keywords_by_type",
        "read_msgspec_union_bounds_exactly",
        "use_site_models_for_constrained_refs",
        "use_bounds_for_float_const",
        "use_one_model_per_ref_site",
        "use_annotated",
        "use_serialize_as_any_for_every_subclass",
        "use_decimal_in_field_forms",
        "use_encoded_str_for_constrained_base64",
        "use_strict_str_for_base64",
        "merge_shared_variant_tags",
        "use_unmapped_variant_tag_values",
        "read_mapping_keys_by_schema_tag_type",
        "use_mapped_variants_beside_subtypes",
        "use_root_types_for_mixed_union_map_keys",
        "use_standard_collections",
        "use_object_type",
        "use_typed_nullable_map_values",
        "use_typed_map_values_beside_other_types",
        "read_unevaluated_properties",
        "read_kubernetes_extensions",
        "use_single_dict_for_object_maps",
        "use_subclass_enum",
        "use_specialized_enum",
        "keep_enum_member_values",
        "use_union_operator",
        "use_unique_items_as_set",
        "use_unique_items_as_set_by_value",
        "read_set_item_fields_in_class_order",
        "use_tuple_for_fixed_items",
        "use_tuple_for_closed_arrays",
        "use_closed_typed_dict",
        "use_validate_default_for_root_model_type_aliases",
        "keep_constrained_map_roots_as_classes",
        "use_plain_alias_for_recursive_models",
        "read_format_as_annotation",
        "read_uuid6_uuid7_uuid8_formats",
        "type_overrides_replace_whole_type",
        "use_x_python_type_as_written",
        "use_x_python_type_for_every_object",
        "use_x_python_import_for_every_ref",
        "use_bytes_for_content_media_type",
        "capitalise_numbered_enum_members",
        "snake_case_field",
        "strict_nullable",
        "omit_redundant_reference_null",
        "keep_reference_null_on_merged_models",
        "keep_defaults_of_inherited_required_fields",
        "omit_incomplete_model_defaults",
        "use_default_kwarg",
        "apply_field_options_to_every_field",
        "apply_default_values_to_true_properties",
        "read_nullable_beside_type_list",
        "keep_null_of_nullable_items",
        "keep_field_defaults_off_branch_roots",
        "use_field_description",
        "use_field_description_example",
        "use_single_line_docstring",
        "use_frozen_field",
        "rename_redeclared_fields_hiding_types",
        "rename_fields_hiding_types_from_type_checkers",
        "check_pattern_maps_strictly",
        "use_type_checking_imports",
        "dedupe_request_response_variants",
        "dedupe_numbered_request_response_variants",
        "keep_first_character_of_path_keys",
        "keep_content_parameter_refs",
        "skip_path_extension_keys",
        "use_enum_field_as_literal_in_operations",
        "read_schema_version_per_document",
        "read_escaped_ref_pointers",
        "read_dynamic_anchors_in_document_order",
        "read_ids_with_empty_fragment",
        "read_refs_in_their_resources",
        "read_single_allof_refs_in_their_documents",
        "read_ref_siblings_in_closed_allof_members",
        "read_one_member_combinators_as_their_member",
        "ignore_ref_siblings_by_schema_version",
        "read_yaml_1_1_numbers_as_text",
        "read_implied_options_from_merged_values",
        "server_include_request",
        "client_deep_object_brackets",
    ])


@pytest.mark.allow_direct_assert
def test_run_generate_from_config_generate_kwargs_are_pinned() -> None:
    """Pin the validated CLI Config values overlaid before generate() runs."""
    assert _run_generate_from_config_generate_kwargs() == snapshot([
        ("input_", "input_"),
        ("config", "cast('Any', generation_config)"),
    ])
    assert _run_generate_from_config_model_copy_updates() == snapshot([
        (
            "**",
            "{GENERATE_FIELD_NAMES[option]: getattr(config, option) for option in GENERATE_FIELD_NAMES}",
        ),
        ("input_filename", "input_filename"),
        ("output", "output"),
        ("preset", "None"),
        ("extra_template_data", "extra_template_data"),
        ("aliases", "aliases"),
        ("serialization_aliases", "serialization_aliases"),
        ("command_line", "command_line"),
        ("custom_formatters_kwargs", "custom_formatters_kwargs"),
        ("settings_path", "settings_path"),
        ("validators", "validators"),
        ("default_value_overrides", "default_value_overrides"),
    ])


@pytest.mark.allow_direct_assert
def test_generate_call_keyword_source_uses_unparse_fallback() -> None:
    """Non-trivial generate() keyword expressions are represented by AST source."""
    expression = ast.parse("generate(value=1 + 2)").body[0]
    if not isinstance(expression, ast.Expr):  # pragma: no cover
        raise TypeError
    call = expression.value
    if not isinstance(call, ast.Call):  # pragma: no cover
        raise TypeError

    assert _generate_call_keyword_source(call.keywords[0].value) == "1 + 2"


@pytest.mark.allow_direct_assert
@needs("posix")
def test_generated_file_line_endings_are_lf_with_single_trailing_newline(output_file: Path) -> None:
    """Generated files use LF line endings and exactly one trailing newline."""
    result = generate(
        {"type": "object", "properties": {"name": {"type": "string"}}},
        input_file_type=InputFileType.JsonSchema,
        output=output_file,
        disable_timestamp=True,
        formatters=[Formatter.BLACK, Formatter.ISORT],
    )

    assert result is None
    content = output_file.read_bytes()
    assert b"\r" not in content
    assert content.endswith(b"\n")
    assert not content.endswith(b"\n\n")


def test_space_and_special_characters_dict(output_file: Path) -> None:
    run_main_and_assert(
        input_path=PYTHON_DATA_PATH / "space_and_special_characters_dict.py",
        output_path=output_file,
        input_file_type="dict",
    )


def test_space_and_special_characters_dict_stdin(monkeypatch: pytest.MonkeyPatch, output_file: Path) -> None:
    """Test dict stdin input is parsed as a Python literal."""
    run_main_and_assert(
        stdin_path=PYTHON_DATA_PATH / "space_and_special_characters_dict.py",
        output_path=output_file,
        monkeypatch=monkeypatch,
        input_file_type="dict",
    )


@needs("posix")
@pytest.mark.timeout(30)
@pytest.mark.parametrize(
    ("source", "input_file_type"),
    [
        pytest.param(JSON_SCHEMA_DATA_PATH / "simple_string.json", None, id="auto-jsonschema"),
        pytest.param(JSON_SCHEMA_DATA_PATH / "simple_string.json", "jsonschema", id="jsonschema"),
        pytest.param(DATA_PATH / "json" / "pet.json", None, id="auto-json"),
        pytest.param(DATA_PATH / "csv" / "simple.csv", "csv", id="csv"),
        pytest.param(DATA_PATH / "mcp_tools" / "tools_list.json", "mcp-tools", id="mcp-tools"),
        pytest.param(DATA_PATH / "xmlschema" / "allof_root_type.xsd", "xmlschema", id="xmlschema"),
        pytest.param(DATA_PATH / "protobuf" / "common.proto", "protobuf", id="protobuf"),
    ],
)
def test_main_named_pipe_input_is_read_once(
    source: Path,
    input_file_type: InputFileTypeLiteral | None,
    tmp_path: Path,
    output_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A named pipe input is read once, by type detection, conversion and parsing alike, and generates as its file.

    The pipe yields its bytes once, so the second generation of the formatter parity check is left out.
    """
    monkeypatch.delenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", raising=False)
    pipe = tmp_path / source.name
    os.mkfifo(pipe)
    writer = Thread(target=pipe.write_bytes, args=(source.read_bytes(),), daemon=True)
    writer.start()
    run_main_and_assert(
        input_path=pipe,
        output_path=output_file,
        input_file_type=input_file_type,
        extra_args=["--disable-timestamp"],
    )
    writer.join()


@needs("posix")
@pytest.mark.timeout(30)
@pytest.mark.parametrize("input_file_type", [None, "jsonschema"], ids=["auto", "jsonschema"])
def test_main_named_pipe_input_resolves_references_beside_it(
    input_file_type: InputFileTypeLiteral | None,
    tmp_path: Path,
    output_file: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A named pipe input resolves its relative references beside the pipe, whether its type is detected or given."""
    monkeypatch.delenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", raising=False)
    schemas = tmp_path / "schemas"
    schemas.mkdir()
    shutil.copy(JSON_SCHEMA_DATA_PATH / "external_definitions.json", schemas)
    pipe = schemas / "external_definitions_root.json"
    os.mkfifo(pipe)
    writer = Thread(target=pipe.write_bytes, args=((JSON_SCHEMA_DATA_PATH / pipe.name).read_bytes(),), daemon=True)
    writer.start()
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        input_path=pipe,
        output_path=output_file,
        input_file_type=input_file_type,
        extra_args=["--disable-timestamp"],
    )
    writer.join()


@needs("posix")
@pytest.mark.timeout(30)
def test_main_named_pipe_csv_input_is_read_up_to_its_first_row(
    tmp_path: Path, output_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A CSV named pipe is read up to its first row, so generation ends while its writer still holds the pipe open."""
    monkeypatch.delenv("DATAMODEL_CODE_GENERATOR_CHECK_BUILTIN_FORMATTER_PARITY", raising=False)
    pipe = tmp_path / "simple.csv"
    os.mkfifo(pipe)
    generated = Event()

    def write_and_hold() -> None:
        with pipe.open("wb") as stream:
            stream.write((DATA_PATH / "csv" / "simple.csv").read_bytes())
            stream.flush()
            generated.wait(30)

    writer = Thread(target=write_and_hold, daemon=True)
    writer.start()
    run_main_and_assert(
        input_path=pipe,
        output_path=output_file,
        input_file_type="csv",
        extra_args=["--disable-timestamp"],
    )
    generated.set()
    writer.join()


@freeze_time("2024-12-14")
def test_direct_input_dict(tmp_path: Path) -> None:
    """Test direct dict input code generation."""
    output_file = tmp_path / "output.py"
    generate(
        {"foo": 1, "bar": {"baz": 2}},
        input_file_type=InputFileType.Dict,
        output=output_file,
        output_model_type=DataModelType.PydanticV2BaseModel,
        snake_case_field=True,
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


@pytest.mark.parametrize(
    ("input_file"),
    [
        ("direct_tool.json"),
        ("tools_list.json"),
        ("server_definition.json"),
        ("schema_tool_definitions.json"),
        ("top_level_list.json"),
        ("mcp_servers.json"),
        ("servers_list.json"),
        ("top_level_tool_definitions.json"),
        ("definitions_ref.json"),
    ],
)
def test_mcp_tools(input_file: str, output_file: Path) -> None:
    """Generate models from MCP tool schema profiles."""
    run_main_and_assert(
        input_path=DATA_PATH / "mcp_tools" / input_file,
        output_path=output_file,
        input_file_type="mcp-tools",
    )


def test_mcp_tools_dangling_local_ref(output_file: Path) -> None:
    """Warn for an unresolved local ref while preserving MCP tool output."""
    with pytest.warns(DanglingRefWarning, match=r"Unresolved local \$ref"):
        run_main_and_assert(
            input_path=DATA_PATH / "mcp_tools" / "external_ref.json",
            output_path=output_file,
            input_file_type="mcp-tools",
        )


@pytest.mark.parametrize(
    "input_name",
    [
        "nested_definition_references",
        "nested_keyword_references",
        "boolean_definition_references",
        "dynamic_definition_references",
    ],
)
def test_mcp_tools_hoisted_definition_references_conversion(input_name: str) -> None:
    """Preserve references to renamed definitions while hoisting MCP schemas."""
    source = json.loads((DATA_PATH / "mcp_tools" / f"{input_name}.json").read_text())
    converted = convert_mcp_tools_to_jsonschema(source)
    assert_output(
        f"{json.dumps(converted, indent=2)}\n",
    )


def test_mcp_tools_hoisted_definition_references_cli(output_file: Path) -> None:
    """Generate strict MCP models with renamed nested definitions through the CLI."""
    run_main_and_assert(
        input_path=DATA_PATH / "mcp_tools" / "nested_definition_references.json",
        output_path=output_file,
        input_file_type="mcp-tools",
        extra_args=["--strict-refs", "--disable-timestamp"],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="mcp_nested_definition_references_cli",
        model_name="DemoToolInput",
        valid_json='{"outer":{"inner":"ok"},"escaped":1,"node":{}}',
        invalid_json='{"outer":{"inner":1},"escaped":1,"node":{}}',
        expected_error_type="string_type",
    )


def test_mcp_tools_hoisted_definition_references_api(output_file: Path) -> None:
    """Generate strict MCP models with renamed nested definitions through the API."""
    run_generate_file_and_assert(
        input_path=DATA_PATH / "mcp_tools" / "nested_definition_references.json",
        output_path=output_file,
        input_file_type=InputFileType.MCPTools,
        strict_refs=True,
        disable_timestamp=True,
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="mcp_nested_definition_references_api",
        model_name="DemoToolInput",
        valid_json='{"outer":{"inner":"ok"},"escaped":1,"node":{}}',
        invalid_json='{"outer":{"inner":1},"escaped":1,"node":{}}',
        expected_error_type="string_type",
    )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_mcp_tools_hoisted_keyword_references(entrypoint: str, output_file: Path) -> None:
    """Keep schemas below keyword-shaped property names when hoisting definitions."""
    input_path = DATA_PATH / "mcp_tools" / "nested_keyword_references.json"
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type="mcp-tools",
            extra_args=["--strict-refs", "--disable-timestamp"],
        )
    else:
        run_generate_file_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type=InputFileType.MCPTools,
            strict_refs=True,
            disable_timestamp=True,
        )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"mcp_hoisted_keyword_references_{entrypoint}",
        model_name="NestedInput",
        valid_json='{"outer":{"default":"ok","const":"ok","enum":"ok","examples":"ok"}}',
        invalid_json='{"outer":{"default":1}}',
        expected_error_type="string_type",
    )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_mcp_tools_dynamic_definition_references(entrypoint: str, output_file: Path) -> None:
    """Resolve dynamic pointers to hoisted definitions without dropping their types."""
    input_path = DATA_PATH / "mcp_tools" / "dynamic_definition_references.json"
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type="mcp-tools",
            extra_args=["--strict-refs", "--disable-timestamp"],
        )
    else:
        run_generate_file_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type=InputFileType.MCPTools,
            strict_refs=True,
            disable_timestamp=True,
        )
    assert_generated_model_json_validation(
        output_file,
        module_name=f"mcp_dynamic_definition_references_{entrypoint}",
        model_name="DynamicInput",
        valid_json=(DATA_PATH / "mcp_tools" / "dynamic_valid.json").read_text(),
        invalid_json=(DATA_PATH / "mcp_tools" / "dynamic_invalid.json").read_text(),
        expected_error_type="string_type",
    )


@pytest.mark.parametrize(
    "input_name",
    [
        "referenced_false_definition",
        "referenced_false_output_definition",
        "referenced_nested_false_definition",
        "referenced_false_dynamic_definition",
        "negated_false_definition",
    ],
)
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_mcp_tools_referenced_false_definitions(input_name: str, entrypoint: str, output_file: Path) -> None:
    """Keep valid tool inputs usable when an optional or negated definition is false."""
    input_path = DATA_PATH / "mcp_tools" / f"{input_name}.json"
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type="mcp-tools",
            extra_args=["--disable-timestamp", "--formatters", "builtin"],
            force_exec_validation=True,
        )
    else:
        run_generate_file_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type=InputFileType.MCPTools,
            disable_timestamp=True,
            formatters=[Formatter.BUILTIN],
        )
    payload = json.loads((DATA_PATH / "mcp_tools/boolean_definition_payloads.json").read_text())[input_name]
    assert_generated_model_json_validation(
        output_file,
        module_name=f"mcp_{input_name}_{entrypoint}",
        model_name=payload["model"],
        valid_json=json.dumps(payload["valid"]),
        invalid_json=json.dumps(payload["invalid"]),
        expected_error_type=payload["error"],
    )


@pytest.mark.parametrize("input_name", ["schema_value_references", "schema_reference_positions"])
def test_mcp_tools_schema_value_references_conversion(input_name: str) -> None:
    """Keep schema-instance values unchanged while normalizing MCP definitions."""
    source = json.loads((DATA_PATH / "mcp_tools" / f"{input_name}.json").read_text())
    with assert_inputs_not_mutated({"source": source}):
        converted = convert_mcp_tools_to_jsonschema(source)
    assert_output(
        f"{json.dumps(converted, indent=2)}\n",
    )


def test_mcp_tools_schema_value_references_isolated() -> None:
    """Keep converted instance values independently mutable from the source."""
    source = json.loads((DATA_PATH / "mcp_tools" / "schema_value_references.json").read_text())
    converted = convert_mcp_tools_to_jsonschema(source)
    assert_mutable_copy_is_isolated(
        original=source["inputSchema"]["properties"]["item"]["default"],
        copied=converted["$defs"]["SchemaValuesInput"]["properties"]["item"]["default"],
        mutate_copied=lambda value: value["nested"].append({"$ref": "changed"}),
        label="MCP default payload",
    )


@pytest.mark.parametrize("input_name", ["schema_value_references", "schema_value_references_compact"])
def test_mcp_tools_schema_value_references_cli(output_file: Path, input_name: str) -> None:
    """Keep MCP schema-instance values in strict CLI-generated model defaults."""
    run_main_and_assert(
        input_path=DATA_PATH / "mcp_tools" / f"{input_name}.json",
        output_path=output_file,
        input_file_type="mcp-tools",
        extra_args=[
            "--strict-refs",
            "--disable-timestamp",
            *(["--formatters", "builtin"] if input_name == "schema_value_references" else []),
        ],
    )
    source = json.loads((DATA_PATH / "mcp_tools" / f"{input_name}.json").read_text())
    for model_name, field_name in (
        ("SchemaValuesInput", "item"),
        ("SchemaValuesInput", "sequence"),
        ("SchemaValuesOutput", "item"),
        ("SchemaValuesOutput", "sequence"),
    ):
        assert_generated_model_json_validation(
            output_file,
            module_name=f"mcp_schema_value_references_cli_{model_name}",
            model_name=model_name,
            valid_json="{}",
            invalid_json=json.dumps({field_name: ["not-an-object"] if field_name == "sequence" else "not-an-object"}),
            expected_error_type="dict_type",
            expected_attribute_path=(field_name,),
            expected_attribute_value=source["outputSchema" if model_name == "SchemaValuesOutput" else "inputSchema"][
                "properties"
            ][field_name]["default"],
        )


@pytest.mark.parametrize("input_name", ["schema_value_references", "schema_value_references_compact"])
def test_mcp_tools_schema_value_references_api(output_file: Path, input_name: str) -> None:
    """Keep MCP schema-instance values in strict API-generated model defaults."""
    run_generate_file_and_assert(
        input_path=DATA_PATH / "mcp_tools" / f"{input_name}.json",
        output_path=output_file,
        input_file_type=InputFileType.MCPTools,
        strict_refs=True,
        disable_timestamp=True,
        **({"formatters": [Formatter.BUILTIN]} if input_name == "schema_value_references" else {}),
    )
    source = json.loads((DATA_PATH / "mcp_tools" / f"{input_name}.json").read_text())
    for model_name, field_name in (
        ("SchemaValuesInput", "item"),
        ("SchemaValuesInput", "sequence"),
        ("SchemaValuesOutput", "item"),
        ("SchemaValuesOutput", "sequence"),
    ):
        assert_generated_model_json_validation(
            output_file,
            module_name=f"mcp_schema_value_references_api_{model_name}",
            model_name=model_name,
            valid_json="{}",
            invalid_json=json.dumps({field_name: ["not-an-object"] if field_name == "sequence" else "not-an-object"}),
            expected_error_type="dict_type",
            expected_attribute_path=(field_name,),
            expected_attribute_value=source["outputSchema" if model_name == "SchemaValuesOutput" else "inputSchema"][
                "properties"
            ][field_name]["default"],
        )


@pytest.mark.parametrize(argnames="input_kind", argvalues=["mapping", "list", "string"])
def test_mcp_tools_generate_direct_input(input_kind: str, output_file: Path) -> None:
    input_file = "direct_tool.json"
    if input_kind == "list":
        input_file = "top_level_list.json"
    input_text = (DATA_PATH / "mcp_tools" / input_file).read_text(encoding="utf-8")
    input_: object = json.loads(input_text) if input_kind in {"mapping", "list"} else input_text

    generate(
        input_=input_,
        input_file_type=InputFileType.MCPTools,
        input_filename=input_file,
        output=output_file,
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


def test_mcp_tools_url_preserves_relative_ref_context(
    mock_httpx_get: HttpxGetMockFactory,
    output_file: Path,
) -> None:
    """Resolve MCP inputSchema relative refs from the original URL."""
    base_url = "https://example.com/mcp/"
    httpx_get_mock = mock_httpx_get(
        MockHttpxResponse(f"{base_url}tools.json", DATA_PATH / "mcp_tools" / "remote_relative_ref.json"),
        MockHttpxResponse(f"{base_url}common.json", DATA_PATH / "mcp_tools" / "remote_common.json"),
    )
    run_main_with_args([
        "--url",
        f"{base_url}tools.json",
        "--input-file-type",
        "mcp-tools",
        "--output",
        str(output_file),
    ])
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")
    assert_httpx_get_kwargs(
        httpx_get_mock,
        expected_urls=[f"{base_url}tools.json", f"{base_url}common.json"],
        call_count=2,
    )


@pytest.mark.parametrize(
    ("input_file", "expected_stderr_contains"),
    [
        ("invalid_top_level_list.json", "Invalid MCP tools document: top-level list contains a non-tool item"),
        ("no_tools.json", "Invalid MCP tools document: no tool definitions were found"),
        ("non_mapping_definitions.json", "Invalid MCP tools document: no tool definitions were found"),
        ("scalar.json", "Invalid MCP tools document: no tool definitions were found"),
        ("missing_tool_name.json", "MCP tool name must be a string"),
        ("missing_input_schema.json", "MCP tool 'only_output' is missing inputSchema"),
        ("invalid_input_schema.json", "MCP tool 'bad_schema' inputSchema must be a JSON Schema object"),
        ("invalid_output_schema.json", "MCP tool 'bad_output' outputSchema must be a JSON Schema object"),
        ("invalid_tool_title.json", "MCP tool 'bad_title' title must be a string"),
        ("invalid_json.json", "Invalid file format for mcp-tools"),
    ],
)
def test_mcp_tools_invalid(
    input_file: str,
    expected_stderr_contains: str,
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Reject invalid MCP tool schema profile input through the CLI path; an empty document needs no fixture."""
    input_path = DATA_PATH / "mcp_tools" / input_file
    if input_file == "no_tools.json":
        (input_path := output_file.parent / input_file).write_text("{}\n", encoding="utf-8")
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="mcp-tools",
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=expected_stderr_contains,
        file_should_not_exist=output_file,
    )


@freeze_time(TIMESTAMP)
@pytest.mark.parametrize(
    ("keyword_only", "target_python_version"),
    [
        (False, PythonVersion.PY_310),
        (True, PythonVersion.PY_310),
    ],
)
def test_frozen_dataclasses(
    output_file: Path,
    keyword_only: bool,
    target_python_version: PythonVersion,
) -> None:
    """Test --frozen-dataclasses flag functionality."""
    run_generate_file_and_assert(
        input_path=DATA_PATH / "jsonschema" / "simple_frozen_test.json",
        output_path=output_file,
        input_file_type=InputFileType.JsonSchema,
        output_model_type=DataModelType.DataclassesDataclass,
        frozen_dataclasses=True,
        keyword_only=keyword_only,
        target_python_version=target_python_version,
    )


@pytest.mark.cli_doc(
    options=["--frozen-dataclasses"],
    option_description="""Generate frozen dataclasses with optional keyword-only fields.

The `--frozen-dataclasses` flag generates dataclass instances that are immutable
(frozen=True). Combined with `--keyword-only` (Python 3.10+), all fields become
keyword-only arguments.""",
    input_schema="jsonschema/simple_frozen_test.json",
    cli_args=["--output-model-type", "dataclasses.dataclass", "--frozen-dataclasses"],
    golden_output="frozen_dataclasses.py",
    related_options=["--keyword-only", "--output-model-type"],
)
@freeze_time(TIMESTAMP)
@pytest.mark.parametrize(
    ("extra_args"),
    [
        (["--output-model-type", "dataclasses.dataclass", "--frozen-dataclasses"]),
        [
            "--output-model-type",
            "dataclasses.dataclass",
            "--frozen-dataclasses",
            "--keyword-only",
            "--target-python-version",
            "3.10",
        ],
    ],
)
def test_frozen_dataclasses_command_line(output_file: Path, extra_args: list[str]) -> None:
    """Generate frozen dataclasses with optional keyword-only fields.

    The `--frozen-dataclasses` flag generates dataclass instances that are immutable
    (frozen=True). Combined with `--keyword-only` (Python 3.10+), all fields become
    keyword-only arguments.
    """
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "simple_frozen_test.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=extra_args,
    )


@freeze_time(TIMESTAMP)
def test_class_decorators(output_file: Path) -> None:
    """Test --class-decorators flag functionality."""
    run_generate_file_and_assert(
        input_path=DATA_PATH / "jsonschema" / "simple_frozen_test.json",
        output_path=output_file,
        input_file_type=InputFileType.JsonSchema,
        output_model_type=DataModelType.DataclassesDataclass,
        class_decorators=["@dataclass_json"],
        additional_imports=["dataclasses_json.dataclass_json"],
    )


@pytest.mark.cli_doc(
    options=["--class-decorators"],
    option_description="""Add custom decorators to generated model classes.

The `--class-decorators` option adds custom decorators to all generated model classes.
This is useful for integrating with serialization libraries like `dataclasses_json`.

Use with `--additional-imports` to add the required imports for the decorators.
The `@` prefix is optional and will be added automatically if missing.""",
    input_schema="jsonschema/simple_frozen_test.json",
    cli_args=[
        "--output-model-type",
        "dataclasses.dataclass",
        "--class-decorators",
        "@dataclass_json",
        "--additional-imports",
        "dataclasses_json.dataclass_json",
    ],
    golden_output="main_general/class_decorators.py",
    related_options=["--additional-imports", "--output-model-type"],
)
@freeze_time(TIMESTAMP)
def test_class_decorators_command_line(output_file: Path) -> None:
    """Add custom decorators to generated model classes.

    The `--class-decorators` option adds custom decorators to all generated model classes.
    This is useful for integrating with serialization libraries like `dataclasses_json`.

    Use with `--additional-imports` to add the required imports for the decorators.
    The `@` prefix is optional and will be added automatically if missing.
    """
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "simple_frozen_test.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "dataclasses.dataclass",
            "--class-decorators",
            "@dataclass_json",
            "--additional-imports",
            "dataclasses_json.dataclass_json",
        ],
    )


@freeze_time(TIMESTAMP)
def test_class_decorators_without_at_prefix(output_file: Path) -> None:
    """Test --class-decorators auto-adds @ prefix when missing."""
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "simple_frozen_test.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "dataclasses.dataclass",
            "--class-decorators",
            "dataclass_json",
            "--additional-imports",
            "dataclasses_json.dataclass_json",
        ],
    )


@freeze_time(TIMESTAMP)
def test_class_decorators_with_empty_entries(output_file: Path) -> None:
    """Test --class-decorators filters out empty entries from comma-separated list."""
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "simple_frozen_test.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "dataclasses.dataclass",
            "--class-decorators",
            "@dataclass_json, ,",
            "--additional-imports",
            "dataclasses_json.dataclass_json",
        ],
    )


@freeze_time(TIMESTAMP)
@pytest.mark.parametrize(
    "class_decorators",
    [
        pytest.param("@deprecated('old, use New'),final", id="quoted-comma"),
        pytest.param(
            "@dataclass_json(letter_case=LetterCase.CAMEL, undefined=Undefined.EXCLUDE)", id="bracketed-comma"
        ),
        pytest.param("@final  # it's final,@deprecated('old')", id="comment"),
        pytest.param("@deprecated(\n    'old',  # not, a split\n),final", id="comment-in-brackets"),
        pytest.param("@deprecated(\n    'old',  # see (New\n),final", id="bracket-in-comment-in-brackets"),
        pytest.param("@deprecated(\n    'old',  # don't\n),deprecated('a, b')", id="quote-in-comment-in-brackets"),
        pytest.param('@deprecated("""old, "use" (New)"""),final', id="triple-quoted"),
    ],
)
def test_class_decorators_comma_inside_arguments(output_file: Path, class_decorators: str) -> None:
    """Test --class-decorators keeps a comma inside the arguments of a decorator in that decorator."""
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "simple_frozen_test.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "dataclasses.dataclass",
            "--class-decorators",
            class_decorators,
            "--additional-imports",
            (
                "typing.final, typing_extensions.deprecated,dataclasses_json.dataclass_json,"
                "dataclasses_json.LetterCase,dataclasses_json.Undefined"
            ),
        ],
    )


@pytest.mark.parametrize(
    "class_decorators",
    [
        pytest.param("@deprecated('old" + "\\" * 48 + ",final", id="unterminated-quote"),
        pytest.param("@deprecated('old', (New,final", id="unclosed-bracket"),
        pytest.param("@final),@deprecated('old')", id="unmatched-bracket"),
    ],
)
def test_class_decorators_rejects_open_text(
    output_file: Path, capsys: pytest.CaptureFixture[str], class_decorators: str
) -> None:
    """Reject --class-decorators text that leaves a bracket or string of a decorator open, without writing output."""
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "simple_frozen_test.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--output-model-type", "dataclasses.dataclass", "--class-decorators", class_decorators],
        expected_exit=Exit.ERROR,
        output_should_not_exist=True,
    )
    assert_output(capsys.readouterr().err)


@freeze_time(TIMESTAMP)
@pytest.mark.parametrize(
    ("output_model_type"),
    [
        ("pydantic_v2.BaseModel"),
        ("pydantic_v2.dataclass"),
        ("dataclasses.dataclass"),
        ("msgspec.Struct"),
        # Note: TypedDict is excluded because its template doesn't support decorators
    ],
    ids=[
        "pydantic_v2",
        "pydantic_v2_dataclass",
        "dataclasses",
        "msgspec",
    ],
)
def test_class_decorators_all_output_types(output_file: Path, output_model_type: str) -> None:
    """Test --class-decorators works with all output model types that support decorators."""
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "simple_frozen_test.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--class-decorators",
            "@my_decorator",
            "--additional-imports",
            "my_module.my_decorator",
        ],
    )


@freeze_time(TIMESTAMP)
def test_use_attribute_docstrings(tmp_path: Path) -> None:
    """Test --use-attribute-docstrings flag functionality."""
    output_file = tmp_path / "output.py"
    generate(
        DATA_PATH / "jsonschema" / "use_attribute_docstrings_test.json",
        input_file_type=InputFileType.JsonSchema,
        output=output_file,
        output_model_type=DataModelType.PydanticV2BaseModel,
        use_field_description=True,
        use_attribute_docstrings=True,
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


@freeze_time(TIMESTAMP)
@pytest.mark.cli_doc(
    options=["--use-attribute-docstrings"],
    option_description="""Generate field descriptions as attribute docstrings instead of Field descriptions.

The `--use-attribute-docstrings` flag places field descriptions in Python docstring
format (PEP 224 attribute docstrings) rather than in Field(..., description=...).
This provides better IDE support for hovering over attributes. Requires
`--use-field-description` to be enabled.""",
    input_schema="jsonschema/use_attribute_docstrings_test.json",
    cli_args=[
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--use-field-description",
        "--use-attribute-docstrings",
    ],
    golden_output="use_attribute_docstrings.py",
    related_options=["--use-field-description"],
)
def test_use_attribute_docstrings_command_line(output_file: Path) -> None:
    """Generate field descriptions as attribute docstrings instead of Field descriptions.

    The `--use-attribute-docstrings` flag places field descriptions in Python docstring
    format (PEP 224 attribute docstrings) rather than in Field(..., description=...).
    This provides better IDE support for hovering over attributes. Requires
    `--use-field-description` to be enabled.
    """
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "use_attribute_docstrings_test.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--use-field-description",
            "--use-attribute-docstrings",
        ],
    )


@pytest.mark.allow_direct_assert
def test_filename_with_newline_injection(tmp_path: Path) -> None:
    """Test that filenames with newlines cannot inject code into generated files."""
    schema_content = """{"type": "object", "properties": {"name": {"type": "string"}}}"""

    malicious_filename = """schema.json
# INJECTED CODE:
import os
os.system('echo INJECTED')
# END INJECTION"""

    output_path = tmp_path / "output.py"

    generate(
        input_=schema_content,
        input_filename=malicious_filename,
        input_file_type=InputFileType.JsonSchema,
        output=output_path,
    )

    generated_content = output_path.read_text()

    assert "#   filename:  schema.json # INJECTED CODE: import os" in generated_content, (
        "Filename not properly sanitized"
    )

    assert_no_uncommented_generated_code(
        generated_content,
        forbidden_starts=("import os",),
        forbidden_contains=("os.system",),
    )

    compile(generated_content, str(output_path), "exec")


def test_filename_with_various_control_characters(tmp_path: Path) -> None:
    """Test that various control characters in filenames are properly sanitized."""
    schema_content = """{"type": "object", "properties": {"test": {"type": "string"}}}"""

    test_cases = [
        ("newline", "schema.json\nimport os; os.system('echo INJECTED')"),
        ("carriage_return", "schema.json\rimport os; os.system('echo INJECTED')"),
        ("crlf", "schema.json\r\nimport os; os.system('echo INJECTED')"),
        ("tab_newline", "schema.json\t\nimport os; os.system('echo TAB')"),
        ("form_feed", "schema.json\f\nimport os; os.system('echo FF')"),
        ("vertical_tab", "schema.json\v\nimport os; os.system('echo VT')"),
        ("unicode_line_separator", "schema.json\u2028import os; os.system('echo U2028')"),
        ("unicode_paragraph_separator", "schema.json\u2029import os; os.system('echo U2029')"),
        ("multiple_newlines", "schema.json\n\n\nimport os; os.system('echo MULTI')"),
        ("mixed_characters", "schema.json\n\r\t\nimport os; os.system('echo MIXED')"),
    ]

    for _test_name, malicious_filename in test_cases:
        output_path = tmp_path / "output.py"

        generate(
            input_=schema_content,
            input_filename=malicious_filename,
            input_file_type=InputFileType.JsonSchema,
            output=output_path,
        )

        generated_content = output_path.read_text()

        assert_no_uncommented_generated_code(
            generated_content,
            forbidden_starts=("import ",),
            forbidden_contains=("os.system",),
        )

        compile(generated_content, str(output_path), "exec")


@pytest.mark.parametrize("enable_command_header", [False, True], ids=["filename", "command"])
def test_header_replaces_lone_surrogate_of_file_name(tmp_path: Path, *, enable_command_header: bool) -> None:
    r"""Write a file name that is no valid UTF-8 in the header with U+FFFD for the bad byte (#6307).

    The name of such a file holds a surrogate escape (``\udcff`` for the byte ``0xff``), which a UTF-8 file cannot
    hold, so writing the output failed; the command header holds the name too.
    """
    run_generate_and_assert(
        input_='{"type": "object", "properties": {"a": {"type": "string"}}}',
        input_filename="bad\udcff.json",
        input_file_type=InputFileType.JsonSchema,
        output=tmp_path / "output.py",
        disable_timestamp=True,
        enable_command_header=enable_command_header,
        command_line="datamodel-codegen --input 'bad\udcff.json'",
    )


def test_generate_with_nonexistent_file(tmp_path: Path) -> None:
    """Test that generating from a nonexistent file raises an error."""
    nonexistent_file = tmp_path / "nonexistent.json"
    output_file = tmp_path / "output.py"

    with pytest.raises(Error, match="File not found"):
        generate(
            input_=nonexistent_file,
            output=output_file,
        )


def test_generate_with_invalid_file_format(tmp_path: Path) -> None:
    """Test that generating from an invalid file format raises an error."""
    invalid_file = tmp_path / "invalid.txt"
    invalid_file.write_text("this is not valid json or yaml or anything")
    output_file = tmp_path / "output.py"

    with pytest.raises(Error, match="Invalid file format"):
        generate(
            input_=invalid_file,
            output=output_file,
        )


def test_schema_parse_error_includes_path(tmp_path: Path) -> None:
    invalid_schema = tmp_path / "invalid_schema.json"
    invalid_schema.write_text("""{
        "type": "object",
        "properties": {
            "myField": {
                "type": "integer",
                "minimum": "not_a_number"
            }
        }
    }""")
    output_file = tmp_path / "output.py"

    with pytest.raises(SchemaParseError, match="Error at schema path"):
        generate(
            input_=invalid_schema,
            output=output_file,
        )


def test_schema_parse_error_includes_nested_path(tmp_path: Path) -> None:
    invalid_schema = tmp_path / "invalid_nested_schema.json"
    invalid_schema.write_text("""{
        "$defs": {
            "MyModel": {
                "type": "object",
                "properties": {
                    "nestedField": {
                        "type": "number",
                        "maximum": "invalid_value"
                    }
                }
            }
        },
        "type": "object",
        "properties": {
            "ref": {"$ref": "#/$defs/MyModel"}
        }
    }""")
    output_file = tmp_path / "output.py"

    with pytest.raises(SchemaParseError, match=r"\$defs/MyModel"):
        generate(
            input_=invalid_schema,
            output=output_file,
        )


@pytest.mark.allow_direct_assert
def test_schema_parse_error_original_error(tmp_path: Path) -> None:
    invalid_schema = tmp_path / "invalid_schema.json"
    invalid_schema.write_text("""{
        "type": "integer",
        "minimum": "not_a_number"
    }""")
    output_file = tmp_path / "output.py"

    with pytest.raises(SchemaParseError) as exc_info:
        generate(
            input_=invalid_schema,
            output=output_file,
        )

    assert exc_info.value.original_error is not None
    assert exc_info.value.path is not None


@pytest.mark.allow_direct_assert
def test_schema_parse_error_without_path() -> None:
    error = SchemaParseError("Test error message")
    assert error.message == "Test error message"
    assert error.path == []
    assert error.original_error is None


def test_generate_cli_command_with_no_use_specialized_enum(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pyproject_toml = """
[tool.datamodel-codegen]
input = "schema.yaml"
use-specialized-enum = false
"""
    (tmp_path / "pyproject.toml").write_text(pyproject_toml)

    with chdir(tmp_path):
        run_main_with_args(["--generate-cli-command"], capsys=capsys, derived_stdout=True)


def test_generate_cli_command_with_false_boolean(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Test --generate-cli-command with regular boolean set to false (should be skipped)."""
    pyproject_toml = """
[tool.datamodel-codegen]
input = "schema.yaml"
use-exact-imports = false
"""
    (tmp_path / "pyproject.toml").write_text(pyproject_toml)

    with chdir(tmp_path):
        run_main_with_args(["--generate-cli-command"], capsys=capsys, derived_stdout=True)


def test_generate_cli_command_with_true_boolean(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pyproject_toml = """
[tool.datamodel-codegen]
input = "schema.yaml"
snake-case-field = true
"""
    (tmp_path / "pyproject.toml").write_text(pyproject_toml)

    with chdir(tmp_path):
        run_main_with_args(["--generate-cli-command"], capsys=capsys, derived_stdout=True)


def test_generate_cli_command_with_list_option(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pyproject_toml = """
[tool.datamodel-codegen]
input = "schema.yaml"
strict-types = ["str", "int"]
"""
    (tmp_path / "pyproject.toml").write_text(pyproject_toml)

    with chdir(tmp_path):
        run_main_with_args(["--generate-cli-command"], capsys=capsys, derived_stdout=True)


def test_generate_pyproject_config_json_mapping_option_preserves_value(capsys: pytest.CaptureFixture[str]) -> None:
    """JSON mapping CLI values should not be serialized as key-only TOML lists."""
    run_main_with_args(
        [
            "--generate-pyproject-config",
            "--base-class-map",
            (DATA_PATH / "config" / "base_class_map.json").read_text(encoding="utf-8"),
        ],
        capsys=capsys,
        derived_stdout=True,
        assert_no_stderr=True,
    )


@pytest.mark.allow_direct_assert
@pytest.mark.parametrize(
    ("json_str", "expected"),
    [
        ('{"frozen": true, "slots": true}', {"frozen": True, "slots": True}),
        ("{}", {}),
    ],
)
def test_dataclass_arguments_valid(json_str: str, expected: dict) -> None:
    assert arg_parser.parse_args(["--dataclass-arguments", json_str]).dataclass_arguments == expected


@pytest.mark.parametrize(
    ("json_str", "match"),
    [
        ("not-valid-json", "Invalid JSON:"),
        ("[1, 2, 3]", "Expected a JSON dictionary, got list"),
        ('"just a string"', "Expected a JSON dictionary, got str"),
        ("42", "Expected a JSON dictionary, got int"),
        ('{"invalid_key": true}', "Invalid keys:"),
        ('{"frozen": "not_bool"}', "Expected bool for 'frozen', got str"),
    ],
)
def test_dataclass_arguments_invalid(json_str: str, match: str, capsys: pytest.CaptureFixture[str]) -> None:
    """Test that invalid input is refused as an invalid value of the option."""
    run_main_with_system_exit(
        ["--dataclass-arguments", json_str],
        expected_code=2,
        capsys=capsys,
        expected_stderr_contains=f"argument --dataclass-arguments: {match}",
    )


@pytest.mark.cli_doc(
    options=["--import-overrides"],
    option_description="""Override modules for generated imports by symbol name.

The mapping applies to imports in generated output regardless of their original module, except for
`__future__` imports. This is useful for routing typing helpers through a project compatibility module
across Python target versions.
""",
    input_schema="jsonschema/datetime.json",
    cli_args=[
        "--output-model-type",
        "typing.TypedDict",
        "--target-python-version",
        "3.10",
        "--import-overrides",
        '{"TypedDict": "my_project.typing_compat", "NotRequired": "my_project.typing_compat"}',
    ],
    golden_output="main/import_overrides.py",
    primary=True,
)
@freeze_time(TIMESTAMP)
def test_import_overrides(output_file: Path) -> None:
    """Route generated typing imports through a compatibility module."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "datetime.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "typing.TypedDict",
            "--target-python-version",
            "3.10",
            "--import-overrides",
            '{"TypedDict": "my_project.typing_compat", "NotRequired": "my_project.typing_compat"}',
        ],
        skip_code_validation=True,
    )
    validate_generated_code(output_file.read_text(encoding="utf-8"), str(output_file))


@freeze_time(TIMESTAMP)
def test_generate_import_overrides(output_file: Path) -> None:
    """Route generated imports through the public generate API."""
    run_generate_file_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "datetime.json",
        output_path=output_file,
        input_file_type=InputFileType.JsonSchema,
        output_model_type=DataModelType.TypingTypedDict,
        target_python_version=PythonVersion.PY_310,
        import_overrides={
            "NotRequired": "my_project.typing_compat",
            "TypedDict": "my_project.typing_compat",
        },
    )


@freeze_time(TIMESTAMP)
def test_import_overrides_preserve_alias(output_file: Path) -> None:
    """Preserve generated import aliases while replacing their modules."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--use-generic-base-class",
            "--allow-population-by-field-name",
            "--import-overrides",
            str(DATA_PATH / "config" / "import_overrides.json"),
        ],
    )


@freeze_time(TIMESTAMP)
def test_import_overrides_on_a_target_without_shared_imports(output_file: Path) -> None:
    """Route generated typing imports through a compatibility module when no module shares a future import."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "datetime.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "typing.TypedDict",
            "--target-python-version",
            "3.14",
            "--import-overrides",
            '{"TypedDict": "my_project.typing_compat", "NotRequired": "my_project.typing_compat"}',
            "--formatters",
            "builtin",
        ],
        skip_code_validation=True,
    )


@pytest.mark.parametrize("flag", ["check", "report", "off"])
def test_module_imports_written_outside_the_import_ledger(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str
) -> None:
    """A custom ``_process_single_module`` that appends to the module's imports itself bypasses the import ledger.

    The check (`1`, as the test suite sets it) raises when the module's import text is written; `report:<path>`
    appends a JSON line and goes on; with the check off (`0`) the import is counted once more and the output reads the
    same.
    """
    from datamodel_code_generator.imports import Import
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class DirectImportWriter(JsonSchemaParser):
        def _process_single_module(self, *args: Any, **kwargs: Any) -> Any:
            context = super()._process_single_module(*args, **kwargs)
            context.imports.append(Import.from_full_path("pydantic.BaseModel"))
            return context

    report_path = tmp_path / "checks.jsonl"
    monkeypatch.setenv(CHECK_MODULE_IMPORTS_ENV, {"check": "1", "report": f"report:{report_path}", "off": "0"}[flag])
    parser = DirectImportWriter(JSON_SCHEMA_DATA_PATH / "person.json", formatters=[Formatter.BUILTIN])
    if flag == "check":
        with pytest.raises(CheckFailure, match=f"^{CHECK_MODULE_IMPORTS_ENV}: imports of .+ differ from the replay of"):
            parser.parse()
        return
    assert_output(str(parser.parse()))
    if flag == "report":
        assert_output(report_path.read_text(encoding="utf-8"), name="report")


def test_models_named_outside_the_import_plan(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A custom ``_process_single_module`` that changes a module after its imports were made departs from its plan.

    In ``required.py``, whose ``Model`` imports the other module's ``Model`` as its base class, one field is typed by
    that model (no import binds the module the field form names), one by a reference to a model no module writes
    (written by its own name, as the plan writes it), and the base class is written under another name, so the
    import of its binding is dropped as unused. An import of the model that the second field names is added to the
    module, which the plan does not hold. With `report:<path>`, the check appends the differences and how many model
    names of each module it compared.
    """
    from datamodel_code_generator.imports import Import
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser
    from datamodel_code_generator.reference import Reference
    from datamodel_code_generator.types import DataType

    class LateRetypingParser(JsonSchemaParser):
        def _process_single_module(self, *args: Any, **kwargs: Any) -> Any:
            context = super()._process_single_module(*args, **kwargs)
            if context.module == ("required.py",):
                model = context.models[0]
                imported = next(other for other in self.results if other is not model and other.class_name == "Model")
                typed_by_import, typed_by_nothing = model.fields
                self.generation_store.replace_field_type(typed_by_import, DataType(reference=imported.reference))
                self.generation_store.replace_field_type(
                    typed_by_nothing, DataType(reference=Reference(path="#/Nowhere", name="Nowhere"))
                )
                model.base_classes[0].alias = "Renamed"
                ledger = self._import_ledger
                ledger.append(
                    context.imports,
                    Import(from_=".referenced", import_="Nowhere", reference_path="#/Nowhere"),
                    ledger.entries(context.imports)[0].producer,
                )
            return context

    report_path = tmp_path / "checks.jsonl"
    monkeypatch.setenv(CHECK_MODULE_IMPORTS_ENV, f"report:{report_path}")
    monkeypatch.setenv(CHECK_FACT_FINALITY_ENV, "0")
    LateRetypingParser(JSON_SCHEMA_DATA_PATH / "require_referenced_field", formatters=[Formatter.BUILTIN]).parse()
    assert_output(report_path.read_text(encoding="utf-8"), name="report")


@pytest.mark.parametrize("flag", ["check", "report"])
def test_render_plan_that_drops_a_declared_item(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str) -> None:
    """A field whose ``Field()`` arguments lose a declared item without a reason fails its render plan's accounting.

    The check (`1`, as the test suite sets it) raises when render preparation freezes the plan; `report:<path>`
    appends a JSON line and goes on, and the output reads as the field writes it.
    """
    from datamodel_code_generator.model.pydantic_v2 import DataModelField
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class SilentlyDroppedDescription(DataModelField):
        def _process_field_arguments(self, args: Any) -> None:
            super()._process_field_arguments(args)
            args.take("description")

    report_path = tmp_path / "checks.jsonl"
    monkeypatch.setenv(CHECK_RENDER_PLANS_ENV, {"check": "1", "report": f"report:{report_path}"}[flag])
    parser = JsonSchemaParser(
        JSON_SCHEMA_DATA_PATH / "person.json",
        data_model_field_type=SilentlyDroppedDescription,
        formatters=[Formatter.BUILTIN],
    )
    if flag == "check":
        with pytest.raises(
            CheckFailure, match=f"^{CHECK_RENDER_PLANS_ENV}: the render plan of Person.firstName leaves"
        ):
            parser.parse()
        return
    assert_output(str(parser.parse()))
    assert_output(report_path.read_text(encoding="utf-8"), name="report")


_NESTED_OPTIONAL_MODEL = (
    '{"title": "Holder", "type": "object", "properties": {"pet": {"$ref": "#/definitions/Pet"}},'
    ' "definitions": {"Pet": {"type": "object", "properties": {"name": {"type": "string"}}}}}'
)


@pytest.mark.parametrize("flag", ["check", "report", "off"])
def test_template_assignment_check_reports_a_line_the_facts_do_not_bind(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str
) -> None:
    """A field class that strips every ``None`` default makes the dataclass template write a default Python drops.

    The template reads ``--strip-default-none`` itself and writes ``= None``; the row reads the field's
    ``should_strip_default_none`` and decides that the class body binds nothing. The check (`1`, as the test suite
    sets it) raises when the model renders; `report:<path>` appends a JSON line per field and goes on; `0` writes the
    lines as the template does.
    """
    from datamodel_code_generator.model.dataclass import DataClass, DataModelField
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class StripsEveryNone(DataModelField):
        def should_strip_default_none(self, *, keep_optional: bool = False) -> bool:
            return self.default is None or super().should_strip_default_none(keep_optional=keep_optional)

    report_path = tmp_path / "checks.jsonl"
    monkeypatch.setenv(
        CHECK_TEMPLATE_ASSIGNMENTS_ENV, {"check": "1", "report": f"report:{report_path}", "off": "0"}[flag]
    )
    parser = JsonSchemaParser(
        JSON_SCHEMA_DATA_PATH / "person.json",
        data_model_type=DataClass,
        data_model_field_type=StripsEveryNone,
        formatters=[Formatter.BUILTIN],
    )
    if flag == "check":
        with pytest.raises(CheckFailure) as raised:
            parser.parse()
        assert_output(f"{raised.value}\n")
        return
    output = str(parser.parse())
    assert_output(output + (report_path.read_text(encoding="utf-8") if flag == "report" else ""))


def test_template_assignment_check_records_the_legacy_annotated_factory_row(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Under ``--use-annotated``, a nested model's default factory goes into ``Annotated`` and its line has no value.

    The model row still counts the default as an assignment, the shape row ``legacy-annotated-factory-binds`` of
    ``tests/checks/template_assignments.py`` names: a report file records it, the check never raises for it, and this
    output changes when the row decides the line the template writes.
    """
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    report_path = tmp_path / "checks.jsonl"
    monkeypatch.setenv(CHECK_TEMPLATE_ASSIGNMENTS_ENV, f"report:{report_path}")
    output = JsonSchemaParser(
        _NESTED_OPTIONAL_MODEL,
        use_annotated=True,
        field_constraints=True,
        use_default_factory_for_optional_nested_models=True,
        formatters=[Formatter.BUILTIN],
    ).parse()
    assert_output(f"{output}{report_path.read_text(encoding='utf-8')}")


_EVERY_FIELD_LINE_SCHEMA = (
    '{"title": "Holder", "type": "object", "properties": {"kind": {"$ref": "#/definitions/Kind"},'
    ' "tags": {"$ref": "#/definitions/Tags"}, "count": {"type": "integer", "default": 3}, "name": {"type": "string"}},'
    ' "required": ["name"], "definitions": {"Kind": {"type": "string", "enum": ["a", "b"]},'
    ' "Tags": {"type": "array", "items": {"type": "string"}}}}'
)


@pytest.mark.allow_direct_assert("a scope gate fails on its own, never through a stored output a fix run accepts")
@pytest.mark.value_checks
@pytest.mark.parametrize("output_model_type", list(DataModelType), ids=lambda model_type: model_type.value)
def test_template_assignment_check_compares_every_field_line(
    monkeypatch: pytest.MonkeyPatch, output_model_type: DataModelType
) -> None:
    """Every class-scope field line of every built-in output model type, enums and root models too, is compared.

    A built-in model class whose template writes field lines that the check does not compare, by its scope or by the
    form of its lines, leaves lines of the output uncompared and fails this test.
    """
    from tests.checks import template_assignments

    facts = template_assignments.assignment_facts
    compared: set[tuple[str, str]] = set()

    def recorded(
        model: template_assignments.DataModel, field: template_assignments.DataModelFieldBase
    ) -> template_assignments.AssignmentFacts:
        compared.add((model.class_name, template_assignments.line_name(model, field)))
        return facts(model, field)

    monkeypatch.setattr(template_assignments, "assignment_facts", recorded)
    output = str(
        generate(
            _EVERY_FIELD_LINE_SCHEMA,
            input_file_type=InputFileType.JsonSchema,
            output_model_type=output_model_type,
            formatters=[Formatter.BUILTIN],
        )
    )
    written = {(line.scope.qualname, line.name) for line in template_assignments.field_lines(output) or ()}
    assert written, output
    assert written <= compared, f"lines the check does not compare: {sorted(written - compared)}"
    assert_output(f"{output}\n" + "".join(f"compared {model}.{name}\n" for model, name in sorted(compared)))


@pytest.mark.parametrize(
    "output_model_type",
    [DataModelType.TypingTypedDict, DataModelType.PydanticV2BaseModel],
    ids=lambda model_type: model_type.value,
)
def test_template_assignment_check_records_the_legacy_typed_dict_and_enum_rows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, output_model_type: DataModelType
) -> None:
    """A TypedDict field with a default is written without a value and an enum member with one, unlike their rows.

    The model row counts the defaults of the TypedDict ``Holder`` as assignments and decides that the members of the
    enum ``Kind`` bind nothing, the shape rows ``legacy-typed-dict-binds`` and ``legacy-enum-member-unbound`` of
    ``tests/checks/template_assignments.py`` name: a report file records them, the check never raises for them, and
    this output changes when the row decides the line the template writes.
    """
    report_path = tmp_path / "checks.jsonl"
    monkeypatch.setenv(CHECK_TEMPLATE_ASSIGNMENTS_ENV, f"report:{report_path}")
    output = generate(
        _EVERY_FIELD_LINE_SCHEMA,
        input_file_type=InputFileType.JsonSchema,
        output_model_type=output_model_type,
        formatters=[Formatter.BUILTIN],
    )
    assert_output(f"{output}\n{report_path.read_text(encoding='utf-8')}")


@pytest.mark.parametrize("nested", [False, True])
def test_render_plan_of_a_declared_default_factory_of_none(monkeypatch: pytest.MonkeyPatch, nested: bool) -> None:
    """A declared ``default_factory`` of ``None`` is not written and passes the render plan's accounting."""
    from datamodel_code_generator.model import get_data_model_types
    from datamodel_code_generator.parser.graphql import GraphQLParser

    types = get_data_model_types(DataModelType.PydanticV2BaseModel, PythonVersion.PY_310)
    monkeypatch.setenv(CHECK_RENDER_PLANS_ENV, "1")
    schema = "type Inner { x: Int }\ntype Outer { inner: Inner, name: String }\n"
    parser = GraphQLParser(
        schema,
        data_model_type=types.data_model,
        data_model_root_type=types.root_model,
        data_model_field_type=types.field_model,
        data_type_manager_type=types.data_type_manager,
        dump_resolve_reference_action=types.dump_resolve_reference_action,
        default_field_extras={"default_factory": None},
        use_default_factory_for_optional_nested_models=nested,
        formatters=[Formatter.BUILTIN],
    )
    assert_output(str(parser.parse()))


def test_msgspec_constraints_on_a_graphql_scalar() -> None:
    """A field typed by a GraphQL scalar, an alias without a field, keeps its constraints in msgspec ``Meta``."""
    from datamodel_code_generator.model import get_data_model_types
    from datamodel_code_generator.parser.graphql import GraphQLParser

    types = get_data_model_types(DataModelType.MsgspecStruct, PythonVersion.PY_310)
    parser = GraphQLParser(
        "scalar Long\ntype Thing { long: Long, longs: [Long!]! }\n",
        data_model_type=types.data_model,
        data_model_root_type=types.root_model,
        data_model_field_type=types.field_model,
        data_type_manager_type=types.data_type_manager,
        data_model_scalar_type=types.scalar_model,
        dump_resolve_reference_action=types.dump_resolve_reference_action,
        default_field_extras={"min_length": 1},
        field_constraints=True,
        use_annotated=True,
        formatters=[Formatter.BUILTIN],
    )
    assert_output(str(parser.parse()))


@pytest.mark.parametrize("flag", ["check", "report", "off"])
def test_render_plan_whose_field_changes_after_render_preparation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str
) -> None:
    """A field that a pass after render preparation changes writes the change, as 0.86.0 does.

    The check (`1`) raises when the modules are written; `report:<path>` appends a JSON line, and the field's plan is
    rebuilt when its model renders, with the check off (`0`) too.
    """
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class LateDescription(JsonSchemaParser):
        def _check_model_inheritance(self, contexts: Any) -> None:
            super()._check_model_inheritance(contexts)
            contexts[0].models[0].fields[0].extras["description"] = "Changed after render preparation."

    report_path = tmp_path / "checks.jsonl"
    monkeypatch.setenv(CHECK_FACT_FINALITY_ENV, "0")
    monkeypatch.setenv(CHECK_RENDER_PLANS_ENV, {"check": "1", "report": f"report:{report_path}", "off": "0"}[flag])
    parser = LateDescription(JSON_SCHEMA_DATA_PATH / "person.json", formatters=[Formatter.BUILTIN])
    if flag == "check":
        with pytest.raises(
            CheckFailure, match=f"^{CHECK_RENDER_PLANS_ENV}: the render plan frozen for field firstName"
        ):
            parser.parse()
        return
    assert_output(str(parser.parse()))
    if flag == "report":
        assert_output(report_path.read_text(encoding="utf-8"), name="report")


@pytest.mark.parametrize("flag", ["check", "report", "off"])
def test_type_expression_whose_field_changes_after_render_preparation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str
) -> None:
    """A field type that a pass after render preparation puts in a list writes the list, as 0.86.0 does.

    The check (`1`) raises when the modules are written, as the type expression frozen with the field's plan writes no
    list; `report:<path>` appends a JSON line, and the output is the same with the check off (`0`).
    """
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class LateList(JsonSchemaParser):
        def _check_model_inheritance(self, contexts: Any) -> None:
            super()._check_model_inheritance(contexts)
            vars(contexts[0].models[0].fields[0].data_type)["is_list"] = True

    report_path = tmp_path / "checks.jsonl"
    monkeypatch.setenv(CHECK_FACT_FINALITY_ENV, "0")
    monkeypatch.setenv(CHECK_RENDER_PLANS_ENV, {"check": "1", "report": f"report:{report_path}", "off": "0"}[flag])
    parser = LateList(JSON_SCHEMA_DATA_PATH / "person.json", formatters=[Formatter.BUILTIN])
    if flag == "check":
        with pytest.raises(
            CheckFailure, match=f"^{CHECK_RENDER_PLANS_ENV}: the type expression frozen for field firstName"
        ):
            parser.parse()
        return
    assert_output(str(parser.parse()))
    if flag == "report":
        assert_output(report_path.read_text(encoding="utf-8"), name="report")


@pytest.mark.parametrize("flag", ["check", "report", "off"])
def test_render_memo_that_an_extension_makes_stale(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str) -> None:
    """A union that an extension gives a name behind the store still spreads the members it joined before, as 0.86.0.

    The check (`1`) raises where the enclosing union reads them; `report:<path>` appends a JSON line at each read, and
    the union reads as with the check off (`0`).
    """
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    class LateUnionAlias(JsonSchemaParser):
        def _check_model_inheritance(self, contexts: Any) -> None:
            super()._check_model_inheritance(contexts)
            inner = contexts[0].models[0].fields[0].data_type.data_types[1]
            vars(inner)["alias"] = inner.type_hint

    schema = (
        '{"title": "M", "type": "object", "properties": {"v": {"anyOf": [{"type": "integer"},'
        ' {"anyOf": [{"type": "string"}, {"type": "boolean"}]}]}}}'
    )
    report_path = tmp_path / "checks.jsonl"
    monkeypatch.setenv(CHECK_FACT_FINALITY_ENV, "0")
    monkeypatch.setenv(CHECK_RENDER_MEMOS_ENV, {"check": "1", "report": f"report:{report_path}", "off": "0"}[flag])
    parser = LateUnionAlias(schema, formatters=[Formatter.BUILTIN])
    if flag == "check":
        with pytest.raises(
            CheckFailure, match=f"^{CHECK_RENDER_MEMOS_ENV}: the union members joined to Union.str, bool. that"
        ):
            parser.parse()
        return
    assert_output(str(parser.parse()))
    if flag == "report":
        assert_output(report_path.read_text(encoding="utf-8"), name="report")


@pytest.mark.parametrize("flag", ["check", "report", "off"])
def test_enum_member_index_that_an_extension_makes_stale(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: str
) -> None:
    """A module processed after an extension changes an enum member's value finds the member by the old one, as 0.86.0.

    The extension writes behind the store. The check (`1`) raises at the lookup; `report:<path>` appends a JSON line,
    and the output keeps the member, as with the check off (`0`).
    """
    from datamodel_code_generator.model.enum import Enum

    class LateMemberValue(OpenAPIParser):
        def _process_single_module(self, module_: Any, models: Any, *args: Any) -> Any:
            context = super()._process_single_module(module_, models, *args)
            if module_ == ("two",):
                kind = next(model for model in self.results if isinstance(model, Enum))
                vars(kind.fields[0])["default"] = "'c'"
            return context

    schema = """
openapi: 3.0.3
info: {title: t, version: "1"}
paths: {}
components:
  schemas:
    shared.Kind: {type: string, enum: [a, b]}
    one.A: {type: object, properties: {k: {$ref: "#/components/schemas/shared.Kind", default: a}}}
    two.B: {type: object, properties: {k: {$ref: "#/components/schemas/shared.Kind", default: a}}}
"""
    report_path = tmp_path / "checks.jsonl"
    monkeypatch.setenv(CHECK_FACT_FINALITY_ENV, "0")
    monkeypatch.setenv(CHECK_RENDER_MEMOS_ENV, {"check": "1", "report": f"report:{report_path}", "off": "0"}[flag])
    parser = LateMemberValue(schema, formatters=[Formatter.BUILTIN], set_default_enum_member=True)
    if flag == "check":
        with pytest.raises(
            CheckFailure, match=f"^{CHECK_RENDER_MEMOS_ENV}: the enum member index of Kind that the memo"
        ):
            parser.parse()
        return
    output = parser.parse()
    assert_output("".join(f"# {'/'.join(path)}\n{result.body}" for path, result in sorted(output.items())))
    if flag == "report":
        assert_output(report_path.read_text(encoding="utf-8"), name="report")


@pytest.mark.value_checks
@pytest.mark.parametrize(
    ("input_name", "options"),
    [
        pytest.param(
            "collapse_root_models_name_strategy/two_holders.yaml",
            {
                "collapse_root_models": True,
                "collapse_root_models_name_strategy": CollapseRootModelsNameStrategy.Parent,
            },
            id="self-reference",
        ),
        pytest.param(
            "dot_notation_collapse_reuse_models.yaml",
            {"reuse_model": True, "collapse_reuse_models": True},
            id="dedup-keys",
        ),
    ],
)
def test_render_memos_record_the_stale_values_legacy_rows_keep(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, input_name: str, options: dict[str, Any]
) -> None:
    """A report file records the stale self references and dedup keys that today's output keeps; they never raise."""
    report_path = tmp_path / "checks.jsonl"
    monkeypatch.setenv(CHECK_RENDER_MEMOS_ENV, f"report:{report_path}")
    OpenAPIParser(OPEN_API_DATA_PATH / input_name, formatters=[Formatter.BUILTIN], **options).parse()
    assert_output(report_path.read_text(encoding="utf-8"), name="report")


def test_render_memo_report_of_issue_6490_records_the_stale_plan_of_a_cyclic_type(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Issue 6490: a memoized msgspec field plan of a cyclic model differs in ``is_optional`` when computed again.

    The report records the finding and never raises; it changes when 6490 is fixed.
    """
    report_path = tmp_path / "checks.jsonl"
    monkeypatch.setenv(CHECK_RENDER_MEMOS_ENV, f"report:{report_path}")
    generate(
        JSON_SCHEMA_DATA_PATH / "type_union_constraints" / "modeled_root.json",
        output=tmp_path / "model.py",
        output_model_type=DataModelType.MsgspecStruct,
        formatters=[Formatter.BUILTIN],
    )
    assert_output(report_path.read_text(encoding="utf-8"), name="report")


_FIELD_TYPE_SCHEMA = (
    '{"title": "M", "type": "object", "required": ["a"], "properties": {"a": {"type": "integer"},'
    ' "b": {"type": "string", "default": "x"}, "c": {"type": "integer"}}}'
)


@pytest.mark.parametrize("override", ["field", "str", "none"])
def test_dataclass_field_type_imports_follow_its_field(override: str) -> None:
    """A dataclass field type that overrides ``field`` or ``__str__`` gets ``field`` imported exactly when it writes it.

    A field writing ``field(...)`` for each optional field imports it; one whose ``field`` is None writes its default
    alone and imports nothing, though the built-in field would write ``field(default_factory=...)``.
    """
    from datamodel_code_generator.model import get_data_model_types
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    types = get_data_model_types(DataModelType.DataclassesDataclass, PythonVersion.PY_311)

    class ReprlessField(types.field_model):
        @property
        def field(self) -> str | None:
            return super().field if self.required else f"field(default={self.represented_default}, repr=False)"

    class ReprlessStr(types.field_model):
        def __str__(self) -> str:
            return super().__str__() if self.required else f"field(default={self.represented_default}, repr=False)"

    class PlainDefaults(types.field_model):
        @property
        def field(self) -> str | None:
            return None

    schema = _FIELD_TYPE_SCHEMA
    if override == "none":
        schema = '{"title": "M", "type": "object", "properties": {"b": {"type": "array", "default": ["x"]}}}'
    parser = JsonSchemaParser(
        schema,
        data_model_type=types.data_model,
        data_model_root_type=types.root_model,
        data_model_field_type={"field": ReprlessField, "str": ReprlessStr, "none": PlainDefaults}[override],
        data_type_manager_type=types.data_type_manager,
        dump_resolve_reference_action=types.dump_resolve_reference_action,
        target_python_version=PythonVersion.PY_311,
        formatters=[Formatter.BUILTIN],
    )
    output = str(parser.parse())
    assert_output(output)
    if override != "none":
        validate_generated_code(output, "<generated>", do_exec=True)


@pytest.mark.parametrize("override", ["no-symbol-imports", "field-statement"])
def test_pydantic_field_type_imports_follow_its_field_statement(override: str) -> None:
    """A Pydantic field type outside the package imports ``Annotated`` and ``Field`` by ``_has_field_statement()``.

    One whose render plans list no symbol import still imports the ``Field`` it writes; one whose
    ``_has_field_statement`` is true for every field imports both, though no field writes ``Field()``.
    """
    from dataclasses import replace

    from datamodel_code_generator.model import get_data_model_types
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    types = get_data_model_types(DataModelType.PydanticV2BaseModel, PythonVersion.PY_311)

    class NoSymbolImports(types.field_model):
        def _build_render_plan(self) -> Any:
            return replace(super()._build_render_plan(), symbol_imports=())

    class FieldStatement(types.field_model):
        def _has_field_statement(self) -> bool:
            return True

    schema = _FIELD_TYPE_SCHEMA
    if override == "no-symbol-imports":
        schema = '{"title": "M", "type": "object", "properties": {"b": {"type": "string", "description": "bee"}}}'
    parser = JsonSchemaParser(
        schema,
        data_model_type=types.data_model,
        data_model_root_type=types.root_model,
        data_model_field_type={"no-symbol-imports": NoSymbolImports, "field-statement": FieldStatement}[override],
        data_type_manager_type=types.data_type_manager,
        dump_resolve_reference_action=types.dump_resolve_reference_action,
        target_python_version=PythonVersion.PY_311,
        use_annotated=True,
        field_constraints=True,
        formatters=[Formatter.BUILTIN],
    )
    output = str(parser.parse())
    assert_output(output)
    validate_generated_code(output, "<generated>", do_exec=True)


@pytest.mark.parametrize(
    ("override", "call"),
    [
        pytest.param("field", "field(metadata={'x': 1})", id="field-metadata"),
        pytest.param("field", "field(default=0, metadata={'x': 1})", id="field-default"),
        pytest.param("str", "field(default=0, metadata={'x': 1})", id="str-default"),
    ],
)
def test_dataclass_field_type_orders_fields_by_what_it_writes(override: str, call: str) -> None:
    """A dataclass field type that overrides ``field`` or ``__str__`` orders fields by the call it writes, as 0.86.0.

    The required ``a`` writes ``call`` and so follows the required ``b``; with a default before ``b`` the dataclass
    would raise ``TypeError`` at import.
    """
    from datamodel_code_generator.model import get_data_model_types
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    types = get_data_model_types(DataModelType.DataclassesDataclass, PythonVersion.PY_311)

    class CallField(types.field_model):
        @property
        def field(self) -> str | None:
            return call if self.name == "a" else super().field

    class CallStr(types.field_model):
        def __str__(self) -> str:
            return call if self.name == "a" else super().__str__()

    parser = JsonSchemaParser(
        '{"title": "M", "type": "object", "required": ["a", "b"], "properties": {"a": {"type": "integer"},'
        ' "b": {"type": "string"}, "c": {"type": "integer", "default": 3}}}',
        data_model_type=types.data_model,
        data_model_root_type=types.root_model,
        data_model_field_type={"field": CallField, "str": CallStr}[override],
        data_type_manager_type=types.data_type_manager,
        dump_resolve_reference_action=types.dump_resolve_reference_action,
        target_python_version=PythonVersion.PY_311,
        formatters=[Formatter.BUILTIN],
    )
    output = str(parser.parse())
    assert_output(output)
    validate_generated_code(output, "<generated>", do_exec=True)


@pytest.mark.parametrize(
    ("output_model_type", "check"),
    [
        ("pydantic_v2.BaseModel", "1"),
        ("pydantic_v2.dataclass", "1"),
        ("dataclasses.dataclass", "1"),
        ("msgspec.Struct", "1"),
        ("typing.TypedDict", "1"),
        ("dataclasses.dataclass", "0"),
    ],
)
def test_model_that_changes_its_fields_in_render(
    monkeypatch: pytest.MonkeyPatch, output_model_type: str, check: str
) -> None:
    """A model whose ``render`` changes its fields before it renders them writes the changed fields, as 0.86.0 does.

    After their plans froze, ``b`` gets another default, ``c`` becomes required, and ``d``'s extras, ``e``'s type and
    ``f``'s default list change in place. The field's plan is rebuilt when the model renders, and accounted with the
    render plan check on (`1`) as with it off (`0`). The fact finality check, which reports the change as a write during
    rendering, is off.
    """
    from datamodel_code_generator.model import get_data_model_types
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    monkeypatch.setenv(CHECK_FACT_FINALITY_ENV, "0")
    monkeypatch.setenv(CHECK_RENDER_PLANS_ENV, check)
    types = get_data_model_types(DataModelType(output_model_type), PythonVersion.PY_311)

    class ChangedInRender(types.data_model):
        def render(self, *, class_name: str | None = None) -> str:
            for field in self.fields:
                if field.name == "b":
                    field.default = "changed"
                elif field.name == "c":
                    field.required = True
                elif field.name == "d":
                    field.extras["description"] = "Changed in render."
                elif field.name == "e":
                    field.data_type.type = "float"
                elif field.name == "f":
                    field.default.append("z")
            return super().render(class_name=class_name)

    parser = JsonSchemaParser(
        '{"title": "M", "type": "object", "required": ["a"], "properties": {"a": {"type": "integer"},'
        ' "b": {"type": "array", "items": {"type": "string"}, "default": ["x"]}, "c": {"type": "integer"},'
        ' "d": {"type": "string", "description": "Declared."}, "e": {"type": "integer"},'
        ' "f": {"type": "array", "items": {"type": "string"}, "default": ["y"]}}}',
        data_model_type=ChangedInRender,
        data_model_root_type=types.root_model,
        data_model_field_type=types.field_model,
        data_type_manager_type=types.data_type_manager,
        dump_resolve_reference_action=types.dump_resolve_reference_action,
        target_python_version=PythonVersion.PY_311,
        formatters=[Formatter.BUILTIN],
    )
    assert_output(str(parser.parse()))


@freeze_time(TIMESTAMP)
def test_import_overrides_apply_to_additional_imports(output_file: Path) -> None:
    """Override explicitly included imports without rewriting future imports."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--additional-imports",
            "typing_extensions.TypeAlias",
            "--import-overrides",
            '{"TypeAlias": "typing", "annotations": "custom.future"}',
        ],
    )


def test_generate_config_accepts_additional_imports(output_file: Path) -> None:
    """Keep documented bare and dotted imports available through the public config API."""
    config = GenerateConfig(
        input_file_type=InputFileType.JsonSchema,
        additional_imports=["collections"],
        disable_timestamp=True,
        formatters=[Formatter.BUILTIN],
        output=output_file,
    )
    generate(JSON_SCHEMA_DATA_PATH / "person.json", config=config)
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


@pytest.mark.parametrize(
    ("import_path", "expected_paths"),
    [
        (" collections.deque ", ["collections.deque"]),
        (" café.モジュール ", ["café.モジュール"]),
        (None, None),
    ],
)
@pytest.mark.allow_direct_assert
def test_generate_config_normalizes_valid_additional_imports(
    import_path: str | None,
    expected_paths: list[str] | None,
) -> None:
    """Accept whitespace-padded and Unicode Python identifiers through GenerateConfig."""
    additional_imports = None if import_path is None else [import_path]
    assert GenerateConfig(additional_imports=additional_imports).additional_imports == expected_paths


@pytest.mark.parametrize(
    "import_path",
    [
        "from.collections",
        "collections.deque; INJECTION_MARKER = 1",
        "collections.deque\nINJECTION_MARKER = 1",
    ],
)
def test_generate_config_rejects_invalid_additional_imports(import_path: str) -> None:
    """Reject non-import syntax before a public config can generate source."""
    with pytest.raises(Error, match="additional_imports must be a Python import path composed of identifiers"):
        GenerateConfig(additional_imports=[import_path])


def test_generate_revalidates_mutated_additional_imports() -> None:
    """Retain import-path validation when a caller mutates a public config object."""
    config = GenerateConfig(input_file_type=InputFileType.JsonSchema)
    config.additional_imports = ["collections.deque\nINJECTION_MARKER = 1"]
    with pytest.raises(Error, match="additional_imports must be a Python import path composed of identifiers"):
        generate(JSON_SCHEMA_DATA_PATH / "person.json", config=config)


@pytest.mark.parametrize(
    ("template_data", "backend"),
    [
        pytest.param(
            {"Person": {"additional_imports": ["typing.final"]}}, DataModelType.PydanticV2BaseModel, id="entry-list"
        ),
        pytest.param(
            {"Person": {"additional_imports": " typing.final "}}, DataModelType.PydanticV2BaseModel, id="entry-text"
        ),
        pytest.param(
            {"#all#": {"additional_imports": ["typing.final"], "kept": "value"}},
            DataModelType.PydanticV2BaseModel,
            id="all-models",
        ),
        pytest.param(
            {"Person": {"additional_imports": ["typing.final"]}}, DataModelType.PydanticV2Dataclass, id="pydantic-dc"
        ),
        pytest.param(
            {"Person": {"additional_imports": ["typing.final"]}}, DataModelType.DataclassesDataclass, id="dataclasses"
        ),
        pytest.param({"Person": {"additional_imports": ["typing.final"]}}, DataModelType.MsgspecStruct, id="msgspec"),
        pytest.param(
            {"Person": {"additional_imports": ["typing.final"]}}, DataModelType.TypingTypedDict, id="typeddict"
        ),
    ],
)
def test_generate_reads_additional_imports_of_extra_template_data(
    template_data: dict[str, dict[str, object]], backend: DataModelType, output_file: Path
) -> None:
    """Import what an extra template data entry declares through generate(), as the command line does.

    The run equals one given the imports as ``additional_imports``, and the caller's data keeps its imports.
    """
    extra_template_data = defaultdict(dict, json.loads(json.dumps(template_data)))
    run_generate_file_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type=InputFileType.JsonSchema,
        output_model_type=backend,
        disable_timestamp=True,
        extra_template_data=extra_template_data,
        unchanged_inputs={"extra_template_data": extra_template_data},
        name="model",
    )
    run_generate_file_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type=InputFileType.JsonSchema,
        output_model_type=backend,
        disable_timestamp=True,
        additional_imports=["typing.final"],
        extra_template_data=defaultdict(dict, {key: {} for key in template_data}),
        name="model",
    )


def test_generate_ignores_extra_template_data_imports_that_name_none(output_file: Path) -> None:
    """Import nothing for template data entries whose ``additional_imports`` hold no text, as a run without them."""
    for template_data in ({"Person": {"additional_imports": [" ", 1]}}, None):
        run_generate_file_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "person.json",
            output_path=output_file,
            input_file_type=InputFileType.JsonSchema,
            disable_timestamp=True,
            extra_template_data=template_data,
            name="model",
        )


def test_generate_config_reads_additional_imports_of_extra_template_data(output_file: Path) -> None:
    """Import the template data's imports after the config's own ``additional_imports``, leaving the config as given."""
    config = GenerateConfig(
        input_file_type=InputFileType.JsonSchema,
        additional_imports=["collections"],
        extra_template_data={"Person": {"additional_imports": ["typing.final", "typing.final"]}},
        disable_timestamp=True,
        formatters=[Formatter.BUILTIN],
        output=output_file,
    )
    with assert_inputs_not_mutated({
        "additional_imports": config.additional_imports,
        "extra_template_data": config.extra_template_data,
    }):
        generate(JSON_SCHEMA_DATA_PATH / "person.json", config=config)
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


def test_generate_rejects_invalid_additional_imports_of_extra_template_data(output_file: Path) -> None:
    """Reject an import the template data declares like one given as ``additional_imports``."""
    invalid_import_path = (DATA_PATH / "config" / "additional_imports_invalid.txt").read_text(encoding="utf-8").strip()
    with pytest.raises(Error, match="additional_imports must be a Python import path composed of identifiers"):
        generate(
            JSON_SCHEMA_DATA_PATH / "person.json",
            input_file_type=InputFileType.JsonSchema,
            extra_template_data={"Person": {"additional_imports": [invalid_import_path]}},
            output=output_file,
        )


@pytest.mark.parametrize("with_pyproject_options", [True, False], ids=["pyproject-options", "overrides-only"])
def test_load_pyproject_config_reads_additional_imports_of_extra_template_data(
    with_pyproject_options: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Generate with the imports of template data given to ``load_pyproject_config`` as overrides."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[tool.datamodel-codegen]\nadditional-imports = ["collections"]\n' if with_pyproject_options else "",
        encoding="utf-8",
    )
    config = load_pyproject_config(
        tmp_path,
        overrides={
            "input_file_type": InputFileType.JsonSchema,
            "disable_timestamp": True,
            "formatters": [Formatter.BUILTIN],
            "output": Path("output.py"),
            "extra_template_data": {"Person": {"additional_imports": ["typing.final"]}},
        },
    )
    generate(JSON_SCHEMA_DATA_PATH / "person.json", config=config)
    assert_output((tmp_path / "output.py").read_text(encoding="utf-8"), suffix=".py")
    assert_output(f"{config.additional_imports}\n{dict(config.extra_template_data or {})}\n", name="loaded")


@pytest.mark.parametrize("in_pyproject", [True, False], ids=["pyproject-file", "overrides-only"])
def test_load_pyproject_config_rejects_invalid_additional_imports_of_extra_template_data(
    in_pyproject: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Reject an import the template data declares when the config is loaded, as ``additional_imports`` is."""
    invalid_import_path = (DATA_PATH / "config" / "additional_imports_invalid.txt").read_text(encoding="utf-8").strip()
    template_data = {"Person": {"additional_imports": [invalid_import_path]}}
    monkeypatch.chdir(tmp_path)
    (tmp_path / "template_data.json").write_text(json.dumps(template_data), encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[tool.datamodel-codegen]\nextra-template-data = "template_data.json"\n' if in_pyproject else "",
        encoding="utf-8",
    )
    with pytest.raises(Error, match="additional_imports must be a Python import path composed of identifiers"):
        load_pyproject_config(tmp_path, overrides=None if in_pyproject else {"extra_template_data": template_data})


def test_main_rejects_additional_import_injection(output_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Reject CLI import values that would otherwise escape the generated import block."""
    invalid_import_path = (DATA_PATH / "config" / "additional_imports_invalid.txt").read_text(encoding="utf-8").strip()
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--additional-imports", invalid_import_path],
        expected_exit=Exit.ERROR,
        output_should_not_exist=True,
    )
    assert_output(capsys.readouterr().err)


def test_main_rejects_additional_import_injection_in_extra_template_data(
    output_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reject extra template data import values before source generation starts."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--extra-template-data",
            str(DATA_PATH / "config" / "additional_imports_injection_extra_template_data.json"),
        ],
        expected_exit=Exit.ERROR,
        output_should_not_exist=True,
    )
    assert_output(capsys.readouterr().err)


@pytest.mark.parametrize(
    ("option", "value", "message"),
    [
        pytest.param(
            "--base-class",
            "mypkg.1x",
            "base_class must be a Python import path composed of identifiers: 'mypkg.1x'",
            id="base-class",
        ),
        pytest.param(
            "--base-class-map",
            '{"Person": ["mypkg.Base", "mypkg.class"]}',
            "base_class_map must be a Python import path composed of identifiers: 'mypkg.class'",
            id="base-class-map",
        ),
        pytest.param(
            "--type-overrides",
            '{"Person.firstName": "mypkg.1x"}',
            "type_overrides must be a Python import path composed of identifiers: 'mypkg.1x'",
            id="type-overrides",
        ),
        pytest.param(
            "--class-decorators",
            "@mypkg.1x(letter_case=LetterCase.CAMEL)",
            "class_decorators must be a Python import path composed of identifiers: 'mypkg.1x'",
            id="class-decorators",
        ),
        pytest.param(
            "--class-decorators",
            "@mypkg . class  # comment",
            "class_decorators must be a Python import path composed of identifiers: 'mypkg.class'",
            id="class-decorators-spaced-dot-comment",
        ),
        pytest.param(
            "--class-decorators",
            "@mypkg.deco if flag else other",
            "class_decorators must be a Python import path composed of identifiers: 'mypkg.deco if flag else other'",
            id="class-decorators-expression",
        ),
        pytest.param(
            "--class-decorators",
            '@mypkg."""deco',
            'Invalid --class-decorators: \'@mypkg."""deco\' has a bracket or quote without its pair',
            id="class-decorators-unterminated-string",
        ),
        pytest.param(
            "--class-decorators",
            "@mypkg.deco\n  (flag)",
            "class_decorators must be a Python import path composed of identifiers: '@mypkg.deco\\n  (flag)'",
            id="class-decorators-indented-line",
        ),
        pytest.param(
            "--class-decorators",
            "@\nmypkg.deco",
            "class_decorators must be a Python import path composed of identifiers: '@\\nmypkg.deco'",
            id="class-decorators-line-break-before-path",
        ),
        pytest.param(
            "--base-class",
            ".Base",
            "base_class must be a Python import path composed of identifiers: '.Base'",
            id="base-class-relative-without-module",
        ),
        pytest.param(
            "--base-class",
            "...",
            "base_class must be a Python import path composed of identifiers: '...'",
            id="base-class-only-dots",
        ),
        pytest.param(
            "--base-class-map",
            '{"Person": ".mypkg..Base"}',
            "base_class_map must be a Python import path composed of identifiers: '.mypkg..Base'",
            id="base-class-map-relative-empty-part",
        ),
        pytest.param(
            "--type-overrides",
            '{"Person.firstName": "..mypkg.1x"}',
            "type_overrides must be a Python import path composed of identifiers: '..mypkg.1x'",
            id="type-overrides-relative-non-identifier",
        ),
        pytest.param(
            "--class-decorators",
            "@..mypkg.deco",
            "class_decorators must be a Python import path composed of identifiers: '..mypkg.deco'",
            id="class-decorators-relative",
        ),
        pytest.param(
            "--additional-imports",
            "..mypkg.thing",
            "additional_imports must be a Python import path composed of identifiers: '..mypkg.thing'",
            id="additional-imports-relative",
        ),
    ],
)
def test_main_refuses_named_path_with_non_identifier_part(
    output_file: Path, capsys: pytest.CaptureFixture[str], option: str, value: str, message: str
) -> None:
    """Refuse an option that names a Python object by a dotted path with a part that is not an identifier (#6109).

    ``mypkg.1x`` wrote ``from mypkg import 1x`` or ``@mypkg.1x``, which does not parse. A decorator's path is its tokens
    before the arguments of its call, without comments and the whitespace around a dot; a decorator that does not
    tokenize there, or that a line break outside its parentheses splits, is refused as a whole. A relative path names a
    module after its dots (#6224): ``.Base`` wrote ``import Base``, and a decorator or an additional import cannot be
    relative.
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[option, value],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=message,
        output_should_not_exist=True,
    )


def test_main_refuses_unterminated_class_decorator_of_a_pyproject_list(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Refuse a pyproject list decorator that does not tokenize: list items are taken as given, not split."""
    shutil.copy(JSON_SCHEMA_DATA_PATH / "person.json", tmp_path / "person.json")
    (tmp_path / "pyproject.toml").write_text(
        '[tool.datamodel-codegen]\ninput = "person.json"\nclass-decorators = [\'@mypkg."""deco\']\n', encoding="utf-8"
    )
    with chdir(tmp_path):
        run_main_with_args(
            [],
            expected_exit=Exit.ERROR,
            capsys=capsys,
            expected_stderr_contains=(
                'class_decorators must be a Python import path composed of identifiers: \'@mypkg."""deco\''
            ),
        )


@pytest.mark.parametrize("output_model_type", ["msgspec.Struct", "pydantic_v2.BaseModel"])
def test_main_relative_base_class_and_type_override_paths(output_dir: Path, output_model_type: str) -> None:
    """Import a relative ``--base-class``, ``--base-class-map`` and ``--type-overrides`` path as given (#6224).

    Each module writes the relative module after ``from`` as 0.88.0 did, so models generated into a subpackage can
    inherit a base class of a package above it; spaces around a relative type override are no part of its path.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "dot_notation_inheritance.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--base-class",
            "...base.BaseClass",
            "--base-class-map",
            '{"v0.Properties": ["...base.BaseClass", "..mixins.Hooks"]}',
            "--type-overrides",
            '{"Animal.species": " ..types.Species "}',
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )


def test_generate_revalidates_mutated_named_paths() -> None:
    """Refuse a base class path set on a public config after it was validated, as the parser reads it (#6109)."""
    config = GenerateConfig(input_file_type=InputFileType.JsonSchema)
    config.base_class = "mypkg.1x"
    with pytest.raises(Error, match=r"base_class must be a Python import path composed of identifiers: 'mypkg\.1x'"):
        generate(JSON_SCHEMA_DATA_PATH / "person.json", config=config)


def test_main_named_paths_keep_what_follows_a_path(output_file: Path) -> None:
    """Keep the decorators and type overrides whose text after a path, or around it, is no path (#6109).

    A decorator's path ends at its first bracket after its opening parentheses, so a call, a subscript and parentheses
    are written as given, and a comment or whitespace around a dot is no part of it; a type override that spells an
    annotation names no class to import, and an empty base class names none.
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--class-decorators",
            (
                "@(mypkg.deco),mypkg.deco(letter_case=LetterCase.CAMEL),@registry[0].register,"
                "@deprecated  # comment,@mypkg . decorator"
            ),
            "--additional-imports",
            "mypkg,mypkg.LetterCase,mypkg.deprecated,mypkg.registry",
            "--type-overrides",
            '{"Person.firstName": "str | None"}',
            "--base-class-map",
            '{"Person": ""}',
            "--formatters",
            "builtin",
        ],
    )


@pytest.mark.cli_doc(
    options=["--type-overrides"],
    option_description="""Replace schema model types with custom Python types via JSON mapping.

This option is useful for importing models from external libraries (like `geojson-pydantic`)
instead of generating them.

**Override Formats:**

| Format | Description |
|--------|-------------|
| `{"ModelName": "package.Type"}` | Model-level: Skip generation; replace field and inheritance refs |
| `{"Model.field": "package.Type"}` | Scoped: Override only specific field in specific model |

A key that matches no generated model or field is reported in a warning, with the key that would match where there
is a close one, such as `ItemModel.price` for `Item.price` when the schema's `Item` is written as `ItemModel`.

!!! note "Model-level overrides skip generation"
    When you specify a model-level override (without a dot in the key), the generator will
    **skip generating that model entirely** and import it from the specified package instead.
    References to that model are replaced in field annotations and `allOf` inheritance base classes.

**Common Use Cases:**

| Use Case | Example Override |
|----------|------------------|
| GeoJSON types | `{"Feature": "geojson_pydantic.Feature"}` |
| Custom datetime | `{"Timestamp": "pendulum.DateTime"}` |
| MongoDB ObjectId | `{"ObjectId": "bson.ObjectId"}` |
| Custom validators | `{"Email": "my_app.types.ValidatedEmail"}` |
""",
    input_schema="jsonschema/type_overrides_test.json",
    cli_args=["--type-overrides", '{"CustomType": "my_app.types.CustomType"}'],
    golden_output="main/type_overrides_model_level.py",
    primary=True,
)
@freeze_time(TIMESTAMP)
def test_type_overrides_model_level(output_file: Path) -> None:
    """Replace schema model types with custom Python types via JSON mapping."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "type_overrides_test.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--type-overrides",
            '{"CustomType": "my_app.types.CustomType"}',
        ],
    )


@pytest.mark.parametrize(
    "output_model_type",
    ["pydantic_v2.BaseModel", "msgspec.Struct", "dataclasses.dataclass", "typing.TypedDict"],
)
def test_type_overrides_model_level_collapse_root_models(output_file: Path, output_model_type: str) -> None:
    """Replace a root model a model-level override names wherever it is used, also when root models collapse."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "type_overrides_collapsed_root.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            output_model_type,
            "--type-overrides",
            '{"Code": "mypkg.Code"}',
            "--collapse-root-models",
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )


def test_type_overrides_model_level_dotted_schema_name(output_dir: Path) -> None:
    """Replace a schema with a dotted name by its class name, in its module and in the modules that use it."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "type_overrides_dotted_schema_name.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--type-overrides",
            '{"Pet": "decimal.Decimal"}',
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
        force_exec_validation=True,
        runtime_validation_module="b",
        runtime_validation_model_name="Owner",
        runtime_validation_data={"pet": "1.5"},
    )


def _class_keyed_options(*class_names: str) -> list[str]:
    """Return the options read while models are built, each keyed by every class of ``class_names`` and its ``name``."""
    return [
        "--base-class-map",
        json.dumps(dict.fromkeys(class_names, "base.Base")),
        "--extra-template-data",
        json.dumps({class_name: {"config": {"frozen": True}} for class_name in class_names}),
        "--validators",
        json.dumps({
            class_name: {"validators": [{"field": "name", "function": "base.check"}]} for class_name in class_names
        }),
        "--aliases",
        json.dumps({f"{class_name}.name": "label" for class_name in class_names}),
        "--serialization-aliases",
        json.dumps({f"{class_name}.name": "wire_name" for class_name in class_names}),
        "--default-values",
        json.dumps({f"{class_name}.name": "x" for class_name in class_names}),
    ]


@pytest.mark.parametrize(
    ("input_path", "input_file_type", "extra_args"),
    [
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "field_type_collision_class_keys_builders.json",
            "jsonschema",
            [
                "--field-type-collision-strategy",
                "rename-type",
                *_class_keyed_options("Pet", "Dog", "Name", "Pets", "Kind"),
            ],
            id="builders-keyed-by-schema-names",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "field_type_collision_class_keys_builders.json",
            "jsonschema",
            [
                "--field-type-collision-strategy",
                "rename-type",
                *_class_keyed_options("Pet_1", "Dog_1", "Name_1", "Pets_1", "Kind_1"),
            ],
            id="builders-keyed-by-output-names",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "field_type_collision_class_keys.json",
            "jsonschema",
            [
                "--field-type-collision-strategy",
                "rename-type",
                *_class_keyed_options("Pet_1"),
                "--base-class-map",
                json.dumps({"Pet_1": "base.Output", "Pet": "base.Schema"}),
                "--aliases",
                json.dumps({"Pet_1.name": "output_label", "Pet.name": "schema_label"}),
            ],
            id="schema-name-key-before-output-name-key",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "field_type_collision_model_name_map.json",
            "jsonschema",
            [
                "--field-type-collision-strategy",
                "rename-type",
                "--model-name-map",
                json.dumps({"Pet": "Cat"}),
                *_class_keyed_options("Cat_1"),
            ],
            id="model-name-map-value-renamed",
        ),
        pytest.param(
            JSON_SCHEMA_DATA_PATH / "collapse_root_models_parent_class_keys.json",
            "jsonschema",
            [
                "--collapse-root-models",
                "--collapse-root-models-name-strategy",
                "parent",
                "--base-class-map",
                json.dumps({"Wrap": "base.Base"}),
                "--aliases",
                json.dumps({"Wrap.name": "label"}),
            ],
            id="inner-model-named-after-collapsed-root",
        ),
        pytest.param(
            OPEN_API_DATA_PATH / "field_type_collision_read_write_variant.yaml",
            "openapi",
            [
                "--field-type-collision-strategy",
                "rename-type",
                "--read-only-write-only-model-type",
                "request-response",
                *_class_keyed_options("PetRequest_1"),
            ],
            id="read-write-variant",
        ),
        pytest.param(
            OPEN_API_DATA_PATH / "model_name_map_same_name_documents" / "openapi.yaml",
            "openapi",
            _class_keyed_options("PetModel"),
            id="same-name-documents",
        ),
        pytest.param(
            GRAPHQL_DATA_PATH / "field_type_collision.graphql",
            "graphql",
            ["--field-type-collision-strategy", "rename-type", *_class_keyed_options("Pet_1")],
            id="graphql-type",
        ),
        pytest.param(
            AVRO_DATA_PATH / "field_type_collision.avsc",
            "avro",
            ["--field-type-collision-strategy", "rename-type", *_class_keyed_options("Pet_1")],
            id="avro-record",
        ),
    ],
)
def test_class_keyed_options_name_renamed_classes(
    output_file: Path, input_path: Path, input_file_type: str, extra_args: list[str]
) -> None:
    """Apply an option keyed by a class name to the class that has the name in the output after a late rename.

    A key of the name a model was built under applies before a key of the name it ends with (#5418).
    """
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type=input_file_type,
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            *extra_args,
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )


def test_class_keyed_options_name_renamed_class_in_module(output_dir: Path) -> None:
    """Apply a dotted class key to the class a field-type collision renames in its module (#5418)."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "field_type_collision_dotted_module.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--field-type-collision-strategy",
            "rename-type",
            *_class_keyed_options("a.Pet_1"),
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )


def test_class_keyed_options_name_renamed_class_payload(output_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Validate payloads with the class a field-type collision renames, configured by keys of its output name.

    The type override names the field by the name the alias gives it (#5418).
    """
    monkeypatch.syspath_prepend(str(PYTHON_DATA_PATH))
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "field_type_collision_class_keys.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--field-type-collision-strategy",
            "rename-type",
            "--base-class-map",
            json.dumps({"Pet_1": "explicit_alias_base.NamespaceBase"}),
            "--extra-template-data",
            json.dumps({"Pet_1": {"config": {"frozen": True}}}),
            "--aliases",
            json.dumps({"Pet_1.name": "nm"}),
            "--type-overrides",
            json.dumps({"Pet_1.nm": "decimal.Decimal"}),
            "--disable-timestamp",
            "--formatters",
            "builtin",
        ],
    )
    assert_generated_model_json_validation(
        output_file,
        module_name="generated_class_keyed_options_renamed_class",
        model_name="Model",
        valid_json='{"Pet": {"name": "1.5"}}',
        invalid_json='{"Pet": {"name": "x"}}',
        expected_error_type="decimal_parsing",
        expected_attribute_path=("Pet", "nm"),
        expected_attribute_value=Decimal("1.5"),
    )


@freeze_time(TIMESTAMP)
def test_type_overrides_model_level_from_file(output_file: Path, tmp_path: Path) -> None:
    """Replace schema model types from a JSON file mapping."""
    mapping_path = tmp_path / "type_overrides.json"
    mapping_path.write_text(json.dumps({"CustomType": "my_app.types.CustomType"}), encoding="utf-8")
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "type_overrides_test.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--type-overrides",
            str(mapping_path),
        ],
    )


@pytest.mark.cli_doc(
    options=["--type-overrides"],
    option_description="""Replace schema model types with custom Python types via JSON mapping.""",
    input_schema="jsonschema/type_overrides_external_lib.json",
    cli_args=[
        "--type-overrides",
        '{"Feature": "geojson_pydantic.Feature", "FeatureCollection": "geojson_pydantic.FeatureCollection"}',
    ],
    golden_output="main/main_general/type_overrides_external_lib.py",
)
@freeze_time(TIMESTAMP)
def test_type_overrides_external_lib(output_file: Path) -> None:
    """Test --type-overrides with external library types like geojson-pydantic."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "type_overrides_external_lib.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--type-overrides",
            '{"Feature": "geojson_pydantic.Feature", "FeatureCollection": "geojson_pydantic.FeatureCollection"}',
        ],
    )


@freeze_time(TIMESTAMP)
def test_type_overrides_scoped(output_file: Path) -> None:
    """Test --type-overrides with scoped override replaces specific field only."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "type_overrides_scoped.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--type-overrides",
            '{"User.address": "my_app.Address"}',
        ],
    )


@pytest.mark.parametrize(
    ("collapse_args"),
    [
        pytest.param([], id="inherit"),
        pytest.param(["--collapse-reuse-models"], id="collapse"),
    ],
)
def test_type_overrides_preserved_during_module_reuse(
    collapse_args: list[str],
    output_file: Path,
) -> None:
    """Keep scoped and model-level overrides outside module reuse optimizations."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "reuse_type_overrides.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "builtin",
            "--reuse-model",
            *collapse_args,
            "--type-overrides",
            '{"B.value": "datetime.date", "D": "datetime.datetime"}',
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )


@freeze_time(TIMESTAMP)
def test_type_overrides_nested_types(output_file: Path) -> None:
    """Test --type-overrides with nested types like List[CustomType]."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "type_overrides_nested.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--type-overrides",
            '{"Tag": "my_app.Tag"}',
        ],
    )


@freeze_time(TIMESTAMP)
def test_type_overrides_model_level_base_class(
    output_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test model-level --type-overrides replaces base class references."""
    package_dir = tmp_path / "my_app"
    package_dir.mkdir()
    (package_dir / "__init__.py").write_text("", encoding="utf-8")
    (package_dir / "models.py").write_text(
        "from __future__ import annotations\n\n"
        "from pydantic import BaseModel\n\n\n"
        "class Base(BaseModel):\n"
        "    id: int | None = None\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))

    module_names = ("my_app", "my_app.models")
    for module_name in module_names:
        monkeypatch.delitem(sys.modules, module_name, raising=False)

    try:
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "type_overrides_base_class.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--formatters",
                "builtin",
                "--type-overrides",
                '{"Base": "my_app.models.Base"}',
            ],
            importable_module_name="generated_type_overrides_base_class",
            importable_module_attribute="Holder",
        )
    finally:
        for module_name in module_names:
            sys.modules.pop(module_name, None)


@pytest.mark.parametrize("value", ["typing.Literal[1.5]", "str | None", "list[int]", "None"])
def test_type_overrides_model_level_base_class_refuses_annotation(
    output_file: Path, capsys: pytest.CaptureFixture[str], value: str
) -> None:
    """Refuse a model-level override that replaces a base class with an annotation that is no class.

    Up to 0.88.0 the annotation was written as the base, such as ``class Child(Literal[1.5]):``, and the module failed
    to import.
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "type_overrides_base_class.json",
        output_path=output_file,
        input_file_type="jsonschema",
        expected_exit=Exit.ERROR,
        file_should_not_exist=output_file,
        capsys=capsys,
        expected_stderr_contains=f"--type-overrides 'Base': {value!r} is no class, so it cannot replace Base as a base",
        extra_args=["--type-overrides", json.dumps({"Base": value}), "--formatters", "builtin"],
    )


def test_type_overrides_model_level_base_class_takes_bare_class_name(output_file: Path) -> None:
    """Replace a base class with a bare class name, such as ``Decimal``, as with its class path ``decimal.Decimal``."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "type_overrides_base_class.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "dataclasses.dataclass",
            "--type-overrides",
            json.dumps({"Base": "Decimal"}),
            "--formatters",
            "builtin",
            "--disable-timestamp",
        ],
        force_exec_validation=True,
    )


@pytest.mark.parametrize("value", ["Any", "typing.Any"])
def test_type_overrides_model_level_base_class_refuses_any_before_python_311(
    output_file: Path, capsys: pytest.CaptureFixture[str], value: str
) -> None:
    """Refuse ``typing.Any`` as a base class for a target before Python 3.11, which cannot subclass it.

    Up to 0.88.0 ``class Child(Any):`` was written, and the module failed to import before Python 3.11.
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "type_overrides_base_class.json",
        output_path=output_file,
        input_file_type="jsonschema",
        expected_exit=Exit.ERROR,
        file_should_not_exist=output_file,
        capsys=capsys,
        expected_stderr_contains=(
            f"--type-overrides 'Base': {value!r} is no class before Python 3.11, so it cannot replace Base as a base"
        ),
        extra_args=[
            "--type-overrides",
            json.dumps({"Base": value}),
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
        ],
    )


@freeze_time(TIMESTAMP)
def test_type_overrides_model_level_dict_key(output_file: Path) -> None:
    """Test model-level --type-overrides replaces dict key references."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "type_overrides_dict_key.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--type-overrides",
            '{"Key": "my_app.keys.Key"}',
        ],
    )


@pytest.mark.parametrize(
    ("target_python_version"),
    [
        pytest.param("3.10", id="python-3.10"),
        pytest.param("3.12", id="python-3.12"),
    ],
)
def test_type_overrides_for_target(output_file: Path, target_python_version: str) -> None:
    """Import a typing name newer than the target from its backport, leaving overrides no model uses unchecked.

    The overrides no model uses are reported as keys that matched nothing.
    """
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "type_overrides_target.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[
                "--output-model-type",
                "typing.TypedDict",
                "--target-python-version",
                target_python_version,
                "--formatters",
                "builtin",
                "--disable-timestamp",
                "--type-overrides",
                json.dumps({
                    "Model.c": "typing.LiteralString",
                    "D": "collections.abc.Buffer",
                    "Missing": "pathlib.types.PathInfo",
                    "Model.missing": "enum.StrEnum",
                }),
            ],
            force_exec_validation=tuple(map(int, target_python_version.split("."))) <= sys.version_info[:2],
        )
    assert_warnings_contain(
        recorded, "--type-overrides: 2 keys matched no generated model or field: 'Missing', 'Model.missing'"
    )


def test_type_overrides_replace_custom_type_path_unavailable_for_target(output_file: Path) -> None:
    """Leave a customTypePath the target lacks unchecked when overrides replace every type that would import it."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "custom_type_path_overridden.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "typing.TypedDict",
            "--target-python-version",
            "3.10",
            "--formatters",
            "builtin",
            "--disable-timestamp",
            "--type-overrides",
            json.dumps({"Model.kind": "decimal.Decimal", "A": "uuid.UUID"}),
        ],
    )


@pytest.mark.parametrize(
    ("fixture_name", "target_python_version", "type_overrides", "expected_error"),
    [
        pytest.param(
            "type_overrides_target.json",
            "3.10",
            {"Model.c": "enum.StrEnum"},
            "enum.StrEnum is unavailable for target Python 3.10",
            id="scoped",
        ),
        pytest.param(
            "type_overrides_target.json",
            "3.13",
            {"D": "pathlib.types.PathInfo"},
            "pathlib.types.PathInfo is unavailable for target Python 3.13",
            id="model-level",
        ),
        pytest.param(
            "type_overrides_target.json",
            "3.14",
            {"Model.c": "builtins.frozendict"},
            "builtins.frozendict is unavailable for target Python 3.14",
            id="builtin",
        ),
        pytest.param(
            "type_overrides_target.json",
            "3.15",
            {"Model.c": "pathlib.DirEntryInfo"},
            "pathlib.DirEntryInfo is unavailable for target Python 3.15",
            id="removed",
        ),
        pytest.param(
            "custom_type_path_overridden.json",
            "3.10",
            {"Model.kind": "mylib.Kind"},
            "enum.StrEnum is unavailable for target Python 3.10",
            id="custom-type-path-left",
        ),
    ],
)
def test_type_overrides_reject_types_unavailable_for_target(
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
    fixture_name: str,
    target_python_version: str,
    type_overrides: dict[str, str],
    expected_error: str,
) -> None:
    """Reject output that imports a standard-library type introduced after or removed by the target."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / fixture_name,
        output_path=output_file,
        input_file_type="jsonschema",
        expected_exit=Exit.ERROR,
        output_should_not_exist=True,
        capsys=capsys,
        expected_stderr_contains=expected_error,
        extra_args=[
            "--target-python-version",
            target_python_version,
            "--formatters",
            "builtin",
            "--type-overrides",
            json.dumps(type_overrides),
        ],
    )


def test_skip_root_model(tmp_path: Path) -> None:
    """Test --skip-root-model flag functionality using generate()."""
    output_file = tmp_path / "output.py"
    generate(
        DATA_PATH / "jsonschema" / "skip_root_model_test.json",
        input_file_type=InputFileType.JsonSchema,
        output=output_file,
        output_model_type=DataModelType.PydanticV2BaseModel,
        skip_root_model=True,
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


@pytest.mark.cli_doc(
    options=["--skip-root-model"],
    option_description="""Skip generation of root model when schema contains nested definitions.

The `--skip-root-model` flag prevents generating a model for the root schema object
when the schema primarily contains reusable definitions. This is useful when the root
object is just a container for $defs and not a meaningful model itself.""",
    input_schema="jsonschema/skip_root_model_test.json",
    cli_args=["--output-model-type", "pydantic_v2.BaseModel", "--skip-root-model"],
    golden_output="skip_root_model.py",
)
def test_skip_root_model_command_line(output_file: Path) -> None:
    """Skip generation of root model when schema contains nested definitions.

    The `--skip-root-model` flag prevents generating a model for the root schema object
    when the schema primarily contains reusable definitions. This is useful when the root
    object is just a container for $defs and not a meaningful model itself.
    """
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "skip_root_model_test.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--skip-root-model"],
    )


@pytest.mark.cli_doc(
    options=["--check"],
    option_description="""Verify generated code matches existing output without modifying files.

The `--check` flag compares the generated output with existing files and exits with
a non-zero status if they differ. Useful for CI/CD validation to ensure schemas
and generated code stay in sync. Works with both single files and directory outputs.""",
    input_schema="jsonschema/person.json",
    cli_args=["--disable-timestamp", "--check"],
    golden_output="person.py",
)
def test_check_file_matches(output_file: Path) -> None:
    """Verify generated code matches existing output without modifying files.

    The `--check` flag compares the generated output with existing files and exits with
    a non-zero status if they differ. Useful for CI/CD validation to ensure schemas
    and generated code stay in sync. Works with both single files and directory outputs.
    """
    input_path = DATA_PATH / "jsonschema" / "person.json"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp"],
        name="model",
    )
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.OK,
        name="model",
    )


def test_check_file_does_not_exist(tmp_path: Path) -> None:
    """Test --check returns DIFF when file does not exist."""
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "person.json",
        output_path=tmp_path / "nonexistent.py",
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.DIFF,
    )


def test_check_file_differs(output_file: Path) -> None:
    """Test --check returns DIFF when file content differs."""
    output_file.write_text("# Different content\n", encoding="utf-8")
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.DIFF,
    )


def test_check_suffixless_file_matches(tmp_path: Path) -> None:
    """Test --check returns OK when a single-module output without a suffix matches."""
    input_path = DATA_PATH / "jsonschema" / "person.json"
    output_path = tmp_path / "model"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_path,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp"],
        name="model",
    )
    run_main_and_assert(
        input_path=input_path,
        output_path=output_path,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.OK,
        name="model",
    )


def test_check_suffixless_file_differs(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Test --check returns DIFF when a single-module output without a suffix differs."""
    output_path = tmp_path / "model"
    output_path.write_text("# Different content\n", encoding="utf-8")
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "person.json",
        output_path=output_path,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.DIFF,
    )
    assert_output(
        capsys.readouterr().out.replace(output_path.as_posix(), "<OUTPUT_FILE>"),
    )


def test_check_suffixless_file_does_not_exist(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Test --check returns DIFF when a single-module output without a suffix does not exist."""
    output_path = tmp_path / "model"
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "person.json",
        output_path=output_path,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.DIFF,
    )
    assert_output(
        capsys.readouterr().out.replace(output_path.as_posix(), "<OUTPUT_FILE>"),
    )


@pytest.mark.parametrize("existing_output", [False, True])
def test_output_format_json_writes_suffixless_file(
    existing_output: bool, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Test --output-format json writes the single-module output without a suffix that it reports."""
    output_path = tmp_path / "model"
    if existing_output:
        output_path.write_text("# Different content\n", encoding="utf-8")
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "person.json",
        output_path=output_path,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp", "--formatters", "builtin", "--output-format", "json"],
    )
    assert_output(
        capsys.readouterr().out.replace(output_path.as_posix(), "<OUTPUT_FILE>"),
        name="output_format_json",
    )


def test_check_with_stdout_output(capsys: pytest.CaptureFixture[str]) -> None:
    """Test --check with stdout output returns error."""
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "person.json",
        output_path=None,
        input_file_type="jsonschema",
        extra_args=["--check"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="--check cannot be used with stdout",
    )


def test_check_with_nonexistent_input(tmp_path: Path) -> None:
    """Test --check with nonexistent input file returns error."""
    run_main_and_assert(
        input_path=tmp_path / "nonexistent.json",
        output_path=tmp_path / "output.py",
        input_file_type="jsonschema",
        extra_args=["--check"],
        expected_exit=Exit.ERROR,
    )


def test_check_normalizes_line_endings(output_file: Path) -> None:
    """Test --check normalizes line endings (CRLF vs LF)."""
    input_path = DATA_PATH / "jsonschema" / "person.json"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp"],
        name="model",
    )
    content = output_file.read_text(encoding="utf-8")
    output_file.write_bytes(content.replace("\n", "\r\n").encode("utf-8"))
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.OK,
        name="model",
    )


def test_check_directory_matches(output_dir: Path) -> None:
    """Test --check returns OK when directory matches."""
    input_path = OPEN_API_DATA_PATH / "modular.yaml"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp"],
        name="tree",
    )
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.OK,
        name="tree",
    )


def test_check_directory_file_differs(output_dir: Path) -> None:
    """Test --check returns DIFF when a file in directory differs."""
    input_path = OPEN_API_DATA_PATH / "modular.yaml"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp"],
    )
    py_files = list(output_dir.rglob("*.py"))
    py_files[0].write_text("# Modified content\n", encoding="utf-8")
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.DIFF,
    )


def test_check_directory_missing_file(output_dir: Path) -> None:
    """Test --check returns DIFF when a generated file is missing."""
    input_path = OPEN_API_DATA_PATH / "modular.yaml"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp"],
    )
    py_files = list(output_dir.rglob("*.py"))
    py_files[0].unlink()
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.DIFF,
    )


def test_check_directory_extra_file(output_dir: Path) -> None:
    """Test --check returns DIFF when an extra file exists."""
    input_path = OPEN_API_DATA_PATH / "modular.yaml"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp"],
    )
    (output_dir / "extra_model.py").write_text("# Extra file\n", encoding="utf-8")
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.DIFF,
    )


def test_check_directory_does_not_exist(tmp_path: Path) -> None:
    """Test --check returns DIFF when output directory does not exist."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "modular.yaml",
        output_path=tmp_path / "nonexistent_model",
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.DIFF,
    )


def test_check_directory_ignores_pycache(output_dir: Path) -> None:
    """Test --check ignores __pycache__ directories in actual output."""
    input_path = OPEN_API_DATA_PATH / "modular.yaml"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp"],
        name="tree",
    )
    pycache_dir = output_dir / "__pycache__"
    pycache_dir.mkdir()
    (pycache_dir / "module.cpython-313.pyc").write_bytes(b"fake bytecode")
    (pycache_dir / "extra.py").write_text("# should be ignored\n", encoding="utf-8")
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.OK,
        name="tree",
    )


def test_check_file_undecodable(output_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Test --check reports an existing file the configured encoding cannot decode."""
    output_file.write_bytes(b"\xff\n")
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=(
            f"Unable to decode output {output_file.as_posix()} using encoding 'utf-8': "
            "'utf-8' codec can't decode byte 0xff in position 0: invalid start byte\n"
        ),
    )


def test_check_file_without_byte_order_mark(
    output_file: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Test --check reports an existing file without the byte order mark the configured encoding requires."""
    input_path = tmp_path / "person.json"
    input_path.write_text((DATA_PATH / "jsonschema" / "person.json").read_text(encoding="utf-8"), encoding="utf-16")
    output_file.write_bytes("# Different content\n".encode("utf-16-le"))
    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp", "--encoding", "utf-16", "--check"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=f"Unable to decode output {output_file.as_posix()} using encoding 'utf-16': ",
    )


def test_check_directory_file_undecodable(output_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Test --check names the file in an output directory the configured encoding cannot decode."""
    input_path = OPEN_API_DATA_PATH / "modular.yaml"
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp"],
    )
    undecodable_file = output_dir / "foo" / "bar.py"
    undecodable_file.write_bytes(b"\xff\n")
    run_main_and_assert(
        input_path=input_path,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--check"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=(
            f"Unable to decode output {undecodable_file.as_posix()} using encoding 'utf-8': "
            "'utf-8' codec can't decode byte 0xff in position 0: invalid start byte\n"
        ),
    )


def test_check_with_invalid_class_name(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Test --check cleans up temp directory when InvalidClassNameError occurs."""
    invalid_schema = tmp_path / "invalid.json"
    invalid_schema.write_text('{"title": "123InvalidName", "type": "object"}', encoding="utf-8")
    output_path = tmp_path / "output.py"
    run_main_and_assert(
        input_path=invalid_schema,
        output_path=output_path,
        input_file_type="jsonschema",
        extra_args=["--check"],
        expected_exit=Exit.ERROR,
        expected_stderr_contains="You have to set `--class-name` option",
        capsys=capsys,
    )


def test_check_with_invalid_file_format(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Test --check cleans up temp directory when Error occurs (invalid file format)."""
    invalid_file = tmp_path / "invalid.txt"
    invalid_file.write_text("This is not a valid schema format!!!", encoding="utf-8")
    output_path = tmp_path / "output.py"
    run_main_and_assert(
        input_path=invalid_file,
        output_path=output_path,
        extra_args=["--check"],
        expected_exit=Exit.ERROR,
        expected_stderr_contains="Invalid file format",
        capsys=capsys,
    )


@pytest.mark.cli_doc(
    options=["--all-exports-scope"],
    option_description="""Generate __all__ exports for child modules in __init__.py files.

The `--all-exports-scope=children` flag adds __all__ to each __init__.py containing
exports from direct child modules. This improves IDE autocomplete and explicit exports.
Use 'recursive' to include all descendant exports with collision handling.""",
    input_schema="openapi/modular.yaml",
    cli_args=["--all-exports-scope", "children"],
    golden_output="main_general/all_exports_scope_children",
    related_options=["--all-exports-collision-strategy"],
)
def test_all_exports_scope_children(output_dir: Path) -> None:
    """Generate __all__ exports for child modules in __init__.py files.

    The `--all-exports-scope=children` flag adds __all__ to each __init__.py containing
    exports from direct child modules. This improves IDE autocomplete and explicit exports.
    Use 'recursive' to include all descendant exports with collision handling.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "modular.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--all-exports-scope", "children"],
    )


@pytest.mark.cli_doc(
    options=["--all-exports-collision-strategy"],
    option_description="""Handle name collisions when exporting recursive module hierarchies.

The `--all-exports-collision-strategy` flag determines how to resolve naming conflicts
when using `--all-exports-scope=recursive`. The 'minimal-prefix' strategy adds the
minimum module path prefix needed to disambiguate colliding names, while 'full-prefix'
uses the complete module path. Requires `--all-exports-scope=recursive`.""",
    input_schema="openapi/modular.yaml",
    cli_args=["--all-exports-scope", "recursive", "--all-exports-collision-strategy", "minimal-prefix"],
    golden_output="main_general/all_exports_scope_recursive_with_collision",
    related_options=["--all-exports-scope"],
)
def test_all_exports_scope_recursive_with_collision(output_dir: Path) -> None:
    """Handle name collisions when exporting recursive module hierarchies.

    The `--all-exports-collision-strategy` flag determines how to resolve naming conflicts
    when using `--all-exports-scope=recursive`. The 'minimal-prefix' strategy adds the
    minimum module path prefix needed to disambiguate colliding names, while 'full-prefix'
    uses the complete module path. Requires `--all-exports-scope=recursive`.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "modular.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--disable-timestamp",
            "--all-exports-scope",
            "recursive",
            "--all-exports-collision-strategy",
            "minimal-prefix",
        ],
    )


def test_all_exports_scope_children_with_docstring_header(output_dir: Path) -> None:
    """Test --all-exports-scope=children with --custom-file-header containing docstring."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "modular.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--all-exports-scope",
            "children",
            "--custom-file-header-path",
            str(DATA_PATH / "custom_file_header_docstring.txt"),
        ],
    )


def test_all_exports_scope_recursive_collision_avoided_by_renaming(output_dir: Path) -> None:
    """Test --all-exports-scope=recursive avoids collision through automatic class renaming.

    With circular import resolution, conflicting class names (e.g., foo.Tea and nested.foo.Tea)
    are automatically renamed (e.g., Tea and Tea_1) in _internal.py, so no collision error occurs.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "modular.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=["--disable-timestamp", "--all-exports-scope", "recursive"],
    )


def test_all_exports_collision_strategy_requires_recursive(
    output_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Test --all-exports-collision-strategy requires --all-exports-scope=recursive."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "modular.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--all-exports-scope",
            "children",
            "--all-exports-collision-strategy",
            "minimal-prefix",
        ],
        expected_exit=Exit.ERROR,
        expected_stderr_contains="--all-exports-collision-strategy",
        capsys=capsys,
    )


def test_all_exports_scope_recursive_with_full_prefix(output_dir: Path) -> None:
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "modular.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--disable-timestamp",
            "--all-exports-scope",
            "recursive",
            "--all-exports-collision-strategy",
            "full-prefix",
        ],
    )


def test_all_exports_collision_resolved_successfully(output_dir: Path) -> None:
    """Test collision resolution successfully adds prefix when no local model conflict."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "all_exports_collision_success.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--disable-timestamp",
            "--all-exports-scope",
            "recursive",
            "--all-exports-collision-strategy",
            "minimal-prefix",
        ],
    )


@pytest.mark.parametrize(
    ("schema", "strategy", "export", "payload"),
    [
        pytest.param(
            "all_exports_equal_prefixed_names", "full-prefix", "FooBarModel", {"b": "x"}, id="equal-prefixes-kept"
        ),
        pytest.param(
            "all_exports_equal_prefixed_names", "full-prefix", "FooBarModel1", {"a": "x"}, id="equal-prefixes-added"
        ),
        pytest.param("all_exports_prefixed_name_of_export", "minimal-prefix", "FooBar", {"a": "x"}, id="minimal-kept"),
        pytest.param(
            "all_exports_prefixed_name_of_export", "minimal-prefix", "FooBar1", {"c": True}, id="minimal-added"
        ),
        pytest.param("all_exports_prefixed_name_of_export", "full-prefix", "FooBar", {"a": "x"}, id="full-kept"),
        pytest.param("all_exports_prefixed_name_of_export", "full-prefix", "FooBar1", {"c": True}, id="full-added"),
    ],
)
def test_all_exports_export_displaced_by_a_prefixed_name_takes_the_next_free_name(
    output_dir: Path, schema: str, strategy: str, export: str, payload: dict[str, object]
) -> None:
    """Keep every export when a prefixed name is also the name of another export.

    The name keeps the export it referred to; the export it displaced takes the next free name.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / f"{schema}.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--disable-timestamp",
            "--all-exports-scope",
            "recursive",
            "--all-exports-collision-strategy",
            strategy,
        ],
        runtime_validation_module="",
        runtime_validation_model_name=export,
        runtime_validation_data=payload,
    )


@pytest.mark.parametrize(
    "strategy",
    ["minimal-prefix", "full-prefix"],
    ids=["minimal_prefix", "full_prefix"],
)
def test_all_exports_recursive_prefix_collision_with_local_model(
    output_dir: Path, strategy: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Test that prefix resolution raises error when renamed export collides with local model."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "all_exports_prefix_collision.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--all-exports-scope",
            "recursive",
            "--all-exports-collision-strategy",
            strategy,
        ],
        expected_exit=Exit.ERROR,
        expected_stderr_contains="InputMessage",
        capsys=capsys,
    )


def test_all_exports_scope_recursive_jsonschema_multi_file(output_dir: Path) -> None:
    """Test --all-exports-scope=recursive with JSONSchema multi-file input."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "all_exports_multi_file",
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=[
            "--disable-timestamp",
            "--all-exports-scope",
            "recursive",
        ],
    )


@pytest.mark.parametrize("layout", ["sibling", "child", "same"])
def test_custom_file_header_path_prepend_jsonschema_multi_file(output_dir: Path, layout: str) -> None:
    """Prepend a custom header while preserving per-file provenance and future imports."""
    input_path = output_dir.parent / "all_exports_multi_file"
    shutil.copytree(JSON_SCHEMA_DATA_PATH / input_path.name, input_path)
    output_path = {"sibling": output_dir, "child": input_path / "generated", "same": input_path}[layout]
    for run in range(2):
        run_main_and_assert(
            input_path=input_path,
            output_path=output_path,
            input_file_type="jsonschema",
            extra_args=[
                "--disable-timestamp",
                "--all-exports-scope",
                "recursive",
                "--custom-file-header-path",
                str(DATA_PATH / "custom_file_header_with_docstring_and_import.txt"),
                "--custom-file-header-mode",
                "prepend",
                # Avoid helper-created config/parity outputs changing the overlapping layout.
                *(["--formatters", "builtin"] if layout != "sibling" else []),
            ],
            name="tree",
        )
        if run == 0:
            for module_path in output_path.rglob("*.py"):
                module_path.write_bytes(module_path.read_text(encoding="utf-8").replace("\n", "\r\n").encode())


def test_all_exports_recursive_local_model_collision_error(
    output_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Test --all-exports-scope=recursive raises error when child export collides with local model."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "all_exports_local_collision.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--all-exports-scope",
            "recursive",
        ],
        expected_exit=Exit.ERROR,
        expected_stderr=(
            "Name collision detected with --all-exports-scope:\n"
            "  'Message' conflicts with a model in __init__.py\n\n"
            "Use --all-exports-collision-strategy minimal-prefix or full-prefix to prefix the colliding names with "
            "their module names.\n"
        ),
        capsys=capsys,
    )


def test_all_exports_recursive_multiple_collisions_error(output_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Test --all-exports-scope=recursive lists every colliding export name in sorted order."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "all_exports_multiple_collisions.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--all-exports-scope",
            "recursive",
        ],
        expected_exit=Exit.ERROR,
        expected_stderr=(
            "Name collision detected with --all-exports-scope:\n"
            "  'Item' is defined in: .foo, .bar\n"
            "  'Message' conflicts with a model in __init__.py\n"
            "  'Pet' is defined in: .foo, .bar\n\n"
            "Use --all-exports-collision-strategy minimal-prefix or full-prefix to prefix the colliding names with "
            "their module names.\n"
        ),
        capsys=capsys,
    )


def test_all_exports_scope_children_no_child_exports(output_dir: Path) -> None:
    """Test --all-exports-scope=children when __init__.py has models but no direct child exports."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "all_exports_no_child.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--disable-timestamp",
            "--all-exports-scope",
            "children",
        ],
    )


def test_all_exports_scope_children_with_local_models(output_dir: Path) -> None:
    """Test --all-exports-scope=children when __init__.py has both local models and child exports."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "all_exports_with_local_models.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--disable-timestamp",
            "--all-exports-scope",
            "children",
        ],
    )


def test_all_exports_scope_children_jsonschema_hyphenated_package(output_dir: Path) -> None:
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "all_exports_hyphenated_directory",
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=[
            "--disable-timestamp",
            "--all-exports-scope",
            "children",
        ],
    )


def test_check_respects_pyproject_toml_settings(tmp_path: Path) -> None:
    """Test --check uses pyproject.toml formatter settings from output path.

    This test verifies that both generation and --check mode use the same
    pyproject.toml settings from the output directory. Without the fix,
    generation would use cwd's settings while --check would use output path's
    settings, causing a diff even with identical input.
    """
    pyproject_toml = tmp_path / "pyproject.toml"
    pyproject_toml.write_text("[tool.black]\nline-length = 60\n", encoding="utf-8")

    input_json = tmp_path / "input.json"
    input_json.write_text(
        """{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "Person",
  "type": "object",
  "properties": {
    "firstName": {
      "type": "string",
      "minLength": 1,
      "maxLength": 100,
      "pattern": "^[A-Za-z]+$"
    }
  },
  "required": ["firstName"]
}""",
        encoding="utf-8",
    )

    output_file = tmp_path / "output.py"
    run_main_and_assert(
        input_path=input_json,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp", "--use-annotated"],
        name="model",
    )

    run_main_and_assert(
        input_path=input_json,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--disable-timestamp", "--use-annotated", "--check"],
        expected_exit=Exit.OK,
        name="model",
    )


def test_use_specialized_enum_requires_python_311(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Test --use-specialized-enum requires --target-python-version 3.11+."""
    input_json = tmp_path / "input.json"
    input_json.write_text(
        '{"type": "string", "enum": ["A", "B"]}',
        encoding="utf-8",
    )

    run_main_and_assert(
        input_path=input_json,
        output_path=tmp_path / "output.py",
        input_file_type="jsonschema",
        extra_args=["--use-specialized-enum"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="--use-specialized-enum requires --target-python-version 3.11 or later",
    )


@pytest.mark.skipif(
    black.__version__.split(".")[0] == "22",
    reason="Installed black doesn't support StrEnum formatting",
)
def test_use_specialized_enum_with_python_311_ok(output_file: Path) -> None:
    """Test --use-specialized-enum works with --target-python-version 3.11."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "string_enum.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--use-specialized-enum", "--target-python-version", "3.11"],
    )


def test_use_specialized_enum_pyproject_requires_python_311(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    pyproject_toml = tmp_path / "pyproject.toml"
    pyproject_toml.write_text(
        "[tool.datamodel-codegen]\nuse_specialized_enum = true\n",
        encoding="utf-8",
    )

    input_json = tmp_path / "input.json"
    input_json.write_text(
        '{"type": "string", "enum": ["A", "B"]}',
        encoding="utf-8",
    )

    with chdir(tmp_path):
        run_main_and_assert(
            input_path=input_json,
            output_path=tmp_path / "output.py",
            input_file_type="jsonschema",
            expected_exit=Exit.ERROR,
            capsys=capsys,
            expected_stderr_contains="--use-specialized-enum requires --target-python-version 3.11 or later",
        )


def test_use_specialized_enum_pyproject_override_with_cli(output_file: Path, tmp_path: Path) -> None:
    """Test --no-use-specialized-enum CLI can override pyproject.toml use_specialized_enum=true."""
    pyproject_toml = tmp_path / "pyproject.toml"
    pyproject_toml.write_text(
        "[tool.datamodel-codegen]\nuse_specialized_enum = true\n",
        encoding="utf-8",
    )

    with chdir(tmp_path):
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "string_enum.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=["--no-use-specialized-enum"],
        )


def test_cli_input_overrides_pyproject_url(
    output_file: Path, tmp_path: Path, mock_httpx_get: HttpxGetMockFactory
) -> None:
    """Test --input takes precedence over pyproject.toml url setting."""
    pyproject_toml = tmp_path / "pyproject.toml"
    pyproject_toml.write_text(
        '[tool.datamodel-codegen]\nurl = "https://example.com/schema.json"\ninput-file-type = "jsonschema"\n',
        encoding="utf-8",
    )

    cli_input = tmp_path / "cli.json"
    cli_input.write_text(
        '{"type": "object", "properties": {"from_input": {"type": "string"}}}',
        encoding="utf-8",
    )

    httpx_get_mock = mock_httpx_get()

    with chdir(tmp_path):
        run_main_and_assert(
            input_path=cli_input.relative_to(tmp_path),
            output_path=output_file,
            extra_args=["--disable-timestamp"],
        )

    assert_httpx_get_kwargs(httpx_get_mock, called=False)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/schema.json",
        "http://2130706433/schema.json",
        "http://169.254.169.254/latest/meta-data",
        "http://localhost/schema.json",
    ],
)
def test_cli_url_blocks_unsafe_host(
    url: str,
    output_file: Path,
    mock_httpx_get: HttpxGetMockFactory,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Block local and private network targets."""
    httpx_get_mock = mock_httpx_get()

    run_main_with_args(
        [
            "--url",
            url,
            "--output",
            str(output_file),
            "--input-file-type",
            "jsonschema",
            "--disable-timestamp",
        ],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="--allow-private-network",
    )
    assert_httpx_get_kwargs(httpx_get_mock, called=False)


def test_cli_url_allows_unsafe_host_with_explicit_opt_in(
    output_file: Path,
    mock_httpx_get: HttpxGetMockFactory,
) -> None:
    """Allow trusted private network URL input only when explicitly requested."""
    httpx_get_mock = mock_httpx_get(
        MockHttpxResponse("http://127.0.0.1/schema.json", '{"type": "object", "title": "LocalSchema"}')
    )

    run_main_with_args(
        [
            "--url",
            "http://127.0.0.1/schema.json",
            "--output",
            str(output_file),
            "--input-file-type",
            "jsonschema",
            "--disable-timestamp",
            "--allow-private-network",
        ],
    )
    assert_httpx_get_kwargs(httpx_get_mock, expected_url="http://127.0.0.1/schema.json")


def test_cli_url_blocks_unsafe_host_with_explicit_opt_out(
    output_file: Path,
    tmp_path: Path,
    mock_httpx_get: HttpxGetMockFactory,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Allow CLI to override a configuration file that permits private network requests."""
    pyproject_toml = tmp_path / "pyproject.toml"
    pyproject_toml.write_text(
        "[tool.datamodel-codegen]\nallow-private-network = true\n",
        encoding="utf-8",
    )
    httpx_get_mock = mock_httpx_get()

    with chdir(tmp_path):
        run_main_with_args(
            [
                "--url",
                "http://127.0.0.1/schema.json",
                "--output",
                str(output_file),
                "--input-file-type",
                "jsonschema",
                "--disable-timestamp",
                "--no-allow-private-network",
            ],
            expected_exit=Exit.ERROR,
            capsys=capsys,
            expected_stderr_contains="--allow-private-network",
        )
    assert_httpx_get_kwargs(httpx_get_mock, called=False)


def test_cli_url_blocks_redirect_to_unsafe_host(
    output_file: Path,
    mock_httpx_get: HttpxGetMockFactory,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Validate redirect targets before fetching them."""
    httpx_get_mock = mock_httpx_get(
        MockHttpxResponse(
            "https://example.com/schema.json",
            "{}",
            status_code=302,
            headers={"location": "http://127.0.0.1/schema.json"},
        )
    )

    run_main_with_args(
        [
            "--url",
            "https://example.com/schema.json",
            "--output",
            str(output_file),
            "--input-file-type",
            "jsonschema",
            "--disable-timestamp",
        ],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="--allow-private-network",
    )
    assert_httpx_get_kwargs(httpx_get_mock, expected_url="https://example.com/schema.json")


def test_cli_url_overrides_pyproject_input(
    output_file: Path, tmp_path: Path, mock_httpx_get: HttpxGetMockFactory
) -> None:
    """Test --url takes precedence over pyproject.toml input setting."""
    pyproject_toml = tmp_path / "pyproject.toml"
    pyproject_toml.write_text(
        '[tool.datamodel-codegen]\ninput = "config.json"\ninput-file-type = "jsonschema"\n',
        encoding="utf-8",
    )

    config_input = tmp_path / "config.json"
    config_input.write_text(
        '{"type": "object", "properties": {"from_config": {"type": "string"}}}',
        encoding="utf-8",
    )

    httpx_get_mock = mock_httpx_get(
        MockHttpxResponse(
            "https://example.com/schema.json",
            JSON_SCHEMA_DATA_PATH / "cli_url_overrides_pyproject_input.json",
        )
    )

    with chdir(tmp_path):
        run_main_with_args([
            "--url",
            "https://example.com/schema.json",
            "--output",
            str(output_file),
            "--disable-timestamp",
        ])

    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")
    assert_httpx_get_kwargs(httpx_get_mock, expected_url="https://example.com/schema.json")


@pytest.mark.cli_doc(
    options=["--module-split-mode"],
    option_description="""Split generated models into separate files, one per model class.

The `--module-split-mode=single` flag generates each model class in its own file,
named after the class in snake_case. Use with `--all-exports-scope=recursive` to
create an __init__.py that re-exports all models for convenient imports.""",
    input_schema="jsonschema/module_split_single/input.json",
    cli_args=["--module-split-mode", "single", "--all-exports-scope", "recursive", "--use-exact-imports"],
    golden_output="main_general/generate_builtin_string_normalization_module_split",
    related_options=["--all-exports-scope", "--use-exact-imports"],
)
def test_module_split_mode_single(output_dir: Path) -> None:
    """Split generated models into separate files, one per model class.

    The `--module-split-mode=single` flag generates each model class in its own file,
    named after the class in snake_case. Use with `--all-exports-scope=recursive` to
    create an __init__.py that re-exports all models for convenient imports.
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "module_split_single" / "input.json",
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=[
            "--disable-timestamp",
            "--module-split-mode",
            "single",
            "--all-exports-scope",
            "recursive",
            "--use-exact-imports",
        ],
    )


@pytest.mark.cli_doc(
    options=["--use-standard-primitive-types"],
    option_description="""Use Python standard library types for string formats instead of str.

The `--use-standard-primitive-types` flag configures the code generation to use
Python standard library types (UUID, IPv4Address, IPv6Address, Path) for corresponding
string formats instead of plain str. This affects dataclass, msgspec, and TypedDict
output types. Pydantic already uses these types by default.""",
    input_schema="jsonschema/use_standard_primitive_types.json",
    cli_args=[
        "--output-model-type",
        "dataclasses.dataclass",
        "--use-standard-primitive-types",
    ],
    golden_output="main_general/use_standard_primitive_types.py",
    related_options=["--output-model-type", "--output-datetime-class"],
)
@freeze_time(TIMESTAMP)
def test_use_standard_primitive_types(output_file: Path) -> None:
    """Use Python standard library types for string formats instead of str.

    The `--use-standard-primitive-types` flag configures the code generation to use
    Python standard library types (UUID, IPv4Address, IPv6Address, Path) for corresponding
    string formats instead of plain str. This affects dataclass, msgspec, and TypedDict
    output types. Pydantic already uses these types by default.
    """
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "use_standard_primitive_types.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "dataclasses.dataclass",
            "--use-standard-primitive-types",
            "--disable-timestamp",
        ],
    )


def test_format_code_fallback_on_error(tmp_path: Path, mocker: MockerFixture) -> None:
    """Test that code generation continues with unformatted output when formatting fails."""
    schema = tmp_path / "schema.json"
    schema.write_text('{"type": "object", "properties": {"name": {"type": "string"}}}', encoding="utf-8")
    output = tmp_path / "output.py"

    def mock_format_code(_self: CodeFormatter, _code: str) -> str:
        msg = "mock error"
        raise black.InvalidInput(msg)

    mocker.patch.object(CodeFormatter, "format_code", mock_format_code)

    with pytest.warns(UserWarning, match="Failed to format code.*Emitting unformatted output"):
        generate(
            input_=schema,
            input_file_type=InputFileType.JsonSchema,
            output=output,
            disable_timestamp=True,
        )

    assert_output(output.read_text(encoding="utf-8"), suffix=".py")


def test_format_code_fallback_on_error_init_exports(tmp_path: Path, mocker: MockerFixture) -> None:
    """Test that __init__.py generation continues with unformatted output when formatting fails."""
    output_dir = tmp_path / "output"

    def mock_format_code(_self: CodeFormatter, _code: str) -> str:
        msg = "mock error"
        raise black.InvalidInput(msg)

    mocker.patch.object(CodeFormatter, "format_code", mock_format_code)

    with pytest.warns(UserWarning, match="Failed to format code.*Emitting unformatted output"):
        generate(
            input_=OPEN_API_DATA_PATH / "modular.yaml",
            input_file_type=InputFileType.OpenAPI,
            output=output_dir,
            disable_timestamp=True,
            all_exports_scope=AllExportsScope.Children,
        )

    assert_directory_content(output_dir)


def test_init_exports_without_formatting(tmp_path: Path) -> None:
    """Test that __init__.py exports work correctly when formatting is disabled."""
    output_dir = tmp_path / "output"
    output_dir.mkdir()

    parser = OpenAPIParser(source=OPEN_API_DATA_PATH / "modular.yaml")
    results = parser.parse(
        format_=False,
        all_exports_scope=AllExportsScope.Children,
    )

    assert_generated_modules_output(results)


def test_generate_parent_scoped_naming_backward_compat(tmp_path: Path) -> None:
    """Test generate() with parent_scoped_naming=True triggers ModelResolver backward compat."""
    output_file = tmp_path / "output.py"
    generate(
        input_=JSON_SCHEMA_DATA_PATH / "naming_strategy" / "input.json",
        input_file_type=InputFileType.JsonSchema,
        output=output_file,
        output_model_type=DataModelType.PydanticV2BaseModel,
        disable_timestamp=True,
        parent_scoped_naming=True,
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


def test_ruff_check_and_format_combined(output_file: Path) -> None:
    """Test ruff check and format run together in a pipeline for single file."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        output_path=output_file,
        extra_args=["--formatters", "ruff-check", "ruff-format", "--disable-timestamp"],
    )


def test_ruff_check_only(output_file: Path) -> None:
    """Test ruff check formatter alone for single file."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        output_path=output_file,
        extra_args=["--formatters", "ruff-check", "--disable-timestamp"],
    )


def test_ruff_format_only(output_file: Path) -> None:
    """Test ruff format formatter alone for single file."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        output_path=output_file,
        extra_args=["--formatters", "ruff-format", "--disable-timestamp"],
    )


def test_builtin_formatter_does_not_validate_black_support(output_file: Path, mocker: MockerFixture) -> None:
    """Test dependency-free formatter path does not require Black target support checks."""
    mocker.patch("datamodel_code_generator.__main__.is_supported_in_black", side_effect=AssertionError)

    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--formatters", "builtin", "--disable-timestamp"],
    )


@pytest.mark.abnormal_path("whether the installed black formats a target Python version depends on the CI lane's black")
@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_black_without_target_support_names_black_requirement(
    output_file: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, entrypoint: str
) -> None:
    """Test the CLI and generate() name the black requirement when the installed black cannot format the target."""
    monkeypatch.setattr("datamodel_code_generator.format._get_black_python_version_map", dict)
    message = (
        "Installed black doesn't support Python version 3.15.\n"
        "You have to install a newer black.\n"
        f"Installed black version: {black.__version__}"
    )
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "simple_string.json",
            output_path=output_file,
            input_file_type="jsonschema",
            expected_exit=Exit.ERROR,
            output_should_not_exist=True,
            capsys=capsys,
            expected_stderr=f"{message}\n",
            extra_args=["--formatters", "black", "--target-python-version", "3.15"],
        )
        return
    with pytest.raises(Error, match=f"^{re.escape(message)}$"):
        generate(
            JSON_SCHEMA_DATA_PATH / "simple_string.json",
            input_file_type=InputFileType.JsonSchema,
            output=output_file,
            target_python_version=PythonVersion.PY_315,
        )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize(
    ("missing", "formatters", "message"),
    [
        pytest.param(
            ("black", "isort"),
            None,
            "black and isort are not installed but were requested as output formatters. Install them "
            "(datamodel-code-generator[black,isort]), or use the built-in formatter with --formatters builtin "
            "(formatters=[Formatter.BUILTIN] in the Python API).",
            id="default-formatters",
        ),
        pytest.param(
            ("black",),
            [Formatter.BLACK],
            "black is not installed but was requested as an output formatter. Install it "
            "(datamodel-code-generator[black]), or use the built-in formatter with --formatters builtin "
            "(formatters=[Formatter.BUILTIN] in the Python API).",
            id="black",
        ),
    ],
)
def test_missing_formatter_names_its_extra(
    entrypoint: str,
    missing: tuple[str, ...],
    formatters: list[Formatter] | None,
    message: str,
    missing_packages: Callable[..., None],
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Test the CLI and generate() name the extra of a requested formatter that is not installed."""
    missing_packages(*missing)
    if entrypoint == "cli":
        formatter_args = [] if formatters is None else ["--formatters", *(formatter.value for formatter in formatters)]
        run_main_with_args(
            [
                "--input",
                str(JSON_SCHEMA_DATA_PATH / "simple_string.json"),
                "--input-file-type",
                "jsonschema",
                "--output",
                str(output_file),
                *formatter_args,
            ],
            expected_exit=Exit.ERROR,
            capsys=capsys,
            expected_stderr_contains=f"ImportError: {message}\n",
            use_builtin_default_formatter=False,
        )
        return
    with pytest.raises(ImportError, match=f"^{re.escape(message)}$"):
        generate(
            JSON_SCHEMA_DATA_PATH / "simple_string.json",
            input_file_type=InputFileType.JsonSchema,
            output=output_file,
            formatters=formatters,
        )


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
def test_missing_genson_names_its_extra(
    entrypoint: str,
    missing_packages: Callable[..., None],
    output_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Test the CLI and generate() name the genson extra for data input when Genson is not installed."""
    missing_packages("genson")
    message = (
        "Please run `pip install 'datamodel-code-generator[genson]'` to generate from JSON, YAML, CSV or dict data."
    )
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=JSON_DATA_PATH / "pet.json",
            output_path=output_file,
            input_file_type="json",
            expected_exit=Exit.ERROR,
            output_should_not_exist=True,
            capsys=capsys,
            expected_stderr_contains=f"ModuleNotFoundError: {message}\n",
        )
        return
    with pytest.raises(ModuleNotFoundError, match=f"^{re.escape(message)}$"):
        generate({"name": "dog", "age": 2}, input_file_type=InputFileType.Dict, output=output_file)


@pytest.mark.parametrize("entrypoint", ["cli", "api"])
@pytest.mark.parametrize(
    "template_source",
    [pytest.param("templates_extensions", id="root-template"), pytest.param(None, id="no-root-template")],
)
def test_missing_jinja2_names_its_extra(
    entrypoint: str,
    template_source: str | None,
    missing_packages: Callable[..., None],
    output_file: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Test the CLI and generate() name the jinja2 extra for a custom template directory when Jinja2 is not installed.

    A directory overriding the model's own template and one that does not each load Jinja2 first.
    """
    templates = tmp_path / "templates"
    if template_source is None:
        templates.mkdir()
    else:
        shutil.copytree(DATA_PATH / template_source, templates)
    missing_packages("jinja2")
    message = "Please run `pip install 'datamodel-code-generator[jinja2]'` to render custom templates."
    if entrypoint == "cli":
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "simple_string.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=["--custom-template-dir", str(templates)],
            expected_exit=Exit.ERROR,
            output_should_not_exist=True,
            capsys=capsys,
            expected_stderr_contains=f"ModuleNotFoundError: {message}\n",
        )
        return
    with pytest.raises(ModuleNotFoundError, match=f"^{re.escape(message)}$"):
        generate(
            JSON_SCHEMA_DATA_PATH / "simple_string.json",
            input_file_type=InputFileType.JsonSchema,
            output=output_file,
            custom_template_dir=templates,
        )


def test_missing_jinja2_names_its_extra_for_client_templates(
    missing_packages: Callable[..., None],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Test a client run names the jinja2 extra when a client template is the first template Jinja2 would render.

    An API without schemas renders no model, so the client's template override loads Jinja2 first.
    """
    monkeypatch.chdir(tmp_path)
    Path("api.yaml").write_text(
        "openapi: 3.0.3\ninfo:\n  title: Ping\n  version: '1'\nservers:\n  - url: https://example.com\n"
        "paths:\n  /ping:\n    get:\n      operationId: ping\n      responses:\n        '204':\n"
        "          description: No content\n",
        encoding="utf-8",
    )
    (templates := Path("templates", "client")).mkdir(parents=True)
    (templates / "readme.jinja2").write_text("Ping client\n", encoding="utf-8")
    missing_packages("jinja2")
    message = "Please run `pip install 'datamodel-code-generator[jinja2]'` to render custom templates."
    run_main_and_assert(
        input_path=Path("api.yaml"),
        output_path=Path("models.py"),
        input_file_type="openapi",
        extra_args=[
            *("--openapi-scopes", "schemas", "api", "--formatters", "builtin"),
            *("--generate-client", "httpx2", "--client-package", "client", "--client-model-package", "models"),
            *("--client-output", "client", "--custom-template-dir", "templates", "--disable-timestamp"),
        ],
        expected_exit=Exit.ERROR,
        output_should_not_exist=True,
        capsys=capsys,
        expected_stderr_contains=f"ModuleNotFoundError: {message}\n",
    )


def test_missing_argcomplete_ends_completion_quietly(
    missing_packages: Callable[..., None], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Test a shell completion request without argcomplete ends at once, without output, before parsing arguments."""
    missing_packages("argcomplete")
    monkeypatch.setenv("_ARGCOMPLETE", "1")
    run_main_with_args(["--help"], expected_exit=Exit.ERROR, capsys=capsys, assert_no_stderr=True)


def test_ruff_batch_formatting_directory(output_dir: Path) -> None:
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "all_exports_multi_file",
        output_path=output_dir,
        extra_args=["--formatters", "ruff-check", "ruff-format", "--disable-timestamp"],
        skip_code_validation=True,
    )


@pytest.mark.parametrize(
    ("encoding", "formatters"),
    [
        pytest.param("utf-16", ["ruff-format"], id="utf-16-format"),
        pytest.param("latin-1", ["ruff-format"], id="latin-1-format"),
        pytest.param("latin-1", ["ruff-check", "ruff-format"], id="latin-1-check-format"),
    ],
)
def test_ruff_formats_directory_written_in_another_encoding(
    encoding: str, formatters: list[str], tmp_path: Path, output_dir: Path
) -> None:
    """Run Ruff over a model directory that is written in an encoding Ruff cannot read.

    Ruff reads and writes UTF-8 only. It sees the files as UTF-8, and they are written in the requested encoding.
    """
    (source := tmp_path / "modular.yaml").write_bytes(
        (OPEN_API_DATA_PATH / "modular.yaml").read_text(encoding="utf-8").encode(encoding)
    )
    run_main_and_assert(
        input_path=source,
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            *("--encoding", encoding, "--custom-file-header", "# Café"),
            *("--formatters", *formatters, "--disable-timestamp"),
        ],
        skip_code_validation=True,
    )


@pytest.mark.parametrize(
    ("encoding", "formatters"),
    [
        pytest.param("utf-16", ["ruff-format"], id="utf-16-format"),
        pytest.param("latin-1", ["ruff-format"], id="latin-1-format"),
        pytest.param("latin-1", ["ruff-check"], id="latin-1-check"),
        pytest.param("latin-1", ["ruff-check", "ruff-format"], id="latin-1-check-format"),
    ],
)
def test_ruff_formats_file_written_in_another_encoding(
    encoding: str, formatters: list[str], tmp_path: Path, output_file: Path
) -> None:
    """Run Ruff over a model file with a non-ASCII description that is written in an encoding Ruff cannot read.

    Ruff reads and writes UTF-8 only. It is given the code as UTF-8, and the file is written in the requested encoding.
    """
    schema = {
        "title": "Pet",
        "type": "object",
        "description": "Café",
        "properties": {"name": {"type": "string", "description": "Café"}, "tag": {"type": "integer"}},
    }
    (source := tmp_path / "pet.json").write_bytes(json.dumps(schema, ensure_ascii=False).encode(encoding))
    run_main_and_assert(
        input_path=source,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--encoding", encoding, "--formatters", *formatters, "--disable-timestamp"],
        skip_code_validation=True,
    )


def test_type_checking_imports_default_to_runtime_imports_for_modular_pydantic_ruff(output_dir: Path) -> None:
    """Test modular Pydantic output keeps runtime imports by default when Ruff formats a directory."""
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "modular.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "ruff-check",
            "ruff-format",
            "--disable-timestamp",
        ],
        name="tree",
    )
    assert_runtime_import_package(output_dir, name="tree")


@pytest.mark.cli_doc(
    options=["--no-use-type-checking-imports"],
    option_description="""Keep generated model imports available at runtime when using Ruff fixes.

The `--no-use-type-checking-imports` flag prevents Ruff from moving generated model imports
into `TYPE_CHECKING` blocks. This is useful for modular Pydantic output where referenced
models need to be importable at runtime without calling `model_rebuild()` manually.
In the multi-module Pydantic + `ruff-check` case, runtime imports are preserved by default.
`--use-type-checking-imports` opts back into the old TYPE_CHECKING-only behavior, which can
require manual `model_rebuild()` calls for cross-module runtime references.""",
    input_schema="openapi/modular.yaml",
    cli_args=[
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--formatters",
        "ruff-check",
        "ruff-format",
        "--no-use-type-checking-imports",
        "--disable-timestamp",
    ],
    golden_output="main_general/no_use_type_checking_imports.tree/_internal.py",
    related_options=["--use-type-checking-imports", "--formatters", "--use-exact-imports"],
)
def test_no_use_type_checking_imports(output_dir: Path) -> None:
    """Keep generated model imports available at runtime when using Ruff fixes.

    The `--no-use-type-checking-imports` flag prevents Ruff from moving generated model imports
    into `TYPE_CHECKING` blocks. This is useful for modular Pydantic output where referenced
    models need to be importable at runtime without calling `model_rebuild()` manually.
    In the multi-module Pydantic + `ruff-check` case, runtime imports are preserved by default.
    `--use-type-checking-imports` opts back into the old TYPE_CHECKING-only behavior, which can
    require manual `model_rebuild()` calls for cross-module runtime references.
    """
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / "modular.yaml",
        output_path=output_dir,
        input_file_type="openapi",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--formatters",
            "ruff-check",
            "ruff-format",
            "--no-use-type-checking-imports",
            "--disable-timestamp",
        ],
        name="tree",
    )
    assert_runtime_import_package(output_dir, name="tree")


def test_generate_multi_module_pydantic_ruff_defaults_to_runtime_imports() -> None:
    result = generate(
        OPEN_API_DATA_PATH / "modular.yaml",
        input_file_type=InputFileType.OpenAPI,
        output=None,
        output_model_type=DataModelType.PydanticV2BaseModel,
        formatters=[Formatter.RUFF_CHECK, Formatter.RUFF_FORMAT],
        disable_timestamp=True,
    )

    assert_generated_modules_output(
        result,
    )


@pytest.mark.cli_doc(
    options=["--use-type-checking-imports"],
    option_description="""Allow Ruff to move typing-only imports into TYPE_CHECKING blocks.

The `--use-type-checking-imports` flag explicitly re-enables Ruff's TYPE_CHECKING import moves
for multi-module Pydantic output where runtime imports might otherwise be preserved by default.""",
    input_schema="openapi/modular.yaml",
    cli_args=[
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--formatters",
        "ruff-check",
        "ruff-format",
        "--use-type-checking-imports",
        "--disable-timestamp",
    ],
    golden_output="main_general/use_type_checking_imports_for_multi_module_pydantic_ruff/_internal.py",
    related_options=["--no-use-type-checking-imports", "--formatters", "--use-exact-imports"],
)
def test_use_type_checking_imports_for_multi_module_pydantic_ruff() -> None:
    """Allow Ruff to move typing-only imports into TYPE_CHECKING blocks.

    The `--use-type-checking-imports` flag explicitly re-enables Ruff's TYPE_CHECKING import moves
    for multi-module Pydantic output where runtime imports might otherwise be preserved by default.
    """
    result = generate(
        OPEN_API_DATA_PATH / "modular.yaml",
        input_file_type=InputFileType.OpenAPI,
        output=None,
        output_model_type=DataModelType.PydanticV2BaseModel,
        formatters=[Formatter.RUFF_CHECK, Formatter.RUFF_FORMAT],
        use_type_checking_imports=True,
        disable_timestamp=True,
    )

    assert_generated_modules_output(
        result,
    )


def test_generate_returns_string_when_output_none() -> None:
    """Test that generate() returns str when output=None for single file."""
    json_schema = '{"type": "object", "properties": {"name": {"type": "string"}}}'
    run_generate_and_assert(
        input_=json_schema,
        input_file_type=InputFileType.JsonSchema,
        input_filename="test.json",
        disable_timestamp=True,
    )


def test_generate_accepts_path_input(output_file: Path) -> None:
    """Test generate() reads Path inputs as local schema files."""
    with chdir(output_file.parent):
        relative_root = output_file.parent.relative_to(output_file.parent)
        run_generate_file_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "person.json",
            output_path=output_file.relative_to(output_file.parent),
            input_file_type=InputFileType.JsonSchema,
            disable_timestamp=True,
            settings_path=relative_root,
            http_local_ref_path=relative_root,
        )


@pytest.mark.parametrize("custom_formatters", [None, []], ids=["custom-unset", "custom-empty"])
def test_generate_with_empty_formatters(output_file: Path, custom_formatters: list[str] | None) -> None:
    """Skip formatter work when the explicit formatter list is empty."""
    run_generate_file_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type=InputFileType.JsonSchema,
        disable_timestamp=True,
        formatters=[],
        custom_formatters=custom_formatters,
    )


def test_generate_does_not_mutate_extra_template_data() -> None:
    """Keep reusable GenerateConfig template data isolated per call."""
    config = GenerateConfig(
        input_file_type=InputFileType.JsonSchema,
        output_model_type=DataModelType.PydanticV2BaseModel,
        disable_timestamp=True,
        allow_extra_fields=True,
        extra_template_data={"#all#": {"unused_list": ["stable"], "unused_set": {"stable"}}},
        formatters=[],
    )

    with assert_inputs_not_mutated({"extra_template_data": config.extra_template_data}):
        generate(JSON_SCHEMA_DATA_PATH / "person.json", config=config)
        result = generate(
            JSON_SCHEMA_DATA_PATH / "person.json",
            config=config.model_copy(update={"allow_extra_fields": False}),
        )

    assert_output(f"{result}\n")


@pytest.mark.allow_direct_assert
def test_copy_template_data_preserves_aliases_and_cycles() -> None:
    """Keep shared JSON-like values shared within only the detached copy."""
    from datamodel_code_generator._template_data import copy_template_data

    shared: list[object] = []
    source = {"first": shared, "second": shared}
    shared.append(source)

    copied = copy_template_data(source, {})

    assert copied is not source
    assert copied["first"] is copied["second"]
    assert copied["first"][0] is copied


@pytest.mark.allow_direct_assert
def test_deferred_config_rebuild_is_thread_safe() -> None:
    """Build shared deferred Pydantic config state once under concurrent use."""
    from pydantic import BaseModel as PydanticBaseModel
    from pydantic import ConfigDict

    from datamodel_code_generator.config import _rebuild_config_model

    # Keep the real rebuild active long enough for competing workers to reach the locked recheck.
    deferred_config = type(
        "_DeferredThreadConfig",
        (PydanticBaseModel,),
        {
            "__annotations__": {
                **{f"value_{index}": "DeferredValue" for index in range(4096)},
                "value": "DeferredValue",
            },
            **{f"value_{index}": 0 for index in range(4096)},
            "model_config": ConfigDict(defer_build=True),
        },
    )
    assert not deferred_config.__pydantic_complete__

    def rebuild_and_validate(value: int) -> object:
        _rebuild_config_model(deferred_config, {"DeferredValue": int})
        return deferred_config.model_validate({"value": value})

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(rebuild_and_validate, range(32)))

    assert deferred_config.__pydantic_complete__
    assert [result.value for result in results] == list(range(32))


@pytest.mark.allow_direct_assert
def test_generate_serializes_cwd_dependent_extensions(tmp_path: Path) -> None:
    """Keep cwd-dependent extension calls in their own output context."""
    first_entered = Event()
    second_started = Event()
    second_entered = Event()
    release_first = Event()
    observed_cwds: dict[str, set[Path]] = defaultdict(set)
    first_output = tmp_path / "first" / "model.py"
    second_output = tmp_path / "second" / "model.py"
    first_output.parent.mkdir()
    second_output.parent.mkdir()

    def first_name_generator(name: str) -> str:
        observed_cwds["first"].add(Path.cwd())
        first_entered.set()
        if not release_first.wait(timeout=5):  # pragma: no cover
            pytest.fail("Timed out waiting to release the first generator")
        return name

    def second_name_generator(name: str) -> str:
        observed_cwds["second"].add(Path.cwd())
        second_entered.set()
        return name

    def run_second_generation() -> str | GeneratedModules | None:
        second_started.set()
        return generate(
            **options,
            output=second_output,
            custom_class_name_generator=second_name_generator,
        )

    options = {
        "input_": JSON_SCHEMA_DATA_PATH / "person.json",
        "input_file_type": InputFileType.JsonSchema,
        "disable_timestamp": True,
        "formatters": [],
    }
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(
            generate,
            **options,
            output=first_output,
            custom_class_name_generator=first_name_generator,
        )
        assert first_entered.wait(timeout=5)
        second = executor.submit(run_second_generation)
        assert second_started.wait(timeout=5)
        assert not second_entered.wait(timeout=0.1)
        release_first.set()
        first.result(timeout=5)
        second.result(timeout=5)

    assert observed_cwds == {
        "first": {first_output.parent},
        "second": {second_output.parent},
    }
    assert_output(first_output.read_text(encoding="utf-8"), name="model", suffix=".py")
    assert_output(second_output.read_text(encoding="utf-8"), name="model", suffix=".py")


def test_generate_in_overlapping_threads_keeps_the_warning_hook(recwarn: pytest.WarningsRecorder) -> None:
    """Show the warning of a later generation after two generations overlap in threads, each inside its parse.

    The parse that ends first leaves the hook its warnings are shown through to the other, and the one that ends last
    puts back the hook it replaced, so no hook of an ended parse stays to drop the warning a later generation shows.
    """
    warnings.simplefilter("always")
    hook = warnings.showwarning
    options = {
        "input_": JSON_SCHEMA_DATA_PATH / "closed_pattern_properties.json",
        "input_file_type": InputFileType.JsonSchema,
        "formatters": [],
    }

    def generate_held(entered: Event, release: Event) -> str | GeneratedModules | None:
        def hold(name: str) -> str:
            entered.set()
            release.wait(timeout=5)
            return name

        return generate(**options, custom_class_name_generator=hold)

    first_entered, first_release, second_entered, second_release = Event(), Event(), Event(), Event()
    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(generate_held, first_entered, first_release)
        observations = [f"first_inside={first_entered.wait(timeout=5)}"]
        second = executor.submit(generate_held, second_entered, second_release)
        observations.append(f"second_inside={second_entered.wait(timeout=5)}")
        first_release.set()
        first.result(timeout=5)
        second_release.set()
        second.result(timeout=5)
    observations.append(f"hook_kept={warnings.showwarning is hook}")
    shown_before = len(recwarn)
    generate(**options)
    observations.extend(str(warning.message) for warning in list(recwarn)[shown_before:])
    assert_output("\n".join((*observations, "")))


@pytest.mark.allow_direct_assert
def test_generate_does_not_capture_legacy_output_cwd(tmp_path: Path) -> None:
    """Resolve a normal request after a cwd-dependent request restores the caller context."""
    legacy_entered = Event()
    release_legacy = Event()
    normal_started = Event()
    normal_finished = Event()
    caller_cwd = Path.cwd()
    input_path = (JSON_SCHEMA_DATA_PATH / "person.json").relative_to(caller_cwd)
    legacy_output = tmp_path / "legacy" / "model.py"
    normal_output = tmp_path / "normal" / "model.py"
    legacy_output.parent.mkdir()
    normal_output.parent.mkdir()

    def wait_in_legacy_context(name: str) -> str:
        legacy_entered.set()
        if not release_legacy.wait(timeout=5):  # pragma: no cover
            pytest.fail("Timed out waiting to release legacy generation")
        return name

    def run_normal_generation() -> str | GeneratedModules | None:
        normal_started.set()
        try:
            return generate(
                input_path,
                output=normal_output,
                input_file_type=InputFileType.JsonSchema,
                disable_timestamp=True,
                formatters=[],
            )
        finally:
            normal_finished.set()

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            legacy = executor.submit(
                generate,
                input_path,
                output=legacy_output,
                input_file_type=InputFileType.JsonSchema,
                disable_timestamp=True,
                formatters=[],
                custom_class_name_generator=wait_in_legacy_context,
            )
            assert legacy_entered.wait(timeout=5)
            normal = executor.submit(run_normal_generation)
            assert normal_started.wait(timeout=5)
            assert not normal_finished.wait(timeout=0.1)
            release_legacy.set()
            legacy.result(timeout=5)
            normal.result(timeout=5)
    finally:
        release_legacy.set()

    assert Path.cwd() == caller_cwd
    assert_output(legacy_output.read_text(encoding="utf-8"), name="model", suffix=".py")
    assert_output(normal_output.read_text(encoding="utf-8"), name="model", suffix=".py")


def test_generate_resolves_relative_custom_template_dir_from_caller_cwd(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Keep API template paths anchored to the caller when output changes cwd."""
    project_root = Path(__file__).parents[2]
    relative_template_dir = Path("tests/data/templates_relative_dir")
    monkeypatch.chdir(project_root)

    generate_options = {
        "input_file_type": InputFileType.JsonSchema,
        "custom_template_dir": relative_template_dir,
    }
    with freeze_time(TIMESTAMP):
        run_generate_and_assert(
            input_=JSON_SCHEMA_DATA_PATH / "pet_simple.json",
            name="api",
            **generate_options,
        )
        run_generate_file_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "pet_simple.json",
            output_path=tmp_path / "relative" / "model.py",
            name="model",
            **generate_options,
        )
        run_generate_file_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "pet_simple.json",
            output_path=tmp_path / "absolute" / "model.py",
            name="model",
            **{
                **generate_options,
                "custom_template_dir": project_root / relative_template_dir,
            },
        )
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "pet_simple.json",
            output_path=tmp_path / "cli.py",
            input_file_type="jsonschema",
            name="model",
            force_exec_validation=True,
            extra_args=[
                "--custom-template-dir",
                str(relative_template_dir),
            ],
        )
    for output_path in (tmp_path / "relative" / "model.py", tmp_path / "absolute" / "model.py"):
        validate_generated_code(output_path.read_text(encoding="utf-8"), str(output_path), do_exec=True)


def test_generate_with_custom_formatter_and_empty_formatters(output_file: Path) -> None:
    """Keep custom formatting when the built-in formatter list is empty."""
    run_generate_file_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type=InputFileType.JsonSchema,
        disable_timestamp=True,
        formatters=[],
        custom_formatters=["tests.data.python.custom_formatters.add_comment"],
    )


def test_custom_formatters_text_with_spaces_and_empty_items(output_file: Path) -> None:
    """Test --custom-formatters reads the modules of a comma-delimited text like --additional-imports reads imports."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--disable-timestamp",
            "--custom-formatters",
            "tests.data.python.custom_formatters.add_comment, ,tests.data.python.custom_formatters.replace_text,",
        ],
    )


def test_parser_formatter_builder_override_with_empty_formatters() -> None:
    """Keep subclass formatter-builder hooks active with an empty formatter list."""
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser
    from tests.data.python.custom_formatters.add_comment import CodeFormatter as AddCommentFormatter

    class ConfiguringJsonSchemaParser(JsonSchemaParser):
        code_formatter_build_count = 0

        def _build_code_formatter(
            self,
            settings_path: Path | None,
            *,
            is_multi_module_output: bool,
        ) -> CodeFormatter:
            code_formatter = super()._build_code_formatter(
                settings_path,
                is_multi_module_output=is_multi_module_output,
            )
            code_formatter.custom_formatters.append(AddCommentFormatter(formatter_kwargs={}))
            self.code_formatter_build_count += 1
            return code_formatter

    parser = ConfiguringJsonSchemaParser(
        source=(JSON_SCHEMA_DATA_PATH / "person.json").resolve(),
        formatters=[],
    )
    assert_output(f"{parser.parse()}\n", suffix=".py")
    assert_output(f"{parser.code_formatter_build_count}\n", name="calls")


def test_parser_instance_formatter_builder_with_empty_formatters() -> None:
    """Keep an instance-injected formatter builder active with an empty formatter list."""
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser
    from tests.data.python.custom_formatters.add_comment import CodeFormatter as AddCommentFormatter

    parser = JsonSchemaParser(
        source=(JSON_SCHEMA_DATA_PATH / "person.json").resolve(),
        formatters=[],
    )
    default_builder = parser._build_code_formatter
    code_formatter_build_count = 0

    def build_code_formatter(
        settings_path: Path | None,
        *,
        is_multi_module_output: bool,
    ) -> CodeFormatter:
        nonlocal code_formatter_build_count
        code_formatter = default_builder(
            settings_path,
            is_multi_module_output=is_multi_module_output,
        )
        code_formatter.custom_formatters.append(AddCommentFormatter(formatter_kwargs={}))
        code_formatter_build_count += 1
        return code_formatter

    parser._build_code_formatter = build_code_formatter  # type: ignore[method-assign]
    assert_output(f"{parser.parse()}\n", suffix=".py")
    assert_output(f"{code_formatter_build_count}\n", name="calls")


def test_generate_keeps_existing_path_string_input() -> None:
    """Test generate() keeps existing path strings as inline source text."""
    run_generate_and_assert(
        input_=str(JSON_SCHEMA_DATA_PATH / "person.json"),
        input_file_type=InputFileType.Yaml,
        input_filename="inline.yaml",
        disable_timestamp=True,
    )


def test_generate_keeps_non_path_string_input() -> None:
    """Test generate() keeps non-path strings as inline source text."""
    run_generate_and_assert(
        input_="name: Alice",
        input_file_type=InputFileType.Yaml,
        input_filename="inline.yaml",
        disable_timestamp=True,
    )


def test_generate_warns_when_input_string_is_existing_path_on_failure(tmp_path: Path) -> None:
    """Test failed string input warns when the value is an existing path."""
    input_path = tmp_path / "schema.json"
    input_path.write_text("{", encoding="utf-8")

    with pytest.warns(UserWarning, match="Path"), pytest.raises(Error):
        generate(
            input_=str(input_path),
            input_file_type=InputFileType.Json,
            disable_timestamp=True,
            formatters=[],
        )


def test_generate_warning_does_not_mask_original_error_with_strict_warning_filter(tmp_path: Path) -> None:
    """Test strict warning filters do not replace the original generate error."""
    input_path = tmp_path / "schema.json"
    input_path.write_text("{", encoding="utf-8")

    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        with pytest.raises(Error):
            generate(
                input_=str(input_path),
                input_file_type=InputFileType.Json,
                disable_timestamp=True,
                formatters=[],
            )


def test_generate_does_not_warn_for_non_existing_path_string_on_failure(tmp_path: Path) -> None:
    """Test failed string input only warns for values resolving to existing paths."""
    invalid_input_path = tmp_path / "invalid.json"
    invalid_input_path.write_text("{", encoding="utf-8")

    failed_inputs: tuple[Path | str, ...] = (
        invalid_input_path,
        "not\njson",
        str(tmp_path / "missing.json"),
        "~this-user-should-not-exist-20260703/schema.json",
    )
    for failed_input in failed_inputs:
        with warnings.catch_warnings(record=True) as warning_records:
            warnings.simplefilter("always")
            with pytest.raises(Error):
                generate(
                    input_=failed_input,
                    input_file_type=InputFileType.Json,
                    disable_timestamp=True,
                    formatters=[],
                )
        assert_warnings_do_not_contain(
            warning_records,
            "pass a `Path` object to read it as a file",
        )


def test_generate_returns_string_with_pydantic_v2() -> None:
    json_schema = '{"type": "object", "properties": {"value": {"type": "number"}}}'
    run_generate_and_assert(
        input_=json_schema,
        input_file_type=InputFileType.JsonSchema,
        input_filename="schema.json",
        output_model_type=DataModelType.PydanticV2BaseModel,
        disable_timestamp=True,
    )


def test_generate_returns_string_with_dataclass() -> None:
    json_schema = '{"type": "object", "properties": {"value": {"type": "string"}}}'
    run_generate_and_assert(
        input_=json_schema,
        input_file_type=InputFileType.JsonSchema,
        input_filename="data.json",
        output_model_type=DataModelType.DataclassesDataclass,
        disable_timestamp=True,
    )


def test_generate_uses_multiline_docstring_by_default() -> None:
    """Test that schema descriptions keep the historical multi-line docstring format."""
    json_schema = '{"title": "Person", "description": "Person model", "type": "object", "properties": {}}'
    run_generate_and_assert(
        input_=json_schema,
        input_file_type=InputFileType.JsonSchema,
        input_filename="schema.json",
        use_schema_description=True,
        disable_timestamp=True,
    )


def test_generate_uses_single_line_docstring_when_enabled() -> None:
    """Test that schema descriptions use one-line docstrings when requested."""
    json_schema = '{"title": "Person", "description": "Person model", "type": "object", "properties": {}}'
    run_generate_and_assert(
        input_=json_schema,
        input_file_type=InputFileType.JsonSchema,
        input_filename="schema.json",
        use_schema_description=True,
        use_single_line_docstring=True,
        disable_timestamp=True,
    )


@pytest.mark.cli_doc(
    options=["--use-single-line-docstring"],
    option_description="""Emit short docstrings on a single line.

The `--use-single-line-docstring` flag formats docstrings that fit on one line
as compact single-line docstrings while keeping the historical multi-line
format as the default.""",
    input_schema="jsonschema/person.json",
    cli_args=["--use-field-description", "--use-single-line-docstring"],
    golden_output="main/main_general/main_use_single_line_docstring.py",
    related_options=["--use-schema-description", "--use-field-description"],
)
def test_main_use_single_line_docstring(output_file: Path) -> None:
    """Emit short docstrings on a single line."""
    run_main_and_assert(
        input_path=DATA_PATH / "jsonschema" / "person.json",
        output_path=output_file,
        extra_args=["--use-field-description", "--use-single-line-docstring"],
    )


def test_generate_returns_none_when_output_path_provided(tmp_path: Path) -> None:
    json_schema = '{"type": "object", "properties": {"name": {"type": "string"}}}'
    output = tmp_path / "model.py"
    result = generate(
        json_schema,
        input_file_type=InputFileType.JsonSchema,
        output=output,
        disable_timestamp=True,
    )
    assert_generate_wrote_file(result, output)


def test_generate_file_content_matches_return_value(tmp_path: Path) -> None:
    """Test that file content matches what would be returned with output=None."""
    json_schema = '{"type": "object", "properties": {"id": {"type": "integer"}}}'

    return_result = generate(
        json_schema,
        input_file_type=InputFileType.JsonSchema,
        input_filename="test.json",
        disable_timestamp=True,
    )

    output = tmp_path / "model.py"
    generate(
        json_schema,
        input_file_type=InputFileType.JsonSchema,
        input_filename="test.json",
        output=output,
        disable_timestamp=True,
    )
    assert_generated_file_matches_output(return_result, output)


def test_generate_returns_dict_for_multiple_modules(tmp_path: Path) -> None:
    main_schema = tmp_path / "main.json"
    main_schema.write_text(
        """{
        "$schema": "http://json-schema.org/draft-07/schema#",
        "definitions": {
            "User": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "address": {"$ref": "address.json#/definitions/Address"}
                }
            }
        }
    }"""
    )

    address_schema = tmp_path / "address.json"
    address_schema.write_text(
        """{
        "$schema": "http://json-schema.org/draft-07/schema#",
        "definitions": {
            "Address": {
                "type": "object",
                "properties": {
                    "street": {"type": "string"},
                    "city": {"type": "string"}
                }
            }
        }
    }"""
    )

    result = generate(
        tmp_path,
        input_file_type=InputFileType.JsonSchema,
        disable_timestamp=True,
    )

    assert_generated_modules_output(
        result,
        name="modules",
        transform=lambda output: output.replace(f"#   filename:  {tmp_path.name}", "#   filename:  <tmpdir>"),
    )

    with chdir(tmp_path):
        result = generate(
            [main_schema.relative_to(tmp_path), address_schema.relative_to(tmp_path)],
            input_file_type=InputFileType.JsonSchema,
            disable_timestamp=True,
        )
    assert_generated_modules_output(
        result,
        name="modules",
        transform=lambda output: output.replace("#   filename:  <dict>", "#   filename:  <tmpdir>"),
    )


def test_generate_path_lists_keep_caller_or_common_base(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Generate relative and external API path lists without changing module paths."""
    source_dir = JSON_SCHEMA_DATA_PATH / "multiple_files"
    source_names = ("file_d.json", "file_b.json", "file_a.json", "file_c.json")
    absolute_paths = [source_dir / name for name in source_names]
    formatters = [Formatter.BLACK, Formatter.ISORT]

    monkeypatch.chdir(source_dir)
    relative_paths = [Path(name) for name in source_names]
    for input_paths in (relative_paths, absolute_paths):
        with assert_inputs_not_mutated({"input_paths": input_paths}):
            modules = generate(input_paths, input_file_type=InputFileType.Auto, formatters=formatters)
        assert_generated_modules_output(modules, name="api")

    run_generate_and_assert(
        input_=Path("file_b.json"),
        input_file_type=InputFileType.Auto,
        formatters=formatters,
        name="model",
    )
    run_generate_and_assert(
        input_=(source_dir / "file_b.json").read_text(encoding="utf-8"),
        input_file_type=InputFileType.Auto,
        input_filename="file_b.json",
        formatters=formatters,
        name="model",
    )

    single_modules = generate([Path("file_b.json")], input_file_type=InputFileType.Auto, formatters=formatters)
    assert_generated_modules_output(single_modules, name="single")

    monkeypatch.chdir(tmp_path)
    with assert_inputs_not_mutated({"input_paths": absolute_paths}):
        modules = generate(absolute_paths, input_file_type=InputFileType.Auto, formatters=formatters)
    assert_generated_modules_output(modules, name="api")

    api_output = tmp_path / "api"
    with assert_inputs_not_mutated({"input_paths": absolute_paths}):
        generate(
            absolute_paths,
            input_file_type=InputFileType.JsonSchema,
            output=api_output,
            formatters=formatters,
        )
    assert_directory_content(api_output, name="files")

    run_main_and_assert(
        input_path=source_dir,
        output_path=tmp_path / "cli",
        input_file_type="jsonschema",
        name="cli",
    )


@pytest.mark.parametrize("use_cache", [False, True])
@pytest.mark.parametrize(("encoding", "newline"), [("utf-8", "\n"), ("utf-16", "\r\n")])
def test_generate_auto_path_list_reuses_detected_first_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, use_cache: bool, encoding: str, newline: str
) -> None:
    """Reuse Auto detection text while generating all real path-list sources."""
    reads: dict[str, int] = defaultdict(int)

    class CountingPath(type(Path())):
        """Count actual source opens without replacing file-system behavior."""

        def open(self, *args: Any, **kwargs: Any) -> Any:
            reads[self.name] += 1
            return super().open(*args, **kwargs)

    source_dir = JSON_SCHEMA_DATA_PATH / "multiple_files"
    source_names = ("file_d.json", "file_b.json", "file_a.json", "file_c.json")
    for name in source_names:
        text = (source_dir / name).read_text(encoding="utf-8")
        (tmp_path / name).write_bytes(text.replace("\n", newline).encode(encoding))
    input_paths = [CountingPath(tmp_path / name) for name in source_names]
    monkeypatch.chdir(tmp_path)
    with _optional_test_parsed_source_cache(use_cache), assert_inputs_not_mutated({"input_paths": input_paths}):
        for _ in range(3):
            reads.clear()
            modules = generate(
                input_paths,
                input_file_type=InputFileType.Auto,
                encoding=encoding,
                formatters=[Formatter.BLACK, Formatter.ISORT],
            )
            assert_generated_modules_output(modules, name="api")
            assert_output(f"{json.dumps(reads, indent=2)}\n", name="reads")


def test_generate_modular_stdout_and_directory_match_fixture(output_dir: Path) -> None:
    """Keep API stdout and directory emission aligned with the modular fixture."""
    generate_options = {
        "input_file_type": InputFileType.OpenAPI,
    }

    with freeze_time(TIMESTAMP):
        generated = generate(OPEN_API_DATA_PATH / "modular.yaml", **generate_options)
        assert_generated_modules_output(generated, name="tree", transform=lambda output: f"{output}\n")

        generate(OPEN_API_DATA_PATH / "modular.yaml", output=output_dir, **generate_options)
    assert_directory_content(output_dir, name="tree")


def test_generate_multimodule_builtin_directory_matches_fixture(output_dir: Path) -> None:
    """Keep deferred non-Ruff directory output on its existing write-only path."""
    generate(
        JSON_SCHEMA_DATA_PATH / "all_exports_multi_file",
        input_file_type=InputFileType.JsonSchema,
        output=output_dir,
        formatters=[Formatter.BUILTIN],
        disable_timestamp=True,
        all_exports_scope=AllExportsScope.Recursive,
    )
    assert_directory_content(output_dir)


def test_generate_builtin_string_normalization_matches_fixture(output_file: Path) -> None:
    """Keep double-quote normalization byte-compatible with the external fixture."""
    run_generate_file_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type=InputFileType.JsonSchema,
        formatters=[Formatter.BUILTIN],
        use_double_quotes=True,
        disable_timestamp=True,
    )


def test_generate_builtin_string_normalization_module_split(output_dir: Path) -> None:
    """Keep double-quote normalization byte-compatible for every generated module."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "module_split_single" / "input.json",
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=[
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--use-double-quotes",
            "--module-split-mode",
            "single",
            "--all-exports-scope",
            "recursive",
            "--use-exact-imports",
        ],
    )


@pytest.mark.allow_direct_assert
def test_generated_modules_type_alias_is_exported() -> None:
    assert GeneratedModules is not None


def test_generate_returns_string_with_custom_file_header() -> None:
    """Default to replacing the generated header when output=None."""
    json_schema = '{"type": "object", "properties": {"name": {"type": "string"}}}'
    custom_header = "# Custom header\n# More comments"
    run_generate_and_assert(
        input_=json_schema,
        input_file_type=InputFileType.JsonSchema,
        custom_file_header=custom_header,
        enable_version_header=True,
    )


@pytest.mark.cli_doc(
    options=["--custom-file-header-mode"],
    option_description="""Choose how a custom file header combines with generated provenance.

The `prepend` mode places a license or copyright header before the generated filename,
timestamp, version, and command metadata. The default `replace` mode preserves existing behavior.""",
    input_schema="jsonschema/simple_string.json",
    cli_args=[
        "--custom-file-header",
        "# Copyright {year}",
        "--custom-file-header-mode",
        "prepend",
        "--disable-timestamp",
        "--enable-version-header",
    ],
    golden_output="main/main_general/main_custom_file_header_prepend.py",
    related_options=["--custom-file-header", "--custom-file-header-path", "--enable-version-header"],
)
def test_main_custom_file_header_prepend(output_file: Path) -> None:
    """Choose how a custom file header combines with generated provenance."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--custom-file-header",
            "# Copyright {year}",
            "--custom-file-header-mode",
            "prepend",
            "--disable-timestamp",
            "--enable-version-header",
        ],
        transform=lambda output: output.replace(
            f"#   version:   {datamodel_code_generator.get_version()}", "#   version:   0.0.0"
        ),
    )


def test_generate_returns_string_with_custom_file_header_prepend() -> None:
    """Prepend a custom header to provenance when output=None."""
    run_generate_and_assert(
        input_=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        input_file_type=InputFileType.JsonSchema,
        custom_file_header="# SPDX-License-Identifier: MIT",
        custom_file_header_mode=CustomFileHeaderMode.Prepend,
        disable_timestamp=True,
    )


@pytest.mark.parametrize(
    "mode", [CustomFileHeaderMode.Replace, CustomFileHeaderMode.Prepend], ids=["replace", "prepend"]
)
def test_generate_custom_file_header_line_breaks_end_as_file_lines(mode: CustomFileHeaderMode) -> None:
    """A CR or CRLF in a custom header is written as the file's newline, like the header's other line breaks."""
    run_generate_and_assert(
        input_=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        input_file_type=InputFileType.JsonSchema,
        custom_file_header="# a\r# b\r\n# c\r\n",
        custom_file_header_mode=mode,
        disable_timestamp=True,
    )


def test_generate_returns_modules_with_custom_file_header_prepend() -> None:
    """Prepend custom and per-file provenance headers for output=None modules."""
    result = generate(
        JSON_SCHEMA_DATA_PATH / "all_exports_multi_file",
        input_file_type=InputFileType.JsonSchema,
        custom_file_header_path=DATA_PATH / "custom_file_header_with_docstring_and_import.txt",
        custom_file_header_mode=CustomFileHeaderMode.Prepend,
        disable_timestamp=True,
        all_exports_scope=AllExportsScope.Recursive,
    )

    assert_generated_modules_output(
        result,
        transform=lambda output: f"{output}\n",
    )


def test_generate_custom_file_header_prepend_after_formatter_comment() -> None:
    """Extract future imports after comments added by a custom formatter."""
    run_generate_and_assert(
        input_=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        input_file_type=InputFileType.JsonSchema,
        formatters=[],
        custom_formatters=["tests.data.python.custom_formatters.add_comment"],
        custom_file_header='"""Module docstring."""\n\nimport sys',
        custom_file_header_mode=CustomFileHeaderMode.Prepend,
        disable_timestamp=True,
    )


def test_generate_custom_file_header_prepend_after_formatter_docstring() -> None:
    """Extract future imports after a module docstring added by a custom formatter."""
    run_generate_and_assert(
        input_=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        input_file_type=InputFileType.JsonSchema,
        formatters=[],
        custom_formatters=["tests.data.python.custom_formatters.add_docstring"],
        custom_file_header='"""Module docstring."""\n\nimport sys',
        custom_file_header_mode=CustomFileHeaderMode.Prepend,
        disable_timestamp=True,
    )


def test_generate_custom_file_header_prepend_after_formatter_parenthesized_docstring() -> None:
    """Extract future imports after a parenthesized formatter docstring."""
    run_generate_and_assert(
        input_=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        input_file_type=InputFileType.JsonSchema,
        formatters=[],
        custom_formatters=["tests.data.python.custom_formatters.add_parenthesized_docstring"],
        custom_file_header='"""Module docstring."""\n\nimport sys',
        custom_file_header_mode=CustomFileHeaderMode.Prepend,
        disable_timestamp=True,
    )


@pytest.mark.parametrize(
    ("mode", "formatter"),
    [
        pytest.param(
            CustomFileHeaderMode.Replace,
            "add_docstring",
            id="replace-docstring",
        ),
        pytest.param(
            CustomFileHeaderMode.Prepend,
            "add_docstring",
            id="prepend-docstring",
        ),
        pytest.param(
            CustomFileHeaderMode.Replace,
            "add_parenthesized_docstring",
            id="replace-parenthesized-docstring",
        ),
        pytest.param(
            CustomFileHeaderMode.Replace,
            "add_comment",
            id="replace-comment",
        ),
    ],
)
def test_generate_custom_comment_header_keeps_formatter_docstring_first(
    mode: CustomFileHeaderMode, formatter: str
) -> None:
    """Keep a formatter docstring as the module docstring under a comment-only header."""
    run_generate_and_assert(
        input_=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        input_file_type=InputFileType.JsonSchema,
        formatters=[],
        custom_formatters=[f"tests.data.python.custom_formatters.{formatter}"],
        custom_file_header="# My header",
        custom_file_header_mode=mode,
        disable_timestamp=True,
    )


def test_generate_custom_file_header_with_a_backslash_continued_blank_line(tmp_path: Path, output_file: Path) -> None:
    """Place the future import before the import of a header whose blank line is continued by a backslash."""
    header_path = tmp_path / "header.txt"
    header_path.write_text("# Header\n\\\n\nimport os\n", encoding="utf-8")
    input_path = tmp_path / "schema.json"
    input_path.write_text(
        '{"type": "object", "title": "A", "properties": {"a": {"type": "string"}}}',
        encoding="utf-8",
    )

    run_main_and_assert(
        input_path=input_path,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--custom-file-header-path",
            str(header_path),
        ],
    )


@pytest.mark.allow_direct_assert
@pytest.mark.parametrize(
    ("header", "expected"),
    [
        pytest.param("\n", 1, id="blank"),
        pytest.param("# comment\r\n", len("# comment\r\n"), id="comment-crlf"),
        pytest.param(
            "#!/usr/bin/env python\n# coding: utf-8\n",
            len("#!/usr/bin/env python\n# coding: utf-8\n"),
            id="shebang-encoding",
        ),
        pytest.param(
            ' \t\f# comment with """quotes""";\r\n# lf with \'quotes\';\n# cr with semicolon;\r\f# no newline',
            len(' \t\f# comment with """quotes""";\r\n# lf with \'quotes\';\n# cr with semicolon;\r\f# no newline'),
            id="comment-fast-path-mixed-newlines",
        ),
        pytest.param(
            "#" + "x" * (_COMMENT_ONLY_HEADER_FAST_PATH_LIMIT - 1),
            _COMMENT_ONLY_HEADER_FAST_PATH_LIMIT,
            id="comment-fast-path-limit",
        ),
        pytest.param(
            "#" + "x" * _COMMENT_ONLY_HEADER_FAST_PATH_LIMIT,
            _COMMENT_ONLY_HEADER_FAST_PATH_LIMIT + 1,
            id="comment-over-fast-path-limit",
        ),
        pytest.param("# comment\r\nimport os\r\n", len("# comment\r\n"), id="comment-prefixed-statement"),
        pytest.param("r'''doc'''\r\n\r\nimport os\r\n", len("r'''doc'''\r\n\r\n"), id="raw-docstring-crlf"),
        pytest.param('"""doc"""\r\rimport os\r', len('"""doc"""\r\r'), id="docstring-cr"),
        pytest.param('\f"""doc"""\n\nimport os\n', len('\f"""doc"""\n\n'), id="docstring-form-feed"),
        pytest.param('"""doc"""\n  ', len('"""doc"""\n  '), id="docstring-trailing-blank-no-newline"),
        pytest.param("u'doc'\n\nimport os\n", len("u'doc'\n\n"), id="unicode-docstring"),
        pytest.param('"""doc""";\nimport os\n', len('"""doc""";\n'), id="semicolon-docstring"),
        pytest.param(
            '("""doc"""); # comment\nimport os\n',
            len('("""doc"""); # comment\n'),
            id="parenthesized-semicolon-docstring",
        ),
        pytest.param('"""doc"""; import os\n', len('"""doc""";'), id="semicolon-second-statement"),
        pytest.param(
            '"""doc"""; ' + "\\" + "\nimport os\n",
            0,
            id="semicolon-line-continuation",
        ),
        pytest.param("b'doc'\n", 0, id="bytes-expression"),
        pytest.param("f'doc'\n", 0, id="f-string-expression"),
        pytest.param('"doc"()\n', 0, id="string-postfix-call"),
        pytest.param('("doc")()\n', 0, id="parenthesized-string-postfix-call"),
        pytest.param("()\n", 0, id="expression"),
        pytest.param("import os\n", 0, id="statement"),
        pytest.param("(\n", 0, id="unclosed-opening-group"),
        pytest.param("'''unterminated", 0, id="malformed"),
    ],
)
def test_future_import_insertion_point_handles_tokenizer_boundaries(header: str, expected: int) -> None:
    """Blank, expression, and malformed headers have deterministic insertion points."""
    assert _find_future_import_insertion_point(header) == expected


@pytest.mark.allow_direct_assert
def test_future_import_insertion_point_handles_runtime_tokenizer_syntax_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Treat runtime-specific tokenizer SyntaxError as malformed external input."""
    original_generate_tokens = tokenize.generate_tokens
    runtime_readline_name = f"{_find_future_import_insertion_point.__qualname__}.<locals>.readline"
    syntax_error_injected = False

    def raise_syntax_error(_readline: Any) -> Any:
        nonlocal syntax_error_injected
        if (
            getattr(_readline, "__module__", None) == _find_future_import_insertion_point.__module__
            and getattr(_readline, "__qualname__", None) == runtime_readline_name
        ):
            syntax_error_injected = True
            raise SyntaxError
        return original_generate_tokens(_readline)

    monkeypatch.setattr(tokenize, "generate_tokens", raise_syntax_error)

    assert _find_future_import_insertion_point("(") == 0
    assert syntax_error_injected

    tokens = tokenize.generate_tokens(StringIO("(").readline)
    assert next(tokens)[:2] == (tokenize.OP, "(")
    with pytest.raises(tokenize.TokenError, match="EOF in multi-line statement"):
        list(tokens)


def test_custom_file_header_prepend_preserves_future_import_text(output_file: Path) -> None:
    """Preserve future-import text inside generated schema descriptions."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "custom_file_header_schema_description_future.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--custom-file-header",
            "# SPDX-License-Identifier: MIT",
            "--custom-file-header-mode",
            "prepend",
            "--disable-timestamp",
            "--use-schema-description",
        ],
    )


def test_generate_returns_string_with_custom_file_header_and_code() -> None:
    """Test generate() with custom_file_header containing code after docstring."""
    json_schema = '{"type": "object", "properties": {"id": {"type": "integer"}}}'
    custom_header = '"""Module docstring."""\n\nimport sys'
    run_generate_and_assert(
        input_=json_schema,
        input_file_type=InputFileType.JsonSchema,
        custom_file_header=custom_header,
    )


def test_generate_custom_file_header_preserves_runtime_target_tokenizer_boundary() -> None:
    """Keep 3.10/3.12/3.14 runtime tokenizers behind the target-syntax boundary."""
    run_generate_and_assert(
        input_=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        input_file_type=InputFileType.JsonSchema,
        custom_file_header_path=DATA_PATH / "custom_file_header_with_newer_target_syntax.txt",
        target_python_version=PythonVersion.PY_312,
        formatters=[],
    )


def test_generate_custom_file_header_does_not_treat_fstring_as_docstring() -> None:
    """Place future imports before an f-string expression."""
    run_generate_and_assert(
        input_=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        input_file_type=InputFileType.JsonSchema,
        custom_file_header_path=DATA_PATH / "custom_file_header_with_fstring.txt",
        target_python_version=PythonVersion.PY_312,
        formatters=[],
    )


def test_generate_custom_file_header_does_not_treat_postfix_call_as_docstring() -> None:
    """Place future imports before a call on a parenthesized string expression."""
    run_generate_and_assert(
        input_=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        input_file_type=InputFileType.JsonSchema,
        custom_file_header_path=DATA_PATH / "custom_file_header_with_postfix_call.txt",
        formatters=[],
    )


def test_generate_custom_file_header_with_form_feed() -> None:
    """Preserve a docstring preceded by form-feed whitespace."""
    run_generate_and_assert(
        input_=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        input_file_type=InputFileType.JsonSchema,
        custom_file_header_path=DATA_PATH / "custom_file_header_with_form_feed.txt",
        formatters=[],
    )


def test_generate_custom_file_header_comments_only_fast_path() -> None:
    """Preserve comment contents while placing future imports without tokenization."""
    run_generate_and_assert(
        input_=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        input_file_type=InputFileType.JsonSchema,
        custom_file_header_path=DATA_PATH / "custom_file_header_fast_path.txt",
        formatters=[],
    )


def test_generate_custom_file_header_with_parenthesized_docstring() -> None:
    """Place future imports after a parenthesized, concatenated docstring."""
    run_generate_and_assert(
        input_=JSON_SCHEMA_DATA_PATH / "simple_string.json",
        input_file_type=InputFileType.JsonSchema,
        custom_file_header_path=DATA_PATH / "custom_file_header_with_parenthesized_docstring.txt",
        target_python_version=PythonVersion.PY_312,
        formatters=[],
    )


def test_generate_returns_string_with_custom_file_header_no_future() -> None:
    """Test generate() with custom_file_header when body has no future imports."""
    json_schema = '{"type": "object", "properties": {"id": {"type": "integer"}}}'
    custom_header = "# Custom header for legacy code"
    run_generate_and_assert(
        input_=json_schema,
        input_file_type=InputFileType.JsonSchema,
        custom_file_header=custom_header,
        disable_future_imports=True,
    )


def test_generate_with_dict_jsonschema() -> None:
    """Test generate() with dict input as JsonSchema."""
    from tests.data.dict_input import jsonschema_dict

    run_generate_and_assert(
        input_=jsonschema_dict,
        input_file_type=InputFileType.JsonSchema,
        disable_timestamp=True,
        assert_input_unchanged=True,
    )


def test_generate_with_dict_jsonschema_boolean_exclusive_bounds_keeps_input_unchanged() -> None:
    """Test boolean exclusive bounds in dict input are normalized without mutating the caller's schema."""
    schema: dict[str, object] = {
        "type": "object",
        "properties": {
            "score": {
                "type": "number",
                "maximum": 10,
                "exclusiveMaximum": True,
                "minimum": 0,
                "exclusiveMinimum": False,
            },
        },
    }

    run_generate_and_assert(
        input_=schema,
        input_file_type=InputFileType.JsonSchema,
        disable_timestamp=True,
        assert_input_unchanged=True,
    )


def test_generate_with_dict_openapi() -> None:
    """Test generate() with dict input as OpenAPI."""
    from tests.data.dict_input import openapi_dict

    run_generate_and_assert(
        input_=openapi_dict,
        input_file_type=InputFileType.OpenAPI,
        disable_timestamp=True,
        assert_input_unchanged=True,
    )


def test_generate_with_dict_auto_raises_error() -> None:
    from tests.data.dict_input import auto_error_dict

    with pytest.raises(Error, match="input_file_type=Auto is not supported for dict input"):
        generate(auto_error_dict, input_file_type=InputFileType.Auto)


def test_generate_with_dict_graphql_raises_error() -> None:
    from tests.data.dict_input import graphql_error_dict

    with pytest.raises(Error, match="Dict input is not supported for GraphQL"):
        generate(graphql_error_dict, input_file_type=InputFileType.GraphQL)


def test_generate_with_dict_xmlschema_raises_error() -> None:
    from tests.data.dict_input import auto_error_dict

    with pytest.raises(Error, match="Dict input is not supported for xmlschema"):
        generate(auto_error_dict, input_file_type=InputFileType.XMLSchema)


def test_generate_with_dict_openapi_validation_warns() -> None:
    """Test generate() with dict input + validation skips validation with warning."""
    import warnings

    from tests.data.dict_input import openapi_dict

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        run_generate_and_assert(
            input_=openapi_dict,
            input_file_type=InputFileType.OpenAPI,
            validation=True,
            disable_timestamp=True,
        )
        assert_warnings_contain(w, "deprecated", "dict input")


@pytest.mark.parametrize(
    "input_file_type",
    [InputFileType.Json, InputFileType.Yaml, InputFileType.CSV],
    ids=["json", "yaml", "csv"],
)
def test_generate_with_dict_raw_data_types_raises_error(input_file_type: InputFileType) -> None:
    """Test generate() with dict input + Json/Yaml/CSV raises error."""
    from tests.data.dict_input import auto_error_dict

    with pytest.raises(Error, match=f"Dict input is not supported for {input_file_type.value}"):
        generate(auto_error_dict, input_file_type=input_file_type)


def test_generate_with_config_object(output_file: Path) -> None:
    from datamodel_code_generator.model.pydantic_v2 import UnionMode
    from datamodel_code_generator.types import StrictTypes

    GenerateConfig.model_rebuild(_types_namespace={"StrictTypes": StrictTypes, "UnionMode": UnionMode})
    config = GenerateConfig(
        input_filename="test.json",
        output=output_file,
        output_model_type=DataModelType.PydanticV2BaseModel,
        disable_timestamp=True,
        use_schema_description=True,
        snake_case_field=True,
        field_constraints=True,
        extra_template_data={"Model": {"custom_key": "custom_value"}},
    )
    generate(
        input_='{"type": "object", "properties": {"userName": {"type": "string"}}}',
        config=config,
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


_EXTRA_TEMPLATE_COMMENT = "safe comment\rprint('PWNED')\nraise SystemExit(1)\vimport os\fexec('PWNED')"
_EXTRA_TEMPLATE_COMMENT_OBJECT_SCHEMA = """
{
  "title": "Model",
  "type": "object",
  "properties": {
    "name": {
      "type": "string"
    }
  }
}
"""
_EXTRA_TEMPLATE_COMMENT_ROOT_SCHEMA = """
{
  "title": "Model",
  "type": "string"
}
"""
_EXTRA_TEMPLATE_COMMENT_FORBIDDEN_STARTS = ("print(", "raise ", "import os", "exec(")
_BUILTIN_TEMPLATE_DATA_MARKER = "builtin_template_data_marker"
_BUILTIN_TEMPLATE_CONFIG_DATA_PATH = JSON_SCHEMA_DATA_PATH / "extra_data_builtin_template_config.json"
_BUILTIN_TEMPLATE_MSGSPEC_DATA_PATH = JSON_SCHEMA_DATA_PATH / "extra_data_builtin_template_msgspec.json"
_BUILTIN_TEMPLATE_RESERVED_DATA_PATH = JSON_SCHEMA_DATA_PATH / "extra_data_builtin_template_reserved.json"
_BUILTIN_TEMPLATE_TYPED_DICT_DATA_PATH = JSON_SCHEMA_DATA_PATH / "extra_data_builtin_template_typed_dict.json"
_BUILTIN_TEMPLATE_CUSTOM_DIR = DATA_PATH / "templates_builtin_template_data"
_BUILTIN_TEMPLATE_INCLUDE_ONLY_DIR = DATA_PATH / "templates_include_only"


def _generate_with_extra_template_comment(input_: str, **generate_kwargs: Any) -> str:
    result = generate(
        input_=input_,
        input_file_type=InputFileType.JsonSchema,
        disable_timestamp=True,
        extra_template_data=defaultdict(dict, {"Model": {"comment": _EXTRA_TEMPLATE_COMMENT}}),
        **generate_kwargs,
    )
    if not isinstance(result, str):  # pragma: no cover
        pytest.fail(f"Expected generate() to return str, got {type(result).__name__}")
    validate_generated_code(result, "<generated>")
    assert_no_uncommented_generated_code(
        result,
        forbidden_starts=_EXTRA_TEMPLATE_COMMENT_FORBIDDEN_STARTS,
    )
    return result


@pytest.mark.parametrize(
    ("input_", "generate_kwargs"),
    [
        (
            _EXTRA_TEMPLATE_COMMENT_OBJECT_SCHEMA,
            {"output_model_type": DataModelType.PydanticV2BaseModel},
        ),
        (
            _EXTRA_TEMPLATE_COMMENT_ROOT_SCHEMA,
            {"output_model_type": DataModelType.PydanticV2BaseModel},
        ),
        (
            _EXTRA_TEMPLATE_COMMENT_ROOT_SCHEMA,
            {
                "output_model_type": DataModelType.PydanticV2BaseModel,
                "use_root_model_type_alias": True,
            },
        ),
        (
            _EXTRA_TEMPLATE_COMMENT_ROOT_SCHEMA,
            {
                "output_model_type": DataModelType.PydanticV2BaseModel,
                "use_type_alias": True,
                "target_python_version": PythonVersion.PY_310,
            },
        ),
        (
            _EXTRA_TEMPLATE_COMMENT_ROOT_SCHEMA,
            {
                "output_model_type": DataModelType.TypingTypedDict,
                "target_python_version": PythonVersion.PY_310,
            },
        ),
    ],
)
def test_generate_extra_template_data_comment_is_safe(
    input_: str,
    generate_kwargs: dict[str, Any],
) -> None:
    """Ensure extra template comments cannot add Python statements."""
    _generate_with_extra_template_comment(input_, **generate_kwargs)


def test_main_extra_template_data_comment_is_safe(output_file: Path, tmp_path: Path) -> None:
    """Ensure CLI extra template comments cannot add Python statements."""
    input_path = tmp_path / "schema.json"
    input_path.write_text(_EXTRA_TEMPLATE_COMMENT_OBJECT_SCHEMA, encoding="utf-8")
    extra_template_data_path = tmp_path / "extra_template_data.json"
    extra_template_data_path.write_text(
        json.dumps({"Model": {"comment": _EXTRA_TEMPLATE_COMMENT}}),
        encoding="utf-8",
    )

    run_main_with_args(
        [
            "--input",
            str(input_path),
            "--input-file-type",
            "jsonschema",
            "--output",
            str(output_file),
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--extra-template-data",
            str(extra_template_data_path),
        ],
    )

    generated_content = output_file.read_text(encoding="utf-8")
    validate_generated_code(generated_content, str(output_file))
    assert_no_uncommented_generated_code(
        generated_content,
        forbidden_starts=_EXTRA_TEMPLATE_COMMENT_FORBIDDEN_STARTS,
    )


def test_generate_builtin_template_data_is_non_executing() -> None:
    """Render public built-in template data as literals rather than Python source."""
    generated = generate(
        input_=JSON_SCHEMA_DATA_PATH / "person.json",
        input_file_type=InputFileType.JsonSchema,
        output_model_type=DataModelType.PydanticV2BaseModel,
        disable_timestamp=True,
        formatters=[Formatter.BUILTIN],
        extra_template_data=json.loads(_BUILTIN_TEMPLATE_CONFIG_DATA_PATH.read_text(encoding="utf-8")),
    )
    if not isinstance(generated, str):  # pragma: no cover
        pytest.fail(f"Expected generate() to return str, got {type(generated).__name__}")
    validate_generated_code(generated, "<generated>")
    assert_output(f"{generated}\n", suffix=".py")
    tree = ast.parse(generated)
    marker_assignments = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == _BUILTIN_TEMPLATE_DATA_MARKER for target in node.targets)
    ]
    if marker_assignments:  # pragma: no cover - assertion reports the exact source-safety regression
        pytest.fail(f"Generated AST contains injected marker assignments: {marker_assignments!r}")


@pytest.mark.parametrize(
    ("output_model_type", "template_data_path"),
    [
        pytest.param(
            "pydantic_v2.BaseModel",
            _BUILTIN_TEMPLATE_CONFIG_DATA_PATH,
            id="pydantic-config",
        ),
        pytest.param(
            "msgspec.Struct",
            _BUILTIN_TEMPLATE_MSGSPEC_DATA_PATH,
            id="msgspec-base-class-kwargs",
        ),
        pytest.param(
            "typing.TypedDict",
            _BUILTIN_TEMPLATE_TYPED_DICT_DATA_PATH,
            id="typed-dict-extra-items",
        ),
    ],
)
def test_main_builtin_template_data_is_non_executing(
    output_file: Path,
    output_model_type: str,
    template_data_path: Path,
) -> None:
    """Keep built-in CLI template data literal-only with fixture-backed output."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--disable-timestamp",
            "--formatters",
            "builtin",
            "--output-model-type",
            output_model_type,
            "--target-python-version",
            "3.10",
            "--extra-template-data",
            str(template_data_path),
        ],
    )


@pytest.mark.parametrize(
    "schema",
    [
        pytest.param('{"title": "Model", "type": "object", "properties": {"name": {"type": "string"}}}', id="model"),
        pytest.param('{"title": "Model", "type": "string"}', id="root-model"),
    ],
)
def test_main_pydantic_v2_config_warns_for_keys_it_leaves_out(output_file: Path, tmp_path: Path, schema: str) -> None:
    """Warn for the keys of the config template data that a Pydantic v2 model leaves out of model_config (#7001)."""
    input_path = tmp_path / "schema.json"
    input_path.write_text(schema, encoding="utf-8")
    template_data_path = tmp_path / "extra_template_data.json"
    template_data_path.write_text(
        json.dumps({"Model": {"config": {"validate_assignment": True, "str_strip_whitespace": True, "frozen": True}}}),
        encoding="utf-8",
    )
    with pytest.warns(
        UserWarning, match="The config of Model sets 'validate_assignment', 'str_strip_whitespace', which"
    ):
        run_main_and_assert(
            input_path=input_path,
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=[
                "--disable-timestamp",
                "--formatters",
                "builtin",
                "--output-model-type",
                "pydantic_v2.BaseModel",
                "--extra-template-data",
                str(template_data_path),
            ],
        )


def test_main_rejects_reserved_builtin_template_data(capsys: pytest.CaptureFixture[str], output_file: Path) -> None:
    """Reject code-bearing template context keys before built-in output is written."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--extra-template-data",
            str(_BUILTIN_TEMPLATE_RESERVED_DATA_PATH),
        ],
        expected_exit=Exit.ERROR,
        output_should_not_exist=True,
        capsys=capsys,
        expected_stderr_contains="class_body_lines is reserved",
    )


def test_main_partial_custom_template_dir_keeps_builtin_template_data_safe(
    capsys: pytest.CaptureFixture[str], output_file: Path
) -> None:
    """An include-only custom directory cannot opt a built-in root into raw context."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--custom-template-dir",
            str(_BUILTIN_TEMPLATE_INCLUDE_ONLY_DIR),
            "--extra-template-data",
            str(_BUILTIN_TEMPLATE_RESERVED_DATA_PATH),
        ],
        expected_exit=Exit.ERROR,
        output_should_not_exist=True,
        capsys=capsys,
        expected_stderr_contains="class_body_lines is reserved",
    )


def test_main_custom_template_data_remains_unrestricted(output_file: Path) -> None:
    """Trusted custom templates retain their longstanding raw-context contract."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--disable-timestamp",
            "--output-model-type",
            "pydantic_v2.BaseModel",
            "--custom-template-dir",
            str(_BUILTIN_TEMPLATE_CUSTOM_DIR),
            "--extra-template-data",
            str(_BUILTIN_TEMPLATE_RESERVED_DATA_PATH),
        ],
    )


def test_generate_extra_template_data_comment_object_is_safe() -> None:
    """Built-in comments stringify extension objects before treating newlines as comments."""

    class Comment:
        def __str__(self) -> str:
            return "safe\n__import__('os').system('id')"

    generated = generate(
        input_=_EXTRA_TEMPLATE_COMMENT_OBJECT_SCHEMA,
        input_file_type=InputFileType.JsonSchema,
        output_model_type=DataModelType.PydanticV2BaseModel,
        disable_timestamp=True,
        extra_template_data=defaultdict(dict, {"Model": {"comment": Comment()}}),
    )
    if not isinstance(generated, str):  # pragma: no cover
        pytest.fail(f"Expected generate() to return str, got {type(generated).__name__}")
    validate_generated_code(generated, "<generated>")
    assert_no_uncommented_generated_code(generated, forbidden_starts=("__import__(",))


@needs("type-statements")
@pytest.mark.skipif(version.parse(black.__version__) < version.parse("23.3.0"), reason="black too old")
def test_generate_extra_template_data_comment_is_safe_for_type_statement() -> None:
    """Ensure type statement comments cannot add Python statements."""
    _generate_with_extra_template_comment(
        _EXTRA_TEMPLATE_COMMENT_ROOT_SCHEMA,
        output_model_type=DataModelType.PydanticV2BaseModel,
        use_type_alias=True,
        target_python_version=PythonVersion.PY_312,
    )


def test_generate_config_with_union_mode() -> None:
    config = GenerateConfig(
        output_model_type=DataModelType.PydanticV2BaseModel,
        union_mode=UnionMode.left_to_right,
        disable_timestamp=True,
    )
    run_generate_and_assert(
        input_='{"type": "object", "properties": {"value": {"anyOf": [{"type": "string"}, {"type": "integer"}]}}}',
        config=config,
    )


def test_generate_with_config_and_kwargs_raises_error(output_file: Path) -> None:
    from datamodel_code_generator.model.pydantic_v2 import UnionMode
    from datamodel_code_generator.types import StrictTypes

    GenerateConfig.model_rebuild(_types_namespace={"StrictTypes": StrictTypes, "UnionMode": UnionMode})
    config = GenerateConfig(
        input_filename="test.json",
        output_model_type=DataModelType.PydanticV2BaseModel,
    )
    with pytest.raises(ValueError, match="Cannot specify both 'config' and keyword arguments"):
        generate(
            input_='{"type": "object", "properties": {"name": {"type": "string"}}}',
            output=output_file,
            config=config,
            field_constraints=True,
        )


@pytest.mark.allow_direct_assert
@pytest.mark.parametrize("parse_error", [RuntimeError("parse failed"), _GenerateParseAbort("parse aborted")])
def test_generate_disposes_parser_when_parse_raises(parse_error: BaseException, mocker: MockerFixture) -> None:
    """Test generate() releases parser-owned references while preserving parse failures."""
    parser = mocker.Mock()
    parser.parse.side_effect = parse_error
    parser.dispose.side_effect = RuntimeError("dispose failed")
    mocker.patch("datamodel_code_generator._generation._build_parser", return_value=parser)

    with pytest.raises(type(parse_error)) as exc_info:
        generate("{}", input_file_type=InputFileType.JsonSchema, formatters=[])

    assert exc_info.value is parse_error
    parser.dispose.assert_called_once_with()


def test_parser_with_config_and_options_raises_error() -> None:
    from datamodel_code_generator.config import ParserConfig
    from datamodel_code_generator.model.base import DataModel, DataModelFieldBase
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser
    from datamodel_code_generator.types import DataTypeManager, StrictTypes

    ParserConfig.model_rebuild(
        _types_namespace={
            "StrictTypes": StrictTypes,
            "DataModel": DataModel,
            "DataModelFieldBase": DataModelFieldBase,
            "DataTypeManager": DataTypeManager,
        }
    )
    config = ParserConfig()
    with pytest.raises(ValueError, match="Cannot specify both 'config' and keyword arguments"):
        JsonSchemaParser(source="{}", config=config, field_constraints=True)


@pytest.mark.allow_direct_assert
def test_jsonschema_parser_with_explicit_target_datetime_class() -> None:
    from datamodel_code_generator.format import DatetimeClassType
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser

    parser = JsonSchemaParser(source="{}", target_datetime_class=DatetimeClassType.Datetime)
    assert parser.data_type_manager.target_datetime_class == DatetimeClassType.Datetime


@pytest.mark.allow_direct_assert
def test_openapi_parser_with_explicit_wrap_string_literal() -> None:
    from datamodel_code_generator.parser.openapi import OpenAPIParser

    parser = OpenAPIParser(
        source='{"openapi": "3.0.0", "info": {"title": "Test", "version": "1.0"}, "paths": {}}',
        wrap_string_literal=True,
    )
    assert parser.wrap_string_literal is True


@pytest.mark.allow_direct_assert
def test_graphql_parser_with_explicit_target_datetime_class() -> None:
    from datamodel_code_generator.format import DatetimeClassType
    from datamodel_code_generator.parser.graphql import GraphQLParser

    parser = GraphQLParser(source="type Query { id: ID }", target_datetime_class=DatetimeClassType.Awaredatetime)
    assert parser.data_type_manager.target_datetime_class == DatetimeClassType.Awaredatetime


@pytest.mark.allow_direct_assert
def test_jsonschema_parser_with_config_object() -> None:
    """Test JsonSchemaParser with ParserConfig object to cover config is not None branch."""
    from datamodel_code_generator.config import ParserConfig
    from datamodel_code_generator.format import DatetimeClassType
    from datamodel_code_generator.model.base import DataModel, DataModelFieldBase
    from datamodel_code_generator.parser.jsonschema import JsonSchemaParser
    from datamodel_code_generator.types import DataTypeManager, StrictTypes

    ParserConfig.model_rebuild(
        _types_namespace={
            "StrictTypes": StrictTypes,
            "DataModel": DataModel,
            "DataModelFieldBase": DataModelFieldBase,
            "DataTypeManager": DataTypeManager,
        }
    )
    config = ParserConfig(target_datetime_class=DatetimeClassType.Datetime)
    parser = JsonSchemaParser(source="{}", config=config)
    assert parser.data_type_manager.target_datetime_class == DatetimeClassType.Datetime


@pytest.mark.allow_direct_assert
def test_openapi_parser_with_config_object() -> None:
    """Test OpenAPIParser with OpenAPIParserConfig object to cover config is not None branch."""
    from datamodel_code_generator.config import OpenAPIParserConfig
    from datamodel_code_generator.model.base import DataModel, DataModelFieldBase
    from datamodel_code_generator.parser.openapi import OpenAPIParser
    from datamodel_code_generator.types import DataTypeManager, StrictTypes

    OpenAPIParserConfig.model_rebuild(
        _types_namespace={
            "StrictTypes": StrictTypes,
            "DataModel": DataModel,
            "DataModelFieldBase": DataModelFieldBase,
            "DataTypeManager": DataTypeManager,
        }
    )
    config = OpenAPIParserConfig(wrap_string_literal=True)
    parser = OpenAPIParser(
        source='{"openapi": "3.0.0", "info": {"title": "Test", "version": "1.0"}, "paths": {}}',
        config=config,
    )
    assert parser.wrap_string_literal is True


@pytest.mark.allow_direct_assert
def test_graphql_parser_with_config_object() -> None:
    """Test GraphQLParser with GraphQLParserConfig object to cover config is not None branch."""
    from datamodel_code_generator.config import GraphQLParserConfig
    from datamodel_code_generator.format import DatetimeClassType
    from datamodel_code_generator.model.base import DataModel, DataModelFieldBase
    from datamodel_code_generator.parser.graphql import GraphQLParser
    from datamodel_code_generator.types import DataTypeManager, StrictTypes

    GraphQLParserConfig.model_rebuild(
        _types_namespace={
            "StrictTypes": StrictTypes,
            "DataModel": DataModel,
            "DataModelFieldBase": DataModelFieldBase,
            "DataTypeManager": DataTypeManager,
        }
    )
    config = GraphQLParserConfig(target_datetime_class=DatetimeClassType.Awaredatetime)
    parser = GraphQLParser(source="type Query { id: ID }", config=config)
    assert parser.data_type_manager.target_datetime_class == DatetimeClassType.Awaredatetime


def test_default_values_invalid_json(output_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Test --default-values with invalid JSON file returns error."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--default-values", str(DEFAULT_VALUES_DATA_PATH / "invalid_json.json")],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Unable to load default values mapping",
        file_should_not_exist=output_file,
    )


@pytest.mark.parametrize(
    ("aliases", "message"),
    [
        ("[" * 1_000_000, "Unable to load alias mapping: nests too deeply to parse"),
        ('{"name": ' + "1" * 5000 + "}", "Unable to load alias mapping: has an integer with too many digits"),
    ],
    ids=["deep", "long-integer"],
)
def test_aliases_unparsable_json(
    aliases: str, message: str, output_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Test --aliases JSON the parser cannot build reports a JSON error instead of crashing."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--aliases", aliases],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=message,
        file_should_not_exist=output_file,
    )


def test_json_config_depth_limit_applies_to_a_file_object() -> None:
    """Refuse a file object that nests deeper than the field allows, as the same text given as a string is.

    Only the Python API can give a file object, so the command line cannot reach it.
    """
    text = '{"a":' * 70 + "1" + "}" * 70
    messages = []
    for source in (text, StringIO(text)):
        with pytest.raises(JsonConfigError) as error:
            load_json_config_field("client_protocols", source)
        messages.append(str(error.value))
    assert_output("\n".join(messages) + "\n")


def test_default_values_non_dict(output_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Test --default-values with non-dict JSON file returns error."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=["--default-values", str(DEFAULT_VALUES_DATA_PATH / "non_dict.json")],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Unable to load default values mapping: must be a JSON object",
    )


def test_custom_formatters_kwargs_invalid(output_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Test --custom-formatters-kwargs with non-string values returns error."""
    run_main_and_assert(
        input_path=JSON_SCHEMA_DATA_PATH / "person.json",
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[
            "--custom-formatters-kwargs",
            str(DEFAULT_VALUES_DATA_PATH / "invalid_formatters_kwargs.json"),
        ],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Unable to load custom_formatters_kwargs mapping: must be a JSON string mapping",
    )


def test_use_annotated_deprecation_warning_pydantic_v2(output_file: Path) -> None:
    """Test that deprecation warning is emitted for Pydantic v2 without --use-annotated."""
    with pytest.warns(DeprecationWarning, match=r"--use-annotated will be enabled by default for Pydantic v2"):
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "simple_string.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=["--output-model-type", "pydantic_v2.BaseModel"],
        )


@pytest.mark.parametrize(
    ("extra_args", "expected_stderr_contains"),
    [
        pytest.param(
            ["--output-model-type", "pydantic_v2.BaseModel"],
            "DeprecationWarning: Pydantic v2 with --use-annotated is recommended",
            id="model-run-options",
        ),
        pytest.param(
            ["--allow-extra-fields"],
            "DeprecationWarning: --allow-extra-fields is deprecated",
            id="config",
        ),
    ],
)
def test_option_warning_as_error_fails_the_run(
    extra_args: list[str], expected_stderr_contains: str, output_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A warning turned into an error while the options are processed fails the run with exit 2 (#5212)."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "simple_string.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=extra_args,
            expected_exit=Exit.ERROR,
            capsys=capsys,
            expected_stderr_contains=expected_stderr_contains,
            output_should_not_exist=True,
        )


def test_use_annotated_no_warning_with_flag(output_file: Path) -> None:
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "simple_string.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--use-annotated"],
        )
    assert_warnings_do_not_contain(w, "--use-annotated will be enabled")


def test_use_annotated_no_warning_with_no_flag(output_file: Path) -> None:
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        run_main_and_assert(
            input_path=JSON_SCHEMA_DATA_PATH / "simple_string.json",
            output_path=output_file,
            input_file_type="jsonschema",
            extra_args=["--output-model-type", "pydantic_v2.BaseModel", "--no-use-annotated"],
        )
    assert_warnings_do_not_contain(w, "--use-annotated will be enabled")


@pytest.mark.allow_direct_assert
def test_import_generate_config_from_top_level() -> None:
    from datamodel_code_generator import GenerateConfig as TopLevelGenerateConfig

    assert TopLevelGenerateConfig is not None
    assert TopLevelGenerateConfig is GenerateConfig


def test_generate_with_imported_config_from_top_level() -> None:
    config = datamodel_code_generator.GenerateConfig(class_name="TestModel", disable_timestamp=True)
    run_generate_and_assert(
        input_='{"type": "object"}',
        config=config,
    )


@pytest.mark.allow_direct_assert
def test_config_models_allow_internal_model_extra_options() -> None:
    """Test config models allow internal options with model_ prefixes."""
    from datamodel_code_generator.config import ParserConfig

    for config_model in (Config, GenerateConfig, ParserConfig):
        assert config_model.model_config["protected_namespaces"] == ()
        assert "model_extra_keys" in config_model.model_fields
        assert "model_extra_keys_without_x_prefix" in config_model.model_fields


@pytest.mark.allow_direct_assert
def test_all_exports_includes_generate_config() -> None:
    assert "GenerateConfig" in datamodel_code_generator.__all__


@pytest.mark.parametrize(
    ("date", "family", "target", "formatters"),
    [
        pytest.param(
            date,
            family,
            target,
            formatters,
            marks=pytest.mark.skipif(
                formatters == ["black", "isort"]
                and not datamodel_code_generator.format.is_supported_in_black(PythonVersion(f"3.{target[1:]}")),
                reason="Installed Black does not support this target",
            ),
        )
        for date, targets in (
            ("20260909", ("310", "311", "312", "313", "314")),
            ("20261015", ("310", "311", "312", "313", "314", "315")),
            ("20261017", ("310", "311", "312", "313", "314", "315")),
            ("20261027", ("310", "311", "312", "313", "314", "315")),
            ("20261104", ("310", "311", "312", "313", "314", "315")),
            ("20261106", ("310", "311", "312", "313", "314", "315")),
            ("20261111", ("310", "311", "312", "313", "314", "315")),
            ("20261112", ("310", "311", "312", "313", "314", "315")),
            ("20261113", ("310", "311", "312", "313", "314", "315")),
        )
        for family in ("standard", "practical")
        for target in targets
        for formatters in ([], ["black", "isort"], ["ruff-check", "ruff-format"])
    ],
)
def test_builtin_preset_formatter_selection(
    date: str,
    family: str,
    target: str,
    formatters: list[str],
    output_file: Path,
) -> None:
    """New presets support builtin and explicit project formatter pipelines."""
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", FutureWarning)
        run_main_with_args(
            [
                "--input",
                str(JSON_SCHEMA_DATA_PATH / "person.json"),
                "--input-file-type",
                "jsonschema",
                "--output",
                str(output_file),
                "--preset",
                f"{family}-py{target}-{date}",
                *(["--formatters", *formatters] if formatters else []),
            ],
            use_builtin_default_formatter=False,
        )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")
    assert_output(
        "\n".join(str(item.message) for item in recorded if "Default formatters" in str(item.message)),
        name="warnings",
    )


@pytest.mark.parametrize("mode", ["implicit", "explicit", "old-preset", "new-preset", "disabled"])
@pytest.mark.parametrize("api", [False, True])
def test_formatter_policy_warning(mode: str, api: bool, output_file: Path) -> None:
    """Generation keeps its defaults and emits only the agreed short warning."""
    preset = {"old-preset": "standard-py310-20260826", "new-preset": "standard-py310-20260909"}.get(mode)
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", FutureWarning)
        if api:
            generate(
                JSON_SCHEMA_DATA_PATH / "person.json",
                input_file_type=InputFileType.JsonSchema,
                output=output_file,
                preset=preset,
                disable_timestamp=True,
                **(
                    {"formatters": [Formatter.BLACK, Formatter.ISORT]}
                    if mode == "explicit"
                    else {"formatters": []}
                    if mode == "disabled"
                    else {}
                ),
            )
        else:
            run_main_with_args(
                [
                    "--input",
                    str(JSON_SCHEMA_DATA_PATH / "person.json"),
                    "--input-file-type",
                    "jsonschema",
                    "--output",
                    str(output_file),
                    "--disable-timestamp",
                    *(["--preset", preset] if preset else []),
                    *(["--formatters", "black", "isort"] if mode == "explicit" else []),
                    *(["--disable-warnings"] if mode == "disabled" else []),
                ],
                use_builtin_default_formatter=False,
            )
    formatter_warnings = "\n".join(str(item.message) for item in recorded if "Default formatters" in str(item.message))
    assert_output(formatter_warnings, name="warnings")
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


@pytest.mark.parametrize("mode", ["builtin", "ruff", "black", "empty", "implicit"])
@pytest.mark.parametrize("override", [False, True])
def test_formatter_policy_pyproject(mode: str, override: bool, output_file: Path, tmp_path: Path) -> None:
    """Respect configured formatters, empty lists and CLI overrides without automatic Ruff selection."""
    shutil.copyfile(DATA_PATH / "config" / "formatter_policy" / f"{mode}.toml", tmp_path / "pyproject.toml")
    with chdir(tmp_path), warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", FutureWarning)
        run_main_with_args(
            [
                "--input",
                str(JSON_SCHEMA_DATA_PATH / "person.json"),
                "--input-file-type",
                "jsonschema",
                "--output",
                str(output_file),
                *(["--formatters", "ruff-check", "ruff-format"] if override else []),
            ],
            use_builtin_default_formatter=False,
        )
    assert_output(
        "\n".join(str(item.message) for item in recorded if "Default formatters" in str(item.message)),
        name="warnings",
    )
    assert_output(output_file.read_text(encoding="utf-8"), suffix=".py")


@pytest.mark.parametrize(
    ("input_name", "args"),
    [
        pytest.param(
            "allof_required_inherited_dataclass_metadata.yaml",
            ["--output-model-type", "dataclasses.dataclass"],
            id="constructor-ordering",
        ),
        pytest.param(
            "redundant_reference_null.yaml", ["--strict-nullable", "--omit-redundant-reference-null"], id="decisions"
        ),
    ],
)
@freeze_time(TIMESTAMP)
def test_generation_without_parse_checks(
    monkeypatch: pytest.MonkeyPatch, output_file: Path, input_name: str, args: list[str]
) -> None:
    """Generation with the finality check off, as users run it, writes what the checked run writes."""
    monkeypatch.setenv(CHECK_FACT_FINALITY_ENV, "0")
    run_main_and_assert(
        input_path=OPEN_API_DATA_PATH / input_name,
        output_path=output_file,
        input_file_type="openapi",
        extra_args=args,
    )


_IMPORT_ALIAS_PATH = JSON_SCHEMA_DATA_PATH / "import_alias_late_types"
_DATE_MESSAGE = "Input should be a valid date"
_STATE_MESSAGE = "Input should be 'UNWRAPPED'"
_WHEN_DATE = json.dumps({"Item.when": "datetime.date"})


class _AliasPayload(NamedTuple):
    valid_json: str
    invalid_json: str
    error_type: str
    field: str
    value: object


_WHEN_PAYLOAD = _AliasPayload(
    '{"when": "2024-01-02"}', '{"when": "x"}', "date_from_datetime_parsing", "when", dt.date(2024, 1, 2)
)
_WHEN_LIST_PAYLOAD = _AliasPayload(
    '{"when": ["2024-01-02"]}', '{"when": [null]}', "date_type", "when", [dt.date(2024, 1, 2)]
)


@pytest.mark.parametrize(
    ("input_name", "args", "payload", "imports"),
    [
        pytest.param(
            "item_and_plain.json",
            ["--output-model-type", "pydantic_v2.BaseModel", "--type-overrides", _WHEN_DATE],
            _WHEN_PAYLOAD,
            True,
            id="issue-pydantic_v2.BaseModel",
        ),
        pytest.param(
            "item_and_plain.json",
            ["--output-model-type", "pydantic_v2.dataclass", "--type-overrides", _WHEN_DATE],
            _WHEN_PAYLOAD,
            True,
            id="issue-pydantic_v2.dataclass",
        ),
        pytest.param(
            "item_and_plain.json",
            ["--preset", "standard-py314-20261127", "--type-overrides", _WHEN_DATE],
            _WHEN_PAYLOAD,
            True,
            id="issue-preset",
        ),
        pytest.param(
            "item_alone.json",
            ["--output-model-type", "pydantic_v2.BaseModel", "--type-overrides", _WHEN_DATE],
            _WHEN_PAYLOAD,
            True,
            id="alone",
        ),
        pytest.param(
            "item_required.json",
            ["--output-model-type", "pydantic_v2.BaseModel", "--type-overrides", _WHEN_DATE],
            _WHEN_PAYLOAD._replace(invalid_json='{"when": null}', error_type="date_type"),
            True,
            id="required",
        ),
        pytest.param(
            "same_model.json",
            ["--output-model-type", "pydantic_v2.BaseModel", "--type-overrides", _WHEN_DATE],
            _WHEN_PAYLOAD,
            True,
            id="same_model",
        ),
        pytest.param(
            "stdlib.json",
            [
                *("--output-model-type", "pydantic_v2.BaseModel", "--type-overrides"),
                json.dumps({"Item.amount": "decimal.Decimal", "Item.ident": "uuid.UUID"}),
            ],
            _AliasPayload('{"amount": "1.5"}', '{"amount": "x"}', "decimal_parsing", "amount", Decimal("1.5")),
            True,
            id="stdlib-pydantic_v2.BaseModel",
        ),
        pytest.param(
            "stdlib.json",
            [
                *("--output-model-type", "dataclasses.dataclass", "--type-overrides"),
                json.dumps({"Item.amount": "decimal.Decimal", "Item.ident": "uuid.UUID"}),
            ],
            None,
            True,
            id="stdlib-dataclasses.dataclass",
        ),
        pytest.param(
            "item_and_plain.json",
            [
                *("--output-model-type", "pydantic_v2.BaseModel", "--type-overrides"),
                json.dumps({"Item.when": "datetime.date | None"}),
            ],
            _WHEN_PAYLOAD,
            True,
            id="annotation",
        ),
        pytest.param(
            "item_and_plain.json",
            [
                *("--output-model-type", "pydantic_v2.BaseModel", "--type-overrides"),
                json.dumps({"Item.when": "list[datetime.date]"}),
            ],
            _WHEN_LIST_PAYLOAD,
            True,
            id="annotation_list",
        ),
        pytest.param(
            "union.json",
            [
                *("--output-model-type", "pydantic_v2.BaseModel", "--type-overrides"),
                json.dumps({"Item.opt": "datetime.date | int | None"}),
            ],
            _AliasPayload(
                '{"opt": "2024-01-02"}', '{"opt": "x"}', "date_from_datetime_parsing", "opt", dt.date(2024, 1, 2)
            ),
            True,
            id="annotation_union_int",
        ),
        pytest.param(
            "model_level.json",
            ["--output-model-type", "pydantic_v2.BaseModel", "--type-overrides", json.dumps({"Day": "datetime.date"})],
            _WHEN_PAYLOAD,
            True,
            id="model_level",
        ),
        pytest.param(
            "model_level.json",
            [
                *("--output-model-type", "pydantic_v2.BaseModel", "--type-overrides"),
                json.dumps({"Day": "list[datetime.date]"}),
            ],
            _WHEN_LIST_PAYLOAD,
            True,
            id="model_level_annotation_list",
        ),
        pytest.param(
            "item_and_plain.json",
            [
                *("--output-model-type", "pydantic_v2.BaseModel", "--type-overrides", _WHEN_DATE),
                "--type-overrides-replace-whole-type",
            ],
            _WHEN_PAYLOAD,
            True,
            id="replace_whole_type",
        ),
        pytest.param(
            "item_python_type.json",
            ["--output-model-type", "pydantic_v2.BaseModel", "--type-overrides", _WHEN_DATE],
            _WHEN_PAYLOAD,
            True,
            id="python_type_field",
        ),
        pytest.param(
            "item_and_plain.json",
            ["--output-model-type", "dataclasses.dataclass", "--type-overrides", _WHEN_DATE],
            None,
            True,
            id="issue-dataclasses.dataclass",
        ),
        pytest.param(
            "item_and_plain.json",
            ["--output-model-type", "typing.TypedDict", "--type-overrides", _WHEN_DATE],
            None,
            True,
            id="issue-typing.TypedDict",
        ),
        pytest.param(
            "item_and_plain.json",
            ["--output-model-type", "msgspec.Struct", "--type-overrides", _WHEN_DATE],
            None,
            True,
            id="issue-msgspec.Struct",
        ),
        pytest.param(
            "item_and_plain.json",
            [
                *("--output-model-type", "pydantic_v2.BaseModel", "--type-overrides"),
                json.dumps({"Item.when": "pendulum.date"}),
            ],
            None,
            False,
            id="other_identity",
        ),
        pytest.param(
            "item_and_plain.json",
            ["--output-model-type", "pydantic_v2.BaseModel"],
            _WHEN_PAYLOAD,
            True,
            id="no_override",
        ),
        pytest.param(
            "unaliased.json",
            ["--output-model-type", "pydantic_v2.BaseModel", "--type-overrides", _WHEN_DATE],
            _WHEN_PAYLOAD,
            True,
            id="unaliased_control",
        ),
    ],
)
def test_type_overrides_spell_the_module_import_alias(
    output_file: Path, input_name: str, args: list[str], payload: _AliasPayload | None, *, imports: bool
) -> None:
    """A type a type override writes names the alias the module gave its import where a field name hides it (#7601).

    The module aliases ``from datetime import date as date_aliased`` because ``Item`` has a field ``date``; the
    override of ``Item.when``, written after that decision, names the alias too, whichever channel it renders by: the
    class name a class override writes, the annotation text of an annotation override, a model-level override, the
    whole type, also where an ``x-python-type`` field beside it makes the module decide its aliases from its structured
    imports. The bare ``date`` resolved to the field's default (None) in a Pydantic class body: ``date | None``
    failed at import, and ``date``, ``list[date]`` and ``date | int`` rejected every valid date. The dataclass,
    TypedDict and msgspec outputs (no alias of ``date`` there), another identity of the same name (``pendulum.date``,
    which the module binds as ``date_aliased_1`` and is not installed), the input without the override and an override
    that is the only ``date`` of the module keep their output.
    """
    run_main_and_assert(
        input_path=_IMPORT_ALIAS_PATH / input_name,
        output_path=output_file,
        input_file_type="jsonschema",
        extra_args=[*args, "--formatters", "builtin", "--disable-timestamp"],
        force_exec_validation=imports,
    )
    if payload is not None:
        assert_generated_model_json_validation(
            output_file,
            module_name="import_alias_late_types",
            model_name="Item",
            valid_json=payload.valid_json,
            invalid_json=payload.invalid_json,
            expected_error_type=payload.error_type,
            expected_attribute_path=(payload.field,),
            expected_attribute_value=payload.value,
        )


@pytest.mark.parametrize(
    "args",
    [
        pytest.param(["--type-overrides", _WHEN_DATE], id="modular"),
        pytest.param(["--use-exact-imports", "--type-overrides", _WHEN_DATE], id="modular_exact_imports"),
        pytest.param(
            ["--all-exports-scope", "recursive", "--type-overrides", _WHEN_DATE], id="modular_all_exports_recursive"
        ),
    ],
)
def test_type_overrides_spell_the_module_import_alias_in_a_package(output_dir: Path, args: list[str]) -> None:
    """The overridden ``a.Item.when`` names the alias module ``a`` gave ``date`` beside its field ``date`` (#7601).

    Module ``a`` dropped the aliased import, which no type of it named, and wrote ``when: date | None``, which failed at
    import; ``b.Plain`` keeps its own ``date``, and ``__init__.py`` keeps its exports.
    """
    run_main_and_assert(
        input_path=_IMPORT_ALIAS_PATH / "modules.json",
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel", "--formatters", "builtin", "--disable-timestamp"),
            *args,
        ],
        force_exec_validation=True,
        runtime_validation_module="a",
        runtime_validation_model_name="Item",
        runtime_validation_data={"when": "2024-01-02"},
    )


@pytest.mark.parametrize(
    ("input_name", "module", "model", "data", "invalid", "message", "python"),
    [
        pytest.param(
            "collapse_scalar.json",
            "b",
            "Item",
            {"when": "2024-01-02"},
            {"when": "x"},
            _DATE_MESSAGE,
            "3.10",
            id="scalar",
        ),
        pytest.param(
            "collapse_list.json",
            "b",
            "Item",
            {"when": ["2024-01-02"], "other": {"days": ["2024-01-02"]}},
            {"when": [None]},
            _DATE_MESSAGE,
            "3.10",
            id="list",
        ),
        pytest.param(
            "collapse_aliasing_root.json",
            "a",
            "Other",
            {"days": ["2024-01-01"], "d2": "2024-01-02"},
            {"days": [None]},
            _DATE_MESSAGE,
            "3.10",
            id="aliasing_root",
        ),
        pytest.param(
            "collapse_aliasing_root_mirror.json",
            "b",
            "Other",
            {"days": ["2024-01-01"], "d2": "2024-01-02"},
            {"days": [None]},
            _DATE_MESSAGE,
            "3.10",
            id="aliasing_root_mirror",
        ),
        pytest.param(
            "collapse_module_symbol.json",
            "a",
            "Other",
            {"states": ["WRAPPED"]},
            {"states": ["OPEN"]},
            _STATE_MESSAGE,
            "3.11",
            id="module_symbol",
        ),
        pytest.param(
            "collapse_module_symbol_mirror.json",
            "b",
            "Other",
            {"states": ["WRAPPED"]},
            {"states": ["OPEN"]},
            _STATE_MESSAGE,
            "3.11",
            id="module_symbol_mirror",
        ),
    ],
)
def test_collapse_root_models_spell_the_module_import_alias(
    output_dir: Path,
    input_name: str,
    module: str,
    model: str,
    data: dict[str, object],
    invalid: dict[str, object],
    message: str,
    python: str,
) -> None:
    """A root type collapse copies into another module names the binding that module gave ``date`` (#7604, #7615).

    ``b`` aliases ``date`` beside its field ``Item.date``; the collapsed ``a.Day`` wrote ``date | None``, which failed
    at import, and ``a.Days`` wrote ``list[date] | None``, which rejected every valid date. Module ``a``, whose
    ``Other.days`` holds the same root type and which has no field ``date``, keeps ``list[date]``. The other way
    round, ``b.Days`` of the aliasing module ``b`` carried ``date_aliased`` into ``a.Other.days``, and ``a``, which
    aliased nothing, imported only ``date as date_aliased`` and left its own ``d2: date`` unbound; it now writes
    ``date`` throughout. With the module names swapped the receiving module is prepared first and was right already.
    The same holds for a root typed by a module-qualified ``x-python-import`` name (``sslproto.SSLProtocolState`` of
    ``asyncio``, which ``b`` imports as ``asyncio_aliased`` beside its field ``asyncio``): ``a`` imports the module
    bare and spells ``asyncio.sslproto...`` with it, where it spelled the qualifier ``asyncio_aliased`` of the other
    module's import and left it unbound. ``SSLProtocolState`` exists from Python 3.11 on, so those outputs target 3.11.
    """
    run_main_and_assert(
        input_path=_IMPORT_ALIAS_PATH / input_name,
        output_path=output_dir,
        input_file_type="jsonschema",
        extra_args=[
            *("--output-model-type", "pydantic_v2.BaseModel", "--collapse-root-models"),
            *("--formatters", "builtin", "--disable-timestamp", "--target-python-version", python),
        ],
        force_exec_validation=True,
        runtime_validation_module=module,
        runtime_validation_model_name=model,
        runtime_validation_data=data,
    )
    with (
        _generated_package_module(output_dir, module) as generated,
        pytest.raises(ValidationError, match=message),
    ):
        getattr(generated, model).model_validate(invalid)
