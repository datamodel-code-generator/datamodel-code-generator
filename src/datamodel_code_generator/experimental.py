"""Central registry for experimental features."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from textwrap import fill as fill
from typing import Literal

from datamodel_code_generator._message_text import extra_requirement
from datamodel_code_generator._registry_render import (
    _RegistryPage,
    _render_registry,
    _render_registry_entries_json,
    _render_registry_markdown,
    _render_registry_table,
    _render_release_notes,
)

ExperimentalFeatureKind = Literal["input-format", "formatter", "cli-option", "python-api", "behavior", "extra"]
ExperimentalFeatureFormat = Literal["table", "json", "markdown"]
_COLUMNS = ("ID", "Kind", "Target", "Since", "Tracking")
ExperimentalFeatureId = Literal[
    "behavior.asyncapi-client",
    "behavior.batch-generation-jobs",
    "behavior.naming-hint",
    "behavior.remote-reference-lock",
    "cli-option.client-tools",
    "cli-option.generate-client",
    "cli-option.generate-schema-validators",
    "cli-option.generate-server",
    "cli-option.install-skill",
    "cli-option.read-allof-sites-by-their-schema",
    "cli-option.recommend-options",
    "cli-option.schema-validator-type",
    "cli-option.search-options",
    "cli-option.untrusted-input",
    "cli-option.use-missing-sentinel",
    "cli-option.use-type-alias",
    "cli-option.use-type-alias-type",
    "cli-option.write-pyproject-config",
    "extra.httpx2",
    "input-format.asyncapi",
    "input-format.avro",
    "input-format.mcp-tools",
    "input-format.protobuf",
    "input-format.xmlschema",
    "python-api.generate-dynamic-module",
    "python-api.generate-with-metadata",
]


@dataclass(frozen=True)
class ExperimentalFeature:
    """Structured metadata for an experimental feature entry."""

    id: ExperimentalFeatureId
    kind: ExperimentalFeatureKind
    target: str
    message: str
    since_version: str
    tracking_issue: str | None = None
    note: str | None = None


EXPERIMENTAL_FEATURES: dict[ExperimentalFeatureId, ExperimentalFeature] = {
    "behavior.asyncapi-client": ExperimentalFeature(
        id="behavior.asyncapi-client",
        kind="behavior",
        target="--generate-client httpx2 with --input-file-type asyncapi, and --client-asyncapi-perspective",
        message=(
            "HTTPX2 client generation from AsyncAPI documents is experimental; the channels it opens and the generated "
            "package may change."
        ),
        since_version="0.92.0",
        note=(
            "Each channel of an AsyncAPI 2 or 3 document that a `ws` or `wss` server serves becomes an attribute of "
            "the client, `client.<channel>.connect(...)`, which opens the channel's WebSocket and sends and receives "
            "its messages through the generated models, and each server-sent event channel of an `http`, `https` or "
            "`sse` server, `client.<channel>.open(...)`, which receives its events. `--client-asyncapi-perspective` "
            "says whether the document describes the server (the default), whose sends the client receives on a "
            "WebSocket, or the client. A channel that uses "
            "a feature the client does not support is left out with a warning."
        ),
    ),
    "behavior.batch-generation-jobs": ExperimentalFeature(
        id="behavior.batch-generation-jobs",
        kind="behavior",
        target="[tool.datamodel-codegen.jobs], --job, --all-jobs",
        message=(
            "Named batch jobs are experimental; their configuration schema, batch output, and transactional/watch "
            "execution contracts may change."
        ),
        since_version="0.72.3",
        note=(
            "Define named generation jobs in [tool.datamodel-codegen.jobs] and select them with --job or "
            "--all-jobs. Each selected job has its own input and output, and the full selection is validated "
            "before generation begins."
        ),
    ),
    "behavior.naming-hint": ExperimentalFeature(
        id="behavior.naming-hint",
        kind="behavior",
        target="NamingHintWarning",
        message=(
            "The hint at --recommend-options that a command line generation shows when many class names are numbered "
            "collisions is experimental; when it is shown and its text may change."
        ),
        since_version="0.86.0",
        note=(
            "A command line generation warns with datamodel_code_generator.NamingHintWarning when at least 10 class "
            "names, and at least one in five, are numbered collisions: names the model resolver numbered because the "
            "name without the number was taken, such as Pet1 beside Pet. It is shown at most once per command and "
            "never by generate(). An explicit --naming-strategy, --model-name-map, or deprecated "
            "--parent-scoped-naming, on the command line or in pyproject.toml, --check, --diff-against, "
            "--output-format json, --disable-warnings, and the options --recommend-options refuses (--watch, "
            "--all-jobs, and more than one --job) leave it out; a filter that turns warnings into errors drops it. "
            "It never changes the generated files, the result of --check, or the exit code."
        ),
    ),
    "behavior.remote-reference-lock": ExperimentalFeature(
        id="behavior.remote-reference-lock",
        kind="behavior",
        target="datamodel-codegen.lock, --lockfile, --update-lock, and --locked",
        message=(
            "Remote reference integrity locking is experimental: the lock document schema and request-identity "
            "compatibility may evolve, but integrity mismatches remain fail-closed and credentials are never persisted."
        ),
        since_version="0.72.3",
        note=(
            "The lock stores opaque SHA-256 request-identity digests and SHA-256 body digests, never response "
            "bodies or request values directly. Each saved display origin contains only the scheme, host, and "
            "explicit port—never a path, query, or request headers."
        ),
    ),
    "extra.httpx2": ExperimentalFeature(
        id="extra.httpx2",
        kind="extra",
        target=extra_requirement("httpx2"),
        message="The HTTPX2-backed HTTP client is experimental and may change as compatibility is validated.",
        since_version="0.72.0",
        note=(
            f"`{extra_requirement('http')}` remains the stable HTTPX backend and is not deprecated; "
            f"`{extra_requirement('httpx2')}` is experimental. The default HTTP backend policy is auto: stable "
            "httpx is selected when its client module is installed, including when both pairs are installed, and "
            "experimental httpx2 is selected only when that module is absent. Use `--http-backend httpx2` or "
            "`HTTPBackend.HTTPX2` to require the experimental pair. Explicit selections and paired dependency "
            "errors do not fall back."
        ),
    ),
    "cli-option.client-tools": ExperimentalFeature(
        id="cli-option.client-tools",
        kind="cli-option",
        target=(
            "--client-tools functions and mcp (client-tools in [tool.datamodel-codegen], client_tools in generate())"
        ),
        message=(
            "The tool table of a generated client and its MCP server are experimental; its tools, their names, "
            "schemas, annotations, search, and error values may change."
        ),
        since_version="0.103.0",
        note=(
            "`--client-tools functions` adds `tools.py` to a client package of Pydantic v2 models: `Toolset(client)` "
            "and `AsyncToolset(client)` hold a tool for each operation whose arguments and success results are JSON "
            "values, named by its client method, such as `pets_get_pet`. `search(query)` ranks the tools by their "
            "names, tags, routes, descriptions, and signatures, `schema(name)` gives the JSON schemas of a tool's "
            "arguments and result from the models, and `call(name, arguments)` validates the arguments as JSON "
            "through the models, calls the client's method, and returns the JSON result, or an error value that "
            "holds no header or URL, with each credential the client placed on the call's requests replaced in the "
            "result and in an error's request ID and body. The arguments are the operation's parameters and body, "
            "never a parameter at a credential's position or the request options; `read_only=True` leaves out the "
            "tools of unsafe methods. An operation left out of the tools keeps its method, and generation warns why. "
            "Under `--untrusted-input` a tool's description leaves out the operation's summary and description, and "
            "`schema(name)` leaves out the `description`, `title`, and `examples` of every JSON schema, while the "
            "models keep theirs, and the entries of `search`, `search_tools`, and `catalog()` leave out the tags. "
            "`--client-tools mcp` also adds `mcp_server.py`, which serves the tools of the asyncio client over MCP "
            "through the low-level server of the `mcp` SDK: `server(client)` returns the server, `serve(make_client)` "
            "and `python -m <package>.mcp_server` serve it on stdin and stdout. Each tool is listed with the JSON "
            "schemas `schema(name)` gives, without the output schema where it holds a pattern Python's `re` rejects, "
            "and with read-only and idempotent annotations from its HTTP method; a "
            "refused argument or a failed call is a result marked as an error, and an unknown tool a protocol error. "
            "The server looks up no credentials, and the printed requirements gain `mcp`."
        ),
    ),
    "cli-option.generate-client": ExperimentalFeature(
        id="cli-option.generate-client",
        kind="cli-option",
        target=(
            "--generate-client httpx2 and the --client-* options (and their [tool.datamodel-codegen] keys and "
            "generate() options)"
        ),
        message=(
            "HTTPX2 client generation from the CLI is experimental; its options and generated package may change."
        ),
        since_version="0.84.0",
        note=(
            "`--generate-client httpx2` generates the models at `--output` and a client package at "
            "`--client-output`; `--client-package` and `--client-model-package` name their import paths, and the "
            "other `--client-*` options configure the package. Like model options, they can be set in "
            "`[tool.datamodel-codegen]` of `pyproject.toml`, in its profiles, and in its jobs. `--check`, "
            "`--diff-against`, `--watch`, `--output-format json`, and the `uv add` and next-step notice on stderr "
            "work as with `--generate-server`. `generate()` takes them as `generate_client` and the `client_*` "
            "options, and returns every generated file without an output. It needs Python 3.11 or later, both to "
            "run and as `--target-python-version`, `--use-missing-sentinel` for `pydantic_v2.dataclass` models, "
            "`--target-pydantic-version 2.14` with `--use-missing-sentinel`, and `--use-msgspec-tagged-unions` and "
            "`--use-msgspec-nullable-enum-alias` for `msgspec.Struct` models; one left unset takes that value, as "
            "with `--generate-server`."
        ),
    ),
    "cli-option.generate-schema-validators": ExperimentalFeature(
        id="cli-option.generate-schema-validators",
        kind="cli-option",
        target="--generate-schema-validators",
        message=(
            "Schema-derived runtime validators are experimental and may change as JSON Schema coverage is expanded."
        ),
        since_version="0.66.1",
        note=(
            "The option currently targets Pydantic v2 BaseModel output and covers selected object-level rules such as "
            "patternProperties, required-only oneOf/anyOf/not groups, and simple if/then/else required-property "
            "conditions."
        ),
    ),
    "cli-option.generate-server": ExperimentalFeature(
        id="cli-option.generate-server",
        kind="cli-option",
        target=(
            "--generate-server fastapi and the --server-* options (and their [tool.datamodel-codegen] keys and "
            "generate() options)"
        ),
        message=(
            "FastAPI server generation from the CLI is experimental; its options and generated package may change."
        ),
        since_version="0.84.0",
        note=(
            "`--generate-server fastapi` generates the models at `--output` and a server package at "
            "`--server-output`, whose `main.py` serves the application with the implementations in the `services` "
            "package beside it; generation writes each missing module of `services` once, with stubs, and never "
            "overwrites one. `--server-package` and `--server-model-package` name their import paths, and the "
            "other `--server-*` options configure the package. Like model options, they can be set in "
            "`[tool.datamodel-codegen]` of `pyproject.toml`, in its profiles, and in its jobs. `--check` compares "
            "without writing, `--diff-against` compares the files two inputs render, `--watch` regenerates after "
            "input changes, `--output-format json` uses the model generation, check, and input-diff payloads, and "
            "generation prints a `uv add` command and the next steps to stderr. `generate()` takes them as "
            "`generate_server` and the `server_*` options, and returns every generated file without an output, "
            "writing no stubs. It needs Python 3.11 or later, both to run and as `--target-python-version`, "
            "`--use-missing-sentinel` for `pydantic_v2.dataclass` models, `--target-pydantic-version 2.14` with "
            "`--use-missing-sentinel`, and `--openapi-scopes` with `api`. A setting left unset, by the options, "
            "`pyproject.toml`, `generate()`, and the preset, takes that value, and the command line prints how to "
            "set it; one set otherwise is refused."
        ),
    ),
    "cli-option.install-skill": ExperimentalFeature(
        id="cli-option.install-skill",
        kind="cli-option",
        target="--install-skill, --skill-scope, and --overwrite-skill",
        message=(
            "Bundled Agent Skill installation is experimental; supported clients, scopes, and installed skill "
            "contents may change."
        ),
        since_version="0.76.0",
        note=(
            "Use --install-skill with codex or claude-code. --skill-scope selects a project or user installation, "
            "and --overwrite-skill safely replaces an existing regular skill directory."
        ),
    ),
    "cli-option.read-allof-sites-by-their-schema": ExperimentalFeature(
        id="cli-option.read-allof-sites-by-their-schema",
        kind="cli-option",
        target="--read-allof-sites-by-their-schema",
        message=(
            "Reading an allOf by its schema is experimental; how the option reads an allOf is still being completed, "
            "so its output may change in later releases."
        ),
        since_version="0.116.0",
        note=(
            "The option types the same allOf the same way at a named schema, a property, an array item, a map value, "
            "and a union member. No dated preset sets it. The options it turns on, such as "
            "--keep-allof-member-annotations, are not experimental and can be set without it."
        ),
    ),
    "cli-option.recommend-options": ExperimentalFeature(
        id="cli-option.recommend-options",
        kind="cli-option",
        target=(
            "--recommend-options, its rule data, its candidate comparison, its JSON payload, and "
            "--generate-prompt --recommend-options with the prompt JSON field recommendation"
        ),
        message=(
            "Option recommendations are experimental; the rules, the schema signals they read, the class-name "
            "metrics, the report, and the JSON payload may change."
        ),
        since_version="0.86.0",
        note=(
            "--recommend-options reads the input schema, measures naming-relevant signals of OpenAPI, AsyncAPI, and "
            "JSON Schema documents, and prints the latest dated preset to start from with the options to add, as a "
            "command and a pyproject.toml block. Options set on the command line or in pyproject.toml are kept. "
            "When no option, key or preset sets the target Python version, it takes the lower bound of the "
            "project's requires-python (>=, ~= or == forms) and adds it to the command and the block. "
            "For schemas of up to 3000 estimated models, it also generates the candidate configurations in memory "
            "and recommends the one whose class names score best; nothing is written. With --generate-prompt, the "
            "prompt embeds the report, and its JSON output carries the recommend-options payload as recommendation."
        ),
    ),
    "cli-option.schema-validator-type": ExperimentalFeature(
        id="cli-option.schema-validator-type",
        kind="cli-option",
        target="--schema-validator-type",
        message=(
            "Schema-derived runtime validator backend selection is experimental and may change as validation "
            "backends are added."
        ),
        since_version="0.66.1",
        note=(
            "The only currently implemented backend is 'pydantic-v2', which preserves the existing generated "
            "Pydantic v2 validator behavior."
        ),
    ),
    "cli-option.search-options": ExperimentalFeature(
        id="cli-option.search-options",
        kind="cli-option",
        target="--search-options and its search-options JSON payload",
        message=(
            "The option search is experimental; how a query matches and the preset and recommender keys of its "
            "items may change."
        ),
        since_version="0.113.0",
        note=(
            "One word that starts with a dash finds only the option of that flag; one word that names an option or a "
            "config field finds that option; other words find the options whose flags, config field, category, "
            "group, help or choices hold all of them."
        ),
    ),
    "cli-option.untrusted-input": ExperimentalFeature(
        id="cli-option.untrusted-input",
        kind="cli-option",
        target="--untrusted-input",
        message=(
            "The untrusted input switch is experimental; the references and schema keywords it refuses may grow as "
            "new ways for a schema to read files or write code are found."
        ),
        since_version="0.92.0",
        note=(
            "With --untrusted-input (untrusted_input=True in generate() and in the GenerateConfig of the dynamic "
            "API), dcg reads no file or URL but the input, refuses x-python-type, x-python-import, customTypePath "
            "and customBasePath, Protocol Buffers input, --validation, patterns that need Python's backtracking regex "
            "engine (python-re; msgspec output checks the patterns it writes with Python's re, which the option does "
            "not refuse) and a schema nested more than 100 levels deep or holding more than 2,000,000 objects "
            "and arrays, and implies --no-allow-remote-refs. It does not sandbox the generated code. In the tools of "
            "a generated client (--client-tools), no tool description holds the operation's summary or description, "
            "no JSON schema its descriptions, titles, or examples, and no search or catalog entry its tags."
        ),
    ),
    "cli-option.use-missing-sentinel": ExperimentalFeature(
        id="cli-option.use-missing-sentinel",
        kind="cli-option",
        target="--use-missing-sentinel",
        message=(
            "Pydantic MISSING sentinel output is experimental because it depends on "
            "pydantic.experimental.missing_sentinel, or on pydantic.MISSING for a 2.14 target."
        ),
        since_version="0.66.1",
        note=(
            "The option requires Pydantic v2 BaseModel or dataclass output and a target Pydantic version that "
            "supports the MISSING sentinel. Server and client generation require it for Pydantic v2 dataclass output, "
            "and `--target-pydantic-version 2.14` with it."
        ),
    ),
    "cli-option.use-type-alias": ExperimentalFeature(
        id="cli-option.use-type-alias",
        kind="cli-option",
        target="--use-type-alias",
        message="Type alias output is experimental and may change as Python typing support evolves.",
        since_version="0.36.0",
        note=(
            "The option replaces root model classes with type aliases where possible. Pydantic v2 output may use "
            "TypeAliasType or Python 3.12 type statements depending on the target Python version."
        ),
    ),
    "cli-option.use-type-alias-type": ExperimentalFeature(
        id="cli-option.use-type-alias-type",
        kind="cli-option",
        target="--use-type-alias-type",
        message="Runtime TypeAliasType output is experimental and may change as Python typing support evolves.",
        since_version="0.72.1",
        note=(
            "The option implies --use-type-alias and selects TypeAliasType for Python 3.10 and 3.11. "
            "Python 3.12 and newer continue to use native type statements."
        ),
    ),
    "cli-option.write-pyproject-config": ExperimentalFeature(
        id="cli-option.write-pyproject-config",
        kind="cli-option",
        target=(
            "--write-pyproject-config, its report, and the written key of the recommend-options and pyproject-config "
            "JSON payloads"
        ),
        message=(
            "Writing the pyproject.toml table is experimental; the file it chooses, the edits it refuses, and its "
            "report may change."
        ),
        since_version="0.102.0",
        note=(
            "It writes the table --recommend-options prints into the pyproject.toml that gives the table, else into "
            "./pyproject.toml, and the table of --generate-pyproject-config into ./pyproject.toml; a missing file is "
            "created with the table alone. "
            "Only the keys to add or change are set; the file keeps its other text, line endings and byte order "
            "mark. An edit that tomllib does not read back as exactly those keys set, such as one of an inline "
            "table or dotted keys, is refused: nothing is written and the block is printed as before. HTTP headers "
            "and query parameters are never written, and URLs are written without credentials, query and fragment."
        ),
    ),
    "input-format.asyncapi": ExperimentalFeature(
        id="input-format.asyncapi",
        kind="input-format",
        target="--input-file-type asyncapi",
        message="AsyncAPI input support is experimental and may change as real-world usage is validated.",
        since_version="0.59.0",
        note="The parser focuses on message payload model generation from AsyncAPI documents.",
    ),
    "input-format.avro": ExperimentalFeature(
        id="input-format.avro",
        kind="input-format",
        target="--input-file-type avro",
        message="Apache Avro schema input support is experimental and may change as real-world usage is validated.",
        since_version="0.59.0",
        note="The parser generates Python models from Avro schemas; it does not provide Avro runtime validation.",
    ),
    "input-format.mcp-tools": ExperimentalFeature(
        id="input-format.mcp-tools",
        kind="input-format",
        target="--input-file-type mcp-tools",
        message="MCP tool schema profile input support is experimental and may change as MCP schemas evolve.",
        since_version="0.60.0",
        note=(
            "The input is converted from MCP tool inputSchema/outputSchema entries into JSON Schema definitions before "
            "model generation."
        ),
    ),
    "input-format.protobuf": ExperimentalFeature(
        id="input-format.protobuf",
        kind="input-format",
        target="--input-file-type protobuf",
        message="Protocol Buffers input support is experimental and may change as real-world usage is validated.",
        since_version="0.59.0",
        note=(
            "The parser generates Python models from .proto schemas; it does not provide protobuf runtime validation "
            "or gRPC code generation."
        ),
    ),
    "input-format.xmlschema": ExperimentalFeature(
        id="input-format.xmlschema",
        kind="input-format",
        target="--input-file-type xmlschema",
        message="XML Schema input support is experimental and may change as real-world usage is validated.",
        since_version="0.59.0",
        note="The parser focuses on model generation from XSD documents, not full XML instance validation.",
    ),
    "python-api.generate-dynamic-module": ExperimentalFeature(
        id="python-api.generate-dynamic-module",
        kind="python-api",
        target="generate_dynamic_module(), DynamicModule, and register_module=True",
        message=(
            "Dynamic module generation is experimental; its parameters, the DynamicModule attributes, the schema "
            "locations it keys classes by, and the module registration rules may change."
        ),
        since_version="0.92.0",
        note=(
            "generate_dynamic_module() generates the classes like generate_dynamic_models() and also returns the "
            "class of the document itself, if it has one (None for an OpenAPI document or with skip_root_model), and "
            "the class of each schema location that becomes a class (a location written as a type alias or merged "
            "into another class has no entry). With register_module=True, it "
            "keeps the module of the classes registered in sys.modules, so that the classes and their instances "
            "pickle. generate_dynamic_models() is not experimental."
        ),
    ),
    "python-api.generate-with-metadata": ExperimentalFeature(
        id="python-api.generate-with-metadata",
        kind="python-api",
        target="generate_with_metadata() and GeneratedCode",
        message="generate_with_metadata() is experimental; its parameters and the GeneratedCode attributes may change.",
        since_version="0.110.0",
        note=(
            "generate_with_metadata() returns the code generate() returns without an output, with the model metadata "
            "of the same run, the metadata entry of the document itself and the entry of each schema location, chosen "
            "by the rule of generate_dynamic_module(). A root written as a type alias is reported, so its class_name "
            "may name an alias rather than a class. It refuses output, emit_model_metadata, generate_server and "
            "generate_client."
        ),
    ),
}


def iter_experimental_features() -> tuple[ExperimentalFeature, ...]:
    """Return all experimental features in stable display order."""
    return tuple(sorted(EXPERIMENTAL_FEATURES.values(), key=lambda item: (item.kind, item.target)))


def experimental_feature_as_dict(feature: ExperimentalFeature) -> dict[str, str | None]:
    """Serialize an experimental feature entry to primitive values."""
    return asdict(feature)


def render_experimental_features_json() -> str:
    """Render all experimental features as JSON."""
    return _render_registry_entries_json(iter_experimental_features())


def _cells(feature: ExperimentalFeature) -> list[str]:
    """Return the summary table cells of an experimental feature."""
    return [feature.id, feature.kind, feature.target, feature.since_version, feature.tracking_issue or "-"]


def _details(feature: ExperimentalFeature) -> list[tuple[str, str | None]]:
    """Return the detail bullets of an experimental feature."""
    return [
        ("Kind", feature.kind),
        ("Target", f"`{feature.target}`"),
        ("Since", feature.since_version),
        ("Tracking", feature.tracking_issue or None),
    ]


_PAGE = _RegistryPage(
    title="Experimental Features",
    script="build_experimental_docs.py",
    intro="This page lists features that are available but still experimental.",
    columns=_COLUMNS,
    cells=_cells,
    details=_details,
    table_notes=True,
)


def render_experimental_features_table() -> str:
    """Render all experimental features as a plain text table with readable notes."""
    return _render_registry_table(iter_experimental_features(), _PAGE)


def render_experimental_features_markdown(*, include_header: bool = True) -> str:
    """Render all experimental features as Markdown."""
    return _render_registry_markdown(iter_experimental_features(), _PAGE, include_header=include_header)


def render_experimental_features(format_: ExperimentalFeatureFormat) -> str:
    """Render experimental features in the requested format."""
    return _render_registry(iter_experimental_features(), _PAGE, format_)


def _release_note_line(feature: ExperimentalFeature) -> str:
    """Return the release-note line of an experimental feature in the release that introduces it."""
    return f"`{feature.target}` is experimental. {feature.message}"


def render_release_note_experimental_features(version: str) -> str:
    """Render release-note text for experimental features introduced in a version."""
    return _render_release_notes((
        (
            "Experimental Features",
            (_release_note_line(item) for item in iter_experimental_features() if item.since_version == version),
        ),
    ))
