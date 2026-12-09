"""Render client targets: resources, methods, parameters, media, responses, servers, and the package files."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from datamodel_code_generator import get_version
from tests.api_generation.support.client_generation import (
    client_api_report,
    client_config_report,
    client_documents,
    client_input_report,
    client_options_report,
    client_ordinary_models,
    client_render,
    client_tree,
    generate_client,
)
from tests.conftest import (
    assert_exact_directory_content,
    assert_generated_modules_output,
    assert_output,
    write_generated_modules,
)

BACKENDS = (
    "dataclasses_dataclass",
    "msgspec_Struct",
    "pydantic_v2_BaseModel",
    "pydantic_v2_dataclass",
    "typing_TypedDict",
)
DATA = Path(__file__).parents[1] / "data"
SOURCE = DATA / "generation_platform" / "client"


def _client_files(root: Path) -> dict[tuple[str, ...], str]:
    """Read the modules, documents and markers of a generated client tree, without its copy of the runtime."""
    return {
        parts: path.read_text(encoding="utf-8")
        for pattern in ("*.py", "*.md", "py.typed")
        for path in sorted(root.rglob(pattern))
        if "_runtime" not in (parts := path.relative_to(root).parts)
    }


@pytest.mark.parametrize(
    "case", ["input-cycle-dict", "input-cycle-list", "input-cycle-mutual", "input-cycle-reference", "input-aliases"]
)
def test_client_input(case: str, tmp_path: Path) -> None:
    """Accept cyclic input the loader keeps, which nothing traverses, and shared aliases."""
    assert_output(client_input_report(case, tmp_path))


@pytest.mark.parametrize(
    "case",
    [
        "allowreserved-path-30",
        "allowreserved-path-31",
        "allowreserved-path-32",
        "pets",
        "auth",
        "auth-no-root",
        "auth-errors",
        "auth-roles",
        "auth-roles-30",
        "auth-roles-30-read-as-31",
        "version-per-document",
        "version-per-document-root",
        "auth-context",
        "auth-wire-conflicts",
        "auth-parameters",
        "auth-shared-wire",
        "credential-name-errors",
        "pets-unpack",
        "retries",
        "retry-headers",
        "retry-header-conflicts",
        "retry-security-context",
        "retry-security-context-conflicts",
        "media",
        "servers",
        "servers-single-value-enum",
        "default-server",
        "default-server-template",
        "implicit-server",
        "names",
        "names-unpack",
        "naming",
        "naming-other-class-aliases",
        "naming-snake",
        "naming-default",
        "naming-default-moved",
        "naming-device-moved",
        "name-errors",
        "method-collisions",
        "method-collisions-suffix",
        "method-collisions-parent-prefixed",
        "method-collisions-parent-scoped",
        "method-collisions-parent-scoped-full-path",
        "child-collision",
        "name-repeats",
        "applied-config",
        "held-extras",
        "held-extras-forbid",
        "held-extras-allow",
        "media-errors",
        "response-keys",
        "form-name-errors",
        "form-name-kept",
        "media-item-parts",
        "parameter-content-defaults-30",
        "parameter-content-defaults-31",
        "parameter-ref-loop-30",
        "multipart-read-only-exploded",
        "multipart-referenced-items",
        "forms-reuse-response",
        "forms-allof-cycle",
        "forms-member-locations",
        "forms-boolean-properties",
        "server-errors",
        "codec-errors",
        "binary-text",
        "item-streams",
        "item-streams-declared",
        "item-streams-collision",
        "binary-allowed",
        "binary-mapped",
        "cookie-names",
        "header-names",
        "required-errors",
        "reference-errors",
        "pointer-errors",
        "setting-errors",
        "empty",
        "empty-security",
        "querystring",
        "references",
        "pointer-references",
        "evolution",
        "validation-ambiguous",
        "union-value-kinds",
        "union-value-kinds-literals",
        "union-value-kinds-enums",
        "codec-wrapped-discriminator",
        "discriminator-copies",
        "discriminator-variants",
        "discriminator-reuse",
        "discriminator-values",
        "discriminator-values-unmapped",
        "discriminator-shared-tags",
        "discriminator-forms",
        "fields",
        "fields-structural",
        "fields-unpack",
        "fields-errors",
        "fields-both",
        "fields-typeddict-template-bases",
        "fields-cycle",
        "fields-optional-models",
        "type-spellings",
        "type-spellings-exact",
        "cross-module-quoted-alias",
        "cross-module-quoted-alias-exact",
        "cross-module-quoted-alias-asyncapi",
        "type-spellings-legacy",
        "type-spellings-reuse",
        "merged-nullable-reference",
        "merged-nullable-forms",
        "merged-nullable-kept",
        "nullable-required-parameters",
        "nullable-required-parameters-31",
        "nullable-required-parameters-unpack",
        "container-item-nulls",
        "container-item-nulls-30",
        "field-null-arguments",
        "field-null-arguments-30",
        "field-null-arguments-30-strict",
        "type-spellings-cycle",
        "type-spellings-bound",
        "type-spellings-containers",
        "helpers",
        "pagination",
        "pagination-counts",
        "fingerprint-nested",
        "fingerprint-nested-changed",
        "fingerprint-write-only",
        "pagination-links",
        "pagination-plans",
        "pagination-querystring",
        "pagination-targets",
        "querystring-targets",
        "polling",
        "polling-plans",
        "uploads",
        "uploads-compression",
        "uploads-plans",
        "webhooks",
        "webhooks-schema",
        "webhooks-public-keys",
        "webhooks-adapters",
        "webhooks-unsigned",
        "streams",
        "streams-mixed",
        "ndjson",
        "stream-resume",
        "sockets",
        "caching",
        "compression",
        "codec-docstrings",
        "docstrings",
        "route-text",
        "templates",
        "templates-helpers",
        "templates-webhooks",
        "templates-invalid",
        "type-checking-imports",
        "type-checking-imports-on",
        "type-checking-imports-off",
        "templates-not-found",
        "api-scope-required",
        "typeddict-target-keys",
        "ref-instance-data",
        "ref-name-positions",
        "text-bound-types",
        "text-bound-types-reuse",
        "text-bound-types-errors",
        "parts-bound-types",
        "parts-bound-types-reuse",
        "parts-bound-types-collapse",
        "parts-bound-types-errors",
        "parts-bound-responses",
        "parts-bound-responses-reuse",
        "multipart-text-files",
        "skip-operations",
        "skip-operations-resources",
        "skip-operations-document-errors",
        "skip-operations-every",
        "skip-operations-features",
        "skip-operations-helper",
        "skip-operations-helper-disabled",
        "skip-operations-helper-later",
        "multipart-media-text",
        "parameter-item-or-array",
        "parameter-item-or-array-errors",
        "binary-json-bodies",
        "multipart-union-parts",
        "multipart-union-parts-errors",
        "query-free-objects",
        "deep-object-brackets",
        "deep-object-brackets-errors",
        "asyncapi-market-v3",
        "asyncapi-market-v2",
        "asyncapi-perspective",
        "asyncapi-handshake",
        "asyncapi-handshake-v2",
        "asyncapi-skips",
        "asyncapi-skips-v2",
        "asyncapi-unloaded-references",
        "asyncapi-unloaded-references-v2",
        "asyncapi-reference-cycles",
        "asyncapi-reference-cycles-operations",
        "asyncapi-imported-entries",
        "asyncapi-schema-formats",
        "asyncapi-message-codecs",
        "asyncapi-handshake-models",
        "asyncapi-handshake-siblings-v2",
        "asyncapi-handshake-siblings-v2-ignored",
        "asyncapi-handshake-defaults-v2",
        "asyncapi-handshake-defaults-v3",
        "asyncapi-handshake-defaults-v2-collapsed",
        "asyncapi-handshake-defaults-v2-ignored",
        "asyncapi-relative-v2",
        "asyncapi-serverless",
        "asyncapi-unopened",
        "asyncapi-setting-errors",
        "asyncapi-class-clash",
        "asyncapi-foreign-operations",
        "asyncapi-mapped-payloads",
        "asyncapi-escaped-channel-ref",
        "asyncapi-messages",
        "asyncapi-messages-aliases",
        "asyncapi-connections",
        "asyncapi-events",
        "asyncapi-events-v2",
        "asyncapi-events-skips",
        "asyncapi-events-client",
        "asyncapi-server-schemes",
        "asyncapi-server-schemes-v2",
        "fields-strip",
        "fields-strip-nullable",
        "bool-before-float-union",
        "bool-before-float-union-discriminator",
        "bool-before-float-union-left-to-right",
        "asyncapi-optional-tags",
        "asyncapi-events-both-v2",
        "asyncapi-schema-version-v2",
        "asyncapi-payload-siblings",
        "asyncapi-nested-messages-v2",
        "asyncapi-missing-messages",
        "asyncapi-missing-messages-v2",
        "asyncapi-missing-messages-external",
        "tools",
        "tools-left-out",
        "tools-not-tools",
        "tools-descriptions",
        "tools-untrusted",
        "tools-adversarial",
        "tools-extras",
        "tools-mcp",
        "tools-mcp-patterns",
        "tools-mcp-patterns-fields",
        "bound-text-import-overrides",
    ],
)
def test_client_render(case: str, tmp_path: Path) -> None:
    """Plan each operation's names, arguments, media, responses, and servers, and render the package they need."""
    report, rendered = client_render(case, tmp_path)
    assert_output(report)
    for backend in BACKENDS:
        if backend in rendered:
            modules = rendered[backend]
            assert_generated_modules_output(
                {parts: content for parts, content in modules.items() if parts[0] != "client"}
                if case in {"auth-no-root", "default-server", "implicit-server", "servers"}
                or (case == "pets" and backend != "pydantic_v2_BaseModel")
                else modules,
                name=backend,
            )
    if case in {
        "auth",
        "auth-context",
        "compatibility",
        "empty",
        "evolution",
        "fields",
        "fields-arguments",
        "fields-optional-models",
        "fields-structural",
        "fields-unpack",
        "helpers",
        "media",
        "names",
        "pagination",
        "pagination-querystring",
        "pets",
        "pets-unpack",
        "querystring",
        "retries",
        "retry-headers",
        "validation-arguments",
    }:
        for backend in client_ordinary_models(case, tmp_path / "ordinary"):
            write_generated_modules(
                tmp_path / "captured" / backend,
                {parts: content for parts, content in rendered.get(backend, {}).items() if parts[0] != "client"},
            )
        assert_exact_directory_content(tmp_path / "captured", name="ordinary")
        assert_exact_directory_content(tmp_path / "ordinary", name="ordinary")


