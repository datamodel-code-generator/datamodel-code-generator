"""Exercise explicit API declaration collection through real model generation."""

from __future__ import annotations

import json
from pathlib import Path
from shutil import copyfile
from typing import TYPE_CHECKING, Any

import pytest

from datamodel_code_generator import DataModelType, Error, InputFileType, OpenAPIScope, SchemaParseError, generate
from datamodel_code_generator.enums import AllExportsScope
from datamodel_code_generator.format import Formatter
from datamodel_code_generator.parser.openapi import OpenAPIParser
from datamodel_code_generator.parser.openapi_scope import ApiModelResolver, ApiOpenAPIParser
from tests.checks.areas import CheckFailure
from tests.conftest import (
    CHECK_SCHEMA_GRAPH_ENV,
    assert_directory_content,
    assert_inputs_not_mutated,
    assert_output,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from datamodel_code_generator.parser.jsonschema import JsonSchemaObject
    from datamodel_code_generator.parser.openapi_scope import SchemaRole
    from datamodel_code_generator.reference import SchemaLocation

DATA = Path(__file__).parents[1] / "data"
SOURCE = DATA / "generation_platform/api_scope"
EXISTING_OUTPUT = "Existing output must be preserved.\n"


@pytest.mark.parametrize("backend", list(DataModelType))
def test_api_facade_backends(backend: DataModelType) -> None:
    result = generate(
        SOURCE / "declarations.json",
        input_file_type=InputFileType.OpenAPI,
        openapi_scopes=[OpenAPIScope.Api],
        output_model_type=backend,
        disable_timestamp=True,
        input_filename="api.json",
        use_operation_id_as_name=True,
        formatters=[Formatter.BLACK, Formatter.ISORT],
    )
    assert_output(result, suffix=".py")


@pytest.mark.parametrize("source", ["external.json", "external-30.json", "external-31.json"])
def test_api_external_declaration(source: str) -> None:
    assert_output(
        generate(
            SOURCE / source,
            input_file_type=InputFileType.OpenAPI,
            openapi_scopes=[OpenAPIScope.Api],
            input_filename="external.json",
            use_union_operator=False,
            use_standard_collections=False,
            disable_timestamp=True,
            formatters=[],
        ),
        suffix=".py",
    )


@pytest.mark.parametrize("dot", [False, True])
@pytest.mark.parametrize("exports", [None, *AllExportsScope])
@pytest.mark.parametrize("existing", [False, True])
def test_api_empty_inventory(dot: bool, exports: AllExportsScope | None, existing: bool, tmp_path: Path) -> None:
    output = tmp_path / "models.py"
    metadata = tmp_path / "metadata.json"
    if existing:
        output.write_text(EXISTING_OUTPUT, encoding="utf-8", newline="")
    result = generate(
        SOURCE / "contentless.json",
        input_file_type=InputFileType.OpenAPI,
        openapi_scopes=[OpenAPIScope.Api],
        output=output,
        emit_model_metadata=metadata,
        treat_dot_as_module=dot,
        all_exports_scope=exports,
        formatters=[],
        disable_timestamp=True,
    )
    assert_output(metadata.read_text(), name="metadata")
    assert_output(
        json.dumps({"result": result, "output_exists": output.exists()}, indent=2) + "\n",
        name="state",
    )
    if existing:
        assert_output(output.read_text(), name="existing_output")


def test_api_info_version_without_models(tmp_path: Path) -> None:
    output = tmp_path / "package"
    generate(
        SOURCE / "contentless.json",
        input_file_type=InputFileType.OpenAPI,
        openapi_scopes=[OpenAPIScope.Api],
        output=output,
        treat_dot_as_module=True,
        openapi_include_info_version=True,
        formatters=[],
        disable_timestamp=True,
    )
    assert_output((output / "__init__.py").read_text(), suffix=".py")


@pytest.mark.parametrize(
    "scopes",
    [
        [OpenAPIScope.Api],
        [OpenAPIScope.Api, OpenAPIScope.Schemas, OpenAPIScope.Paths, OpenAPIScope.Parameters, OpenAPIScope.Api],
        list(OpenAPIScope),
        list(reversed(OpenAPIScope)),
        [*OpenAPIScope, *OpenAPIScope],
    ],
)
def test_api_declarations(scopes: list[OpenAPIScope]) -> None:
    assert_output(
        generate(
            SOURCE / "declarations.json",
            input_file_type=InputFileType.OpenAPI,
            openapi_scopes=scopes,
            input_filename="declarations.json",
            use_operation_id_as_name=True,
            use_union_operator=False,
            use_standard_collections=False,
            disable_timestamp=True,
            formatters=[],
        ),
        suffix=".py",
    )


@pytest.mark.parametrize(
    ("parser_type", "scopes", "message"),
    [
        (OpenAPIParser, [OpenAPIScope.Api], "OpenAPIScope.Api requires ApiOpenAPIParser"),
        (ApiOpenAPIParser, [OpenAPIScope.Schemas], "ApiOpenAPIParser requires OpenAPIScope.Api"),
    ],
)
def test_api_parser_scope_mismatch(parser_type: type[OpenAPIParser], scopes: list[OpenAPIScope], message: str) -> None:
    """Reject incompatible parser selection before parsing input.

    generate always picks the parser that matches the scopes, so this guard is a removal candidate pending review.
    """
    with pytest.raises(Error, match=message):
        parser_type(SOURCE / "declarations.json", openapi_scopes=scopes)


@pytest.mark.parametrize("version", ["30", "31", "32"])
def test_api_media_applicability(version: str) -> None:
    source = SOURCE / f"media-{version}.json"
    assert_output(
        generate(
            source,
            input_file_type=InputFileType.OpenAPI,
            openapi_scopes=[OpenAPIScope.Api],
            input_filename="media.json",
            disable_timestamp=True,
            formatters=[Formatter.BLACK, Formatter.ISORT],
        ),
        suffix=".py",
    )


@pytest.mark.parametrize(("case", "message"), json.loads((SOURCE / "invalid-cases.json").read_text()).items())
def test_api_invalid_declarations(case: str, message: str) -> None:
    with pytest.raises(SchemaParseError, match=message):
        generate(
            SOURCE / f"{case}.json",
            input_file_type=InputFileType.OpenAPI,
            openapi_scopes=[OpenAPIScope.Api, OpenAPIScope.Tags],
            formatters=[],
            disable_timestamp=True,
        )


@pytest.mark.parametrize(
    ("filtered", "scopes"),
    [
        (False, [OpenAPIScope.Api]),
        (True, [OpenAPIScope.Api]),
        (False, [OpenAPIScope.Api, OpenAPIScope.Tags]),
    ],
)
def test_api_callback_cycle_and_root_filter(filtered: bool, scopes: list[OpenAPIScope]) -> None:
    source = json.loads((SOURCE / "traversal.json").read_text())
    with assert_inputs_not_mutated({"source": source}):
        result = generate(
            source,
            input_file_type=InputFileType.OpenAPI,
            input_filename="traversal.json",
            openapi_scopes=scopes,
            openapi_include_paths=["/root"] if filtered else None,
            use_title_as_name=True,
            include_path_parameters=False,
            disable_timestamp=True,
            formatters=[Formatter.BLACK, Formatter.ISORT],
        )
    assert_output(result, suffix=".py")


def test_api_pointer_spellings() -> None:
    assert_output(
        generate(
            SOURCE / "pointer-spellings.json",
            input_file_type=InputFileType.OpenAPI,
            openapi_scopes=[OpenAPIScope.Api],
            use_title_as_name=True,
            disable_timestamp=True,
            formatters=[Formatter.BLACK, Formatter.ISORT],
        ),
        suffix=".py",
    )


@pytest.mark.parametrize("case", ["items-primitive", "items-object", "methods-32"])
def test_api_openapi_32_declarations(case: str) -> None:
    assert_output(
        generate(
            SOURCE / f"{case}.json",
            input_file_type=InputFileType.OpenAPI,
            openapi_scopes=[OpenAPIScope.Api],
            disable_timestamp=True,
            formatters=[Formatter.BLACK, Formatter.ISORT],
        ),
        suffix=".py",
    )


def test_api_external_root_and_reserved_definitions() -> None:
    assert_output(
        generate(
            SOURCE / "resources.json",
            input_file_type=InputFileType.OpenAPI,
            openapi_scopes=[OpenAPIScope.Api],
            disable_timestamp=True,
            formatters=[Formatter.BLACK, Formatter.ISORT],
        ),
        suffix=".py",
    )


@pytest.mark.parametrize("case", ["local-roots", "anchors"])
def test_api_local_roots_and_named_ids(case: str) -> None:
    assert_output(
        generate(
            SOURCE / f"{case}.json",
            input_file_type=InputFileType.OpenAPI,
            openapi_scopes=[OpenAPIScope.Api],
            disable_timestamp=True,
            formatters=[Formatter.BLACK, Formatter.ISORT],
        ),
        suffix=".py",
    )


@pytest.mark.parametrize("raw_text", [False, True])
def test_api_memory_source(raw_text: bool) -> None:
    raw = json.loads((SOURCE / "declarations.json").read_text())
    with assert_inputs_not_mutated({"source": raw}):
        assert_output(
            generate(
                json.dumps(raw) if raw_text else raw,
                input_file_type=InputFileType.OpenAPI,
                openapi_scopes=[OpenAPIScope.Api],
                input_filename="api.json",
                use_operation_id_as_name=True,
                disable_timestamp=True,
                formatters=[Formatter.BLACK, Formatter.ISORT],
            ),
            suffix=".py",
        )


@pytest.mark.parametrize("exports", [None, *AllExportsScope])
def test_api_nonempty_dot_modules(exports: AllExportsScope | None, tmp_path: Path) -> None:
    output = tmp_path / "package"
    generate(
        SOURCE / "dot.json",
        input_file_type=InputFileType.OpenAPI,
        openapi_scopes=[OpenAPIScope.Api],
        treat_dot_as_module=True,
        all_exports_scope=exports,
        disable_timestamp=True,
        formatters=[Formatter.BLACK, Formatter.ISORT],
        output=output,
    )
    assert_directory_content(output)


def test_api_discriminator_canonical_parent() -> None:
    assert_output(
        generate(
            SOURCE / "discriminator.json",
            input_file_type=InputFileType.OpenAPI,
            openapi_scopes=[OpenAPIScope.Api],
            use_title_as_name=True,
            disable_timestamp=True,
            formatters=[Formatter.BLACK, Formatter.ISORT],
        ),
        suffix=".py",
    )


def test_api_missing_operation_id() -> None:
    with pytest.raises(Error, match="All operations must have an operationId"):
        generate(
            SOURCE / "traversal.json",
            input_file_type=InputFileType.OpenAPI,
            openapi_scopes=[OpenAPIScope.Api],
            use_operation_id_as_name=True,
            formatters=[],
        )


def test_api_reference_leaf_extension() -> None:
    """Keep actual source mappings available to an existing reference-leaf extension.

    Only an extension calls the API parser's get_ref_model, so this override is a removal candidate pending review.
    """

    class LeafConsumer(ApiOpenAPIParser):
        same_mapping = False

        def _parse_specification(self, specification: dict[str, Any], path_parts: list[str]) -> None:
            super()._parse_specification(specification, path_parts)
            self.same_mapping = (
                self.get_ref_model("#/components/parameters/Page") is specification["components"]["parameters"]["Page"]
            )

    parser = LeafConsumer(
        SOURCE / "declarations.json", openapi_scopes=[OpenAPIScope.Api], use_operation_id_as_name=True, formatters=[]
    )
    try:
        assert_output(parser.parse(), name="declarations", suffix=".py")
        assert_output(json.dumps(parser.same_mapping) + "\n", name="leaf_mapping")
    finally:
        parser.dispose()


def test_api_repeated_source_declarations(tmp_path: Path) -> None:
    source = tmp_path / "declarations.json"
    copyfile(SOURCE / "declarations.json", source)
    output = tmp_path / "models"
    generate(
        [source, source],
        input_file_type=InputFileType.OpenAPI,
        openapi_scopes=[OpenAPIScope.Api],
        use_operation_id_as_name=True,
        use_union_operator=False,
        use_standard_collections=False,
        disable_timestamp=True,
        formatters=[],
        output=output,
    )
    assert_directory_content(output)


def test_api_external_document_also_collected_as_root(tmp_path: Path) -> None:
    source = tmp_path / "inputs"
    source.mkdir()
    for name in ("external.json", "library.json"):
        copyfile(SOURCE / name, source / name)
    output = tmp_path / "models"
    generate(
        source,
        input_file_type=InputFileType.OpenAPI,
        openapi_scopes=[OpenAPIScope.Api],
        use_union_operator=False,
        use_standard_collections=False,
        disable_timestamp=True,
        formatters=[],
        output=output,
    )
    assert_directory_content(output)


@pytest.mark.parametrize("case", ["local", "external", "relative", "url", "scoped", "bare", "empty", "many_ordinary"])
def test_api_external_discriminator_regressions(case: str, tmp_path: Path) -> None:
    source = DATA / "openapi/external_discriminator_base"
    output = tmp_path / "models.py"
    generate(
        source / f"{case}.json",
        input_file_type=InputFileType.OpenAPI,
        openapi_scopes=[OpenAPIScope.Api],
        disable_timestamp=True,
        formatters=[Formatter.BLACK, Formatter.ISORT],
        output=output,
        allow_remote_refs=case in {"bare", "empty"},
        http_local_ref_path=source / "mirror" if case == "url" else None,
    )
    assert_output(output.read_text(), suffix=".py")


@pytest.mark.parametrize("status_names", [False, True])
def test_api_response_headers(status_names: bool) -> None:
    assert_output(
        generate(
            SOURCE / "headers.json",
            input_file_type=InputFileType.OpenAPI,
            openapi_scopes=[OpenAPIScope.Api],
            use_status_code_in_response_name=status_names,
            disable_timestamp=True,
            formatters=[Formatter.BLACK, Formatter.ISORT],
        ),
        suffix=".py",
    )


def test_api_rejects_lost_declaration_frame() -> None:
    """Fail closed if an extension forwards a schema under an unowned path.

    No public input forwards one, so this guard is a removal candidate pending review.
    """

    class LostFrameParser(ApiOpenAPIParser):
        def parse_obj(self, name: str, obj: JsonSchemaObject, path: list[str]) -> None:
            super().parse_obj(name, obj, [*path, "unowned"])

    parser = LostFrameParser(SOURCE / "declarations.json", openapi_scopes=[OpenAPIScope.Api], formatters=[])
    try:
        with pytest.raises(SchemaParseError, match="API_DECLARATION_CONTEXT_REQUIRED"):
            parser.parse()
        assert_output(json.dumps(len(parser.declaration_frames)) + "\n")
    finally:
        parser.dispose()


def test_api_rejects_unresolved_anchor_from_resolver() -> None:
    """Reject an abnormal resolver result instead of inferring a declaration.

    The real resolver never returns an unresolved anchor, so this guard is a removal candidate pending review.
    """

    class BrokenResolver(ApiModelResolver):
        def resolve_ref(self, path: Sequence[str] | str) -> str:  # ruff: ignore[unused-method-parameter]
            return "reference-cycle.json#missing"

    class BrokenResolverParser(ApiOpenAPIParser):
        _model_resolver_factory = staticmethod(BrokenResolver)

    parser = BrokenResolverParser(SOURCE / "reference-cycle.json", openapi_scopes=[OpenAPIScope.Api], formatters=[])
    try:
        with pytest.raises(SchemaParseError, match="API_DECLARATION_CONTEXT_REQUIRED"):
            parser.parse()
        assert_output(json.dumps(len(parser.declaration_frames)) + "\n")
    finally:
        parser.dispose()


@pytest.mark.parametrize("version", ["auto", "3.2"])
def test_api_root_feature_lifetime(version: str, tmp_path: Path) -> None:
    output = tmp_path / "models"
    generate(
        SOURCE / "version-roots",
        input_file_type=InputFileType.OpenAPI,
        openapi_scopes=[OpenAPIScope.Api],
        schema_version=version,
        disable_timestamp=True,
        formatters=[],
        output=output,
    )
    assert_output(f"{output.exists()}\n")


@pytest.mark.parametrize("mode", ["first", "reversed", "directory", "explicit"])
def test_api_root_dialects_affect_generated_models(mode: str, tmp_path: Path) -> None:
    directory = tmp_path / "inputs"
    directory.mkdir()
    for name in ("a.json", "b.json"):
        copyfile(SOURCE / "version-behavior" / name, directory / name)
    sources = sorted(directory.glob("*.json"), reverse=mode == "reversed")
    output = tmp_path / "models"
    generate(
        directory if mode == "directory" else sources,
        input_file_type=InputFileType.OpenAPI,
        openapi_scopes=[OpenAPIScope.Api],
        schema_version="3.2" if mode == "explicit" else "auto",
        use_operation_id_as_name=True,
        use_union_operator=False,
        use_standard_collections=False,
        disable_timestamp=True,
        formatters=[Formatter.BLACK, Formatter.ISORT],
        output=output,
    )
    assert_directory_content(output)


@pytest.mark.parametrize("backend", list(DataModelType))
def test_api_native_types_and_ref_siblings(backend: DataModelType) -> None:
    assert_output(
        generate(
            SOURCE / "typed-reuse.json",
            input_file_type=InputFileType.OpenAPI,
            openapi_scopes=[OpenAPIScope.Api],
            output_model_type=backend,
            type_overrides={"CustomType": "my_app.types.CustomType"},
            disable_timestamp=True,
            formatters=[Formatter.BLACK, Formatter.ISORT],
        ),
        suffix=".py",
    )


@pytest.mark.parametrize("case", ["header-identity", "method-case"])
def test_api_case_sensitive_declarations(case: str) -> None:
    assert_output(
        generate(
            SOURCE / f"{case}.json",
            input_file_type=InputFileType.OpenAPI,
            openapi_scopes=[OpenAPIScope.Api],
            use_operation_id_as_name=True,
            disable_timestamp=True,
            formatters=[Formatter.BLACK, Formatter.ISORT],
        ),
        suffix=".py",
    )


class _SiteWriterParser(ApiOpenAPIParser):
    """Reads the site of each schema it acquires, writes a keyword into the document there, and reads the site again."""

    def _acquire_schema(
        self, name: str, raw: Any, path: list[str], *, declaration: SchemaLocation, role: SchemaRole
    ) -> None:
        super()._acquire_schema(name, raw, path, declaration=declaration, role=role)
        self._site_facts(declaration)
        raw["format"] = "written"
        self._site_facts(declaration)


class _EarlySiteReader(ApiOpenAPIParser):
    """Reads the site of each schema it acquires before the parser has loaded the documents it references.

    The check raises at that read, so the schema is never parsed.
    """

    def _acquire_schema(self, *_: Any, declaration: SchemaLocation, **__: Any) -> None:
        self._site_facts(declaration)


def test_api_schema_site_check_of_a_reader_that_writes_the_document(monkeypatch: pytest.MonkeyPatch) -> None:
    """A schema site read again after a reader wrote the document there differs from the documents, and is reported.

    The check (`1`, as the test suite sets it) reads each kept site anew at every read of it and raises.
    """
    monkeypatch.setenv(CHECK_SCHEMA_GRAPH_ENV, "1")
    parser = _SiteWriterParser(SOURCE / "declarations.json", openapi_scopes=[OpenAPIScope.Api], formatters=[])
    try:
        with pytest.raises(
            CheckFailure,
            match=f"^{CHECK_SCHEMA_GRAPH_ENV}: the schema site kept for "
            "declarations.json#/components/parameters/Page/schema differs from the documents$",
        ):
            parser.parse()
    finally:
        parser.dispose()


def test_api_schema_site_check_of_a_site_read_before_its_reference_loads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A schema site read before the document its `$ref` names is loaded has a reference that leads nowhere, reported.

    The parameter's schema references `other.json`, which the parser loads only when it parses that schema.
    """
    monkeypatch.setenv(CHECK_SCHEMA_GRAPH_ENV, "1")
    (tmp_path / "other.json").write_text('{"B": {"type": "string"}}', encoding="utf-8")
    (tmp_path / "api.json").write_text(
        json.dumps({
            "openapi": "3.1.0",
            "info": {"title": "t", "version": "1"},
            "paths": {
                "/a": {
                    "get": {
                        "operationId": "getA",
                        "parameters": [{"name": "p", "in": "query", "schema": {"$ref": "other.json#/B"}}],
                        "responses": {"200": {"description": "ok"}},
                    }
                }
            },
        }),
        encoding="utf-8",
    )
    parser = _EarlySiteReader(tmp_path / "api.json", openapi_scopes=[OpenAPIScope.Api], formatters=[])
    try:
        with pytest.raises(
            CheckFailure,
            match=f"^{CHECK_SCHEMA_GRAPH_ENV}: the \\$ref other.json#/B of the schema site "
            "api.json#/paths/~1a/get/parameters/0/schema leads to no loaded schema$",
        ):
            parser.parse()
    finally:
        parser.dispose()