@pytest.mark.parametrize(
    "case",
    [
        "protocols-disabled",
        "protocols-relative",
        "protocols-empty",
        "protocols-unsupported",
        "protocols-unsupported-kinds",
        "protocols-deep-limit",
        "protocols-names",
        "protocols-shared-errors",
        "protocols-pagination-errors",
        "protocols-polling-errors",
        "protocols-stream-errors",
        "protocols-references",
        "protocols-querystring",
        "protocols-reserved-arguments",
        "protocols-pagination-checks",
        "protocols-pagination-querystring-checks",
        "protocols-querystring-target-checks",
        "protocols-pagination-count-checks",
        "protocols-pagination-wrapper-checks",
        "protocols-pagination-strict-checks",
        "protocols-pagination-nullable-false",
        "protocols-pagination-nullable-false-alias",
        "protocols-pagination-nullable-false-ends",
        "protocols-pagination-nullable-false-ends-alias",
        "protocols-polling-checks",
        "protocols-upload-errors",
        "protocols-upload-checks",
        "protocols-pagination-link-checks",
        "protocols-pagination-resume-checks",
        "protocols-webhook-errors",
        "protocols-webhook-checks",
        "protocols-stream-checks",
        "protocols-stream-scope",
        "protocols-ndjson-checks",
        "protocols-stream-resume-checks",
        "protocols-socket-checks",
        "protocols-socket-errors",
        "protocols-socket-scope",
        "protocols-unmodeled",
        "protocols-cache-errors",
        "protocols-cache-checks",
        "protocols-cache-bodyless",
    ],
)
def test_client_protocols(case: str, tmp_path: Path) -> None:
    """Load helper settings from JSON or TOML, validate and record them, and keep the package.

    Cases that give the same settings another way report under the name of the case they equal.
    """
    report, rendered = client_render(case, tmp_path)
    assert_output(report)
    for backend in BACKENDS:
        if backend in rendered:
            assert_generated_modules_output(
                {parts: content for parts, content in rendered[backend].items() if parts[0] != "client"}, name=backend
            )


def test_body_mapping_surfaces(tmp_path: Path) -> None:
    """Take a JSON object body as its model or the JSON object it sends, keeping the type of every other body.

    A form body, an array, a string, a mapping of strings and a union keep theirs, and so does a TypedDict body, which
    is a mapping itself.
    """
    report, rendered = client_render("body-mappings", tmp_path)
    assert_output(report)
    for backend in BACKENDS:
        if backend in rendered:
            assert_generated_modules_output(rendered[backend], name=backend)


def test_event_stream_schema_declared_helper_wins(tmp_path: Path) -> None:
    """Derive a text event helper for each 3.1 event stream except the one a declared SSE helper names."""
    report, rendered = client_render("event-streams-text-declared", tmp_path)
    assert_output(report)
    assert_generated_modules_output(rendered["pydantic_v2_BaseModel"], name="pydantic_v2_BaseModel")


def test_event_stream_schema_helper_collision(tmp_path: Path) -> None:
    """Refuse a declared helper whose name contains the text event helper derived from a 3.1 event stream."""
    report, _ = client_render("event-streams-text-collision", tmp_path)
    assert_output(report)


def test_declared_not_modified_with_configured_status(tmp_path: Path) -> None:
    """Take a declared 304 as a success once, also where the operation configures it, and type its result optional.

    A declared redirect, exact or a range, stays out of the success statuses, also beside an exact 304, and a pageable
    operation that also declares a 204 and a 304 keeps its one page response.
    """
    report, rendered = client_render("not-modified", tmp_path)
    assert_output(report)
    assert_generated_modules_output(rendered["pydantic_v2_BaseModel"], name="pydantic_v2_BaseModel")


@pytest.mark.parametrize(
    ("case", "builtin_sources"),
    [
        ("auth", True),
        ("caching", True),
        ("compression", True),
        ("empty", True),
        ("fields-both", True),
        ("media", True),
        ("ndjson", True),
        ("pagination", True),
        ("pagination-counts", True),
        ("pagination-links", True),
        ("pets-unpack", True),
        ("polling", True),
        ("retries", True),
        ("sockets", True),
        ("stream-resume", True),
        ("streams", True),
        ("uploads", True),
        ("webhooks", True),
        ("webhooks-unsigned", True),
        ("templates-missing", False),
    ],
)
def test_client_template_fallback(case: str, *, builtin_sources: bool, tmp_path: Path) -> None:
    """Render a package from copies of the builtin templates' Jinja sources, or without client overrides, unchanged.

    The copies live in the client directory of a custom template directory; a custom template directory without one
    falls back to the builtin roles. Each case reports under the name of the case it equals.
    """
    report, rendered = client_render(case, tmp_path / "render", builtin_sources=builtin_sources)
    assert_output(report)
    for backend in BACKENDS:
        if backend in rendered:
            assert_generated_modules_output(rendered[backend], name=backend)
    documents = client_documents(case, tmp_path / "documentation", builtin_sources=builtin_sources)
    write_generated_modules(tmp_path / "documents", {tuple(path.split("/")): text for path, text in documents.items()})
    assert_exact_directory_content(tmp_path / "documents", pattern="*.md", name="documents")


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("pagination-root", "pagination-documents"),
        ("references", "self-references"),
    ],
    ids=[
        "pagination-root-pagination-documents-helper-documents",
        "references-self-references-reference-spellings",
    ],
)
def test_client_helper_spellings(first: str, second: str, tmp_path: Path) -> None:
    """Generate equivalent helper settings, such as document references spelled two ways, into the same files.

    Each id names the equality it shows; the copies of the package runtime are compared with each other, not stored.
    """
    left, right = (client_tree(name, tmp_path / name) for name in (first, second))
    for tree in (left, right):
        assert_generated_modules_output(_client_files(tree), pattern="*", name="client")
    assert_exact_directory_content(left / "client" / "_runtime", pattern="*", against=right / "client" / "_runtime")


@pytest.mark.parametrize(
    "case",
    [
        "retries",
        "default-server",
        "empty",
        "auth",
        "pagination",
        "pagination-counts",
        "pagination-links",
        "polling",
        "uploads",
        "streams",
        "ndjson",
        "ndjson-split",
        "stream-resume",
        "sockets",
        "caching",
        "compression",
        "fields-both",
        "pets-unpack",
        "media",
        "templates",
        "asyncapi-market-v3",
        "asyncapi-events",
        "tools-mcp-empty",
    ],
)
def test_client_documentation(case: str, tmp_path: Path) -> None:
    """Keep metadata, explicit retry overrides, and documentation ownership visible."""
    documents = client_documents(case, tmp_path / "render")
    write_generated_modules(tmp_path / "documents", {tuple(path.split("/")): text for path, text in documents.items()})
    assert_exact_directory_content(tmp_path / "documents", pattern="*.md")


@pytest.mark.parametrize(
    "case",
    [
        "defaults",
        "auth-values",
        "auth-invalid",
        "auth-unknown",
        "values",
        "invalid-values",
        "invalid-urls",
        "invalid-shapes",
        "invalid-parameter-names",
        "body-fields",
        "body-fields-invalid",
        "body-field-names-invalid",
        "retry-values",
        "retry-invalid",
        "retry-conflicting-controls",
        "retry-unknown-field",
        "compression-values",
        "compression-invalid",
        "reserved-type-name",
    ],
)
def test_client_config(case: str, tmp_path: Path) -> None:
    """Generate a client with client option values, or refuse them."""
    assert_output(client_config_report(case, tmp_path))


@pytest.mark.parametrize(
    "options",
    [
        {
            "operations": {
                "/paths/~1pets/post": {
                    "body_arguments": "both",
                    "body_field_names": {"application/json": {1: "first", None: "second"}},
                }
            }
        },
        {"operations": {"/paths/~1pets/get": {"parameter_names": {1: "first"}}}},
        {"operations": {"/paths/~1pets/get": {"parameter_names": {None: "first"}}}},
        {"operations": {"/paths/~1pets/get": {"runtime": {1: "first", "unknown": "second"}}}},
    ],
    ids=["body-field-keys", "parameter-name-keys", "parameter-name-none-key", "runtime-keys"],
)
def test_client_config_python_keys(options: dict[str, Any], tmp_path: Path) -> None:
    """Refuse an operation setting key that only a Python mapping holds, as the malformed key of its JSON form."""
    assert_output(client_options_report(options, tmp_path))


@pytest.mark.parametrize(
    ("options", "module"),
    [
        (
            {
                "custom_file_header_path": DATA / "custom_file_header_with_docstring.txt",
                "custom_file_header_mode": "prepend",
                "enable_version_header": True,
                "use_double_quotes": True,
            },
            ("resources", "pets", "__init__.py"),
        ),
        (
            {"encoding": "latin-1", "custom_file_header": "# -*- coding: latin-1 -*-\n# Café"},
            ("resources", "pets", "__init__.py"),
        ),
        ({"formatters": ["ruff-format"]}, ("resources", "pets", "__init__.py")),
        ({"builtin_format_line_length": 100}, ("_operations.py",)),
        (
            {"formatters": ["black", "isort"], "use_double_quotes": True, "wrap_string_literal": True},
            ("_operations.py",),
        ),
        (
            {"formatters": ["ruff-check", "ruff-format"], "settings_path": SOURCE / "line-length"},
            ("_operations.py",),
        ),
        (
            {"custom_formatters": ["tests.data.python.custom_formatters.add_comment"]},
            ("_operations.py",),
        ),
        (
            {"encoding": "utf-16", "formatters": ["ruff-check", "ruff-format"]},
            ("resources", "pets", "__init__.py"),
        ),
        (
            {
                "encoding": "latin-1",
                "formatters": ["ruff-check", "ruff-format"],
                "custom_file_header": "# -*- coding: latin-1 -*-\n# Café",
            },
            ("resources", "pets", "__init__.py"),
        ),
    ],
    ids=[
        "header-quotes",
        "encoding",
        "formatters",
        "builtin-line-length",
        "black-isort",
        "ruff-line-length",
        "custom-formatter",
        "ruff-utf-16",
        "ruff-latin-1",
    ],
)
def test_client_output_options(options: dict[str, object], module: tuple[str, ...], tmp_path: Path) -> None:
    """Head, format, and encode the client files with the model output options, exactly like the models.

    The formatters and their settings lay out the plan values the templates leave on one line. Ruff reads only UTF-8,
    so the client files are formatted whatever encoding they are written in.
    """
    encoding = str(options.get("encoding", "utf-8"))
    (source := tmp_path / "pets.yaml").write_bytes((SOURCE / "pets.yaml").read_text(encoding="utf-8").encode(encoding))
    generate_client(source, tmp_path, "client", "pydantic_v2.BaseModel", model=options)
    text = (tmp_path / "client").joinpath(*module).read_bytes().decode(encoding)
    assert_output(text.replace(f"#   version:   {get_version()}", "#   version:   0.0.0"), suffix=".py")


@pytest.mark.parametrize("formatters", [None, ["ruff-check", "ruff-format"]], ids=["default", "ruff-isort-rules"])
def test_client_regenerate_unchanged(formatters: list[str] | None, tmp_path: Path) -> None:
    """Write the same client files again in a copy of a fresh generation, though its models were staged at first."""
    generated, copy = tmp_path / "generated", tmp_path / "copy"
    generated.mkdir()
    shutil.copy2(SOURCE / "pets.yaml", generated / "pets.yaml")
    (generated / "pyproject.toml").write_text('[tool.ruff.lint]\nselect = ["I", "N999"]\n', encoding="utf-8")
    model = {"formatters": formatters}
    generate_client(generated / "pets.yaml", generated, "client", "pydantic_v2.BaseModel", model=model)
    shutil.copytree(generated, copy)
    generate_client(copy / "pets.yaml", copy, "client", "pydantic_v2.BaseModel", model=model)
    changed = sorted(
        path.relative_to(copy).as_posix()
        for path in copy.rglob("*.py")
        if path.read_bytes() != (generated / path.relative_to(copy)).read_bytes()
    )
    assert_output(f"changed {changed}\n")


def test_client_api(tmp_path: Path) -> None:
    """Return the files without an output, generate twice, then rewrite an edited owned file."""
    assert_output(client_api_report(tmp_path))
