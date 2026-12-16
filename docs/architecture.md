# Architecture

`datamodel-code-generator` is organized around one central idea: many input formats are normalized into a shared
generation graph, then rendered through output-model-specific backends.

This page is partly generated from source code. The generated inventory is intentionally small so the narrative can stay
hand-written while release-time details such as parser routes and output backends stay synchronized.

## Generation Pipeline

```mermaid
flowchart TD
    subgraph entry["Entry points"]
        direction TB
        cli["CLI\n__main__.py"]
        api["Python API\ngenerate()"]
    end

    subgraph setup["Configuration and input handling"]
        direction TB
        config["GenerateConfig\nParserConfig"]
        normalize["Input normalization\ninfer / fetch / convert"]
    end

    subgraph parsing["Parsing"]
        direction TB
        parser["Parser.parse()"]
        raw["parse_raw()\nformat-specific parser"]
        model_graph["Generation graph\nDataModel / DataType / Reference"]
    end

    subgraph rendering["Rendering"]
        direction TB
        render["Templates\nmodel/template"]
        format["CodeFormatter"]
        output["Python files\nstdout / return value"]
    end

    cli --> api --> config --> normalize --> parser
    parser --> raw --> model_graph
    parser --> model_graph
    model_graph --> render --> format --> output
```

The CLI builds a `Config` from command-line arguments, `pyproject.toml`, and presets. It then calls the same
`generate()` API that library users can call directly. `generate()` selects the parser, runs it, and either returns code
or writes files. [Model Processing Passes](#model-processing-passes) lists the passes inside `Parser.parse()`.

## Entry Points

The executable entry point is defined in `pyproject.toml`:

```toml
datamodel-codegen = "datamodel_code_generator.__main__:main"
```

`src/datamodel_code_generator/__main__.py` owns CLI-only behavior:

- fast paths for `--version`, `--help`, prompt helpers, and JSON Schema output
- argument parsing and shell completion
- `pyproject.toml` profile loading and inheritance
- `--check` diff generation
- `--watch` regeneration
- structured JSON command output
- `--input-model` loading before normal generation

`src/datamodel_code_generator/__init__.py` owns the public generation API:

- `generate()`
- input type inference
- raw JSON/YAML/CSV/Dict conversion through genson
- MCP tool schema conversion
- parser construction
- generated headers and output file writing
- optional model metadata emission

## Parser Model

Each parser turns its input into `DataModel` objects. The parser-specific part is `parse_raw()`. The shared part is
`Parser.parse()`, which handles sorting, module layout, imports, rendering, exports, formatting, and optional metadata.

```mermaid
flowchart TD
    parse["Parser.parse()"]
    raw["parse_raw()\nimplemented by subclasses"]
    sort["sort_data_models()"]
    modules["_build_module_structure()"]
    process["_process_single_module()"]
    render["_generate_module_output()"]
    metadata["_build_model_metadata()"]
    result["str or module map"]

    parse --> raw --> sort --> modules --> process --> render --> metadata --> result
```

JSON Schema is the main reusable parser surface. OpenAPI and AsyncAPI extend it. Avro, XML Schema, Protocol Buffers,
raw data, and MCP tools convert to a JSON Schema-shaped document before using the same model-building machinery.
GraphQL is the main parser that builds models directly from its own schema API.

Ordering and module splitting use small graph helpers. `_scc.py` finds strongly connected components with an
iterative Tarjan traversal so large graphs do not hit Python recursion limits. `_graph.py` provides stable
topological ordering, the stack walk over what some starts reach (`reach`) and the nodes that reach some seeds (`reaching`). Together they keep `sort_data_models()` deterministic and let `_build_module_structure()` move
circular module SCCs into `_internal.py` forwarder modules when imports would otherwise cycle. `_mro.py` gives the
C3 order of classes and their bases over any item, also without recursion. The passes that read
cycles or an order among models (module dependencies, class body order, circular root models, keep model order, alias
cycles, nested model default factories, the structs below tagged bases, alias loops, msgspec alias recursion) each take a snapshot of one reference graph, `_reference_graph.py`:
the models by model key and the edges between them by kind, which answers their components, orders and loops. The
references between models come from the generation store (`GenerationIndex.reference_graph`). The edges between
groups of models, such as the modules of a quotient and the import cycles that the `_internal` merges check, are a
`GroupGraph`, which answers their components and orders the same way. The
predicates that models answer on demand by walking base classes, root types or mapping defaults (inherited fields,
ancestors, cyclic ancestry, the C3 order of bases, msgspec struct tags, pydantic protected namespaces, preservable root
constraints, recursive dataclass mapping defaults) take a snapshot of the models they reach when asked and answer from
it, each model once. Every walk over base classes takes its snapshot through one walk, `model/base.py:_base_walk`
(snapshot `bases`; a walk that follows only some bases names them, as msgspec its Struct bases), and reads its order
from it: bases first (`_walk_bases_first`, the walk of `DataModel.iter_all_fields`), the stack walk
(`ReferenceGraph.preorder`, msgspec's `listed` and `graph` struct option chains), the ancestors, the components or the
C3 order; the fields of the live models a uniqueItems set by value reads take the same snapshot and are read nearest
first (`ReferenceGraph.level_order`, row `legacy-unique-sets-level-order`). Hashability
(`model/_decisions/hashability.py`) reads the chain of each set item model, of each root model a dict key names, and of
each msgspec struct the items of a uniqueItems array name, from such a snapshot over base classes.

## Generated Inventory

<!-- BEGIN AUTO-GENERATED ARCHITECTURE INVENTORY -->
!!! note "Generated inventory"
    This section is generated by `scripts/build_architecture_docs.py` from the current source tree.
    Edit the surrounding prose by hand, then run the script before release.

### Parser Inheritance

```mermaid
classDiagram
    AvroConvertingParser <|-- AsyncAPIParser
    AvroConvertingParser <|-- AvroParser
    JsonSchemaParser <|-- AvroConvertingParser
    JsonSchemaParser <|-- OpenAPIParser
    JsonSchemaParser <|-- ProtobufParser
    JsonSchemaParser <|-- XMLSchemaParser
    OpenAPIParser <|-- ApiOpenAPIParser
    OpenAPIParser <|-- AsyncAPIParser
    Parser <|-- GraphQLParser
    Parser <|-- JsonSchemaParser
```

### Input Routes

| Input file type | Parser route | Notes |
| --- | --- | --- |
| `auto` | `pre-parser inference` | Resolved before parser selection by content inference. |
| `openapi` | `OpenAPIParser` | Routed directly by `_build_parser()`. |
| `asyncapi` | `AsyncAPIParser` | Routed directly by `_build_parser()`. |
| `jsonschema` | `JsonSchemaParser` | Routed directly by `_build_parser()`. |
| `mcp-tools` | `JsonSchemaParser after conversion` | MCP tool input/output schemas are hoisted into JSON Schema definitions first. |
| `xmlschema` | `XMLSchemaParser` | Routed directly by `_build_parser()`. |
| `protobuf` | `ProtobufParser` | Routed directly by `_build_parser()`. |
| `avro` | `AvroParser` | Routed directly by `_build_parser()`. |
| `json` | `JsonSchemaParser after conversion` | Sample data is converted to JSON Schema with genson first. |
| `yaml` | `JsonSchemaParser after conversion` | Sample data is converted to JSON Schema with genson first. |
| `dict` | `JsonSchemaParser after conversion` | In-memory mapping is converted to JSON Schema with genson first. |
| `csv` | `JsonSchemaParser after conversion` | The header and first data row are converted to JSON Schema with genson first. |
| `graphql` | `GraphQLParser` | Routed directly by `_build_parser()`. |

### Output Backends

| Output model type | Data model | Root model | Field model | Type manager |
| --- | --- | --- | --- | --- |
| `pydantic_v2.BaseModel` | `model.pydantic_v2.base_model.BaseModel` | `model.pydantic_v2.root_model.RootModel` | `model.pydantic_v2.base_model.DataModelField` | `model.pydantic_v2.types.DataTypeManager` |
| `pydantic_v2.dataclass` | `model.pydantic_v2.dataclass.DataClass` | `model.type_alias.TypeAliasTypeBackport` | `model.pydantic_v2.dataclass.DataModelField` | `model.pydantic_v2.types.DataTypeManager` |
| `dataclasses.dataclass` | `model.dataclass.DataClass` | `model.type_alias.TypeAlias` | `model.dataclass.DataModelField` | `model.dataclass.DataTypeManager` |
| `typing.TypedDict` | `model.typed_dict.TypedDict` | `model.type_alias.TypeAlias` | `model.typed_dict.DataModelFieldBackport` | `model.types.DataTypeManager` |
| `msgspec.Struct` | `model.msgspec.Struct` | `model.type_alias.TypeAlias` | `model.msgspec.DataModelField` | `model.msgspec.DataTypeManager` |

### Configuration Surface

| Config model | Field count | Purpose |
| --- | ---: | --- |
| `BaseGenerateConfig` | 299 | Shared generation options. |
| `GenerateConfig` | 314 | Public `generate()` configuration. |
| `ParserConfig` | 250 | Base parser dependency injection and parser options. |
| `JSONSchemaParserConfig` | 252 | JSON Schema parser options. |
| `OpenAPIParserConfig` | 264 | OpenAPI-specific parser options. |
| `AsyncAPIParserConfig` | 267 | AsyncAPI-specific parser options. |
| `XMLSchemaParserConfig` | 253 | XML Schema-specific parser options. |
| `ProtobufParserConfig` | 253 | Protocol Buffers-specific parser options. |
| `AvroParserConfig` | 252 | Avro-specific parser options. |
| `GraphQLParserConfig` | 253 | GraphQL-specific parser options. |

### Formatter Names

| Formatter | Default when unspecified |
| --- | --- |
| `builtin` | no |
| `black` | yes |
| `isort` | yes |
| `ruff-check` | no |
| `ruff-format` | no |
<!-- END AUTO-GENERATED ARCHITECTURE INVENTORY -->

## Intermediate Model Graph

The generation graph is built from a small set of core objects:

- `DataModel`: a generated class, root model, type alias, enum, scalar alias, or union alias.
- `DataModelFieldBase`: one field on a generated model, including defaults, aliases, constraints, and metadata.
- `DataType`: a Python type annotation tree, including containers, unions, literals, generated-model references, and
  imports.
- `Reference`: a schema reference path and generated Python name.
- `GenerationStore`: the parser-owned model list plus a query index over model and type dependencies.

```mermaid
classDiagram
    class Parser
    class GenerationStore
    class GenerationIndex
    class ModelResolver
    class DataModel
    class DataModelFieldBase
    class DataType
    class Reference

    Parser --> GenerationStore
    Parser --> ModelResolver
    GenerationStore --> GenerationIndex
    GenerationStore --> DataModel
    DataModel --> DataModelFieldBase
    DataModelFieldBase --> DataType
    DataModel --> Reference
    DataType --> Reference
    ModelResolver --> Reference
```

`GenerationStore` is the preferred mutation boundary for parser-side changes that affect dependency facts. Parser code
should register models and update references, fields, bases, names, and paths through store methods instead of mutating
the live objects directly. `GenerationIndex` keeps stable facts about the model list and gives later phases efficient
queries such as "which data types point at this reference?". A refresh records only the models that were appended and
the field types and base lists that store mutations changed, and rebuilds every fact only when the model list changes
otherwise or `discard_derived_facts()` drops them.

## Model Processing Passes

`Parser.parse()` runs a fixed sequence of passes between `parse_raw()` and rendering. Most of them change models,
fields and data types in place, so a fact that one pass reads may still be changed by a later pass. This section lists
the passes in execution order, says when each fact becomes final, and shows where a new decision belongs. Paths are
relative to `src/datamodel_code_generator/`; names are given as `file:function` so they can be found with `git grep`.

### Layers

| Layer | Entry point | Purpose |
| --- | --- | --- |
| L0 input loading | `parser/jsonschema.py:JsonSchemaParser.parse_raw`, `parser/openapi.py:OpenAPIParser.parse_raw` | Load sources and normalize the raw document before any schema object exists. |
| L1 parsing | `parser/jsonschema.py:JsonSchemaParser.parse_obj`, `parser/graphql.py:GraphQLParser.parse_raw` | Build `Reference`, `DataModel` and `DataType` objects and register models in the store. |
| L2 settle | segment `settle` of `parser/_passes/_tables.py:PIPELINE` | Settle yielding names, report diagnostics, sort models and base classes. |
| L3 module structure | `parser/base.py:Parser._build_module_structure` | Group models into output modules, remove duplicates, reuse across modules, merge circular imports. |
| L4 cross-module pre-pass | segment `plan` of `parser/_passes/_tables.py:PIPELINE` | Facts every module reads before any module is processed. |
| L5 per-module processing | `parser/base.py:Parser._process_single_module` | Prepare and process the models of one module; runs once per module and hands the module over to its render preparation. |
| L6 cross-module finalization | segments `cross_module`, `generic_base_class`, `decide`, `render_preparation` and `finish` of `parser/_passes/_tables.py:PIPELINE`, `parser/base.py:Parser._finalize_modules` | First point where every module has been processed: tags of tagged bases, import repairs, generic base class, decisions, constructor order and render preparation of each module, imports, final renames. |
| L7 rendering | `parser/_passes/imports.py:render_modules`, `parser/base.py:Parser._generate_module_output`, `model/base.py:DataModel.render` | Module code, templates or compiled renderers, exports. |
| L8 formatting and output | `format.py:CodeFormatter`, `_generation.py:_format_deferred_output`, `_facade.py:generate` | Format module bodies and write or return the result. |

`_generation.py:_parse_generation` may run L0–L8 again with a fresh parser (root-model collapse that stops before a
data type cycle, yielding names that class-keyed options name, untyped nullable maps, invalid dotted stdout
modules, and a run that fails after a reference held a document it had prepared as an OpenAPI object of another role,
which parses again with every role known at L0: `document_roles_to_seed`). These are retries around the whole
pipeline, not passes inside it. A run is prepared once (`_GenerationRun`: its input, its parser options and source,
`_prepare_parser_common_options`), every parser of it is built from that record (`_build_generation_parser`, with
its own copy of a mapping source and fresh template data) and every parse again of a run goes through `_parse_again`,
with the remote text cache and the base path of the parser before it and, but for the read-again of YAML 1.1-only
numbers, the documents it loaded. Which signal asks for which
parse again, what it changes in the run context or the config, when the parser before it is disposed and which
warnings it ignores are the rows of `_parse_first` (collapse, document roles), `_parse_yaml_numbers_again`,
`_parse_generation_run` (the names, untyped maps, stdout repair), `_parse_with_import_cycle_seeds` and
`_parse_generation` (the run without the class-name keys of `--model-name-map`, a whole run before the run).

**L0.** `_load_source_dict` calls `parser/_schema_documents.py:read_document`, which keeps the document as written and
reads it copy-on-write, each schema object after its children through one walk (`_read_schema_objects`, which skips
instance-data keywords and extension keys other than `x-propertyNames` through `_document_child_entries`) and by the
readings its options turn on, in this order, each taking the object as the readings before it left it: first, under
`--read-kubernetes-extensions`, the Kubernetes extensions as the keywords they stand for (`_read_kubernetes_extensions`:
`x-kubernetes-int-or-string` or the format `int-or-string` as `type: [integer, string]`,
`x-kubernetes-preserve-unknown-fields` beside `properties` as `additionalProperties: true`, and where `const` is a
keyword `x-kubernetes-group-version-kind` as the `const` and `default` of `apiVersion` and `kind`, each property so
written read by the readings after this one), so no later step reads an `x-kubernetes-*` key and the format
`int-or-string` is read before anything leaves it out; then, under `--read-format-as-annotation`, each `format` that no
`--type-mappings` entry names for the schema's type, except `binary`, left out (`_read_format_as_annotation`); then,
under `--use-single-value-enum-as-const`, one-value `enum` as `const`, except beside `nullable: true` when the value is
not null (`_single_value_enum_as_const`). `_parse_file` then calls `_prepare_schema_resources`, which
adds the document to the schema graph (`parser/_schema_graph.py`): `walk_schema_resources` finds which absolute URI
names which schema of it (the root, `$id` or draft-04 `id` resources, the implicit component resources of OpenAPI,
the schemas of the object a reference names the document's root as, `$anchor` and `$dynamicAnchor`) and returns one
frozen `DocumentResources` record (with the base URI of each resource, the plain names more than one schema
declares, every declaration in walk order and the `$anchor`s of the schemas the walk passes over: a namespace of
definitions and the subschemas it holds outside its definitions, which register nothing), which the document's
`DocumentRecord` keeps (`resources`) and from which
`ResourceRegistry.register` fills the registry dicts L1 resolves references through (a generated server's served
document reads the merged `locations` and `root_bases` once the attempt is parsed, `_target_binding.py:_registered`,
through `_openapi_generation.py:SourceLease.declared`); then `$ref`s that resolve through
an embedded `$id` are rewritten copy-on-write (`parser/_schema_documents.py:rewrite_schema_resource_refs`), and one walk of the prepared document
(`SchemaGraphBuilder.index_document`, see [Metadata Output](#metadata-output)) indexes the location of every object and
makes each `$ref` and `$dynamicRef` keyword a `ResolvedRef` (a `str` equal to the value, carrying its `RefEdge`: the
holder's location and document; copy-on-write, only at the keywords that hold schemas, never inside instance data,
examples, extensions, OAuth scopes, discriminator mappings or unknown keywords; `JsonSchemaObject` and the OpenAPI
`ReferenceObject` keep the edge through a wrap validator).
Referenced documents go through the same steps when `resolve_ref` loads them: documents enter the graph in the order
L1 asks for them, and the graph never loads one by itself. Every reference whose target is static carries an edge: a rewrite of a reference to name its target (canonicalized, lenient or normalized) keeps it
(`keep_resolved_ref`); an object a reference names is read as a schema once (`SchemaGraphBuilder.read_as_schema`), so a
`$ref` the walk read as data or names there (a nested definitions container) gets one too; schemas converted from
another format are mounted with edges to the locations their targets are mounted at (an AsyncAPI payload converted from
Protocol Buffers or XML Schema under the internal container of a root the graph owns for its document,
`SchemaGraphBuilder.mount_root` and `mount_in`, so the loaded document is never written); and a reference the parser derives
gets the edge of the reference it stands for (`_derived_ref`: discriminator mappings and subtypes,
`x-python-type` names, a merged `$recursiveRef` with a fixed target, an `itemSchema` projection, an AsyncAPI Reference
Object). Only the references of the dynamic-scope rule (`parser/_schema_refs.py:dynamic_scope_target`: a `$recursiveRef`, and a plain-name
`$dynamicRef` bound in the dynamic scope or named by the first `$dynamicAnchor` of its name in the document being
parsed) stay plain strings: they resolve against the dynamic scope of the model being parsed, not their own document.
Every L1 site takes the key of a reference from its edge (`_ref_key`, `_ref_path`): the edge's spelling
resolved once, at its first consumption, in the document that holds it (`_home_context`: its location, root `$id`
and, for an OpenAPI input document or under the `api` scope, its `$self`; a schema the parser keeps in a document of its
own, an Avro schema of an AsyncAPI document, names that document as its edges' `home`) through the external mapping, the embedded
resource, the normalized spelling and `ModelResolver.resolve_ref`; a new model is named after that spelling
(`ModelResolver._add_ref_at`). A plain string has no edge and resolves in the context its caller set. A schema copied
into another (a merged `$ref` target, an inherited property) keeps its references as written: a site that asks whether
a reference is a fragment of the document parsed now reads its edge (`parser/_schema_refs.py:is_local_ref`), and only a merged `$recursiveRef`
with a fixed target is rewritten, to a `$ref` (`parser/_schema_refs.py:pin_recursive_refs`).
OpenAPI and AsyncAPI register a schema that declares a discriminator, and a component schema whose `allOf` names one,
under the key of the reference that names the schema from its own document (`_schema_key`), the key the references to
it get, whatever document is being parsed when the discriminators are collected.
A JSON object of a loaded document is validated once per parse (`SchemaGraphBuilder.schema`): the targets
`_load_ref_schema_object`, `_load_inherited_schema_object` and OpenAPI's `resolve_object` load, the response and request
body targets of `get_ref_model`, and the `if`, `then`, `else` and `not` branches `_get_conditional_schema` reads share
one object per located value and its type, which no reader writes: heki's `readonly-returns` contract of
`scripts/heki_contracts/shared_objects.toml` (`MUT202`) holds `SchemaGraphBuilder.schema`, `SchemaGraphBuilder.pointer_value`,
`prepare_schema_resources` and `ApiOpenAPIParser._site_facts` to it, deep. A write that reaches a loaded document
through a parameter or an attribute is no return heki follows: `DATAMODEL_CODE_GENERATOR_CHECK_SCHEMA_GRAPH`, which
`tests/conftest.py` sets for the test suite, compares each loaded document at the end of L1 with the fingerprint taken
when it was first prepared, and a value a document record keeps for a pointer with its tree at every ask
(`tests/checks/schema_graph.py`). The client and server bindings read the schemas of an API document by location, one
site per location (`ApiOpenAPIParser._site_facts`, see Fact Finality), which the same check reads anew at every read.
The walks that follow references from a schema (field flags, literal and null checks, inherited properties and
overrides, validation sources, `uniqueItems` rules, merged `allOf` values) visit each schema graph node once
(`SchemaNodeId`, the location of the object a reference names: `parser/_schema_refs.py:key_node`), and a `$ref` target merged with its sibling
keywords is dumped once per node and document being parsed (`parser/_schema_refs.py:ref_target_dump`).
A local reference whose model a document has not parsed yet is reserved for that document (`reserved_refs`).
`_parse_file`, `_resolve_unparsed_json_pointer` and AsyncAPI's `_resolve_asyncapi_unparsed_json_pointer` take the
targets from one worklist (`_reserved_targets`: a `ReservedTarget` with the document, the key and the node the key names
in the document's prepared tree), in key order, repeating while a round reserves more keys (`_parse_file`) or adds
models (the others), and parse each target from the prepared tree.
The `$dynamicRef` analysis
(`parser/_schema_refs.py:dynamic_anchors_used`, `dynamic_ref_edges`) and the models specialized for a dynamic scope are keyed by the schema
graph node a reference names, so references that spell one schema differently share its analysis and its specialized
model. The fallbacks of the dynamic-scope rule still read the anchors L1 has registered so far (`_build_anchor_indexes`
and `_parse_file`: the root, the definitions and each schema parsed through `_parse_raw_or_validated_obj`):
`parser/_schema_refs.py:resolve_dynamic_ref`, `resolve_recursive_ref` and `recursive_ref_target`: a `$recursiveAnchor` below `properties`
is never registered, and an OpenAPI component's `$dynamicRef` parsed before the component that declares its anchor
resolves through its edge instead (row `legacy-dynamic-anchor-parse-index`). Under
`--read-dynamic-anchors-in-document-order` the `$dynamicRef` fallback reads the first `$dynamicAnchor` of its name in
the document of the dynamic scope as loaded (`document_dynamic_anchor`, `DocumentResources.first_dynamic_anchors`).
A plain-name fragment (`#name`) left after the embedded-resource and lenient resolutions names the schema the registry
records for it against the base URI of the schema resource enclosing the reference (`parser/_schema_documents.py:plain_name_ref`,
`ResourceRegistry.plain_name_uri`): an `$anchor` or a `$dynamicAnchor` at any position of the resource; a name the
model resolver registered in the walk of the definitions (`parse_id`) keeps that answer (row `legacy-anchor-parse-index`).
An object `$ref` with sibling keywords is parsed as its target merged with them at the field that holds it (row
`ref-site` of the field table, `JsonSchemaParser._build_field_ref_site`), at each path that reaches it (row
`legacy-merged-site-per-path`); under `--use-one-model-per-ref-site` each site, the object that holds the `$ref` with
the `$dynamicAnchor` bindings of its dynamic scope, gets one model (`parser/_schema_refs.py:ref_site_reference`, a
parser-owned table like the dynamic specializations; a site with schema validators takes row `validated-ref-site`,
before `schema-validator-object`), which every copy of it a merge leaves unchanged shares, parsed from a worklist after
the model that met it, in the context it was met in (`parse_ref_sites`, drained after each `_parse_schema_obj` and
around the targets a parse reserves), so a chain of such sites nests no parse per hop. A recursion limit exceeded in a
site that another site holds, parsed in place, names the option where it would remove that nesting: without it and
unless request and response models are split (`_document_reader.py:MergedRefSiteRecursionError`, `nesting_limit`).
A plain-name `$dynamicRef` that the dynamic-scope rule leaves to its edge reserves its target as a `$ref` does
(`resolve_ref_callback`). A plain name that more than one schema of a document declares
(`DocumentResources.duplicate_names`), which JSON Schema leaves undefined, warns where a reference uses it
(`duplicate_name_location`, a `SchemaResourceRefWarning` per name), and names its first declaration in document
order under `--read-dynamic-anchors-in-document-order`.
OpenAPI parses its main document in `_parse_specification` (merging path-level parameters into shallow copies of
operations in `_process_path_items`) instead of `_parse_file`. Converted inputs (Avro, XML Schema, Protocol Buffers)
build a JSON Schema dict and call `_parse_file` without `parser/_schema_documents.py:read_document`, so document rewrites do not apply to them.

**L1.** Each place where the parser meets a schema object chooses its parse method from one table of
`parser/_schema_dispatch.py`: `_DEFINITION_TABLE` in `_parse_schema_obj` (definitions, roots, reserved targets,
AsyncAPI payloads and the `api` scope), `_FIELD_TABLE` in `parse_item` (fields, items and map values) and
`_OPENAPI_OPERATION_TABLE` in `OpenAPIParser.parse_schema` (the bodies, responses and parameters of the legacy scopes). A table
holds, in order, the steps that rewrite the site (a `$ref` with sibling keywords merged with its target,
`_merge_ref_with_schema`) and the rows whose predicates choose `parse_array`, `parse_all_of`, `parse_one_of` or
`parse_any_of` (both through `parse_combined_schema`), `parse_object`, `parse_enum`, `parse_root_type` and the other
builders; the rows of an object-kind schema (`_OBJECT_KIND_ROWS`) are shared by the definition table and the
object-kind table that `_parse_object_kind_schema` chooses from. A predicate or builder that rows of several tables share
is one module function of `parser/jsonschema.py` (`_array_applies`, `_parse_root_type_site`, ...), which
`parser/openapi.py` imports: a row holds the function itself, and a function of a concern module (`parser/_<concern>.py`)
that takes the parser first is the `--debug` tracer's wrapper in a module that imports it after `snooper_to_methods` ran.
Rows that differ only in data are one function too, bound to it without a frame of their own: the field rows
`any-of` and `one-of` are made by `_field_union_row` for their keyword, and the `one-of-any-of` rows of definitions and
operation schemas are `_parse_combined_root`, which a definition binds (`functools.partial`) to read a oneOf or anyOf
of consts as its Enum or Literal root model first. The predicate of the `all-of-beside-one-of` rows is one function
(`_all_of_beside_one_of_applies`): a definition with an allOf beside a oneOf or anyOf is that union, and an operation
schema is too unless row `legacy-operation-all-of-before-union` (without `--distribute-allof-over-unions`) keeps its
`all-of` row first. Rows call the public hooks through the parser, so overriding subclasses keep working; a
change of what a position parses is a row edit. A table also declares what its sites type (`TypedChild`: the child schemas and the models their types name): `DispatchTable.typed_children` returns the declaration of the row chosen for a site (`Row.typed`), else the table's (`DispatchTable.typed`); the field table's `python-type` and `custom-type` rows type nothing, its `constrained-item` row, and its `item-counts-alias` row (the type alias of a nested array whose item counts no field holds without --field-constraints, or of a map item of an array whose property counts no field holds, `_writes_item_counts_on_alias`), the root model of the site's schema (`TypedChild` `root`: it holds one type and no fields, so an object's properties type nothing, and its additionalProperties type the values of a dict only where `_parse_root_type_with_context` builds an object map, its rows `object-map` and `typed-nullable-map` of `_root_type_row`, whatever properties the schema holds), its other rows the model of the site's schema, and the definition table's sites what `_typed_model_children` lists. The row is chosen as `parse_item` chooses it, after the steps of the table (`title-name`, `ref-siblings`) rewrite the site and with the parent `parse_item` gets (the array of an item, the schema of a oneOf or anyOf member, the schema of an additionalProperties value where the output writes field constraints); a property reads a `$ref` merged with its siblings before the table chooses (`parse_object_fields`), so the walk passes the merged site there (`typed_children(as_parsed=...)`). A oneOf or anyOf member is the branch `parse_combined_schema` parses (`_combined_schema_members`: the member mixed with the keywords of its parent, a `$ref` member merged with its siblings), and an additionalProperties value is what `_parse_additional_properties_value` builds (`_additional_properties_value`: the root model of a value with effective constraints where the output writes them in `Annotated`, or of an array or map value whose counts no field holds (`_writes_item_counts_on_alias`), else the site `parse_item` gets), so the walk reads both from the function that decides them. The request/response split walks a key by asking them (`_rw_split.get_ref_schema_rw_model_reference_facts`), not by listing positions itself. The rows that type a site by an import type nothing there (`_types_ref_site`, `_types_all_of_site`); without `--use-x-python-import-for-every-ref` (row `legacy-rw-base-reads-imported-fields`) the walk reads an allOf base, the refs its member sites name, in a reading where no import types a site, as 0.96.0 read every key, with its facts kept apart (`_rw_split.imported_field_reading`), so a model splits for its bases as in 0.96.0 while a type names the variant only of a model that splits. `DispatchTable.choose` returns the chosen row as a `Choice` and the position's method
builds it in its own frame, so a nested schema costs no more stack frames per level than the parse methods it reaches
(`test_main_nesting_within_recursion_limit` fails when it does). A definition written as a `$ref` whose sibling keywords cannot merge into its circular target gets no model outside a definitions container (the `ref` row; `--openapi-as-definitions ref-components` counts the components of an OpenAPI specification as one, `OpenAPIParser._definition_entry_prefixes`); once every schema is parsed (`_end_schema_parsing`), the users of its reference move to the reference that `$ref` names (`_type_references_to_definitions_without_model`), so a reference to it is typed by its target, as such a `$ref` is at a field. Then a schema that an allOf base names, that got no model and that a field naming it would be typed by an import, the class `--external-ref-mapping` imports for a schema of a mapped document or the class `x-python-import` names (not a type expression in its place), is parsed into a stand-in (`_parse_base_stand_ins`): its model, parsed in its own document under the reference the base names (`parse_json_pointer`, past the `x-python-import` shortcut, and the targets that parse reserves there), in the module of the first model that names it, with the import kept by model key (`Parser._base_stand_in_imports`). Only that schema is a stand-in: the other models the parse adds are written, as a generated base gives them. A stand-in may name further such bases and definitions parsed as their `$ref` alone, so the parse and the redirect repeat until no new stand-in appears. Then the import types every other user of a stand-in, one that a reference its document does not map names, as it types a mapped `$ref`, and the parse adds nothing to the imports every module shares: a stand-in is never written, and the models the parse writes import what their types name. A stand-in never splits into read/write variants (`parser/_rw_split.py:get_separate_model_fields`, `_register_root_model_as`), takes part in no reuse (`_ReuseOptimizationContext`), name uniqueness, module dependency or import (L3, L5 `change_from_import`), and leaves its module where model-level type overrides remove models; a stand-in of `x-python-import` is never dropped as a generated root model is (L3 `delete_duplicate_models`), as the class it declares is the base whatever its schema describes. Once every module is processed, the import replaces the bases that name a stand-in (`apply_base_stand_in_imports`), so every pass before reads it as a generated base, in every module whatever their order. Then every other reference that a field naming it types by an import, a `$ref` that `--external-ref-mapping` maps and got no model or a schema with `x-python-import` (the class it imports or the type expression in its place) that is no stand-in (under `--use-x-python-import-for-every-ref`; without it, row `legacy-python-import-modelled-targets` of `_legacy_python_import_rows`, only one its document's definitions read as that class without a model, as in 0.96.0), as the allOf of it and keywords that add no field names it, has its users typed by that import (a schema with `x-python-import` that a JSON pointer or a whole-document `$ref` names keeps its model when it has fields or a root type, `_note_python_import_target`), with the imports every module shares untouched as in the stand-in parse (`_unshared_imports`), and a model that uses a mapped `$ref` whose fragment names no schema stops with an error (`_type_imported_references_without_model`); and the late hook `_generate_forced_base_models` runs. That merge, the inherited `$ref` property
merge (`parser/_inherited_schemas.py`: `resolve_inherited_parent_property`) and a property that overrides an inherited
one (`merge_properties_with_parent_constraints` through `inherited_override_schema`, unless `--allof-merge-mode none`)
stand for the intersection of their parts: the earlier merge (`parser/_intersection.py`: `concatenating_row`,
`inherited_override_row`) stays wherever it enforces what the intersection enforces, and
`parser/_intersection.py:intersect_keywords` writes the tightest bounds, the least common `multipleOf`,
the common `type` and `enum` values, the union of `required` and a `false` that a part sets where the merge does not;
nested schemas follow the same rule. Under `--intersect-combined-schema-keywords` each inline branch of an `anyOf` or
`oneOf` is the intersection of its keywords and those beside it in the same way (`JsonSchemaParser._combined_branch_row`,
its `nullable` left out of the parts); beside the other of the two, a branch keeps the branches of it whose `type` admits
one of the branch's types and is no branch where it keeps none, unless every branch is
(`JsonSchemaParser._combined_branch_outers`); and where parts meet an `enum` loses the values the merged `type` rejects. Where the document's dialect (draft 7 or earlier, OpenAPI 3.0) does not read
`$ref` siblings as parts, a sibling `enum` that the document writes does not narrow the referenced schema (the legacy
sibling enum row; an inherited property override is a part in every dialect). Null comes from the site's own `nullable`, `type` list or `null` value, else only
if every part admits it (`parser/_null_facts.py`, site `all-of-parts`). A keyword whose parts have no value in common keeps the earlier value and warns
(`warn_unsatisfiable`); `pattern`, `format`, tuple positions, combinators and allOf members are not intersected there
yet. A oneOf/anyOf of constants can become a synthetic enum
(`parser/_value_keywords.py:extract_const_enum_from_combined`). An enum class takes a value base (`IntEnum`, `StrEnum`,
`--use-subclass-enum`'s `(T, Enum)`) only when that base keeps every member value (`T(v) == v`, NaN equal to itself),
and is a plain `Enum` otherwise (`model/_decisions/enum_kind.py:decide_enum_kind`). A `const` that admits some but not
all values of the `enum` beside it leaves every enum class as written; `parse_enum` records the const for the model it
builds (`_note_const_narrowing`), the end of L1 marks every value that names that model, and L5
`type_const_narrowed_values` types those values. A Literal enum route (`_enum_value_type`), a `propertyNames` key and
a Literal root type keep only the admitted values (`_const_narrowed_enum`); a const equal to none of the values only
warns. Under `--read-const-beside-enum` and `--use-single-value-enum-as-const` each enum route reads an enum that admits
the const beside it as that const, without an enum class (`_reads_enum_as_const`); like the L0 rewrite, it keeps an enum beside `nullable: true` and
a const other than null, and a model built for the schema object itself then holds only the admitted values
(`_definition_enum`). An object map, an object without `properties` whose keys and values `patternProperties`,
`propertyNames` or `additionalProperties` type, is built by one builder at every position (`_parse_object_map`): one
dict whose value type is the union of the value types of its key classes, never a union of dicts. The dict itself admits
the null of a type array of object and null, or of `nullable: true` under `--strict-nullable` as `_get_data_type` does
for other types, so property counts stay on it, and the other types of a type array join it in a union. A `nullable`
that `parse_combined_schema` copies from an anyOf or oneOf parent into a branch is marked on the branch, and the dict of
that branch leaves it to the union. Without `--use-single-dict-for-object-maps` the builder keeps the 0.86.0 forms as
its `legacy-map-*` rows (see "Legacy rows"). Names come from `ModelResolver.add`.
Each model records the location of the schema object it is built from on its `Reference` (`_record_schema_object`).
Every use of a reference gets a new `DataType` that points to the one shared `Reference`. allOf `$ref` items become base
classes; inherited fields whose parent is not parsed yet stay as placeholders that L5 resolves. Discriminators are only
captured here (`field.extras["discriminator"]`), or inferred here from the property that tags every branch where
`parser/_union_tags.py:discriminator_inference` says so (msgspec output, and Pydantic output under
`--infer-union-discriminators`), each mapping path with the location the parser resolves it to from
the document that declares the mapping (`parser/_union_tags.py:located_mapping_paths` over the references of
`discriminator_mapping_refs`, which an OpenAPI union built from a mapping reads too); the tag passes match a variant by
that location where it is the schema of one (`parser/_tag_plan.py:located_mapping`). The union an OpenAPI `$ref` to a
discriminated schema is typed as records on each member the `$ref` of the subtype it stands for (`subtype_ref_of`),
which a site that distributes its allOf members reads right after the build. The class of a `$ref` branch that takes
the parts of its site records the reference of the schema the branch names
(`_model_keys.py:REF_BRANCH_SCHEMA_KEY`); a tag it takes from a mapping or a schema path is that schema's
(`parser/_passes/_shared.py:_base_schema_paths`). Field construction already decides
const handling: `DataModelFieldBase.__init__` calls `process_const()`, which types the const and decides its default
and nullability (`model/_decisions/literal_default.py`). Dataclass-like models (`dataclasses`, Pydantic dataclasses,
msgspec Structs) sort their fields when they are built, by `DataModel.FIELD_CONSTRUCTION_ORDER_KEY`. The key reads only
facts known then: on a Pydantic dataclass, a `None` default that `--strip-default-none` may keep counts as no default,
while a msgspec Struct counts every optional field as having one, as it never strips its defaults.
`fix_constructor_field_ordering` (`parser/_passes/constructor_order.py`), after the decision phase, decides with the output
model's assignment facts
(`DataModel._field_assignment_facts`, the row `FIELD_ASSIGNMENT_CHECKER` is a view of), which state what the template
writes, and moves fields whose default the template keeps after the fields without one. An inherited field that two
bases put after a default, which `dataclasses` rejects while creating the class, gets a keyword-only copy in the class
(`get_constructor_ordering_conflicts` of `parser/_passes/_shared.py`), whose types name their models from its module.

**L2–L4.**

| Pass (`parser/_passes/`) | Reads | Changes |
| --- | --- | --- |
| `ModelResolver.settle_yielding_names` (`reference.py`) | names that yield to `--model-name-map`, the site models of the parse | `Reference.name` of yielding models; the reuse groups plan (`ReuseGroups` of `parser/_model_shapes.py`): the yielding models and the site models yield the canonical place of a group of duplicates |
| `name_models` (`parser/_passes/naming.py`) | the names the resolver and the settle gave | the naming plan (`NamingPlan` of `parser/_naming.py`) that L3 reads for the name a model was numbered from; under the `legacy` policy it names no model |
| `sort_data_models` (`parser/_passes/settle.py`) | references through the store index | model order, models that need forward-reference updates |
| `sort_base_classes_for_mro` (`parser/_passes/settle.py`) | base classes | base order (before L3 and L5 reuse add bases) |
| L3 `_union_tags` snapshot (`parser/_passes/structure.py`) | discriminator mappings | union tags that reuse compares, taken before any merge |
| L3 `delete_duplicate_models` (`parser/_passes/structure.py`) | rendered model text (`ModelShapes.key` of `parser/_model_shapes.py`) | redirects users, edits base lists (drops root-model bases, not the stand-ins of `x-python-import`; a root model class written in place of the configured representation only from a child that has its own fields or another base, which Pydantic refuses as its subclass, while a child that keeps it is a root model class itself (`Parser._root_model_form`) whose children follow the same rule, and the configured representation from every child, row `legacy-configured-root-model-leaves-every-child`), removes models (a root model that names itself is removed from the bases of its children, which keep their other bases, and is recorded in `_self_named_root_models`, as the fields that use it keep its name) |
| L3 `replace_duplicate_name_in_module` (`parser/_passes/structure.py`) | class names, the imports stand-ins stand for (bound in each module that inherits one), the names `--model-name-map` reserves (`ModelResolver.reserved_names_in_module`) | `class_name` (not of stand-ins) |
| L3 `rename_submodules_hidden_by_classes` (`parser/_passes/structure.py`, `--rename-submodules-hidden-by-classes`) | class names of each module, module paths, the names that an earlier attempt of the run found each package to bind in its output where they disagreed with its renames (`ImportCycleSeeds.package_classes`, from the L7 `reject_class_named_like_submodule`) | the reference names, or the output files of a directory input, of the models of each submodule named like a class of its package (by those names where the run has them) and of the modules below it: the submodule takes the first free `padded` name (`Warn_`) that no class holds here or by those names; records the renames (`Parser._hidden_submodule_renames`) and the input file of each renamed output file, which the header of its module names (`Parser._renamed_module_inputs`); regroups the modules |
| L3 `reuse_model_tree_scope` (`parser/_passes/structure.py`) | rendered model text across modules, the import cycle seeds | moves canonicals to a shared module, replaces duplicates by empty subclasses or removes them; the subclass of a duplicate whose module is in an import cycle that an earlier attempt of the run found to fail (`ImportCycleSeeds.merges`) is named by every user, as the cycle merges and moves it to an `_internal` module, the others by the users of its module |
| L3 `resolve_circular_imports` (`parser/_passes/structure.py`) | module dependency graph (the references of field and base types and of the types that schema validator rules name, those of an alias written as a class for its rules included; without stand-ins), module paths, class names, the `--all-exports-scope` scope | merges cyclic modules into `_internal` modules, and with them the modules and merges of each import cycle through an `_internal` module that would fail (a module it imports below a package of the merge runs that forwarder while `_internal` is half built, unless the cycle is that package and modules below it, which runs first; a module it imports that uses a merged model imports it back; with `--all-exports-scope` the `__init__` module of a package that is no merged module imports the modules below it that have a name to export, so the cycles through it fail too), relocates models; a model whose class name an earlier model of the merge holds takes `<name>_<n>` with the smallest `n` no merged model holds (`_merged_class_names`); a stand-in moves along without taking part in the names or the re-exports; the modules of each import cycle that an earlier attempt of the run found to fail as the output is imported (`ImportCycleSeeds.merges`, from the L7 `check_import_reads`) join the merges as a failing cycle does, a cycle that holds no merge as a merge of its own |
| L4 `flatten_conflicting_base_layouts` (`parser/_passes/plans.py`, msgspec) | bases, fields, possible tags (`possible_tag_names` of `parser/_tag_plan.py`) and reuse duplicates (`find_possible_reuse_duplicates`) | copies base fields into Structs whose generated bases have conflicting layouts, sorted by the construction key (`DataModel.FIELD_CONSTRUCTION_ORDER_KEY`), and drops those bases |
| L4 `unconstrain_union_members_in_modules` (`parser/_passes/plans.py`, msgspec) | union members | field types |
| L4 `set_circular_root_model_paths` (`parser/_passes/plans.py`) | root-model reference graph | the circular root models (`RecursionFacts` by model key) that every module's collapse reads |

Module order is not dependency order: `_internal` modules of import cycles come first, then the tree-scope shared
module, then `_group_models_by_module`'s sort (longest module path first, reverse lexical).
Single-file output has one module, so "per module" then means the whole graph.

**L5**, per module, in this order:

| Step | Pass (`parser/_passes/`) | Reads | Changes |
| --- | --- | --- | --- |
| prepare | `alias_shadowed_imports` (`parser/_passes/_import_aliases.py`) | field names vs imported names | import aliases |
| prepare | `override_required_field` (`parser/_passes/_shared.py`) | inherited placeholders, base models (any module) | replaces placeholders by copies of inherited fields, required, defaults |
| prepare | `replace_unique_list_to_set` (`parser/_passes/modules.py`) | `uniqueItems` of the field's own schema but a type list's, the item types of each list (type aliases read as their values, a model as a value that hashes), defaults | list to set where `parser/_passes/_shared.py:unique_items_plan` says so (`sources="field"`: some value of its items hashes, a list default can be a set), set defaults; each set records that it is one (`_keys.py:with_unique_items_set`) and the field's list default is kept (`_unique_set_defaults`) |
| prepare | `change_from_import` (`parser/_passes/modules.py`) | references to other modules, in field and base types, in the types of schema validator rules and in backend settings (TypedDict `extra_items`); not of stand-ins, nor of the bases that name them, nor of a root that names itself, which deduplication dropped (`_self_named_root_models`) | module imports, `data_type.alias` |
| prepare | `extract_inherited_enum` (`parser/_passes/modules.py`) | models with Enum bases, their own fields included | replaces the model by a new Enum with the same `Reference`, of the class of its first Enum base (`decide_enum_kind`), without the members of the other Enums that class cannot hold (`holds_inherited_member_value`: a value `int()` refuses in an `IntEnum`, as `None` or `'bad'`; a value that is no str in a `StrEnum`) when that class is an `IntEnum` or a `StrEnum`; with the open enum base of the first when every merged Enum is open (`_merged_open_enum_base`) |
| process | `set_reference_default_value_to_field` (`parser/_passes/modules.py`) | defaults of referenced models | field defaults |
| process | `reuse_model` (`parser/_passes/modules.py`) | rendered model text and union tags of this module's models | replaces duplicates by empty subclasses (users in this module redirected) or removes them (Enums, `--collapse-reuse-models`: users in every module redirected) |
| process | `replace_merged_unique_list_to_set` (`parser/_passes/modules.py`) | the `uniqueItems` of a type list (`declares_type_list_unique_items`) and of each node that records it (UNIQUE_ITEMS: anyOf/oneOf/allOf members, items, map values, at any depth), the item types of each list, the models deduplication and reuse merged into the model (`merged_models`, recorded by `merge_duplicate` and `subclass_duplicate`) and their fields of that name, own or inherited | list to set where `unique_items_plan` says so (`sources="merged"`) and every merged model declares `uniqueItems` at the same position too, else the list deduplication compared; a list stays one in a union beside another member of its kind, an array or a map, that keeps its lists (`_beside_its_kind`: a msgspec union holds one of each); set defaults |
| process | `collapse_root_models` (`parser/_passes/modules.py`) | root models referenced from this module (any module), circular paths from L4, the module of each inner model (found by identity in the live module lists) | inlines root types, merges constraints, calls `process_const()` again, redirects references to a root model's inner model and imports it where this module does not emit it, renames (the `parent` strategy names the inner model of any module after the root it replaces, decided at the root's first holder; from then on the root is no member of its module for `change_from_import` and `import_renamed_types`), marks unused roots (not a root that a schema validator rule names); inlining a root's tree under a data type that the tree reaches would make that data type contain itself, so collapse raises `_CollapseRootModelsRecursionError` before it and `_parse_generation` parses again with every circular root model kept named (a `RecursionError` in collapse takes the same retry and is a `MODEL_GRAPH` check violation) |
| process | `replace_unhashable_unique_set_to_list` (`parser/_passes/modules.py`) | the sets `replace_unique_list_to_set` and `replace_merged_unique_list_to_set` wrote (`_keys.py:is_unique_items_set`), now with the root models collapse inlined, the class of each model their items name (`DataModel._instances_never_hash`), the field's kept list default | set to list where `parser/_passes/_shared.py:unhashable_unique_sets` says so (no value of its items hashes, or, but those of the field's own schema, it sits beside a member of its kind that holds a set this pass turned back and no other set), asked again until none is left, each on a copy of the field's type tree (collapse shares the nodes of a root type with its holders); the field's list default again where no set of its own level is left |
| process | `set_default_enum_member` (`parser/_passes/modules.py`) | defaults vs Enum members | defaults |
| process | `sort_models` (`parser/_passes/modules.py`) | `--keep-model-order` | model order |
| process | `change_field_name` (`parser/_passes/modules.py`) | field names vs type names | field names, class names of referenced types (any module) |
| process | `restore_inherited_field_names_for_unique_aliases` (`parser/_passes/modules.py`) | inherited field names | field names |
| process | `apply_discriminator_type` (`parser/_passes/modules.py`) | captured discriminators, variant models (any module); tag values from `model/_decisions/tag_value.py`, tag defaults from `model/_decisions/literal_default.py` | tag field types, required and defaults on variants, appended tag fields, msgspec struct tags (possibly deferred to a later module) |
| process | `type_const_narrowed_values` (`parser/_passes/modules.py`) | values marked at the end of L1 with the const that narrows the enum they name, the enum now named (after reuse and collapse), its members | types each value `Literal[<Enum>.<member>]` when the members equal their values and the output's Literal holds members, None for a null const; otherwise keeps the enum and warns once per schema location |
| process | `set_one_literal_on_default` (`parser/_passes/modules.py`) | required one-literal fields; decision from `model/_decisions/literal_default.py` | default, required, nullable |
| process | `refresh_field_config` (model) | field state | backend field config |
| process | `rename_fields_hiding_types` (`parser/_passes/modules.py`) | same-named fields and types of the model family | field names or type names |
| process | `remove_overridden_models` (`parser/_passes/modules.py`) | model-level `--type-overrides`, stand-ins | removes overridden models and stand-ins from the module's list (constructor ordering still runs on them) |
| process | `apply_field_type_overrides` (`parser/_passes/modules.py`) | `--type-overrides`, field names | field types of the kept models; model-level overrides edit nodes on fields in place |
| process | `type_dict_keys_by_root_types` (`parser/_passes/modules.py`) | dict keys that name a RootModel whose instances cannot be dict keys (`DataModel._keys_take_root_type` over `model/_decisions/hashability.py:dict_key_takes_root_type`: not frozen, no validators, methods or custom root template), its root type and `Field()` constraints (any module) | types the key by the root type, the constraints written into a string type; follows root models inside that type, not union members of a key; refreshes the backend config |
| finalize | `apply_base_class_type_overrides` (`parser/_passes/modules.py`) | model-level `--type-overrides` (not of the bases that name stand-ins) | base classes; edits base-class nodes in place and keeps the generated model each replaced base stood for, which constructor ordering reads |

Once every module is processed, `write_rule_aliases_as_classes` (`parser/_passes/modules.py`, `--generate-schema-validators`) writes each type
alias that holds schema validator rules and that collapse left written as the RootModel class, under its model key:
an alias has no class body for the rules, and whether collapse inlines it into all its holders is final only then.
The class imports the models of other modules that its rules name, as `change_from_import` does for a class.
Last, `apply_base_stand_in_imports` (`parser/_passes/modules.py`) replaces the bases that name a stand-in (L1) by the
import of the class it stands for, as `apply_base_class_type_overrides` replaces bases: until then the passes of every
module read the stand-in as a generated base when they walk the bases of a model of another module, whatever the
order of the modules.
Then `settle_discriminated_unions` (`parser/_passes/modules.py`, Pydantic models and dataclasses) writes no
`discriminator=` for the union of a lone `$ref` variant that no tag reaches: `apply_discriminator_type` writes the
tags of the variants a union lists, not of one it names alone, and a union of any module may still tag that variant, so
a variant without a tag is final only once every module is processed. It writes none either for a lone variant that is
no model (a scalar, `Any` or None, as `--collapse-root-models` leaves a scalar alias in its holder, or as an inline
schema is), which Pydantic rejects as a variant, nor for a union that takes a root model, or a type alias, with a
default as a variant (`--force-optional` gives a root one), as Pydantic reads the root as a `default` schema, which no
tagged union holds; the default is what the root writes (`Field(None, ...)`, the assignment after its annotation, a
default factory), not what its facts hold. A type alias that holds the default of its schema writes it only once
`set_validate_default_on_fields` adds `validate_default=True` to the `Field()` call, so the check reads the facts that
pass reads (`validates_structured_default`: required state, default, type); under `--use-annotated` the call holds no
default, so the alias writes none. Then it writes none for a union two of whose choices hold one tag in the tag
fields that were written (`dropped-shared-tag`), which Pydantic refuses at import (`Value ... mapped to multiple
choices`): a choice is a model the union lists, or a root model or type alias with every variant its root reaches,
and its tags are the `Literal` values of the tag field its class has (`_class_tag_field`). One
model that two choices hold, a root model or type alias of a model beside that model, is no clash: a type alias
written as a plain alias is the model itself, and Pydantic builds that union. The check before the writes
(`site_validity`) compares the tags by the names it reads the variants by, which are not always those the classes end
up with (`legacy-inherited-enum-by-default-name`, `legacy-root-most-first`); the tag fields stay as L5 wrote them.
Last, it writes none for a union a nested choice of which (a `oneOf`, a root model or a type alias the union lists)
gives it a variant without the tag in the field its class has (`dropped-nested-untagged`; `_variant_carries_tag`,
row `collected`): L5 writes the tag of such a variant into the tag field it reads it from, the root-most one
(`legacy-root-most-first`), so where a nearer ancestor declares an optional tag again, the class has that field
optional, and Pydantic refuses the union at import (`needs field ... to be of type Literal`, #6875). The field the
class has is the one Pydantic collects (`_class_tag_field`, `DataModel.effective_fields`): its own, else that of its
first base that has one, which is not the nearest in the C3 order where two bases share an ancestor that declares it
and the later base declares it again (#6905). The variant classes stay as L5 wrote them, so only the module of the
union changes.
The union that `--collapse-root-models` inlines as the items of a list takes its `discriminator=` when the module of
the list is processed, before every tag is written, by the Python name the property takes in any class
(`legacy-collapse-python-name-mode`), and before the site of its root model writes the name the variants share (a
property named like its Enum is renamed in its variants, #6874) or drops the discriminator (#6892). So the pass asks
its choices too, by the tag field its type names, for a root with a default and for a shared tag (`_settle_choices`,
the one function both kinds of union ask), and then whether every choice carries that tag in the field its class has
(`_variant_carries_tag`, row `collected`): where one does not, Pydantic refuses it at import, and the union takes the
decision of its site, the name the site writes where it writes one Pydantic can build (`settle_site`), else none. The
type records that site (`parser/_passes/_keys.py:inlined_site`), which every copy of it keeps. A union whose choices
carry the tag keeps it, also where its site writes none: a variant can carry, from a base another union tagged, a tag
the site does not read.

**L6**, after the module loop:

| Pass (`parser/_passes/`) | Changes |
| --- | --- |
| `tag_fields_of_tagged_bases` (`parser/_passes/cross_module.py`, msgspec; decided by `iter_struct_tag_decisions` of `parser/_tag_plan.py`) | tags structs that inherit a tagged base (the tag field becomes a ClassVar) or opts them out, and opts out the structs whose tag field a base keeps as a field (their tag field is a typed field again) |
| `flatten_narrowed_inherited_fields` (`parser/_passes/cross_module.py`, TypedDict; decided by `model/typed_dict.py:TypedDict._declares_inherited_fields`) | a TypedDict whose key declares a key of a generated base with another type, requiredness or `ReadOnly`, which a type checker holds a subclass to, declares every key of its bases and takes its configured base classes instead (`flatten_base_layouts`), bases first, importing the models of other modules that the copied keys name; one that a base the generator does not write (a stand-in, a type override, another configured class) reaches keeps its bases. A functional TypedDict, which writes no base, declares the keys of its generated bases the same way |
| `write_enum_member_tags_as_values` (`parser/_passes/cross_module.py`, msgspec) | types the tag field of a variant by the values of its enum members, as msgspec's `Literal` holds no member, once the structs are tagged |
| `import_removed_reuse_canonicals` (`parser/_passes/cross_module.py`) | imports of models that a later module's reuse removed |
| `import_renamed_types` (`parser/_passes/cross_module.py`) | imports of types that a later module renamed |
| `import_enum_member_literal_classes` (`parser/_passes/cross_module.py`) | imports for enum member literals |
| `apply_generic_base_class` (`parser/_passes/cross_module.py`) | inserts the generated base model and rewrites base classes; the module an earlier attempt of the run seeded where an import of the class failed (`ImportCycleSeeds.base_class_module`) holds it |
| decision phase: the decisions of `Parser._DECISION_PASSES` (`omit_held_null` behind `--omit-redundant-reference-null`, `omit_untaken_union_constraints` behind `--field-constraints`, `omit_incomplete_model_defaults` behind `--omit-incomplete-model-defaults`) | the facts each declares, read from `FinalFacts` ([Decision Phase](#decision-phase)) |

Render preparation, for the models each module had at the end of L5:

| Pass (`parser/_passes/render_prep.py` and the modules it names) | Runs | Reads | Changes |
| --- | --- | --- | --- |
| `assign_module_forward_reference_fields` | module by module | `--use-annotated` with deferred annotations | assignment form, may reorder fields |
| `fix_constructor_field_ordering` | over every model, each after the models it inherits from | required and default state, assignment form, inherited fields (a base a model-level override replaced as the generated model it stood for), rendered nullability (`types.py:DataType.admits_none`), field types after overrides | field order, constructor adjustments, keyword-only copies of inherited fields and the imports of their types |
| `unbind_fields` (model) | module by module | hidden type names | field binding |
| `update_type_aliases` | module by module | model order, forward references, fields a statement evaluates as it runs (functional TypedDict) | quotes forward references in place (`data_type.alias`), also with deferred annotations in the fields a statement evaluates as it runs, which a functional TypedDict takes from its bases too; a later `type` statement only where the runtime evaluates its name as the model is defined (no deferred annotations, a typed extra before Python 3.14, a functional TypedDict); union operator along one `.parent` chain; schema validator rules get quoted copies of the types that name the model or a later one |
| `set_validate_default_on_fields` | module by module | live models, defaults | deserialized defaults, default validation |
| `warn_required_assignments_after_defaults` | module by module | field order | warnings |

Then, over every model:

| Pass (`parser/_passes/render_prep.py` and the modules it names, `parser/_passes/imports.py`) | Changes |
| --- | --- |
| `fix_tag_opt_out_field_ordering` (msgspec) | keyword-only order of the structs that opted out of a tag, and of those inheriting from them |
| `_finalize_modules`: `prepare_type_alias_fields`, `finalize_type_alias_users` (backend) | type-alias field form, backend config |
| `mark_set_item_models_hashable` | identity hash for set item models that keep no builtin hash (`model/_decisions/hashability.py`), the models of the value of a type alias a set names included |
| `_finalize_structured_imports` | imports |
| `decide_nested_model_default_factories`, `freeze_field_render_plans` | the nested models' default factories (row `legacy.L-NF`), one frozen render plan per field of the built-in output models (B2) |
| model imports snapshot, unused-model removal | imports, module model lists |
| `remove_unused`, `resolve_module_import_conflicts` (backend), `bind_module_field_names` (where a class takes a name its module imports; elsewhere `render_module_models` binds at L7) | module imports, field binding |
| `change_imported_model_name` | renames models that collide with imports (the last class-name change) |
| `model._name_final_classes` (model hook) | renders TypedDict `extra_items` again from the data type it was built from, so that it names the final class, and a class of another module through its import |
| `_check_model_inheritance`, `reject_alias_cycles_without_schema` (output that Pydantic builds or msgspec decodes), `reject_lone_surrogates_pydantic_reads` (output that Pydantic builds), warnings, `_set_nested_model_default_factory_metadata` | errors, warnings, publishes the nested-factory decision for the models that render without frozen plans |

Three L6 passes repair results built from facts that changed afterwards: `import_removed_reuse_canonicals`
and `import_renamed_types` (reuse and renames in a later module, including the `parent` collapse rename) and
`fix_tag_opt_out_field_ordering` (constructor ordering counts an opted-out struct's own field named like the tag at
the place of the base's tag class variable).

Constructor ordering and render preparation run once, after the decision phase, for every model: ordering reads the
facts every module and decision left, and the assignment form of every module, and orders each model after the models
it inherits from, so a model's constructor no longer depends on whether the module of its base is processed before or
after its own (since 0.87.0). Code that overrides `_process_single_module` and runs after
`super()` sees the module before its constructor order and render preparation; the generic base class, the decision
phase and that render preparation run in the pipeline before `_finalize_modules`, so an override of
`_finalize_modules` that does not call `super()` no longer skips them, and a direct call of `_finalize_modules` no
longer applies the generic base class.

**Module imports.** The passes from L1 to L7 write the imports of a module (`ModuleContext.imports`) and the imports
all modules share (`Parser.imports`) only through `parser/_imports_plan.py:ModuleImportLedger`, which applies each write to
the live `Imports` at once and keeps it as an entry with its producer: the pass (`ImportPass`), and the model and
field it wrote for. The live `Imports` is the replay of its entries (`replay`). A module writes what
`ModuleImportLedger.rendered` leaves of it: the shared imports of the class an `--external-ref-mapping` `$ref` or an
`x-python-import` names keep their names in every module, but only a module whose model names the class writes the
import, from the imports of that model (`_NAME_KEEPING_PASSES`, #6787). `imports.py` reads every import the
same way: by its module and name (`_import_key`, the key every alias map uses), a stored `X as Y` split into the name and
the alias kept apart (`_stored_import`), the module `--import-overrides` moves a name to (`_override_module`, never a
`__future__` name), whether an `Imports` holds an import or drops every count of it (`_holds`, `_remove_all`),
the names an import block binds (`_iter_import_bindings`), and the alias `<name>_aliased` an import takes where a name
of its module hides it (`_aliased_name`, each caller numbering it by its released row, `legacy.alias-order`) with the
import that binds the identity under it (`_aliased_as`). How a module imports a model of another module and writes
the expression that names it is `parser/_passes/_import_binding.py`: the rule (`reference_import_target`, under an
`ImportPathRow`; a model is imported from its module, not through the module its package imports, where the module is
named like an import every module shares, such as an `--additional-imports` name, since the package binds that name
too; the import then takes an alias where a shared import binds the model's name as well), the import it adds into
the module a pass imports into (`register_reference_import`, `ModuleImportTarget`, which takes the names the shared
imports bind when a pass first asks for them: `shared_import_bindings`, the `__future__` ones apart,
`shared_future_bindings`; a pass that names a class or an import of a module anew keeps its resolver off them,
`keep_off_shared_bindings`), the import of the generated base class, by the same rule (`generic_base_class_import`),
and the writes through the generation store
(`set_reference_expression`, `import_references`), and the re-import of what a module
imported under a stale import (`reimport_module_references`: drop it, release the names it leaves, write the expression again,
under a `ReimportRow` named after the pass: collapsed holders, renamed types, removed reuse duplicates); the
relative import text it writes, which the forwarders of `parser/base.py` write too, is `_module_paths.py` (`relative`,
`join_module`, `exact_import`, `is_ancestor_package_reference`, `absolute`). The aliases imports take where a field name of the module hides the names they bind
are `parser/_passes/_import_aliases.py` (`alias_shadowed_imports`), which writes them into every type, runtime
expression, additional import and base class that carries the import. Where two imports of a module's bases and field
types bind one name (two configured bases named `Base`, two type overrides of one class name),
`apply_decided_import_aliases` first gives the second `<name>_aliased`, once the type overrides and base stand-ins are
written (the base class of the backend keeps its name; imports its `ONE_CLASS_IMPORTS` joins count as one
class), and writes it with the other aliases.
The import block that `_generate_module_output` writes is `ModuleImportLedger.rendered`: a copy of the live `Imports` minus what the entries
wrote of their models' unrendered imports (`DataModel._unrendered_imports`), counted as the difference between the
replay of the entries and their replay without those imports, so the module lines keep their order and imports
written outside the ledger stay. The named row `legacy.enum-member-import-bindings` uses it: an Enum's `imports` keep
the imports of its member declarations (pydantic's `Field` for described members), so the module binds their names
for class names and reuse keys as in 0.86.0, while the import block leaves them out. The output model's `resolve_module_import_conflicts` gets the live
`Imports`; `ModuleImportLedger.external` records what it changed. heki's `imports-through-the-ledger` contract reports
a call of a method that changes an `Imports` outside the ledger, the `imports` module and the writers it names
(`scripts/heki_contracts/import_ledger.toml`): this hook, and the builders of the re-exports of a package
`__init__` module and of a forwarder module's imports, which write them at once. `DATAMODEL_CODE_GENERATOR_CHECK_MODULE_IMPORTS`
compares each module's imports with the replay of their entries when the import text is written, so a write that
bypasses the ledger in a form heki does not see (an entry or attribute of an `Imports` changed in place, a call on a
value heki cannot tie to a class) fails the check, which the test suite turns on. The names the module's `ModelResolver` gives its
imports are asked for through the ledger too (`NameLog`). After the last rename, `tests/checks/module_imports.py` plans
the models each module names from the final names (`NameTable`): `ModuleImportPlan` holds the imports of other modules'
models, named by `allocate_bindings` in the order the module asked for them (row `legacy.alias-order`), and what the
module writes for each model. Nothing is written from the plan yet; under the same check, the module must write what
the plan writes and its imports must bind every planned import.

**L7.** `_generate_module_output` builds the import block, calls the backend's `render_module_code`, renders each
model and formats the body. It first refuses each relative import block it writes (the module's, the
`--all-exports-scope` exports and a forwarder's, `parser/_passes/imports.py:reject_unimportable_imports`) that names a
module by a part that is a keyword (a directory or file named `class`) or, under `--treat-dot-as-module`, not an
identifier (`1.0` is the packages `_1` and `0`), which the output would write as a syntax error. It reads the final blocks, so an import a pass dropped (a collapsed root model) is not refused, and it
leaves the layout of the modules as released. Each such block is kept (`Parser._record_written_imports`), and
`parser/_passes/imports.py:check_import_reads` runs the import of every module of a modular output as Python does
(`parser/_passes/_import_edges.py:failing_import_reads`): the blocks in the order the formatters write them and the
names the definitions read of the modules they import as they run (Pydantic builds a class as it is defined, so its
annotations count even where the module defers them; with custom templates only the import lines count). A name read of
a module that still runs fails; the run then sets `Parser.import_cycle_seeds_to_apply`, and the generation parses again
with those seeds (`ParserRunContext.import_cycle_seeds`, `_generation.py:_parse_with_import_cycle_seeds`): where the failure
runs an import of the generic base class, they move the class once, at L6, to the first module that takes it and runs no
other module that takes or imports it; otherwise they merge the modules of that import cycle at L3. The seeds only grow; the last parse is kept only where every module of its output
imports, else the first, so an output whose modules all import is parsed once and a layout changes only where that
makes it import. Before the first module it refuses a package whose `__init__.py` binds a class named like a module or package below it
(`parser/_passes/imports.py:reject_class_named_like_submodule`): loading `pkg.Warn` binds `Warn` over the class of `pkg/__init__.py`,
or over the class it re-exports as the forwarder of an import cycle merge. It reads the final class names and import plans, and passes the package
whose `__init__.py` loads the module while its imports run, before its classes are defined or re-exported (`init_load_edges`: the
`--all-exports-scope` re-exports and the imports of the forwarders included, a forwarder read with the re-exports it does not write as
from 0.90.0 on, row `legacy-forwarder-export-loads`; an import of a package above it loads nothing, as that package has started
first). The modules that run after such an `__init__.py`, a forwarder's included, import the models of the module from it
(`submodules_hidden_by_packages`, which reads which modules run first by the imports a forwarder writes, and whether the class keeps its name as the refusal does, row `legacy-forwarder-export-loads`). Under `--rename-submodules-hidden-by-classes` it
first compares the names each package's `__init__.py` binds (its classes, or the names its forwarder re-exports) with the
submodule renames of L3, which a later pass can contradict by renaming a class (`--field-type-collision-strategy rename-type`,
an import that shadows it, `--collapse-root-models-name-strategy parent`). A package disagrees where a name it binds
names a submodule, or where a submodule was renamed for a name it no longer binds; where the names of such packages grow
the seeds (`ImportCycleSeeds.package_classes`, which only grow), the run parses again with them and keeps the refusal its
output would raise (`Parser.hidden_class_refusal`), which `_parse_with_import_cycle_seeds` raises where it keeps that
attempt; otherwise the refusal stands, for a module L3 cannot rename (the shared module of tree-scope reuse). A refusal
is raised after the import check of the output (`check_import_reads`), unless that check seeds a parse again: the
refusal is then kept the same way, as the parse again lays out the modules of an import cycle anew. `DataModel.render` uses the compiled renderer in `model/_compiled_templates/` for built-in
templates and Jinja2 when a custom template directory is set. Type-alias styles are chosen when the parser is built
(`model/__init__.py:get_data_model_types`). Rendering a type hint and collecting a field's imports write no
nullability: `type_hint` renders the None of the type, of the nullable model it names and, for a union, of the members
whose hints strip it (`types.py:_hint_null`), and import collection reads
`types.py:DataType.admits_none`. Render preparation writes rendered nullability once, in its first pass
(`parser/_passes/rendered_nullability.py:finalize_rendered_nullability`, after the module bodies, whose type-alias updates write the
union operators and quotes the members' hints read), through `types.py:DataType._materialize_render_state`, which marks
the None it adds; msgspec's top-level None and the `Field()` default plan read the value without it
(`legacy-msgspec-top-level-null-as-written`; the `Field()` default plan of a Pydantic field reads the None as written the same way, which no row names). Before it, only
`parser/_passes/type_aliases.py:_flatten_union_members` (render preparation), which moves member nullability onto the union, and L3's
`DataModel._write_pre_render_nullability` (`legacy-l3-import-nullability`, which overrides and constructor ordering
read; `DataModel._prepare_dedup_key` writes it for every field whose hint renders its own type before a dedup key
renders, so such a type keeps the None of the nullable model it named when duplicate deletion points it at a model
without one) write it; msgspec's `_strip_null` writes it on the copies its render plans hold. A decision before render preparation reads
`types.py:DataType.admits_none`, which computes the rendered nullability with
`model/_decisions/nullability.py:rendered_nullability` without writing it. A field of every built-in output model
(Pydantic `BaseModel`, `RootModel` and dataclass, msgspec `Struct`, stdlib dataclass, `TypedDict`, enum, type alias)
renders from one frozen render plan (`model/_render_plan.py:FieldRenderPlan`): its annotation form, its calls
(`Field()`, `field()`, msgspec `Meta()`) with each argument and the declared items it writes, its default, the imports
the calls need, every declared item it does not write (`Omitted`, with its reason), each with a `Why`, and for msgspec
the copy of the field's type its annotation writes (its `Annotated` type, or its union with `UnsetType`), which
imports, `annotated` and `type_hint` read. The field's
backend builds it: `model/pydantic_base.py:DataModelField` (a Pydantic dataclass field adds the `Field(...)` of a
forced assignment and the plain annotation of a call the dataclass must see, `model/pydantic_v2/dataclass.py`),
`model/msgspec.py:DataModelField` (`Meta(...)` inside `Annotated`, then `field(...)` or the default alone),
`model/dataclass.py:DataModelField` (`field(...)` or the default alone) and `model/typed_dict.py:DataModelField` (the
`ReadOnly`, `Required` and `NotRequired` qualifiers of the key); an enum member is a field of the output's backend,
whose plan gives the member's imports. The last render preparation pass freezes one per field in the parse's
`RenderReady` (B2), and `field`, `annotated`, `type_hint`, `represented_default`, `has_default_factory_in_field`, the
import collection and the dropped-constraints warnings read the frozen plan; before B2 they read the plan the parse's
memo keeps for the field (`model/base.py:live_render_plan`). One accessor answers which plan a field reads now and its
imports kept with that plan; those of a Pydantic v2 field known to write no call are kept without one
(`_FieldRender.imports`) (`model/base.py:_field_render`). B2 builds each plan from the field's facts, final then, and
keeps with it the expression of the field's type hint, which `type_hint` renders from then on. The plan of a field of
the package's classes is final, except one that holds a copy of the field's type (msgspec's `written_type`, or a Pydantic field's copy without the
patterns `python-re` cannot compile, #6941), which a name written after B2 does not reach, keeps the revisions of its field (`ParseMemo.revision`); for a field, model or parser class outside the package or under custom
templates the plan keeps what it read from its field (`DataModelFieldBase._render_inputs`: the field's attributes, and
inside its types, constraints and containers), and the expression is built at each read. When the model
renders (`DataModel._template_fields`) a plan that keeps revisions or contents is rebuilt where they moved or where any
of what it read changed, replaced or edited in place (`RenderReady.refreshed`), so a model of another class whose
`render` changes its fields first writes the change, as a pass of another parser class that changes a field after
render preparation does. The plan holds
values and writes its text when it is read, so the names it holds are the final ones. Custom templates get the raw
fields, which answer from the same plan. `DATAMODEL_CODE_GENERATOR_CHECK_RENDER_PLANS` checks that each frozen or
rebuilt plan writes or omits every item its field declares and that it renders as the plan rebuilt when the modules are
written, and that the type expression kept with it renders as the type hint then. Row `legacy.L-NF`: the nested models' default factories are decided when render preparation ends, but the
import snapshot reads each field as if the factory were written (a second plan, `RenderReady.import_view`), and the
models that render without frozen plans (GraphQL unions, custom output models) read the decision only once
`_set_nested_model_default_factory_metadata` publishes it after the warnings. A RootModel's config items (its regex
engine and freezing, the literal values it validates and the neutral `extra` of the validator helpers) are decided by
pass `decide_config_items` once the helpers are planned (`model/pydantic_v2/root_model.py:RootModel._decide_config_items`);
the `ConfigDict` import comes with the writer of each item's source, so the module imports collect it. A RootModel
rendered outside a parse decides them, and its `ConfigDict` import, when it renders.

### Pass Table

`Parser.parse()` runs the passes from the tables of `parser/_passes/_tables.py` (`PIPELINE`, with the bodies
`STRUCTURE_BODY`, `MODULE_BODY` and `FINALIZE_SEGMENTS` of the overridable hooks `_build_module_structure`,
`_process_single_module` and `_finalize_modules`), built from the steps of `parser/_pipeline.py`: a `PassSpec` runs one
pass, by its name, when its condition holds; a `ForEachModule` runs passes module by module; a `HookCall` calls an
overridable method whose default runs a sub-table; a `DecisionPhase` runs the decision registry
([Decision Phase](#decision-phase)); a `Segment` enters a phase on the store (`GenerationStore.enter_phase`, read as
`GenerationStore.phase`), then runs its steps. The tables are the one record of a pass: its phase is the phase of the
segment that runs it, and its scope is whether it runs in a module body (once per output module, over that module's
models) or once over every model. The `Runner` is the only caller of a pass; the finality check of the test suite
(`tests/checks/parse.py`) runs each one inside the scope the tables give it, with the models it compares
(`CHECKED_MODELS`); steps call passes through the parser instance, so overrides and `--debug` tracing apply as to any
method. The diagnostics warnings that name the code calling
`parse()` (the dangling and schema-resource references, and each `enum` that lists no value, which the schema objects of
a document collect as they are validated) find that frame however deep the pipeline is (`warn_at_parse_caller`).

A pass runs wherever its `when` holds, and `when` reads only options (the `allow-reads` of heki's `pass-when`
boundary in `scripts/heki_contracts/pass_when.toml`, which checks it). Nothing outside a pass decides that it has
nothing to do: a pass whose source can be empty returns early from the first statement of its body, on the collection
its body iterates or a factor of the set it computes, never on a proxy fact such as the number of modules. So a write
the pass makes runs on every input, and the stored outputs and the finality check see it as they see the writes of every
other pass.

`DEEP_WARNINGS` of `tests/test_build_heki_contracts_script.py` lists the warnings whose `stacklevel` reaches past their
caller, with the frame each names. heki's contracts hold the construction of `FinalFacts` to
`GenerationStore.seal_facts` and the name-mangled members of `Parser` to its body. The test suite keeps the pass traces
of a few inputs (`tests/parser/test_pipeline.py`: each pass that runs, and a `-- module` line where the pipeline starts
each output module) and checks that some input runs every pass of the tables. The finality check
([Fact Finality](#fact-finality)) compares the writes of `fact` rows with the freeze list while the generator runs. A
new pass gets a table entry; `python -m scripts.where <pass>` prints where it runs.

<!-- BEGIN AUTO-GENERATED PASS TABLE -->
!!! note "Generated pass table"
    Generated by `scripts/build_architecture_docs.py` from the pipeline tables of
    `parser/_passes/_tables.py`, in execution order.

| Phase | Pass | Scope |
| --- | --- | --- |
| PARSE | `refresh_custom_template_paths` | global |
| PARSE | `set_typed_extra_annotation_mode` | global |
| PARSE | `parse_raw` | global |
| PARSE | `index_const_narrowed_values` | global |
| SETTLE | `settle_yielding_names` | global |
| SETTLE | `name_models` | global |
| SETTLE | `report_parse_diagnostics` | global |
| SETTLE | `warn_about_unmatched_model_name_keys` | global |
| SETTLE | `prepare_parse_config` | global |
| SETTLE | `sort_data_models` | global |
| SETTLE | `record_source_reference_paths` | global |
| SETTLE | `sort_base_classes_for_mro` | global |
| STRUCTURE | `group_models_by_module` | global |
| STRUCTURE | `reset_collapsed_reuse_state` | global |
| STRUCTURE | `snapshot_union_tags` | global |
| STRUCTURE | `delete_duplicate_models` | module |
| STRUCTURE | `replace_duplicate_name_in_module` | module |
| STRUCTURE | `alias_fieldless_children_of_root_aliases` | global |
| STRUCTURE | `apply_forced_invalid_dotted_stdout_repair` | global |
| STRUCTURE | `rename_submodules_hidden_by_classes` | global |
| STRUCTURE | `reuse_model_tree_scope` | global |
| STRUCTURE | `resolve_circular_imports` | global |
| STRUCTURE | `configure_code_formatter` | global |
| STRUCTURE | `detect_standard_generation_templates` | global |
| PLAN | `reset_per_run_state` | global |
| PLAN | `flatten_conflicting_base_layouts` | global |
| PLAN | `unconstrain_union_members` | global |
| PLAN | `set_circular_root_model_paths` | global |
| PLAN | `record_emitting_modules` | global |
| MODULES | `record_decimal_alias_models` | module |
| MODULES | `alias_shadowed_imports` | module |
| MODULES | `override_required_field` | module |
| MODULES | `replace_unique_list_to_set` | module |
| MODULES | `change_from_import` | module |
| MODULES | `extract_inherited_enum` | module |
| MODULES | `mark_unused_models_start` | module |
| MODULES | `set_reference_default_value_to_field` | module |
| MODULES | `reuse_model` | module |
| MODULES | `replace_merged_unique_list_to_set` | module |
| MODULES | `collapse_root_models` | module |
| MODULES | `replace_unhashable_unique_set_to_list` | module |
| MODULES | `set_default_enum_member` | module |
| MODULES | `sort_models` | module |
| MODULES | `change_field_name` | module |
| MODULES | `restore_inherited_field_names_for_unique_aliases` | module |
| MODULES | `apply_discriminator_type` | module |
| MODULES | `type_const_narrowed_values` | module |
| MODULES | `set_one_literal_on_default` | module |
| MODULES | `refresh_field_config` | module |
| MODULES | `rename_fields_hiding_types` | module |
| MODULES | `remove_overridden_models` | module |
| MODULES | `apply_field_type_overrides` | module |
| MODULES | `type_dict_keys_by_root_types` | module |
| MODULES | `fix_constructor_field_ordering_early` | module |
| MODULES | `snapshot_module_unused_models` | module |
| MODULES | `apply_base_class_type_overrides` | module |
| MODULES | `follow_hiding_field_renames` | global |
| MODULES | `settle_kept_parent_roots` | global |
| MODULES | `write_rule_aliases_as_classes` | global |
| MODULES | `name_inner_models_in_rules` | global |
| MODULES | `apply_base_stand_in_imports` | global |
| MODULES | `settle_discriminated_unions` | global |
| MODULES | `constrain_fields_by_their_reference_sites` | global |
| MODULES | `type_users_of_looping_ref_chains_by_any` | global |
| MODULES | `write_plain_aliases_for_recursive_models` | global |
| MODULES | `write_aliases_read_by_class_namespaces_after_their_classes` | global |
| CROSS_MODULE | `tag_fields_of_tagged_bases` | global |
| CROSS_MODULE | `flatten_conflicting_final_layouts` | global |
| CROSS_MODULE | `flatten_narrowed_inherited_fields` | global |
| CROSS_MODULE | `write_enum_member_tags_as_values` | global |
| CROSS_MODULE | `warn_enums_admitting_other_values` | global |
| CROSS_MODULE | `import_removed_reuse_canonicals` | global |
| CROSS_MODULE | `import_renamed_types` | global |
| CROSS_MODULE | `import_enum_member_literal_classes` | global |
| CROSS_MODULE | `apply_generic_base_class` | global |
| DECIDE | `omit_held_null` | global |
| DECIDE | `serialize_as_any_for_every_subclass` | global |
| DECIDE | `merge_msgspec_str_like_union_members` | global |
| DECIDE | `omit_untaken_union_constraints` | global |
| DECIDE | `write_unique_items_as_sets` | global |
| DECIDE | `order_bool_before_float_union_members` | global |
| DECIDE | `omit_incomplete_model_defaults` | global |
| RENDER_PREPARATION | `assign_forward_reference_fields` | module |
| RENDER_PREPARATION | `fix_constructor_field_ordering` | global |
| RENDER_PREPARATION | `settle_module_unused_models` | global |
| RENDER_PREPARATION | `unbind_hidden_type_fields` | module |
| RENDER_PREPARATION | `update_type_aliases` | module |
| RENDER_PREPARATION | `collect_live_models` | module |
| RENDER_PREPARATION | `set_validate_default_on_fields` | module |
| RENDER_PREPARATION | `warn_required_assignments_after_defaults` | module |
| RENDER_PREPARATION | `keep_string_alias_names_out_of_union_operator` | global |
| RENDER_PREPARATION | `fix_tag_opt_out_field_ordering` | global |
| RENDER_PREPARATION | `finalize_rendered_nullability` | global |
| RENDER_PREPARATION | `collect_all_models` | global |
| RENDER_PREPARATION | `prepare_type_alias_fields` | global |
| RENDER_PREPARATION | `finalize_type_alias_users` | global |
| RENDER_PREPARATION | `decide_nested_model_default_factories` | global |
| RENDER_PREPARATION | `write_converted_defaults_in_final_types` | global |
| RENDER_PREPARATION | `build_default_values` | global |
| RENDER_PREPARATION | `mark_set_item_models_hashable` | global |
| RENDER_PREPARATION | `apply_decided_import_aliases` | global |
| RENDER_PREPARATION | `finalize_structured_imports` | global |
| RENDER_PREPARATION | `finalize_sequence_interface` | global |
| RENDER_PREPARATION | `order_constructor_fields_by_decided_nested_factories` | global |
| RENDER_PREPARATION | `freeze_field_render_plans` | global |
| IMPORTS | `snapshot_model_imports` | global |
| IMPORTS | `append_model_imports` | global |
| IMPORTS | `remove_unused_models` | global |
| IMPORTS | `validate_explicit_field_aliases` | global |
| IMPORTS | `prepare_schema_runtime_validation_module_code` | global |
| IMPORTS | `sync_schema_runtime_validation_module_imports` | global |
| IMPORTS | `merge_runtime_expression_imports` | global |
| IMPORTS | `remove_unused_imports` | global |
| IMPORTS | `resolve_module_import_conflicts` | global |
| IMPORTS | `alias_builtin_shadowing_module_imports` | global |
| IMPORTS | `alias_builtins_hidden_by_submodules` | global |
| IMPORTS | `bind_module_field_names` | global |
| IMPORTS | `change_imported_model_name` | global |
| IMPORTS | `import_models_of_hidden_submodules` | global |
| IMPORTS | `name_final_classes_of_additional_properties` | global |
| IMPORTS | `refresh_sequence_interface_after_renames` | global |
| IMPORTS | `replan_schema_validators_after_renames` | global |
| IMPORTS | `decide_config_items` | global |
| IMPORTS | `remap_import_overrides` | global |
| IMPORTS | `reject_unavailable_imports` | global |
| IMPORTS | `record_generated_class_names` | global |
| IMPORTS | `translate_final_name_keys` | global |
| IMPORTS | `record_model_placement` | global |
| IMPORTS | `check_model_inheritance` | global |
| IMPORTS | `reject_alias_cycles_without_schema` | global |
| IMPORTS | `reject_lone_surrogates_pydantic_reads` | global |
| IMPORTS | `warn_about_dropped_constraints` | global |
| IMPORTS | `warn_about_decimal_defaults` | global |
| IMPORTS | `warn_about_variant_discriminator_tags` | global |
| IMPORTS | `warn_about_msgspec_decoding` | global |
| IMPORTS | `warn_about_unmatched_type_override_keys` | global |
| IMPORTS | `set_nested_model_default_factory_metadata` | global |
| IMPORTS | `reject_python_regex_untrusted_input` | global |
| IMPORTS | `record_pydantic_floor` | global |
| IMPORTS | `add_root_init_result` | global |
| RENDER | `render_modules` | global |
<!-- END AUTO-GENERATED PASS TABLE -->

### Decision Phase

The `decide` segment (`DECIDE`, entered at B1 right after `apply_generic_base_class`) runs the decisions of the
parser's registry, `Parser._DECISION_PASSES` (`parser/_phases.py`). The registry holds five decisions. `omit_held_null`
(`parser/_held_null.py`, `--omit-redundant-reference-null`, #5081): a type that names a model holding null itself (a
root model or type alias whose type admits None, or an enum with a None member) drops the None it restates of that
model; the None it writes itself stays. `omit_untaken_union_constraints` (`parser/_union_constraints.py`,
`--field-constraints`, #6022): a keyword a schema declares beside a union, which the call of the field that holds the
union writes as a `Field()` argument (`written_constraints`, what the renderer writes), leaves the field when the value
of a member cannot take it (`DataTypeManager.member_constraint_keywords`) and every member keeps the check without it
in the output (the call of its own field writes the keyword, the keyword applies to none of its values, or it is
None), or a member that would lose the check is a plain string, which then holds it in place
(`FinalFacts.constrained_member`, `O | constr(max_length=3)`, #6053); otherwise the field keeps it. `serialize_as_any_for_every_subclass` (`parser/_serialize_as_any.py`,
`--use-serialize-as-any-for-every-subclass`, #5673): every live model is marked by whether a live model below it in the
class hierarchy, at any depth and by the bases final at B1, declares fields of its own
(`GenerationStore.mark_serialized_as_any`); a type that names a marked model, by its name or through its module, is
written `SerializeAsAny[...]` under `--use-serialize-as-any`. `write_unique_items_as_sets` (`parser/_unique_sets.py`,
`--use-unique-items-as-set-by-value`, #4834): a uniqueItems list becomes a set where every value of its final items
hashes by value. `omit_incomplete_model_defaults` (`parser/_incomplete_defaults.py`,
`--omit-incomplete-model-defaults`, #6551) runs last: a field whose object default lacks required fields of its model
(`required_fields_a_default_lacks`, which the warning of render preparation reads too) is written without the default,
with the default None and the nullability the parse records for it without the default
(`DataModelFieldBase.nullable_without_default`, as `--strict-nullable` reads a property with a default as not null),
so the constructor ordering places it as a field without a default. A decision is a
`DecisionPass`: a `DecisionSpec` (its name and the issue it fixes), `run(facts, writer)` and, for a decision behind an option, `when(parser)`. When a decision
runs, `GenerationStore.seal_facts` builds the one `FinalFacts` of the parse: per output module, the models that render
(unused models, which leave their modules later, are left out), and the keywords the value of a union member takes in
the output model (`member_keywords`), with the type that holds keywords in place of a plain string member
(`constrained_member`). A decision reads only the facts final at B1 and rendered nullability through `admits_none`,
never the `is_optional` that render preparation writes nor a presentation attribute: heki's
`decisions-read-final-facts` contracts report a read of a render fact (an attribute or `__dict__` key whose row in
`scripts/fact_tables.py` holds no `Fact` final at B1; heki reads a key of `extras` as the whole attribute, so a dict
attribute one of whose keys is a render fact is one as a whole) in the modules of the decisions (the
`decision-modules` group of `scripts/heki_contracts/decisions.toml`), also through the functions they call, except inside the decision writer and the accessors its `allow-calls` lists with what they read, and a read
of such an attribute on a value heki cannot tie to a class. Every decision writes through `_DecisionWriter`, the
one writer over the store, which records the models it changes (`DecisionOutcome`); a decision calls only its own
writes: heki's `decision-writer:` contracts (`scripts/heki_contracts/decisions.toml`, one per decision module) hold
each public method of the writer to the module of the decision that writes through it, and `outcome` to the decision
phase (`parser/_passes/decide.py`). A
writer never changes a data type node that other fields share: it replaces the node in the one field with a copy
first.

The decisions run in registry order. The finality check runs each as a pass of `DECIDE`, before B1, so it may write
every fact ([Fact Finality](#fact-finality)).

### Hidden Couplings

**Per-module passes that change models in other modules.** L5 receives only the current module's models, but reaches
other modules through references. A model in another module may already be processed (its ordering, defaults and
quoting are done) or not yet (its overrides, collapse and reuse have not run).

| Pass | Crosses modules by | Consequence |
| --- | --- | --- |
| `override_required_field` | copying fields of bases in any module | reads base fields at whatever stage that module is in; resolves a base's placeholder that the base's own module has not resolved yet through the bases of that base, read at the stage of the reading module (#7532), so a subclass reads a `Base.x` type override only where Base's module runs first |
| `reuse_model` | removing duplicates (Enums, `--collapse-reuse-models`) and redirecting their users in every module | earlier modules imported the removed duplicate; repaired by `import_removed_reuse_canonicals` |
| `collapse_root_models` | inlining root models of any module; under the `parent` strategy, giving the inner model of any module the root's class name and path | the root's own module may collapse its members later; earlier modules imported the inner model's old name under its old path, repaired by `import_renamed_types` |
| `change_field_name`, `rename_fields_hiding_types` | renaming types of any module | earlier modules imported the old name; repaired by `import_renamed_types` |
| `apply_discriminator_type` | rewriting tag fields of variants in any module | variants in earlier modules were ordered, validated and quoted without the tag; msgspec tags are final only in L6 |

**Nodes with more than one holder.** A `DataType` normally has one owner (`parent`). These create more holders, and
an in-place write to such a node changes every holder:

- Same-module root-model collapse inlines `root_type_field.data_type.model_copy()`, a shallow copy that shares the
  root type's `data_types` list and `dict_key` with the root model and with every other site that inlined it.
  Cross-module collapse uses `_copy_data_type`, a tree copy. The shared members keep `parent` in the root model's
  tree, so a later collapse that replaces one (`replace_nested_data_type`, then `set_nested_data_types` on that
  `parent`) rebinds only the root model's list and detaches the old member, which the other holders still contain.
- `_unique_items_copy` (`is_set=True`) returns a `model_copy()` that shares its members with the list node, and for a list below
  the field's type the store's `swap_data_type` rebinds the parent's `data_types` to a new list.
- `apply_generic_base_class` puts one `BaseClassDataType` object into the base list of every target model.
- `extract_inherited_enum` builds the merged Enum from the base enums' field objects and gives it the original
  model's `Reference`.
- Reuse, collapse-reuse redirects and `Reference` objects are shared by design: a rename or an edit of a canonical
  model is seen by every user.

Known in-place writers on such nodes: forward-reference quoting in `update_type_aliases`, model-level type overrides
(`apply_override_to_data_type`), import aliases (`change_from_import` and the L6 import repairs), and root-model
collapse replacing a member of a shared list.

### Fact Finality

"Final after" names the last pass that can still change the fact. A decision that reads the fact belongs after it.
The finality check enforces it per attribute: `FREEZES` in `tests/checks/freezes.py` names the attributes that freeze
after B1 or that later passes may still write, and every other attribute freezes at B1.

| Fact | Final after |
| --- | --- |
| which models exist | L6 unused-model removal in `_finalize_modules` |
| model kind (Enum, root model, class) | the model's own L5 `extract_inherited_enum` and `reuse_model` (tree scope: L3) |
| bases | L6 `apply_generic_base_class`; base order is sorted in L2 before reuse adds bases |
| instance field set | end of the L5 loop; msgspec: L6 `tag_fields_of_tagged_bases`; TypedDict: L6 `flatten_narrowed_inherited_fields`; keyword-only copies of inherited fields that the ordering pass adds (L6 `fix_constructor_field_ordering`); the effective field set is unchanged |
| field order | end of the L5 loop (discriminator tags append fields to variants of any module); initial order: L1 construction key (`DataModel.FIELD_CONSTRUCTION_ORDER_KEY`); msgspec keyword-only: L6 `fix_tag_opt_out_field_ordering` |
| field names | the model's own L5 `rename_fields_hiding_types` |
| field types | end of the L5 loop (collapse, overrides and discriminator tags reach every module; overrides replace the module's own field types in its L5 `apply_field_type_overrides`, before constructor ordering); pydantic v2 type-alias bodies: L6 `prepare_type_alias_fields`; msgspec tag fields of structs that opt out of their tag: L6 `tag_fields_of_tagged_bases`; msgspec tag fields typed by enum members: L6 `write_enum_member_tags_as_values` |
| rendered nullability of a type | end of the L5 loop, like the field types it is computed from with `types.py:DataType.admits_none`; render preparation writes it into `is_optional` once (see L7) |
| set vs list containers | end of the L5 loop (collapse and overrides can still replace item types) |
| required, nullable | end of the L5 loop (discriminator tags, one-literal defaults, collapse `process_const()`); msgspec: L6 |
| default values | the model's own L5 `set_validate_default_on_fields`, unless another module's discriminator pass changes it; default-factory metadata: decided in render preparation before the defaults are built (`decide_nested_model_default_factories`), published at L6 (`_set_nested_model_default_factory_metadata`) |
| discriminator tags | pydantic: end of the L5 loop, but for `settle_discriminated_unions` after it; msgspec: L6 `tag_fields_of_tagged_bases` |
| applied type overrides | field types: the module's own L5 `apply_field_type_overrides`; base classes: the model's own L5 `apply_base_class_type_overrides` |
| root-model collapse | end of the L5 loop (circular paths: the L4 snapshot, not recomputed) |
| class names and reference paths | L6 `change_imported_model_name` |
| the names planned after the last claim, and the name L3 groups and restores a model by (`NamingPlan.base_of`) | L2 `name_models` |
| what a loaded document knows, in its record (`parser/_schema_graph.py:DocumentRecord`, by registry name in `SchemaGraphBuilder.documents`): its root parts, the schema version it is read by (`parser/_schema_documents.py:record_document_dialect`), the document as loaded and its prepared tree, whether it holds implicit resources and resolves references against itself, its converted schemas, the value each pointer names in its prepared tree (`SchemaGraphBuilder.pointer_value`, read at the first ask, none for a root the graph mounts converted schemas into); and its schema resources and anchors (`parser/_schema_graph.py:DocumentResources`, the registry dicts) | the document's load in L0 (`parser/_schema_documents.py:prepare_schema_resources`), a pointer's value its first ask; loading the document again replaces its entries (a document that declares no version keeps the one its first load gave it) and its pointer values start anew |
| the site of a located schema object that the target bindings read (`parser/openapi_scope.py:ApiOpenAPIParser._site_facts`, `_site_facts.py:SiteFacts`: the keys it writes, its annotations and default as written, and where its `$ref` leads, as the parser resolves it) | the load of its document and of the documents its references name, with their schema resources (`$id`, `$self`); the key of a reference's edge at its first consumption. No pass writes it, and it is read once per location that holds a value; heki's `MUT202` holds it read-only; `DATAMODEL_CODE_GENERATOR_CHECK_SCHEMA_GRAPH` reads each kept site anew at every read and reports one that differs, and a string `$ref` of a site that leads to no loaded schema |
| what the parser reads a model's schema to say of its other and pattern properties, which the target bindings read for the text and the multipart parts of the values that hold the model (`_target_binding.py:_TargetRecording.object_facts`, by the schema's location: its `_model_additional_properties` and whether it has `patternProperties`) | L1, when the model's schema object is recorded (`_record_schema_object`); no pass writes it |
| schema location of a model (`reference.py:location_of`, kept on the `Reference` object, not keyed by its path) | end of L1 |
| where a field was built (`reference.py:field_origin_of`: its kind and the location of the schema object it is built from) | L1, except the tag fields L5 appends: when the field is built in L1, a tag field when the L5 discriminator pass appends it; a copy keeps the origin of the field it copies, except that the copy of an inherited field a property override resolves to takes the override's, and a field another later pass builds has none |
| where a type node was built (`reference.py:type_origin_of`: the location of the subschema `parse_item` built it from, of the union branch, or of the property or root schema for a field's type; the innermost build keeps its record) | when the node is built in L1; a copy keeps the origin of the node it copies (`reference.py:keep_node_records` for the `Annotated` form a type alias body is rebuilt as), and a node a later pass builds has none |
| whether a string holds raw octets (`reference.py:binary_content_of`, BINARY_CONTENT: the specification's reading, whatever the model type: a format that maps to bytes other than bytes mapped from base64 text, or in OpenAPI 3.0 and later a content media type without a content encoding) | when the type mapping builds the node in L1; a copy keeps it (`reference.py:keep_node_records`, as for the origin), and an enum or const of such strings or a node a later pass builds has none |
| whether the schema a type node is built from declares `uniqueItems: true` (`reference.py:unique_items_of`, UNIQUE_ITEMS, written by `types.py:_with_unique_items`: on the node `parse_item` returns for a subschema whose site schema declares it, and on the array the array builders build for such a schema, whatever the options; the arrays it declares unique are the node or the members of its union) | when the node is built in L1; a copy keeps it (`reference.py:keep_node_records`, as for the origin), and a node a later pass builds has none |
| read/write facts of a schema key (`--read-only-write-only-model-type`: whether the documents it reaches declare a readOnly or writeOnly property, `parser/_rw_split.py:get_ref_schema_rw_model_reference_facts`, `get_ref_schema_rw_model_field_facts`) | the L0 load of the documents it reaches; never read from parsed fields. A model at a special path records its split in L1 before a reference reads it. A type that names a schema names its variant in its place only where no import types a field naming that schema (`parser/_rw_split.py:type_names_rw_variant`, read by the split's facts and the variants' retargeting): the class `x-python-import` names, read from the schema at the key, so the same before and after that schema is parsed (`JsonSchemaParser._imports_type_reference`; not the root of an input document, which keeps its model and its users, known from the sources, `parser/_schema_documents.py:is_input_document_root`; not a schema of a document `--external-ref-mapping` maps, whose model an input document writes and whose users it then keeps, known only after the parse); such a type, an allOf of the schema and keywords that add no field, is typed by the import once every schema is parsed (`_type_imported_references_without_model`). Without `--use-x-python-import-for-every-ref` (row `legacy-python-import-modelled-targets`) the import types such a type only where the schema has no model of its own (`_python_import_target_has_model`): read as its class by the definitions of its document (final once read), not a schema a JSON pointer or a whole-document `$ref` parses; a schema not read yet has a model, whichever `$ref` or definitions loop reads it first is not predicted, and a split that names its variant keeps that model (`_keep_python_import_model`), so the decision holds whichever reads it. A base that names such a schema still reads its facts |
| module membership | L6 unused-model removal |
| field aliases | the model's own L5 `rename_fields_hiding_types`; validated in L6 |
| names written in annotations, module imports except future imports | end of `_finalize_modules` |
| the class an enum member literal names its enum by (the first item of each pair of `DataType.enum_member_literals`, whose members are field types) | L6 `import_models_of_hidden_submodules` |
| `from __future__` imports (msgspec deferred annotations, forward references) | written in L7 rendering (`_get_module_future_imports`); on a target with native deferred annotations, the inputs of a module's own `annotations` import (`_writes_module_future_annotations`: its models, their order, field names and unbound fields, class names, the names written in annotations, dataclass slots) are final after `change_imported_model_name`, where `import_models_of_hidden_submodules` reads the decision for a package `__init__` |
| set item identity hash | L6 `mark_set_item_models_hashable` |
| import cycle seeds (`ParserRunContext.import_cycle_seeds`: the merges and the module of the generic base class a parse again lays out, and the names of the packages whose submodule renames disagreed with them) | the L7 `check_import_reads` and `reject_class_named_like_submodule` of the earlier attempt of the run; the run reads them from its first pass |

In practice, the fields, types, defaults, tags and bases of every model are final once `apply_generic_base_class`
has run in `_finalize_modules`, except pydantic v2 type-alias bodies (`prepare_type_alias_fields`). Models that
collapse left unused stay in the module lists until unused-model removal, so a pass placed there skips
`unused_models` (`run_unused_models`). Removal finds a model through the module index built before L3 merges import cycles, so it does not
reach a merged `_internal` module, except for a root model that the `parent` strategy replaced by its inner model,
which is removed from the module that holds it: unused roots of other collapses stay in merged modules. Later passes
change presentation or derive from those facts.

The finality check (`tests/checks/finality.py`, `DATAMODEL_CODE_GENERATOR_CHECK_FACT_FINALITY`) checks
this table while the generator runs. It is a value check of the test suite: the pull request
shards pass `--skip-value-checks` except the Python 3.14 coverage shards, and runs of `main`, the schedule and manual runs keep
it on. It reads what the pipeline tables of `parser/_passes/_tables.py` say of each pass (the phase of its segment,
whether it runs in a `ForEachModule` body or the per-module hook, the module of the code it runs) and the freeze list
`tests/checks/freezes.py`, and keeps a fingerprint per model: the values of the
`fact` rows of `scripts/fact_tables.py` on the model, its fields and the data types of their types and of its bases,
holding the objects it keys. When a pass ends, it compares the models the pass touched (the models of its module and the
models they reference, for a module pass; the models that guarded writes and store operations reached; the models the
pass reported changed with `GenerationStore.note_changed_models` or a field's `invalidate_semantic_caches`) and reports
a changed row as

- `other-module` when a module pass changed a model of another module (whether that module is done is in the report),
- `frozen` when the pipeline has passed the row's freeze point (B1, entering `RENDER_PREPARATION`, for every judged row the
  freeze list does not name; B2, entering `IMPORTS`, or render, entering `RENDER`, where it says so) and the module of
  the pass is not one of the row's late writers in the list. Late writers write until render; render writes only the
  rows that freeze at render, from their writers.

A change that no pass covers is `unattributed`, found at the next comparison of its model: when a pass touches it, when
the next pass starts (for a guarded write outside every pass), at the start and the end of each module and when the
pipeline leaves a phase: entering a phase (`GenerationStore.enter_phase`, which includes B1 and B2) compares every
model. With `DATAMODEL_CODE_GENERATOR_CHECK_FACT_FINALITY_SWEEP` on as well (the test suite on the newest Python), every
global pass compares every model too. A pass that runs in another phase than the phase of its segment is `wrong-phase`.
At B2 the ordering-input check compares the fields of bases that constructor ordering read after the decision phase
(`get_inherited_constructor_info` of `parser/_passes/_shared.py`), with the facts `ORDERING_READS` of the freeze list
names, with those fields at B2 (`ordering-input`): render preparation of a later module must not change what an earlier
module's ordering read. `KNOWN_WRITES` in
`tests/checks/finality.py` lists the violations of today's pipeline, each with the roadmap item that removes it and a
witness, the `datamodel-codegen` arguments of one run that makes it; they are reported with `report:<path>` and never
raise. `python scripts/check_fact_finality.py` (and the test suite) run the witnesses and report the entries
whose witness no longer makes them, so the list only shrinks. Presentation rows, parser state, module imports and
computed rows (a property of the model class) are not fingerprinted. That
a decision of the decision phase reads no render fact is heki's check ([Decision Phase](#decision-phase)), not this
one's.

The check also seals the graph at the freeze points: once the pipeline has passed B1, each guarded write to an object
that a fingerprint holds (an attribute assignment of a fact or presentation row, or a mutation of a guarded list such as
`fields`, `base_classes` or `data_types`) is judged when it is made, inside store operations as well, with the same
`frozen` rule; a write outside every pass has no late writer.
A write that changes no value is not judged, and it covers presentation rows, which no fingerprint holds.

heki holds the glue between the passes statically: the `pass-glue` effect boundary of
`scripts/heki_contracts/store.toml` (what a `HookCall` of the tables runs, which heki selects from the tables, the
parser methods they call, `parser/_pipeline.py` and the decision phase) may write no attribute of the graph classes and
no fact row of the parser, and `scripts/heki_baseline.toml` keeps today's finding (`Parser._recursion_facts`, #7417:
the module loop settles the update actions of each module, outside every pass). heki follows the calls of a hook into
the parser methods it reaches through its host Protocol, and a test of `tests/test_build_heki_contracts_script.py`
holds the forbidden writes to the fact rows. What each pass writes, and when, is the finality check's alone.

### Generation Store

`GenerationStore` (`parser/generation.py`) owns `Parser.results` and indexes, per model, its reference and paths and,
per `DataType` occurrence, its owner model, field index and role (field, base, nested, dict key). It also records
`DataType` objects that occur in more than one place (`shared_data_type_fact_ids`), models by path and by model key,
and every reference occurrence of a type tree as a site (`parser/_sites.py:RefSite`): its owner model, field, position
in the tree, node, target model key, kind (`type`, `base`, `alias_body`) and provenance, keyed by the id of its
occurrence and listed per target (`sites_by_target`, and the sites of bases in `base_sites_by_target`, which
`GenerationIndex.models_inheriting` reads). Queries refresh the facts when a mutation marked them dirty,
either incrementally for appended and changed models or with a full rebuild. Every store mutation states what it does
to the sites (`SITE_EFFECTS`, `NO_SITE_EFFECT`): a new site takes the provenance of the mutation that made it
(`redirected` with the model it named before and the site at its place, `collapsed` with the root model and its site,
`overridden`, `copied`), the sites of the parsed models are `parsed`, and a site whose occurrence a refresh keeps keeps
its provenance; renames touch no site, since sites store no names.

Every mutation goes through the store's `GraphBuilder`, the capability that `GenerationStore.builder()` returns
(`Parser._graph_builder` in the parser): one method per mutation of `GENERATION_STORE_MUTATION_METHODS`, each calling
the store's operation of the same name, so that a store subclass that overrides an operation and the debug checks that
wrap the operations on the store keep seeing every call. heki's `store-op:` contracts report a call of an operation
on `GenerationStore` outside `parser/generation.py`, also on a receiver heki cannot tie to a class, and its
`graph-builder` contract a `GraphBuilder` made outside it.

A `Reference` takes a `ModelKey` when it is built: `Reference.model_post_init` stores the next value of a process-wide
counter in its `__dict__`, beside its schema location, and `_model_keys.py:model_key_of` reads it. A reference that
no model was built with, such as one a parser extension builds, names the model at its path (`names_by_path`, row
`legacy-keyless-reference-by-path`), and the tables the passes keep by model key and by path for it are read through
`keyed_or_path`. A rename of the model at that path (`rename_named_type`) gives the types that name it by such a reference
the model's own reference, so that they follow the new name; it reads the model that is emitted there, not a root model
that collapse replaced (`_replaced_root_models`). The store keys `model_by_ref_id`,
`sites_by_target` and the reference counts of root collapse by it, through
`GenerationStore.model_key`, instead of `id(reference)`, which Python reuses once a Reference is freed. Copies of a
Reference (`deepcopy`, `model_copy`, pickling) keep the key of their original, so the store would take a copy for
the model it was copied from. `DATAMODEL_CODE_GENERATOR_CHECK_MODEL_GRAPH` reports a Reference object that the store
records or is asked about when another one took its key first, and, at the end of L1, a model parsed from a JSON
document that has no owner and is not a root. The owner is the model whose builder built this one: the check
(`tests/checks/model_graph.py`) runs each model builder of `JsonSchemaParser` in a frame whose cell takes the model it
built when it returns, and a model records the frames open when it is recorded. A read or write variant stands for its
base model in those frames, so it takes the base's owner; a document parse (`_parse_file`, also for a `$ref` target)
starts with no frame open, so its models are roots. Because the key sits in `__dict__`, two distinct
References with equal fields compare unequal under pydantic before 2.6, whose `==` compares `__dict__`; no parser
comparison depends on that (a later step turns the remaining `==` sites into `is`). Other parser maps still identify models by
path, class name or `id()`.

The store owns the parse's memos (`_parse_memo.py:ParseMemo`), which `Parser.parse` makes current while it runs. The
model layer keeps there what it derives from the mutable models instead of on them: the dedup keys of a model, the
member indexes of an enum (by model key), whether a field's type names its model (by field key) and the members a union
node joined when it rendered (by node key). A value is kept with the epoch its owner has in its table; the methods that
cleared the caches these memos replace (`invalidate_render_caches`, `invalidate_semantic_caches`) bump the epoch, so the
memos return what those caches returned. Outside a parse values are computed at each read. The render plan of a field
(`FIELD_RENDER_PLAN`, `model/base.py:live_render_plan`) and its imports (`FIELD_IMPORTS`, `field_imports`, by the plan
they read) are derived values: the memo keeps each with the revisions it read, the field's own, its model's own and,
for every model its type references, that model's own and its fields' (`ParseMemo.derived`). The store's mutations
bump what they write (`bump_field`, `bump_node`, `bump_model`, and the invalidation methods above); a node bump reaches
every field whose value read the node or its member list and the field that holds it. `rename_model` and
`update_model_reference` bump the model, so the fields that reference it compute again, and so does a model's
constructor, which names the model the source of its reference. Every bump moves the memo's clock: a value whose
revisions were seen to hold at the current clock is returned without comparing them again, and the references of a
field's type walked at the current clock are not walked again. `DataModel.imports` joins the
fields' kept imports with the model's own (`_additional_imports`) at each read; the snapshot of the IMPORTS phase is
where they become final. Fields and models of classes outside the package, and every field of a parse by a parser
class outside it, compute both at each read (`DataModel.clear_imports_cache` is a deprecated no-op).
`DATAMODEL_CODE_GENERATOR_CHECK_RENDER_MEMOS` (`tests/checks/memos.py`) computes every returned value anew and fails on
a difference, except for the dedup keys and self references whose stale values today's output keeps
(`legacy-stale-dedup-keys`, and the self-reference exemption of `tests/checks/memos.py`), which it records with a report file.

The mutation APIs are the `GenerationStore` methods listed in `GENERATION_STORE_MUTATION_METHODS`, for example
`replace_field_type`, `replace_nested_data_type`, `set_fields`, `set_base_classes`, `update_model_reference` and
`redirect_reference_users`. `rename_model` is the writer of class and reference names after the L2 settle; its callers name one of six schemes
(module, flattened module, field type, imported name, internal module and collapsed root), each with its own universe
for uniqueness, and it records every rename with the names before and after it (`GenerationStore.renames`, forgotten
when the next run enters the parse), which `import_renamed_types` reads for the field type and collapsed root renames. The resolvers of the module, flattened module, field type and imported name schemes, and of the forwarder that
replays the imported names of a released layout, come from `parser/_passes/_name_allocation.py:scheme_resolver`, one
row per scheme.

`scripts/fact_tables.py` says which attribute holds which fact. `ATTRIBUTE_FACTS` has one row per owner class and
attribute, `__dict__` key, dict entry (`extras["kw_only"]`) or cached property, with its kind (`fact`, `presentation`,
`cache` or `bookkeeping`) and the `Fact` and `RenderFact` members a write changes. The finality check judges the
rows that `judges` of `tests/checks/finality.py` accepts (the guards watch them, or a fingerprint holds them on a class of
the model graph) and freezes each at B1 unless the freeze list `tests/checks/freezes.py` names the row; the other rows
(parser state, module imports, bookkeeping and cache rows, presentation rows without a guarded access) freeze nowhere.
`python -m scripts.where <fact>` prints the freeze of each judged row that holds the fact and marks the others. Bookkeeping rows name no fact. The module docstring lists the three allowed exceptions to the
kind rules (plan rows, rendered nullability, the schema-validator plan cache). The module imports only the standard
library (`scripts/_package_layers.py` classifies it as the `facts` leaf layer, whose import boundary in
`scripts/heki_contracts/layers.toml` holds that), so the checkers can read it without importing the package.

heki checks the writes against that table: the `graph-writes` contract of `scripts/heki_contracts/store.toml` names the
attribute of each `fact`, `presentation` and `cache` row of model-graph owners, and the model lists of the parser run
state (`Parser.results`, `ModuleContext.models`), so that only the store module and the methods that run for a store
operation may write them (a test of `tests/test_build_heki_contracts_script.py` holds the contract and the rows equal). heki judges each write in the function that makes it (`attribution =
"lexical"`): an assignment, `del`, augmented assignment, `setattr` with a literal name, an item write or a list, dict
or set mutator, also through an alias, a `__dict__` entry whose key a row names, and a `cached_property` on a
model-graph owner of any row or a class deriving from one (it writes its own name into `__dict__`); a write through an
object or a name it cannot resolve is a finding of its own. Construction writes to the object being built are allowed. `scripts/heki_baseline.toml` records the writes that bypass the store today by
path, function, rule and target, with a count each; it only shrinks, so a change that routes a write through the store
removes its entry, and a new write outside the store fails. The methods a store operation runs to write the graph,
and the bookkeeping of a reference, get contracts of their own in `store.toml` (`store-call`, `store-read`,
`store-write`): only the store, the method's class and the callers its contract names may call such a method, which
may write what the store writes, and only the store, `reference.py` and `_graph_links.py` may read or write the
reverse edges and the loading state of a reference.

`scripts/check_generation_store_usage.py` (with `tests/parser/test_generation_store_usage.py`) imports the table, reads
the store mutations (`SITE_EFFECTS`, `NO_SITE_EFFECT`) through `scripts/_source_model.py` and checks the table itself:
it fails when a row's kind, facts, freeze point or store operations contradict each other, when a model-graph class
sets an attribute (in any method) without a row, and when an attribute or cached property row names nothing the classes
declare. A module the source model cannot read is a problem of its own. A write of a `__dict__` key no row names, on a
class a row describes or on a value heki cannot tie to a class, fails a project check of
`tests/test_build_heki_contracts_script.py`, which reads the writes `heki inspect --project` lists; any function may
write a key a bookkeeping row names, and a row whose attribute or key no class declares fails another check there
(heki's `unmatched-contract-entries` also names it for the rows of `graph-writes`).

heki's contracts are the one check of this rule: they judge every write site of `src/`, whether a test reaches it or
not, and report a write through a receiver heki cannot resolve (`MUT205`) instead of passing it. The write guards of
the finality check (`tests/checks/finality.py`, `DATAMODEL_CODE_GENERATOR_CHECK_FACT_FINALITY`) watch the same
attributes at run time, but only to learn which models a pass touched and, from a freeze point on, to judge a write
where it is made: at the end of L1 `DataType`, `DataModelFieldBase` and `DataModel` get a `__setattr__` guard for the
fact and presentation attributes of `ATTRIBUTE_FACTS`, the lists those attributes hold become guarded copies (shared
where the originals were shared; they are not `list` exactly and outlive the parse, acting as plain lists afterwards),
and each mutation method of the store (`GENERATION_STORE_MUTATION_METHODS`) runs in an operation scope, so that the
lists it sets are guarded too. With the area off nothing is installed.

Current behaviour that a decision reading the index must allow for:

- Index queries answer over the parsed universe: the models parsers registered (`Parser.results`) plus
  redirected edges, removed ones included, not the module lists that L3–L6 edit (in place, through
  `set_module_models`, which notes nothing: nothing the store derives reads them). A model a later pass builds (a reuse
  subclass, the merged inherited Enum, the generic base class) is registered in the emitted universe only, and
  `retire_model` (`replace_model` for a model built in another's place) records each model that leaves the output
  (duplicates, reused and overridden models, unused models leaving their written module list). Under
  `DATAMODEL_CODE_GENERATOR_CHECK_MODEL_GRAPH`, the written models must equal the emitted universe after render
  preparation.
- A store operation called with `refresh="deferred"` notes the models it changes for the next refresh but does not
  mark the facts dirty, so they stay as they were until another mutation. `drop_union_member_constraints` (msgspec
  `unconstrain_union_members`, slice assignment on `data_types`), `swap_data_type` for the lists that
  `replace_unique_list_to_set` makes sets below the field's type, `apply_const`
  (`process_const()` during collapse) and `use_assignment_for_forward_references` change models this way. Under
  `DATAMODEL_CODE_GENERATOR_CHECK_MODEL_GRAPH`, every refresh that records only the noted models compares its facts
  with a full rebuild.
- The operations that write values the facts do not record neither note models nor mark the facts dirty: a field's
  default (`set_field_default`, and `set_field_runtime_default` with the imports it names), `required`
  (`require_field`), name, original name and aliases (`rename_field`, `set_field_identity`), constraints
  (`set_field_constraints`), extras
  (`set_field_extras`, `set_field_extra`, `drop_field_discriminator`), and the import of a model-level
  `--type-overrides` entry (`override_type_import`, `add_model_import`), and the `Union` or `Optional` that a quoted
  name asks of the types joining it (`drop_union_operator`). An entry written into a field's extras, a discriminator
  dropped from a field's type, an override's import and a dropped union operator are seen by every holder of the dict
  or type.
  A copy takes the name, original name and aliases of the placeholder it replaces, and the other values its caller
  gives, when it is made (`_copy_data_model_field` with `identity` and `FieldCopyFacts`); the writes on a copy's
  type and raw schema default before it is installed (`_copy_resolved_inherited_field`, `apply_override_to_field`)
  stay outside the store.
- Most fact writes after parsing still bypass the store; `scripts/heki_baseline.toml` records them by function.
  Writes to module imports (`ModuleContext.imports`) have no store operation and no contract: they go through the
  import ledger and its runtime check instead, see L6 above.
- Dedup keys (cached on the model, read through `ModelShapes.key`) and model shapes are separate caches, not store facts.

### Placement Guide

Procedure for a new decision:

1. List every fact the decision reads, including facts of models reached through references, bases, variants and
   root models.
2. Look up each fact in the finality table. Put the decision after the pass where the last of them becomes final. If
   that point is in L6, the decision is a cross-module pass, not a per-module one.
3. If a pass that runs earlier needs the decision's result, move the pass that sets the fact earlier (for example,
   split it into a plan computed from facts that are final at that point and an apply step), or move the consumer
   after the decision. Never predict what a later pass will do.
4. Before changing a node, check whether it can have more than one holder. Replace it in its owner through the store's
   mutation APIs instead of writing to it.

<!-- BEGIN AUTO-GENERATED PLACEMENTS -->
| The decision reads | Earliest correct place |
| --- | --- |
| raw keywords of one schema object (`const`, `enum`, `nullable`, `uniqueItems`, extension keys) | L1 at that object, or record them on the field for a later pass |
| names settled by `--model-name-map` or yielding names | after L2 `settle_yielding_names` |
| the names of the models once every model has claimed one (the naming plan) | after L2 `name_models` |
| field set, required or nullable of a model in the same module, without discriminator tags | after that module's `set_one_literal_on_default` |
| a fact of a model in another module that the module loop can still change | L6, after the module loop (facts that settle earlier, such as mapped names, follow their own row) |
| discriminator tags or msgspec ClassVars | L6, after `tag_fields_of_tagged_bases` |
| type overrides | field types of a model in the same module: after that module's `apply_field_type_overrides`; of a model in another module: after the module loop; base classes: after the model's `apply_base_class_type_overrides` |
| bases including the generic base class | L6, after `apply_generic_base_class` |
| class names | L6, after `change_imported_model_name` |
| where a model comes from in its document | after L1, through `location_of(model.reference)`, never from `Reference.path` or a parse path |
| imports or names written in annotations | end of `_finalize_modules`, or at render |
| the target Python or Pydantic version a generated construct needs | any pass: read its row in `_requirements.py` (`python_target_meets`, `pydantic_target_meets`, or `model_target_meets` for the target recorded on a Pydantic model); a new construct gets a row instead of a version comparison |
<!-- END AUTO-GENERATED PLACEMENTS -->

A decision that changes field order, defaults or required state must also run before constructor ordering reads them
(`fix_constructor_field_ordering` and `fix_tag_opt_out_field_ordering`, after the decision phase); when that conflicts with a row above,
step 3 applies.

Each row of the table above is a record of `scripts/decision_homes.py` (`PLACEMENTS`): its two cells, the facts of
`scripts/fact_tables.py` it reads and the passes its place puts the decision after. `tests/test_decision_homes.py`
fails for such a pass that no pipeline table runs or that the place cell does not name, for a pass the cell names that
the record leaves out, and for a fact that is no member of `Fact` or `RenderFact`.

**One home per decision.** A decision that several passes or backends need is one pure function in
`model/_decisions/` over the immutable facts it reads, passed by keyword (or as a frozen record), or, for a decision
over dumped schemas or frozen schema facts, in a pure parser core (`parser/_intersection.py`,
`parser/_null_facts.py`, `parser/_model_shapes.py`); the adapter that reads those facts is the only
code that reads the live objects, and callers are to go through it (readers of the stored `is_optional` move in a later
step). The import boundaries of `scripts/heki.toml` keep the package free of concrete backends and the parser cores free
of everything but the standard library and the leaves they read (`_json_schema.py`, `_model_keys.py`, `_records`,
`_regex_syntax`).
A table that `types.py` reads while it is imported is a top-level leaf instead, as the model package imports
`types.py`: `_requirements.py`, `_constraint_applicability.py` and `_container_kinds.py`.

<!-- BEGIN AUTO-GENERATED DECISION HOMES -->
| Decision | Pure core | Adapters |
| --- | --- | --- |
| the schema a `$ref` with sibling keywords, an inherited property override or, under `--intersect-combined-schema-keywords`, a branch of an `anyOf` or `oneOf` beside keywords stands for: the intersection of its parts, keyword by keyword, keeping the earlier merge wherever it enforces the same (JSON value equality, enum intersection and tightest bounds included); an allOf whose `anyOf` and `oneOf` members hold values is the union of one intersection per combination of one branch of each, at most `BRANCH_COMBINATION_LIMIT` | `parser/_intersection.py`: `intersect_keywords`, `warn_unsatisfiable`, `json_values_equal` (from `_json_schema.py`), `intersect_enum_values`, `intersect_constraint`, `enum_metadata`, `INTERSECTED_KEYWORDS`, `branch_combinations`; `LEGACY_ROWS`, by the option whose off state they are, the rows of 0.86.0 output a parse keeps without `--intersect-allof-keywords` (`legacy-merge-row`, `legacy-lookahead-patterns`, `legacy-all-of-site-form`, `legacy-all-of-null-as-written`) and of 0.88.0 output without `--intersect-combined-schema-keywords` (`legacy-combined-branch-row`, `legacy-enum-outside-type-kept`, `legacy-schema-maps-merged-as-schemas`, `legacy-type-narrowing-override-deferred`, `legacy-type-shape-length-from-max-items`, `legacy-all-of-ref-siblings-ignored`, `legacy-all-of-alias-member-base`, `legacy-all-of-union-null-dropped`, `legacy-all-of-required-names-dropped`) and of 0.100.0 output without `--read-allof-parents-as-their-models` (`legacy-ref-sibling-parent-read-alone`, `legacy-inherited-required-names-unwritten`, `legacy-root-site-members-as-written`), with `kept_legacy_rows`, the options' only policy; the inherited property override: its presentation row `inherited_override_row` and the rows of `--allof-merge-mode` (`inherits_keyword`, which keywords and defaults an override inherits; `merge_inherited_value` and `merge_inherited_keyword`, how one subschema value or keyword merges, rows `override` and `type-shape` of `InheritedRow`; `inherited_positional_tail`) | callers: `parser/_all_of_values.py`, `parser/_inherited_schemas.py`, `parser/_lightweight_types.py`, `parser/_passes/_shared.py`, `parser/_schema_reading.py`, `parser/_schema_validators.py`, `parser/_value_keywords.py`, `parser/jsonschema.py` |
| the form of a one-member combinator site: the one schema member an allOf site is parsed as in its place beside boolean members only, the member and `$ref` of an allOf of one schema member, none of them where the site writes `properties`, and the `$ref` an allOf site names as its one class where its other members and its own keywords are metadata and `nullable` only and no schema validator rule keeps it a model | `parser/_all_of_values.py`: `one_member_site` (`OneMemberSite`: `lone_member`, `ref_member`, `member_ref`, `class_ref`) | callers: `parser/jsonschema.py` (`JsonSchemaParser._parse_all_of_single_ref`, `JsonSchemaParser._parse_all_of_field_item`, `JsonSchemaParser._types_all_of_site`) |
| where a schema object's null comes from (a `type` of null or a `type` list holding null, an `anyOf`/`oneOf` member typed null, `nullable`, a null `enum` value) and what each L1 site reads from it; OpenAPI passes `nullable` under `--strict-nullable` as a fact (a marker the first `_get_data_type` call sets) instead of rewriting `type`; today's disagreeing sites are named `legacy-*` rows, each deleted by its fix (the null decision of the allOf intersection): root models ignore `nullable` (`legacy-root-model-type-only`), references read only a `type` of null (`legacy-ref-target-null-type-only`), root and array sites read `nullable` without `--strict-nullable` (`legacy-root-type-nullable-ungated`, `legacy-array-nullable-ungated`; `allOf` sites read it so by the allOf intersection's null rule, `all-of-own-null`), a copied `nullable` leaves a map without null (`legacy-map-copied-nullable`), an array, a map or an `allOf` of one `$ref` as an item, a value or a union member writes no null (`legacy-item-null-by-form`), a `Literal` enum reads its null value alone (`legacy-enum-literal-value-only`), and OpenAPI's `nullable` counts as a type list only after the type is first built (`legacy-nullable-as-type-list`); the step that writes rendered nullability once at render preparation deletes the three use-site rows (`legacy-nullable-as-type-list`, `legacy-root-model-type-only`, `legacy-ref-target-null-type-only`) | `parser/_null_facts.py`: `resolve_null_facts` (`NullSources`, `NullMode`, `NullFacts`), `null_sources` (the one builder of `NullSources`, which `dump_null_sources` calls with the own `type`, `nullable` and `enum` of a dump and `parser/_schema_object.py:_type_null_sources` with those of a schema object), and the forms converters write null in, `with_null` (`NullForm`) and `null_schema` (also the null member of `JsonSchemaParser._add_nullable_combined_schema_branches` and `parser/_all_of_values.py:all_of_site_schema`) | callers: `parser/_schema_reading.py` (`_enum_entries_skip_null`), `parser/_value_keywords.py`, `parser/avro.py`, `parser/graphql.py`, `parser/jsonschema.py`, `parser/protobuf.py`, `parser/xmlschema.py` |
| whether a type's rendered hint, or the annotation a field writes around it, includes None, and the None a reference keeps after model merges: where the None of a type comes from is one record on the type (`TypeNull`), which each merge writes with the null of the schema every moved reference named, in both directions; row `legacy-merged-reference-null`: a reference whose schema admits null takes the null of the model it names after the merge, unless `--keep-reference-null-on-merged-models` makes the merges record that null as the one the reference keeps (`TypeNull.keeps_named`, passed by `parser/_passes/_shared.py:merge_duplicate` and `subclass_duplicate` and read by `_target_binding.py:_Binder._reference_null`) | `model/_decisions/nullability.py`: `rendered_nullability`, `takes_member_null`, `takes_item_null`, `member_null`, `field_renders_none`, `reference_null`, `reference_adds_null` (record `TypeNull`) | callers: `_target_binding.py`, `model/_field_imports.py`, `types.py` |
| whether a member of a union is the None it adds: the type None without members of its own | `types.py:_is_plain_none` | callers: `parser/_field_copies.py`, `parser/_passes/imports.py`, `parser/_value_keywords.py`; not routed: `types.py` (`DataType._is_bare_none`): the bare None a hint writes has no alias, reference or callable either |
| how a data type writes its type hint, and the base hint of RootModel generics: one expression of its tree (`TypeExpr`: `TypeLeaf`, `RefLeaf`, `TypeApply`) that one renderer writes through the backend hooks of its nodes (`_get_wrapped_reference_type_hint`, `_wrap_discriminator_type_hint`, `_CONSTRAINED_TYPE_TO_BASE`, the container orders, the `type_hint` of a class that writes its own); names, quotes and None are read when it is written | `types.py`: `type_expr_of`, `render_type_expr` | callers: `parser/_passes/render_prep.py` |
| which class an enum is written as: under `--keep-enum-member-values` a value base (`IntEnum`, `StrEnum`, `(T, Enum)`) only when it keeps every member value, else `Enum`; without it the 0.86.0 base of the schema type unless that base refuses a member (`legacy-value-base-changing-a-member`); merged enums keep today's kinds as named `legacy-*` rows, and msgspec keeps the 0.86.0 base where it could not decode that `Enum` (`legacy-msgspec-decodable-value-base`, until msgspec Enums are decided as a whole; capability `DataModel._DECODES_MIXED_ENUM_VALUES` through `model/output.py:OutputModelContext.decodes_mixed_enum_values`) | `model/_decisions/enum_kind.py`: `decide_enum_kind` | callers: `parser/_passes/modules.py`, `parser/graphql.py`, `parser/jsonschema.py` |
| the builtin type the members of an enum are instances of, its value base: the `T` of the `(T, Enum)` that `--use-subclass-enum` writes, or the `str` and `int` of a `StrEnum` and an `IntEnum`; it tells whether the members equal their values (the keys of discriminator choices), which constraint keywords a type that names the enum takes and which values msgspec decodes; row `legacy-merged-enum-specialized-only`: merging the enums that a model inherits reads the class of the first alone (`StrEnum`, `IntEnum`) | `model/enum.py`: `enum_value_base` (rows `EnumValueBaseRow`) | callers: `parser/_all_of_values.py`, `parser/_passes/modules.py` |
| whether an enum is written as a `Literal`, and the form an enum site writes (its const, a `Literal` or an Enum class) | `model/_decisions/enum_kind.py`: `enum_as_literal`; the site form: `parser/jsonschema.py:JsonSchemaParser._enum_site_form` (the const beside the enum, then `should_parse_enum_as_literal`, else the class) | callers: `parser/_value_keywords.py`, `parser/graphql.py` |
| whether an enum accepts the values of its type that it does not list (`--open-enums`: the `x-extensible-enum` or `x-ms-enum` `modelAsString` marker beside its `enum`, else `all` for two or more values; a const beside it keeps it closed), and the base an open Enum class takes in place of its `Enum`, `StrEnum` or `IntEnum` (`--open-enum-base-class-map`) | `model/_decisions/enum_kind.py`: `enum_open_marker`, `enum_is_open`, `open_enum_base` | callers: `parser/base.py`, `parser/jsonschema.py` |
| which constraint keywords each emitted type takes in each output model, which keywords a declared schema type holds (a string reads `minItems`/`maxItems` as its lengths), which JSON kind each keyword applies to, the `con*` and `msgspec.Meta` arguments, the classes that enforce a zero bound and the values decoded from base64 text that carry their constraints; which declared keywords a field writes (a number keyword when a number value of the emitted type meets it, a string keyword when the type takes it) and which it leaves out with a warning; the keywords a type enforces itself by its zero-bound class or its literal values, which `--omit-redundant-constraints` leaves out at every position, the zero bound a field form keeps on its type, the `Decimal` of `--use-decimal-in-field-forms`, the `EncodedStr` of `--use-encoded-str-for-constrained-base64`, the `StrictStr` it decodes under `--use-strict-str-for-base64`, the reading by kind of `--read-length-keywords-by-type` (the options as the record `ConstraintOptions`); which types count the keys of a map they replace, a mapping class or a type the generator cannot classify, and so take its property counts (`counts_keys`, under `--type-overrides-replace-whole-type`), by the mapping classes of each output (`OutputKeywords.mapping_classes`), whose keys `msgspec.Meta` also checks as a length; why a field drops its constraints when it is written (a self-reference outside a container, a strict type with arguments, `AnyUrl`, the number constraints of a `None` type, in the Pydantic outputs the keywords no value of a type whose values are the instances of models takes) and the float `multipleOf` divisors msgspec checks inexactly; how a field assembles its constraints, one rule for an object property and a root field (the declared keywords it reads, an array's whatever the options and the others under `--field-constraints` and not beside a model or an enum class; the hostname pattern, the property counts of a map, the item counts of an array (a field whose type is no array takes none, nor does a root beside a model: `can_hold_array`; nor does one whose schema declares types without an array: `admits_array`) and the lengths a fixed tuple leaves out, none of the keywords and item counts for a heterogeneous type list but the `uniqueItems` its array member reads, then what it records), whose site facts are the rows of `_ConstraintSite` (a root is the model its schema becomes, so it reads the keywords beside a `$ref`, a combinator or an object too; a type list of number kinds keeps its shared bounds on a property, whose type leaves them out; a root always holds a constraints record); rows `legacy-consumed-at-object-property`, `legacy-property-counts-beside-models`, `legacy-root-tuple-lengths`, `legacy-root-records-by-option`, `legacy-all-of-root-format-kinds`, `legacy-undeclared-keywords-off-literal`, `legacy-override-keeps-string-keywords`, `legacy-class-override-keeps-container`, `legacy-anyurl-keeps-string-keywords`, `legacy-format-types-drop-string-keywords`, `legacy-reference-takes-every-keyword`, `legacy-length-keywords-across-kinds` keep today's disagreeing sites | `_constraint_applicability.py`: the `OutputKeywords` rows `BASE_OUTPUT`, `PYDANTIC_OUTPUT`, `MSGSPEC_OUTPUT`; `listed_type_keywords`, `unlisted_type_keywords`, `shape_keywords`, `key_count_keywords`, `member_keywords`, `literal_number_keywords`, `DeclaredKinds`, `kind_keywords`, `declared_keywords`, `other_kind_keywords`, `split_declared_keywords`, `declared_string_keywords_taken`, `length_reading`, `untaken_values`, `undeclared_keywords_taken`, `property_consumed_keywords`, `keyword_kinds`, `all_of_root_keyword_kinds`, `format_keyword_form`, `constrained_type_keyword_order`, `shape_meta_keywords`, `meta_keywords`, `overridden_declared_constraints`, `resplit_overridden_constraints`, `untaken_minimums`; `ConstraintOptions`, `enforced_keywords`, `literal_enforces_every_keyword`, `writes_beside_literal`, `literal_met_keywords`, `field_form_zero_bound`, `decimal_field_form`, `strict_decimal_multiple`, `encoded_str_field_form`, `strict_encoded_str`, `length_keywords_by_type`, `render_drop`, `none_type_keywords`, `inexact_float_divisor`, `engine_pattern_types` | callers: `model/base.py`, `model/msgspec.py`, `model/pydantic_base.py`, `model/pydantic_v2/base_model.py`, `model/pydantic_v2/types.py`, `parser/_all_of_values.py`, `parser/_inherited_schemas.py`, `parser/_schema_validators.py`, `parser/_type_overrides.py`, `parser/_value_keywords.py`, `parser/jsonschema.py`, `types.py` |
| the keys deduplication and reuse compare models by (the rendered model and its imports, the rendering with referenced names masked, the union tags taken before any merge, the referenced models compared pairwise, the reuse candidate key and the stdout fingerprint; the type alias of an item-count site, an array that was inline up to 0.89.0, is compared only with other such aliases, so the models those releases wrote group as they did); rendering for a key writes nothing, as `model/base.py:DataModel._prepare_dedup_key` first decides a root model's sequence interface and writes the nullability the field types render; today's disagreeing users are named `legacy-*` rows, replaced by keys over model facts (#4834, #4816): same-name deduplication leaves union tags out, renders models under their own class name, redirects root models that name the model of their own name and tells bases apart by type hint (`legacy-same-name-dedup`), collapse-reuse skips root models, renders each round anew and tells bases apart by reference (`legacy-collapse-reuse`), tree scope compares root models (`legacy-tree-scope`), and `--reuse-model` skips root models only under `--collapse-root-models` (`legacy-reuse-model`); every user but collapse-reuse compares the key the parse's memo kept for a model in an earlier pass, which only render-cache invalidation drops (`legacy-stale-dedup-keys`); which model of a group of duplicates stays canonical, keeping its name and its place: a model created to yield its name yields that place too, a site model in same-name deduplication and a yielding model (a model of a typed map value) for every other user, recorded once those names are settled | `parser/_model_shapes.py`: `ModelShapes` (`ShapeRow`, `ShapeSource`), `skips_root_model`, `reuse_candidate_key`, `stdout_fingerprint`, `STALE_DEDUP_KEYS`, `ReuseGroups` (`site_models_last`, `typed_map_values_last`, `yields_to`, `canonical_pair`) | callers: `parser/_passes/_shared.py`, `parser/_passes/plans.py`, `parser/_passes/settle.py`, `parser/_stdout_repair.py`, `parser/base.py` |
| what becomes of a duplicate that deduplication or reuse found, in the slot of the user that found it: it leaves the output and every user, in any module, names the equal canonical model and records the null of the schema it named; a duplicate that reuse removes instead of subclassing it keeps the tags of the unions that named it (`keeps_duplicate_tags`), and the children of a merged model take their bases once each as the user's row tells them apart (`ShapeRow.base_dedup`); after a merge or a subclass, every model that inherits the canonical model or the subclass, however distant, and whose bases Python would refuse (a base twice, an order C3 cannot merge: `model/base.py:python_base_classes`, not for a TypedDict, which merges its bases itself) lists them once each, descendants first (`settle_python_bases`); reuse removes an Enum, the model of a typed map value, every duplicate under `--collapse-reuse-models` and, in tree scope, every duplicate the output's models cannot inherit (`SUPPORTS_TREE_SCOPE_REUSE_MODEL_INHERITANCE`), and makes any other an empty subclass of the canonical model in its place, which the users of its module (of every module under single-model splitting) name; the canonical model records each duplicate merged into it either way, read by `replace_merged_unique_list_to_set` | `parser/_passes/_shared.py`: `merge_duplicate`, `removes_reuse_duplicate`, `subclass_duplicate`, `merged_models`, `settle_python_bases`; the path suffix of the subclass, `model/base.py:_REUSE_PATH_SUFFIX` (written by `DataModel.create_reuse_model`), and the model it replaced, `DataModel.reused_reference` (read by `_target_binding.py:_Binder.source` and `_Binder.reused`, wherever a later step moved either model) | callers: `parser/_passes/modules.py`, `parser/_passes/structure.py` |
| which values of a `const` or an `enum` meet the length, bound and `multipleOf` keywords beside them that the field does not write (the `Literal` of a Pydantic field or root that writes a keyword keeps its values), and which keywords the values decide, so msgspec leaves them out silently; no value left keeps them as written with the unsatisfiable warning | `_constraint_applicability.py`: `literal_check`, `LITERAL_DECIDABLE_KEYWORDS` | callers: `parser/_value_keywords.py` |
| whether a JSON value is a number: an int or a float, a `bool` being none (the generated runtime keeps its own copy, `_runtime/model_codecs/media.py:json_number`, as it never imports the generator) | `_constraint_applicability.py:json_number` | callers: `_recommend/_signals.py`; not routed: `_option_names.py` (`toml_text`): the dispatch that tells a bool before a number; `_json_schema.py` (`literal_value_kind`): not yet routed: the kind of a value, which the JSON equality of a number reads, as the constraint leaf does not import that leaf |
| whether a JSON value is an integer: an int, a `bool` being none (the generated runtime keeps its own copy, `_runtime/model_codecs/media.py:json_integer`) | `_constraint_applicability.py:json_integer` | callers: `_builtin_formatter.py`, `parser/_value_keywords.py`, `types.py`; not routed: `_client/protocols.py`, `_client/config.py`, `parser/avro.py`, `python_literal.py`, `_target_binding.py`: an int of exactly the `int` class (`type(value) is int`) refuses its subclasses too |
| the least or greatest integer that a `ge`, `gt`, `le` or `lt` bound admits, as the `ge` or `le` that says so: the ceiling or floor of the bound, one more or less for an exclusive one; the schema models read the decimal that is written (`arithmetic="exact"`), the check of a msgspec union reads the float it is (`arithmetic="float"`, row `legacy-msgspec-float-bounds`), or the decimal the schema writes under `--read-msgspec-union-bounds-exactly` (`union_bound_arithmetic`) | `_constraint_applicability.py`: `integer_bound`, `union_bound_arithmetic` | callers: `model/msgspec.py`, `types.py` |
| whether the instances of a model hash by value: a set item model keeps the builtin hash of its class where the backend lets set item models keep it and no `--additional-imports` may shadow the builtin annotations, the first class of its chain (the model and the generated models it inherits from, walked over the reference graph) that sets `frozen` freezes it, every class of the chain is the backend's own class without a custom base class, class code or custom templates, and the values validated for each field hash as builtin values; any other set item model hashes by identity (`__hash__ = object.__hash__`); a dict key that names a root model whose chain does not freeze it, and that checks nothing beyond its root type, takes the root type; an array can be a set where some value of its items hashes (a list, sequence, set, dict or mapping as it is written takes none, a tuple one where each position does, a union one where a member does, None and any other type do, a model whose instances never hash none: a TypedDict, a dataclass or msgspec Struct that compares by value without being frozen, without `unsafe_hash`, class code, a custom base class or templates, and a RootModel written as an alias) | `model/_decisions/hashability.py`: `set_items_may_keep_builtin_hash`, `keeps_builtin_hash`, `frozen_by_config` (`HashClassFacts`), `dict_key_takes_root_type`, `field_value_hashes`, `value_hashes` (`ValueHashFacts`), `set_items_can_hash` (`SetItemFacts`), `instances_never_hash` | callers: `model/base.py`, `model/pydantic_v2/base_model.py`, `parser/_passes/_shared.py`, `parser/_passes/backend_config.py` |
| whether `--collapse-root-models` keeps a root model named at a site that names it or inlines it there (it stays named without a root field, when a model-level `--type-overrides` key replaces it, where the text of an `x-python-type` names it, when circular, with runtime object rules, as the item of a set or frozen set where no value of its root type hashes, as the `Literal` type alias of an enum under `--keep-enum-literal-aliases`, with constraints its holder's type would not carry (the type alias of an item-count site, an array that was inline there up to 0.89.0, keeps its counts itself, so only the models it reaches count), with a constrained map, under `--field-constraints` with constraints beside a dict, union or list of the holder (unless, under `--collapse-constrained-root-models-as-annotated`, the member, item or value it is takes a string type that writes them in `Annotated`), where its root type names a model other than such an alias and no name strategy is set, and as a list item where the parser does not collapse those, which GraphQL does not), and whether the later holders of a root model that the `parent` strategy collapsed at its first holder name its inner model too; row `legacy-predicted-rename` keeps such a root model for its later holders, as 0.86.0 did, where the run renames colliding types and both models are written in one module, until `settle_kept_parent_roots` reads the final class names | `model/_decisions/collapse_eligibility.py`: `keeps_root_model_named` (`CollapseSiteFacts`, `KeepRule`), `later_holders_follow` (`LaterHolderFacts`) | callers: `parser/_passes/modules.py` |
| how the constraints of two fields overlay (the overriding values win): the class of the result comes from the first given argument (inherited field copies) or the first `ConstraintsBase` (collapsing root models, `ConstraintsBase.merge_constraints`) | `model/base.py:_overlay_constraints`, rows `first-given` and `first-constraints` | callers: `parser/_field_copies.py` |
| whether a root field constrains its value: row `declared` when its constraints set a value (`ConstraintsBase.has_constraints`), row `with-consumed` also when its type or a direct member of it writes a keyword itself | `model/base.py:_has_root_field_constraints` (`_RootConstraintRow`) | callers: `_target_binding.py`, `parser/_passes/modules.py`, `parser/base.py` |
| the kind of a JSON value (a bool is no int) and its JSON type, none for a value outside JSON, which only a schema built in Python holds; row of `json_type`: outside JSON a Decimal is a number and any other value an array | `_json_schema.py`: `literal_value_kind`, `json_value_type`, `json_type` | callers: `_client/pagination.py`, `_client/polling.py`, `_target_binding.py`, `model/_decisions/enum_kind.py`, `model/_decisions/literal_default.py`, `model/_decisions/msgspec_str_like.py`, `model/_decisions/tag_value.py`, `parser/_passes/imports.py`, `parser/_schema_reading.py`, `parser/_str_like_unions.py`, `parser/_value_keywords.py`, `parser/avro.py`, `parser/jsonschema.py` |
| the kind of a const or enum value, the kinds of the members an enum class holds (its value base, or the values as written without the aliases of earlier members), and whether a `Literal` or a msgspec tag holds it, so which values a type is written in place of, admitting others | `model/_decisions/enum_kind.py`: `enum_member_kinds`, `is_literal_kind`, `is_tag_kind`, `values_no_literal_holds`, over `literal_value_kind` (the row above) | callers: `model/_decisions/literal_default.py`, `model/_decisions/tag_value.py`, `parser/_passes/imports.py`, `parser/_tag_plan.py`, `parser/_value_keywords.py`, `parser/jsonschema.py` |
| the JSON equality of two values: a bool is no number, `1 == 1.0`, NaN equals NaN, arrays and objects item by item, an instance of a subclass of `int`, `float` or `str` (an `IntEnum` or `StrEnum` member of a schema built in Python) as the value of that type it holds, a value outside JSON equal to nothing; it is the equality of their keys, by which values are also found; the rows of enum member lookups are the parameters of the key: `legacy-exact-type-key` (`exact_types`) and `legacy-python-equality-fallback` (`python_items`) | `_json_schema.py`: `json_value_key`, `json_values_equal` | callers: `model/enum.py`, `parser/_all_of_values.py`, `parser/_inherited_schemas.py`, `parser/_intersection.py`, `parser/_schema_validators.py`, `parser/jsonschema.py`; not routed: `model/pydantic_v2/root_model.py` (`RootModel.add_literal_validation`): the JSON literal check a generated root model carries writes its own key, as generated code cannot import the home |
| discriminator tags: which value tags a union variant (L1 branch literals, L5 tag fields, L6 redeclared tag fields), which field holds the tag property, which schemas a mapping path names, which value a mapping key names, how tags are told apart, and the `tag` and `tag_field` of a msgspec Struct; today's disagreements are named `legacy-*` rows, each deleted by its fix: the L6 redeclared tag field read only as a one-value `Literal` (`legacy-literal-only`), the tag field of a nested or inline variant read without the root model its type names (`legacy-nested-root-model-tag`), `1 == True` at L5 and L6 but not at L1 (`legacy-python-equality`), the redeclared tag field picked in string-hash order when both its names are tag fields (`legacy-hash-order`), msgspec `tag_field` by Python name without `--use-msgspec-tagged-unions` (`legacy-python-name`), the L1 tag property replacing a declared one (`legacy-literal-property-replaces-declared`), the wider mapping-path keys of the msgspec layout prediction (`legacy-any-key`), and a variant a mapping names taking only its keys, not the other values its tag field admits, without `--use-unmapped-variant-tag-values` (`legacy-mapped-tags-only`); a variant whose tag field admits several values takes those no mapping key and no other variant claim (`own-field-values`), a msgspec Struct, which takes one tag, only where they are one or where it has no name (an inline variant); a null the tag field admits is no tag at L5 | `model/_decisions/tag_value.py`: `field_tag`, `variant_tags`, `tag_field_matches`, `tag_field_kept`, `redeclared_tag_field`, `mapped_tags` (`mapping_path_keys`, `schema_path_keys`), `mapping_key_tag`, `tag_key` (`same_tag`, `same_tags`, `distinct_tags`), `union_tag_values`, `tagged_union_discriminator`, `struct_tag_field`, `struct_tag_conflicts`, `struct_tag_clash`, `struct_tag_options`, `struct_discriminator_tag`, `enum_tag_literal`, `enum_tag_members`, `enum_tag_as_values` | callers: `_client/codec_plan.py`, `model/msgspec.py`, `parser/_passes/_shared.py`, `parser/_passes/cross_module.py`, `parser/_passes/modules.py`, `parser/_tag_plan.py`, `parser/_union_tags.py` |
| the tag plan: which fields are union sites (a discriminator object naming a property), and what the tag passes recorded in a parse (the tags each variant keeps from the first union that tags it, or under `--merge-shared-variant-tags` every tag the unions give it, read from every union once the variants it nests have tags, the inline variants that take the tag they inherit, the fields a union with a reused variant annotates, the msgspec unions that wait for later modules, what became of the structs below tagged bases, and the union tags reuse compares); each pass keeps its slot, so today's timing is named `legacy-*` rows, each kept for good as the default output (fix `keep` in the table below): a union is tagged when its module is processed (`legacy-decide-in-union-module`), a variant keeps the tags of the first union that tags it (`legacy-tag-from-earlier-union`), the inline variants are decided at the first collapse or apply that asks (`legacy-inline-variants-at-first-ask`), L4 layout flattening reads a superset of the msgspec tag fields (`legacy-predicted-tag-names`), and the union `--collapse-root-models` inlines as list items is checked by the Python names of its variants' tag fields where L5 checks one that writes `discriminator=` by the schema's names (`legacy-collapse-python-name-mode`); the L5 decisions, which the passes write through the store in the order they read them: whether a union can be tagged, the Python name of its tag field, the tags of each variant and the form each tag field takes, which msgspec unions take struct tags, and which `discriminator=` Pydantic cannot build once every module wrote its tags (the lone variant of a union without a tag, a variant whose tag field admits None or reads its tag through a RootModel on a target before Pydantic 2.13, a variant whose root has a default, two choices that hold one tag in the tag fields that were written); the L6 decision, which L6 writes the same way, base by base in the order of the reference graph: which msgspec structs below tagged bases take the tags their fields redeclare, opt out of the tag they inherit, or declare the fields of their bases; the class constants of a backend these read are the rows of `TagCapabilities` (`variant_takes_tag`, `writes_argument`, `struct_tags`, `bool_tags`, `literal_holds_members`, `flattens_layouts`), a variant's from its own class | `parser/_tag_plan.py`: `UnionSite`, `union_site`, `iter_union_sites`, `TagPlan` (`VariantTags`, `UnionTagDecision`, `inline_variant_tags`, `merged_variant_tags`, `record_variant_tags`, `record_collapsed_tags`, `record_settled`), `TagCapabilities` (`tag_capabilities`), `site_names`, `shared_site_names` (`field_namer`), `_SiteReading` (`_site_reading`, the mode columns `_SITE_MODES` by `writes_argument`, `site_mode`), `collapsed_item_site`, `_tag_fields_of` (the fields of a variant that hold the tag property: those it declares, `_own_tag_fields`, then those it inherits, `_inherited_tag_fields`, model by model in an order of `TagFieldOrder`: `nearest-first`, with the rows `legacy-root-most-first` and `legacy-direct-bases-first`; the models in that order are `_inherited_models`, whose root-most order is `model/base.py:_walk_bases_first`, the walk of `DataModel.iter_all_fields`), `site_validity` (`has_any_variant`), `nested_variant_tags`, `UnionView` (`TagReading`), `iter_tag_field_decisions` (`KeptTagField`, `RetypedTagField`), `mapped_struct_tag`, `appended_takes_struct_tag`, `tag_msgspec_unions` (`MsgspecUnion`), `settle_site` and `iter_unbuildable_inlined_unions` (`_settle_choices`, `_shares_written_tag`, `_variant_carries_tag`, `_class_tag_field`), `iter_struct_tag_decisions` (`StructTagDecision`), `declared_union_tags`, `possible_tag_names` | callers: `parser/_passes/cross_module.py`, `parser/_passes/modules.py`, `parser/_passes/plans.py`, `parser/_passes/structure.py`, `parser/base.py`, `parser/jsonschema.py` |
| the type a const takes, and the default, required and nullability of a field fixed to one value: by its `const`, by one `Literal` under `--use-one-literal-as-default`, or as a discriminator tag (an optional tag is its field's default where Pydantic rejects one, a tag whose type L5 writes is required); today's disagreements are named `legacy-*` rows, each deleted by its fix: a required or defaulted const drops the null its schema admits (`legacy-const-drops-null`, #4873), an optional const that no `Literal` holds is not nullable either (`legacy-const-without-literal-not-null`), a msgspec const is never nullable and takes no default (`legacy-msgspec-const-not-null`), and a one-literal default drops the null of a `type` list that a tag keeps (`legacy-one-literal-drops-type-null`) | `model/_decisions/literal_default.py`: `decide_literal_default`, `const_type` | callers: `model/base.py`, `model/msgspec.py`, `parser/_passes/modules.py`, `parser/_value_keywords.py` |
| which members a union holds, in which order, whether it writes None itself, and how it writes them: each builder passes its row (`declared` for the jsonschema and OpenAPI builders, `ordered` for msgspec field hints with None and `UNSET` as members), render preparation rewrites the union around a quoted container under `flattened` (a member that only groups its members gives them its place, and every member's None moves to the union), every `DataType` drops a member that admits any value and null beside another member and takes its None (`constructed`), and rendering keeps each written member once and takes over the None of its members; today's disagreements are named `legacy-*` rows, each deleted by its fix: the branches beside `array` of a type array go before it (`legacy-non-array-first`), the member collapse replaces goes last (`legacy-replacement-last`), the GraphQL union template writes `Union[...]` whatever the union operator (`legacy-graphql-template`), rendering compares a member's text before stripping its None (`legacy-dedup-before-strip`), and Pydantic writes `MISSING` after the rendered hint, keeping a union in it nested (`legacy-missing-appended`) | `model/_decisions/union_assembly.py`: `assemble_union` (`MemberFacts`, `UnionPolicy`, `UnionPlan`), `merge_members`, `join_union` | callers: `_target_binding.py`, `model/msgspec.py`, `model/pydantic_v2/base_model.py`, `parser/_passes/type_aliases.py`, `parser/generation.py`, `parser/graphql.py`, `types.py` |
| the type of an object map: one dict with the key type of its patterns or `propertyNames` and the union of the value types of its key classes, the null and the other types of its type array (an L1 builder over raw keywords of the map object, not a pure core); an `additionalProperties` schema that asserts something admits the keys outside the patterns, which makes the keys those of `propertyNames` or `str`, except for msgspec, which keeps its 0.86.0 type until msgspec union fallbacks are decided as a whole (capability `DataModel._DECODES_VALUE_UNIONS` through `model/output.py:OutputModelContext.decodes_value_unions`) | `parser/jsonschema.py:JsonSchemaParser._parse_object_map` | callers: `parser/_object_maps.py`, `parser/jsonschema.py` |
| what the class body writes after a field's annotation (its call, its default, or nothing) and what that gives the model's constructor (a default value or factory, whether the field takes part, whether it must be given a value: required, its default not kept beside it under `--use-default`), per output row (`model`, `dataclass`, `pydantic-dataclass`, `msgspec`), classified when a pass reads it; row `legacy-stdlib-annotated` (a stdlib dataclass `field(...)` under `--use-annotated` counts as unassigned); the written assignment is read with the nested-model default factories it has then, before L6 records the recursive paths that drop them (`legacy-nested-factory-at-read`) | `model/_decisions/assignment.py`: `classify_assignment`, `participates_in_constructor`, `excluded_from_init`, `requires_value`, `struct_assigned`, `written_data`; the record `model/_render_plan.py:AssignmentFacts`; `model/base.py:_default_state` (a default is none given, `None` or another value: `DefaultState`) | callers: `model/dataclass.py` (`_has_constructor_default`): it reads nested mapping defaults and skips rendering structured values, which is left out of this decision; `_target_binding.py`, `model/dataclass.py`, `model/msgspec.py`, `model/pydantic_base.py`, `model/pydantic_v2/base_model.py`, `model/pydantic_v2/dataclass.py`, `parser/_passes/_shared.py`, `parser/_passes/defaults.py` |
| which model or field an option keyed by a class name, `<class>.<field>` or a field name applies to, per option at the pass that reads it and under the names models have there: the order of the keys (`<class>.<field>` before `field`), the class part of a key (the pairs it splits into at its dots: row `every-dot`, `first-dot` for `--type-overrides`), model-level against scoped `--type-overrides` keys, and which of a model's names the class part is compared with (`class_key` rows `predicted`, `reference-name`, `original-name`, `class-name`, named where a model is looked up; `model_type_override` row `class-name` for a model-level `--type-overrides` key, read by the removal, the references and the bases alike); row `legacy-reparse-for-final-names` keeps the options read while models are built on the name a model is created under, and parses again with the final names when a yielding name that their keys name changed; a key of those options that names the name a rename after L2 (`GenerationStore.rename_model`) gave a model also names that model: the run records the name by the path the model had at L2 and parses again, and the lookups of that path compare the key with it after the name of their row, the template data of the name joining that of the path; the class-name keys of `--model-name-map` name the models of the output without them: a generation run generates the input without them first and translates each to the model it names there, by schema path, and every other name that model had there stays free only for the models that end that run with it | `_user_keys.py`: `field_keys`, `class_field_key`, `class_key`, `ClassScope`, `scoped_key`, `first_present`, `first_given`, `mapped_base_class`, `template_data_keys`, `model_level_type_override`, `model_type_override`, `type_override_classes`, `ConstructionKeys`, `class_name_keys`, `model_name_path_keys`, `translate_class_keys` (over a `ModelNameRecord`, to `ModelNameKeys`) | callers: `_generation.py`, `model/base.py`, `model/scalar.py`, `parser/_field_copies.py`, `parser/_passes/_shared.py`, `parser/_passes/modules.py`, `parser/_passes/plans.py`, `parser/_type_overrides.py`, `parser/base.py`, `parser/jsonschema.py`, `parser/openapi.py`, `reference.py` |
| whether a model keeps the keys it does not declare (`extra='allow'`), forbids or ignores them: read from the template data of the model (`DataModel.extra_template_data`, where the parser stored what the schema's `additionalProperties` and `unevaluatedProperties` say), where `extra_fields` and `allow_extra_fields` come before the schema's keywords | `model/_decisions/extra_keys.py`: `get_config_extra` | callers: `model/pydantic_v2/_config.py`, `parser/jsonschema.py` |
| where a run's remote lock lives and its policy: the lockfile option or `datamodel-codegen.lock` in the default directory (the directory of the pyproject.toml the command line read, or that `load_pyproject_config()` read for the config of `generate()`; else the working directory on the command line and the caller's directory in `generate()`), its literal path (the lexical form from the caller's directory, the working directory on the command line, in every run) and its canonical path (the resolved form of the literal one, which every run opens, checks and publishes to), and update, locked, verify or inactive | `_lock_plan.py`: `default_lock_parent`, `remote_lock_plan`, `owns_lock_update`, `models_lockfile` | callers: `__main__.py`, `_api_generation.py`, `_facade.py`, `_generation.py`, `_target_cli.py` |
| how a remote lock update is staged for the publication journal: the held directory it is published into, its private staging (`.datamodel-codegen-lock-`) and the staged file | `remote_lock.py`: `_open_lock_staging`, `_staged_lock` | callers: `__main__.py`, `_api_generation.py`, `_generation.py` |
| how a generation's output and model metadata are staged for the publication journal: their private staging, the options that write there (`output`, `emit_model_metadata`), the held directory each is published into (an output that is an existing directory at its root, else its parent), an output that is an existing directory staged as an empty directory (as the models of a target are through `staged_artifact_path`), and the staged files paired with their targets (a staged directory file by file, nothing staged pairs nothing); the concrete roots (each artifact's resolved path and concrete parent) are bound when the caller plans the run (the command line when it plans the job, `generate()` when it stages); the model metadata pairs as staged, so one that is missing when a run publishes fails the publication of every file | `_publication.py`: `artifact_roots`, `stage_outputs`, `StagedOutputs`, `StagedArtifact` | callers: `__main__.py`, `_generation.py` |
| where a private staging directory beside a target goes, on the filesystem the target is published to: in the deepest existing parent of the target (a relative target joined to the caller's directory), or beside the output `around` that contains the target, so a render writes nothing into that output | `_publication.py`: `staging_directory_for` | callers: `_api_generation.py` (`_staging`); not routed: `_api_generation.py` (`_stage`): it stages in the anchor `publication_anchor` holds; `_target_selection.py` (`_render`): a render directory under the working directory |
| where an artifact is staged in its private staging directory: under the target's name, or a default name (`output`, `model-metadata.json`) for a target without one, created as an empty directory when the caller asks | `_publication.py:staged_artifact_path` | callers: `_api_generation.py` |
| the encoding a generated file of a target run is written in and read back in: models and Python files (`.py`, `.pyi`) in the model encoding, other text as UTF-8; the planner writes the files of a target in it, and the generation payload, `generate()`'s returned texts and `--check` decode rendered files in it | `_api_generation.py`: `file_encoding`, `artifact_text` | callers: `_target_cli.py`, `_target_selection.py` |
| the encoding of the text Ruff reads and of the code and messages it writes: UTF-8, as Ruff reads and writes UTF-8 only; a file written in another encoding is held as UTF-8 while Ruff formats it and written back in its encoding, and the files of a target are staged for Ruff in UTF-8 | `format.py:_RUFF_ENCODING` | callers: `_api_generation.py`, `format.py` (`CodeFormatter._ruff_check`, `CodeFormatter._run_ruff_command`, `CodeFormatter.apply_ruff_check_and_format`, `CodeFormatter.apply_ruff_formatter`, `CodeFormatter.apply_ruff_lint`, `_held_as_utf8`); not routed: `format.py` (`_read_by_ruff`): it reads `utf-8-sig`, as Ruff skips a byte order mark |
| the deepest existing ancestor of a local path: rows `directory` (an existing directory: the publication anchor, the remote lock's temporary file, a watch root) and `exists` (any existing path: the parents a publication creates are the ones below it); the deepest existing path above a path a run creates must be a directory (`creation_root`: private staging, and the check of `generate()`, the command line and the target runs that the output, the model metadata and a lock update can be created, which names a regular file there or a root that does not exist); a root that fails the test (a missing drive) is returned (the watcher) or raises the caller's error (the remote lock; `missing_root`, which names the root, for the publication walks) | `_paths.py`: `existing_ancestor`, `missing_root`, `creation_root` | callers: `_generation.py`, `_publication.py`, `remote_lock.py`, `watch_dependencies.py` |
| where a local path is published: its concrete parent (its parent with `~` expanded and symlinks resolved) joined with its last component as written; the journal binds staged files to it and checks it again on Windows, the remote lock commits to it, the watcher watches it beside the lexical and resolved forms, the target coordinator stages, shares and collision-checks models at it, and the command line and `generate()` anchor staged output and model metadata at the concrete parent | `_paths.py`: `concrete`, `concrete_parent` | callers: `_api_generation.py`, `_generation.py`, `_publication.py`, `remote_lock.py`, `watch_dependencies.py`; not routed: `_target_cli.py` (`_stage_implementations`): it resolves an existing services directory to compare it with the output root |
| the lexical and the resolved form of a path an option or a caller spells: `~` expanded and a relative spelling joined to the caller's directory (or the working directory), then its dot components folded as written (lexical, symlinks kept) or its symlinks resolved (resolved: a symlink loop stays as written on every Python version, and an existing path whose links lead to nothing that exists, such as `/dev/stdin` reading a pipe, keeps its lexical form); the path checks of `generate()`, the command line and the target coordinator compare these forms, the watcher records the lexical form, staging is placed from them, and the command line reads its path options and `load_pyproject_config` its start path in the resolved form | `_paths.py`: `lexical`, `resolved` | callers: `__main__.py`, `_api_generation.py`, `_cli_config.py`, `_generation.py`, `_lock_plan.py`, `_project_config.py`, `_publication.py`, `watch_dependencies.py` |
| how two local paths relate: they overlap when one lies inside the other or is the other, compared as written (`Path.is_relative_to` either way; one inside the other is `Path.is_relative_to` itself), and they name one file when both exist and reach one inode; the callers choose the forms they compare (lexical, resolved or both) and what an error of the filesystem means (the path check of `generate()` and of a direct command raises it; the job and lock checks of the command line, the watcher and the journal's rollback take it as no match) | `_paths.py`: `overlaps`, `same_file` | callers: `__main__.py`, `_api_generation.py`, `_generation.py`, `_publication.py`, `watch_dependencies.py` |
| what a generation wrote at an output path and whether it can replace what the destination holds: a file is one module, any other existing path a package, nothing written neither; one module pairs with the destination itself, a package's files with their paths below it; one module cannot replace an existing directory, a package an existing file, and every run that writes, stages or checks an output (a direct write, `--check`, `--output-format json`, `--update-lock`, jobs, `generate()` with a lock update, the models of a target) refuses such a generation with the refusal of a direct write before it copies, compares or publishes anything; `--diff-against` reads no destination | `_paths.py`: `output_layout`, `output_files`, `layout_refusal` | callers: `__main__.py`, `_api_generation.py`, `_generation.py`, `_output_comparison.py`, `_publication.py` |
| the Pydantic release that generated models need above an explicit target, which a generation states once, as a `UserWarning`, for the output it keeps | `_requirements.py`: `pydantic_floor`, `pydantic_floor_message` over the rows (`label`, `config_key`; `CONFIG_KEY_REQUIREMENTS` is a view of them) | callers: `_generation.py`, `parser/_passes/imports.py` |
| whether Pydantic needs Python's `re` (the `python-re` engine) for a pattern, decided from the static scan of the Rust grammar: a lookaround and syntax Rust rejects (also a Unicode property it does not implement, a class escape as the start of a range and counted repetitions past its compiled-size limit, alone by `_SIZE_THRESHOLDS` or together by `_CERTAIN_THRESHOLDS`), whichever Python's `re` parses it; row `model` (the config of a model, or of the models that use a type alias keeping string patterns: syntax Rust rejects counts for the pattern of a string type or a `Literal`, which Pydantic compiles, the string types read from the constraint table; a verbose pattern is read when it starts with `(?x)` and any other keeps the default engine), row `adapter` (a schema validator's adapter: also a pattern the scan cannot read, a verbose pattern; `is_portable_pattern`, a pattern it leaves on the default engine, is what the pattern conjunction and the allOf value parts read through `patterns_conjoin_on_every_engine`, and the allOf branch conjunctions as their legacy reading); an allOf value part written at its site, or a value that leaves out a referenced type, keeps the earlier form where its pattern selects an engine in row `model` of an output whose models pick one (`pattern_selects_holder_engine`), and on every output where the value writes an `enum` or `const` (row `legacy-all-of-literal-keeps-python-re-reference`, `_literal_site_row`); the rows disagree only on a verbose pattern that Rust accepts; row `legacy-dataclass-overwrites-engine` (a `pydantic_v2.dataclass` replaces an engine its config names); row `legacy-dataclass-follows-every-reference` (a `pydantic_v2.dataclass` also reads the patterns of every model its fields reach); a lone surrogate selects the engine only where every other pattern the config builds holds one too or needs the engine (#6320), otherwise the config keeps the default engine and warns | `_regex_syntax.py`: `pattern_engine`, `selects_python_engine`, `is_portable_pattern`, `patterns_conjoin_on_every_engine`; `parser/_all_of_values.py`: `pattern_selects_holder_engine`, `_literal_site_row` | callers: `model/pydantic_v2/base_model.py`, `model/runtime_validation.py`, `parser/_all_of_values.py` |
| how a schema's `pattern` is written for the regex engines of the output's models (`OutputKeywords.regex_engines`): left out with a warning where no engine compiles it (Python's `re` rejects it, and Rust too where Rust is an engine), with each `[` inside a class escaped where only that makes Rust read it as Python does, else as written; read from the text alone, on each schema object with a location as it is validated (L1) | `_regex_syntax.py`: `read_pattern` | callers: `parser/_schema_object.py` |
| whether a pattern means the same when each control character in it is written as its escape (`\n` for a line feed), which decides a pattern's raw literal: a regex reads `\t`, `\n`, `\f` and `\r` as the character each names, except after a backslash and in a verbose pattern, where the character is ignored or ends a comment, and `\b` is a word boundary, not a backspace; a pattern for which it does not is written as the plain literal | `_regex_syntax.py`: `control_escapes_keep_meaning` | callers: `model/pydantic_v2/types.py` |
| how the config of a Pydantic v2 model takes Python's regex engine once a pattern needs it: `regex_engine="python-re"` unless the config already names an engine, which the model keeps (row `legacy-dataclass-overwrites-engine`: a dataclass writes it over the engine its config names); a config the model takes from a base gives its items first, which only the engine the patterns of a dataclass's bases select keeps (row `legacy-dataclass-own-config-drops-taken-config`: with `--keep-inherited-dataclass-config` a dataclass with a config of its own reads and, once every config is final, writes the items of its first dataclass base it does not set, `DataClass._store_inherited_configs`); with `--merge-config-of-generated-bases` a model with generated bases writes the strictest `extra` of them (`_PydanticV2Model._merge_extra_of_bases`; an `extra` the user set through `--extra-template-data`, or `force_extra_allow`, keeps precedence over it) and a base whose own config applies the default engine keeps its patterns where the model builds it with `python-re` (row `legacy-python-engine-marks-every-built-base`: otherwise every base the model builds is marked, `_PydanticV2Model._bases_keeping_their_engine`); the config is stored with the items its template writes, which the readers take from there inside a parse | `model/pydantic_v2/base_model.py`: `_PydanticV2Model._select_python_regex_engine`, `_PydanticV2Model._store_config` (a model's config as a `ConfigDict`, a dataclass's as the mapping), `_PydanticV2Model._rendered_config_items`, `_PydanticV2Model._own_patterns_select_python` (whether a model's own patterns select the engine; a dataclass's are also those of the models its fields reach, `_FOLLOWS_PATTERN_REFERENCES`) | callers: `model/pydantic_v2/dataclass.py`, `model/pydantic_v2/root_model.py` |
| targets (`--generate-client`, `--generate-server`): what an API object of an OpenAPI document says (method, path, parameters, bodies, responses, media, encodings, headers, links, callbacks, servers, security, schemes), read once where the API walk visits it, then recorded; no `YamlValue` or raw-key read after the walk (the served-document copier copies the recorded objects); the messages an AsyncAPI message value stands for, after every `$ref` and `oneOf`, with where each payload schema is and the `$ref` it is used as (`OpenAPIParser._reference_use`, as an OpenAPI body), recorded where the AsyncAPI walk reaches them and read by the channel reader (`_asyncapi_connections.py:_Reader.messages`) | `parser/openapi_scope.py` (the walk); `parser/asyncapi.py:AsyncAPIParser._walked_message` (the AsyncAPI messages, recorded by `_target_binding.py:TargetAsyncAPIParser`); planned: `_target_walk.py` | callers: `_openapi_generation.py` |
| targets: where a `$ref` or a JSON pointer of a loaded document leads (no second `urljoin`/`unquote` follower in a target) | `parser/_schema_graph.py`, `parser/_api_reference.py`, `parser/openapi_scope.py` | callers: layer `target` |
| which container a node of a type tree is in: the flag of each container slot (`is_frozen_set`, `is_set`, `is_sequence`, `is_list`, `is_mapping`, `is_dict`, `is_tuple`), the order in which a type hint looks for the slots it writes as a generic class (the tuple is a form of its own), and the kinds of slot a decision treats alike: mappings (a dict or a `Mapping`, which writes a key), item containers, sequences (a list or a `Sequence`), arrays (with the tuple), generic containers, any container, unhashable containers (what Pydantic validates as a list, a set or a dict) and sets, each without the slots a legacy row leaves out (`ContainerKind.without`); the class each slot is written as (a builtin or an abstract class of `collections.abc`, or the alias of `typing` without `--use-standard-collections`; a set, list or dict as the frozen set, `Sequence` or `Mapping` under `--use-generic-container-types`) and the slot each builtin container class stands for; the container a class an `x-python-type` names gives a node, its slot and, under `--use-x-python-type-as-written` where it is compatible with the schema (`DataType.given_container`), the class it is written as around the schema's item, key and value types, a tuple with `...`, whose values hash as that class; and the slot of each generic class a target's type view writes a container as (a `frozenset`, `Sequence` or `Mapping` under `--use-generic-container-types` reads as the slot that writes it), which the view keeps beside its class (`GenericType.slot`), so an `--import-overrides` entry that moves where the class is imported from leaves it | `_container_kinds.py`: `CONTAINER_FLAGS`, `WRITTEN_CONTAINERS`, `SLOT_CLASSES` (`ContainerClass`), `written_slot`, `abstract_class_module`, `BUILTIN_CONTAINERS`, `CONTAINER_CLASSES` (read off `SLOT_CLASSES`), `GIVEN_CONTAINERS` (`GivenContainer`), `given_container_of`, `hash_slot`, `ContainerKind` (`node in MAPPINGS`, `ITEM_CONTAINERS`, `SEQUENCES`, `ARRAYS`, `GENERIC_CONTAINERS`, `CONTAINERS`, `UNHASHABLE_CONTAINERS`, `SETS`), `LegacyKindRow`; `types.py:_container_name` (the class a written slot is spelled as); `parser/jsonschema.py:JsonSchemaParser` (`_get_python_type_flags`, the slot an `x-python-type` gives, and `_container_flags`, the class) | callers: `_target_binding.py`, `parser/_passes/_shared.py`, `parser/_unique_sets.py` |
| how a `DataType` is copied: a node copy owns its lists and `kwargs` and keeps the private state of its original (`_copied_node`); a tree copy shares the References it names, registered with them or not and linked to its holders or not (`_copy_data_type`: `register_references`, `link_parents`); a deep copy copies the References too and keeps the private state but the `Literal` import alias, with its rendered None not rendered yet (`DataType.__deepcopy__`) | `types.py`: `_copied_node`, `_copy_data_type`, `DataType.__deepcopy__` | callers: `parser/base.py` (`Parser`): its body binds the copy as the hook parsers override (`_copy_model_type`); `model/base.py`, `model/msgspec.py`, `model/pydantic_base.py`, `parser/_field_copies.py`, `parser/_passes/decide.py`, `parser/_passes/modules.py`, `parser/_passes/type_aliases.py`, `parser/_type_overrides.py`, `parser/generation.py`, `parser/jsonschema.py` |
| how a field is copied: a copy owns its data type tree (`_copy_data_type`, or the type its caller built), its extras, validation aliases and mutable default, and is made with the names and aliases (`FieldIdentity`) and the other values (`FieldCopyFacts`: required, nullability, constraints, extras, read/write only, default) its caller gives, so no copy is finished by hand before it is installed | `model/base.py:DataModelFieldBase.copy_owning`; `parser/_field_copies.py:_copy_data_model_field` (its typed form); `parser/_field_rows.py`: `FieldIdentity`, `FieldCopyFacts` | callers: `parser/base.py` (`Parser`): its body binds the copy as the hook parsers override (`_copy_model_field`); `parser/graphql.py`; not routed: `model/typed_dict.py` (`TypedDict.all_fields`), `parser/openapi.py` (`OpenAPIParser.parse_object_fields`): the functional-syntax view of the fields, and the field a parser rebuilds from a field's `__dict__` |
| making a field required where a required name asks for it: its `required`, and under `--use-default` the default it keeps beside it when it has one (`uses_default_with_required`) | `parser/generation.py:GenerationStore.require_field`, through `GraphBuilder.require_field`; `parser/_field_rows.py:uses_default_with_required` | - |
| which data types and models name a `Reference` (its back links, `Reference.children`, in the order they were added): a data type when it is built, registered as a copy or moved to another reference, and a model for each base when it is built, come after the other children (`add_child`); a data type that leaves its reference drops every record of itself (`drop_child`), the type a root-model collapse replaces drops with every child nothing holds (`drop_child_and_detached`), a type built only to read facts from drops every node of its tree (`drop_tree`), and disposing a parse forgets them all (`clear_children`); the children the store redirects, and asks the modules of, are the data types (`data_type_children`: a data type names its reference through `replace_reference`), the others are the models that inherit it (`Reference.iter_data_model_children`, which `--use-serialize-as-any` asks for a subclass with fields) | `_graph_links.py`: `add_child`, `drop_child`, `drop_child_and_detached`, `drop_tree`, `clear_children`, `data_type_children`; `reference.py:Reference.iter_data_model_children` | callers: `_target_binding.py`, `model/base.py`, `model/pydantic_v2/base_model.py`, `parser/_rw_split.py`, `parser/generation.py`, `types.py` |
| which field and model hold a data type node (its other back links, through `parent`): a data type is the holder of its children, its members and then its dict key (`type_children`, the one list of them that every walk of a type tree reads; `link_members`, which every copy that keeps its parents and every member msgspec writes again calls, so that collapse sees a dict key as it sees a member), its nearest holder that is a field, through the data types above it (a field is the holder with `invalidate_semantic_caches`; a model has no `parent`), its outermost holder (the field's model, or the top of a chain nothing holds), and the models of a list whose `base_classes` hold a base class node, which has no `parent` (the store scans its models while its facts are stale and a refresh is deferred, and reads the base owners its facts index otherwise); a tree its holder lets go of clears the `parent` of every node (`clear_parents`) | `_graph_links.py`: `type_children`, `link_members`, `nearest_field`, `chain_root`, `base_owners`, `clear_parents` | callers: `_parse_memo.py`, `model/_field_imports.py`, `model/base.py`, `model/msgspec.py`, `model/pydantic_base.py`, `model/pydantic_v2/base_model.py`, `parser/_held_null.py`, `parser/_passes/_shared.py`, `parser/_passes/modules.py`, `parser/_passes/type_aliases.py`, `parser/_passes/defaults.py`, `parser/_type_overrides.py`, `parser/_union_constraints.py`, `parser/generation.py` (`GenerationIndex.inlined_holders_of`, `GenerationStore._cache_owners_for_data_type`, `_tree_nodes`), `types.py`; not routed: `parser/generation.py` (`_walk_tree`): it labels the role and position of each child, another rule |
| how the generation store indexes the data type occurrences of a model, whether a full build records the model or a refresh records it again: each occurrence by id, the occurrence its object is found by (the last in `(owner parse order, id)` order) with the ids of every occurrence of an object that occurs more than once, the owners of a base class node, and the sites of each target in that order wherever a site is inserted; an occurrence the model keeps keeps its id, the others take new ids; an id is its slot (a field's tree or the base list) above a sequence number, so a refresh records only the slots that changed | `parser/generation.py:GenerationIndexBuilder._record_slots` (the slots and their sites) and `_record_data_types` (the ids and facts), with `_record_fact` (`_index_data_type_object`, `_add_target_site`), `_forget_fact` and `_update_base_owners` | callers: `parser/generation.py` |
| whether text is a name Python binds (an identifier and no keyword), alone or as a dotted path: row `target` (the target's identifier characters, for every name the generator writes or checks for the target, the names an option, template data or a schema extension gives included: `--schema-validator-base-class-name`, `--validators` field names and functions, `--additional-imports`, the paths `--base-class`, `--base-class-map`, `--class-decorators` and `--type-overrides` name, `customBasePath`, `customTypePath`, `x-python-import` (its `qualname`, `native-field` and `symbols` included), template keys and the bare type names of template data) and `ascii` (Starlette's path placeholders, the field names the Pydantic resolver keeps as given); whether Python imports a module by a part of its path: row `target` (a name by the target's rule, the parts `--treat-dot-as-module` writes for the dots of a name), `keyword` (a keyword alone is refused, the parts written without it) and `legacy-keyword-directory-kept` (an identifier, a keyword kept) | `_target_unicode.py`: `is_python_name`, `is_dotted_python_name`, `is_importable_part` | callers: layer `output-model`, layer `parser`, layer `parser-passes`, layer `reference`, layer `shared`, layer `shared-model`, layer `target` |
| the key two names or paths of generated files compare in, as case-insensitive file systems compare them: NFC, then case-folded by the target's rules (the generated files of an API run, the client's helper names and webhook packages, the reserved file names `__init__` and the Windows devices, the folded name scopes of client resources and server routers, the client's resource namespaces); a derived name of generated API code is written in the NFKC form Python reads an identifier in (`TargetNames.function`, `TargetNames.pascal`), so two tags Python reads as one name take the duplicate suffix | `_target_naming.py`: `fold_key`, `TargetNames` | callers: layer `shared`, layer `target` |
| which names the builtins namespace has, by the static table and never the running interpreter: its classes and `None`, the names an annotation writes bare, of the target (row `target`: type overrides, bare type names and the builtins that a module import, a package's submodule or a field hides, where a name a later Python adds is free for a user's symbol) or of every supported target (row `any-target`: a `builtins.X` path that some target has is told from an unknown one, and refused for a target without it); with its functions and constants, the names a field hides (`target_builtin_names`); the public attributes of `str`, `int`, `float` and `bytes` on the target, which the members of a subclass enum avoid (`target_builtin_type_attributes`) | `_python_target_names.py`: `is_builtin_type_name`, `target_builtin_names`, `target_builtin_type_attributes` | callers: `_python_type_import_registry.py`, `parser/_passes/imports.py`, `parser/base.py`, `reference.py` |
| which top-level modules the standard library of the target has, by the static table and never the running interpreter | `_python_target_names.py:target_stdlib_module_names` | callers: `_builtin_formatter.py`, `parser/_type_overrides.py`, `types.py` |
| how `repr()` writes text and the values that hold it, so that a message quoting a name or path a user gave and a string literal of generated code read the same on every interpreter: a character that the newest target prints is itself and any other its escape, by the static tables (`ASSIGNED`, `UNPRINTABLE`) and never the running interpreter; a string of a class that keeps the `repr()` of `str` is its text (but row `legacy-str-subclass-host-repr`); a tuple, list, set or dict is written as `repr()` writes it around the `repr()` of its items (`[...]` inside itself), by the displays that also write a container, a subclass's too, for `represent_python_value` and `represent_untrusted_python_value`, which sort a set's items (`_SetOrder`); `pprint` wraps the strings it writes so | `_target_unicode.py:string_repr`, `python_literal.py`: `stable_repr`, `_represent_container`, `stable_pformat` | callers: `__main__.py`, `_cli_config.py`, `_document_reader.py`, `_openapi_wire_plan.py`, `_option_names.py`, `_option_table.py`, `_python_type_annotation.py`, `_shared_types.py`, `_target_binding.py`, `_target_contract.py`, `_target_module.py`, `dynamic.py`, `format.py`, `http.py`, `imports.py`, `json_config.py`, `parser/_all_of_values.py` (`conjoined_declarations`), `parser/_api_reference.py`, `parser/_inherited_schemas.py`, `parser/_schema_documents.py`, `parser/_schema_validators.py`, `parser/_tag_plan.py`, `parser/asyncapi.py`, `parser/avro.py` (`_AvroSchemaConverter._build_definition`, `_AvroSchemaConverter._convert_schema`, `_AvroSchemaConverter._convert_schema_dict`, `_AvroSchemaConverter._validate_union`), `parser/_avro_defaults.py` (`_logical_default_expression`), `parser/base.py`, `parser/jsonschema.py`, `parser/mcp.py`, `parser/openapi.py`, `parser/protobuf.py`, `preset.py`, `remote_lock.py`, `types.py`, `util.py`, `validators.py`, layer `entrypoint`, layer `input-model`, layer `output-model`, layer `parser-passes`, layer `reference`, layer `shared-model`, layer `target`; not routed: `_builtin_line_split.py` (`_string_split`): it splits the text of string literals that already exist and never writes one; `_requirements.py`: the requirement table's own error, a leaf that names its ASCII rows; `parser/_all_of_values.py` (`schema_signature`), `parser/avro.py` (`_AvroSchemaConverter._convert_logical_bytes_default`), `_recommend/_signals.py`: keys that compare values only |
| the supported target versions and how a dotted version compares: its integer parts (a target Pydantic version, the minimum of a requirement row), the oldest target Python version (`PythonVersionMin`) and the newest (`NEWEST_TARGET`: the default target on an interpreter newer than every target, and the target whose identifier rules accept every identifier) | `enums.py:_version_key`, `_format_types.py` (`PythonVersion.version_key`, `PythonVersionMin`, `NEWEST_TARGET`) | callers: `_requirements.py` |
| the target Python version a generated construct needs, as an option's documentation, a message or an implied setting names it: the minimum of the construct's row in the requirement table | `_requirements.py:REQUIREMENTS` | callers: `_option_rules.py`, `base_config.py`, `parser/_type_overrides.py` |
| how a name that its scope already holds is told apart: the first candidate of the feature's sequence that the scope does not hold, row `underscore` (`name_1`: fields, target scopes and imports, `_internal` modules, merged classes, validator functions, import aliases), `joined` (`Name1`: classes of the models and of target scopes, which take the duplicate name suffix of the model type: its `--duplicate-name-suffix` entry, the default entry, else the suffix given alone; the exports of an `__init__.py` whose name a prefixed name of `--all-exports-collision-strategy` takes get none), `joined-from-2` (`Name2`: converted definitions, schema validator helpers), `underscore-from-2` (`name_2`: input model definitions, bundled components of the served document), `joined-from-0` (route slots) and `padded` (`name_`: field-collision import aliases, the starred-parse sentinel) | `_free_names.py`: `first_free`, `candidate_at`, `is_numbered`; `reference.py`: `ModelResolver._duplicate_name_suffix`, `ModelResolver._name_taken` (the test of the models' class names, by row: `plain`, `beside-yielding` for a model that does not yield beside yielding names, `yielding-module` for a yielding name, `map-conflict` for a `--model-name-map` value; every row but `map-conflict` takes a name `--model-name-map` reserves for other models, `ModelResolver.reserved_for_another`, which the `module` scheme of L3 reads too) | callers: `_fastapi/routes.py`, `_fastapi/source_document.py`, `_naming_hint.py`, `_target_module.py`, `_target_naming.py`, `imports.py`, `input_model.py`, `model/pydantic_v2/base_model.py`, `parser/_convert_common.py`, `parser/_init_exports.py`, `parser/_naming.py`, `parser/_passes/structure.py`, `parser/_python_type_imports.py`, `validators.py` |
| how a class name is made from the words of a free text: its runs of ASCII letters and digits, each titled, joined; the feature's row is how a word is titled (`first_upper`: the converters' definition and namespace names, MCP tools, AsyncAPI, the recommender's `--class-name` for an input file; `str.title`: a schema title, `title_to_class_name`; the XML Schema titler for its namespace names), the prefix a name that would start with a digit takes (`Model`: MCP tools and the recommender) and the name of a text without a word (each caller's) | `_name_words.py`: `pascal_words`, `first_upper`, `ASCII_WORD` | callers: `_recommend/_rules.py`, `parser/_convert_common.py`, `parser/asyncapi.py`, `parser/avro.py`, `parser/base.py`, `parser/mcp.py`, `parser/xmlschema.py` |
| the name L1 gives a model it builds for another model, the parent: the parent's name and the word of the model's role, after the parent's allocated name for the enum of a nullable enum (`Enum`) and after the name the parent asked for otherwise: the model of a map's values (`AdditionalProperty`), the enum of an allOf array's items (`Item`), the map branch of a type list (`Object`), the constrained branch of a type list (its type, titled) and the response of a status code under `--use-status-code-in-response-name` (the code, capitalized); the request and response variants of a model (the suffix goes before a trailing `--class-name-suffix` and its digits); a union branch without a name of its own takes the union's name (row `legacy-variant-takes-parent-name`) | `parser/_naming.py`: `composed_name` (`ComposedRole`), `rw_variant_name` | callers: `parser/_object_maps.py`, `parser/_passes/naming.py`, `parser/_schema_validators.py`, `parser/_union_tags.py`, `parser/jsonschema.py`, `parser/openapi.py` |
| the model whose builder built a model (its owner), and what the code that names a model claims for it, recorded while L1 parses when a naming rule reads them: the builder frames open when a model's location is recorded (a read or write variant stands for its base in them, a document parses with none open), whether the model is an entry of a definitions container of its document, the model a name is composed from (`Composed`: the enum of a nullable enum, the model of a typed extra field's values, a read or write variant) or the position of a union branch named as the union (`Ordinal`), the part of a branch's name its tag gives (`Tag`), the union member and the shared part an allOf builds for a oneOf or anyOf it holds (`AllOfPart`), and the name each model asked the resolver for (`reference.py:NameRequest`) | `parser/_naming.py`: `NamingFrames`, `NamingScope` (`UNRECORDED`), `BuildFrame`, `BuildRecord` (`owner`, `root`, `claim_for`), `Composed`, `Ordinal`, `Tag`, `AllOfPart` | callers: `parser/_object_maps.py`, `parser/_passes/naming.py`, `parser/_union_tags.py`, `parser/base.py`, `parser/jsonschema.py` |
| which name a model takes once every model has claimed one, and the name L3 numbers a class its module holds from and gives back where the module leaves it free: the plan of the names after the last claim, by model key (`PlannedName`: module, class and base), made under the naming rules (`NamingRules`) from the claims of the models (`NameClaim`: role, owner, the model a name is composed from, document rank and order, the name L1 gave); with no rule on (`legacy`) it plans no name, so every model keeps the name the L1 resolver allocated first come, first served (`legacy-first-come`, `legacy-external-only-primary-first`, `legacy-closest-registered-parent`, `legacy-fixed-definition-patterns`, `legacy-allof-members-under-holder`) and `settle_yielding_names` settled, and L3 restores the name it asked for (`legacy-module-restore`); under `--naming-strategy definitions-first` the first definition of each family of one asked name takes it, a model that held it takes the name the definition gave up or the first free one, a model whose name is composed from a renamed one is named again from it, and every other name stays reserved; under `--naming-strategy enclosing-model` (L1 names as `full-path` does) every model is named again, owners first and definitions before the others: a model built for another one takes the owner's final class joined once with its own part (the name it asked for, the part its tag gives, its position as a branch named as the union, or the word of a composed role), a definition, a document root and an operation model their own names; under `--name-allof-union-members-after-branches` the classes an allOf builds for the oneOf or anyOf it holds take the holder's name and the branch's tag (under `--infer-union-variant-names` or `--use-tag-as-union-variant-name`), the class of a `$ref` branch or the member's position, a branch-only base the member's name and `Base`, the shared part the holder's name and `Base`; a model prefixed with its owner's name under `full-path` or `parent-prefixed` is named again from the owner's new name; the options read while models are built see the planned names in a parse again | `parser/_naming.py`: `plan_names`, `NamingPlan` (`base_of`), `PlannedName`, `NamingRules`, `NameClaim`, `Namer` | callers: `parser/_passes/naming.py`, `parser/base.py` |
| the definition name each named type of a converted schema takes (Avro, XML Schema): in the order of their local names, a local name one type declares is its name (row `lone`: `titled` for Avro, `as-written` for XML Schema), else the namespace's name (`_namespace_name`) when the namespaces of the local name differ, the titled local name and the titled kind when one qualified name has several kinds (an XML Schema type and element); each takes the first free name (`joined-from-2`); the caller's rows are its titler (`first_upper`, the XML Schema titler) and the order of the types of one local name (Avro by full name, XML Schema by namespace, absent first, then kind) | `parser/_convert_common.py:_name_definitions` | callers: `parser/avro.py`, `parser/xmlschema.py` |
| how generated code builds a date, time or datetime, and an XML Schema timedelta, at run time: an expression on the `datetime` module imported as `datetime_module`, and for the ISO text of a date, time or datetime its `fromisoformat` call; an RFC 3339 text is read into the canonical ISO text of its value | `imports.py:IMPORT_DATETIME_MODULE`; `python_literal.py`: `_datetime_expression`, `_isoformat_expression`, `_rfc3339_expression` | callers: `parser/_avro_defaults.py`, `parser/_passes/_default_reading.py`, `parser/_xmlschema_literals.py`, `parser/xmlschema.py` |
| how generated code builds a value from its text at run time: the call of the value's constructor on the string literal of the text, an expression whose value (`str()`) stays the text | `python_literal.py:_text_constructor_expression` | callers: `model/pydantic_v2/base_model.py`, `parser/_passes/_default_reading.py`, `parser/_passes/_shared.py`, `parser/_passes/defaults.py` |
| whether a parsed non-finite float is held source-safe (written `float('inf')`, `float('nan')`) or as a plain float: each one of a parsed JSON value, and one of a converted schema exactly when the converter's caller writes Python source (row `source_safe_non_finite`: the parsers and AsyncAPI payloads that convert Protocol Buffers or XML Schema, not the `convert_*_schema_data` functions) | `python_literal.py`: `_converted_float`, `_safe_non_finite_value` | callers: `parser/_xmlschema_literals.py`, `parser/jsonschema.py`, `parser/protobuf.py` |
| the path that the output writes a module's file at: each `-` of a name as `_`, then without `--treat-dot-as-module` the dots of a name but the one before its extension as `_` (the parser's result keys; a model's module path has the dots of its directories and its file's name as `_` already, and a directory Python cannot import by its name once its `-` is `_` (`my dir`, `1.0`; `café-models` can) is sanitized as a file's name is, `model/base.py:get_module_path`), with it each dotted name split into packages, a file name keeping its extension | `_module_paths.py`: `written_name`, `written_names`, `flat_name`, `normalized_path`, `package_path`, `expanded_path`, `written_path` | callers: layer `parser`, layer `parser-passes`, layer `shared`, layer `shared-model` |
| which module a written Python file holds: the file's path without its `.py` and without a package's `__init__` (a module path without a file name reads the same), below the package the reader names, and whether a file is a package's `__init__.py` | `_module_paths.py`: `module_parts`, `dotted_module`, `is_package_init` | callers: `_openapi_codec_plan.py`, `_source.py`, `dynamic.py`, layer `parser`, layer `parser-passes`, layer `target`; not routed: `_shadowed_modules.py`: the files on disk beside a written module |
| the dotted name of a name in a module: the module's dotted name, a dot and the name, or the name alone without a module; a model is named across modules by it (its class name in the root module), and an import names the path of its name (`import m` names `m`; `Import.from_full_path` splits a path back) | `_module_paths.py`: `dotted_name`; `imports.py:_import_path` | callers: `_client/model_facts.py`, `_fastapi/packages.py`, `_python_type_annotation.py`, `_target_binding.py`, `parser/_passes/_import_binding.py`, `parser/_passes/_import_edges.py`, `parser/_passes/_shared.py`, `parser/_passes/cross_module.py`, `parser/_passes/imports.py`, `parser/_type_overrides.py`, `parser/_value_keywords.py`, `parser/jsonschema.py`, `types.py` |
| which expressions a node of a Python type annotation (`PythonTypeExpr`) holds, in written order, and the node rebuilt around the ones a rewrite changed, sharing every unchanged subtree: all of them (row `all`: the base and the arguments of a subscript, the items of a union, a parameter list or a tuple, the model of a field path, the owner of a member, the value of a starred expression) or its values (row `values`: the arguments of a subscript and the items); and whether a subscript is a `Literal`, by its base's last name, a base that is a subscript itself naming none | `_python_type_annotation.py`: `_children`, `_with_children`, `_is_literal_base`, `is_literal_python_type_expr` | callers: `_python_type_annotation_codec.py`; not routed: `model/_decisions/nullability.py` (`written_annotation_null`), `model/_decisions/hashability.py` (`_python_type_hashes`), `types.py` (`DataTypeManager._annotation_constraint_keywords`): decisions that read some kinds only, or tell a `Literal` by its import or its path |
| whether a rewrite changed no part of a value, so that it keeps the value itself, shared with every holder, and builds a new one only after a change: each rewritten part is its original part at its position, the same object | `_copy_on_change.py:unchanged` | callers: `_python_type_annotation.py`, `model/dataclass.py`, `parser/_imports_plan.py`, `parser/_inherited_schemas.py`, `parser/_passes/_default_reading.py`, `python_literal.py` |
| whether a module lies below a package (the package's path starts its own and is shorter, so Python runs the package's `__init__` first) or within it (that package or below it); a dotted name lies below or within another by their parts | `_module_paths.py`: `is_below`, `is_within`, `is_below_name`, `is_within_name` | callers: `parser/_stdout_repair.py`, `parser/base.py`, layer `parser-passes`, layer `reference`, layer `shared`, layer `target`; not routed: `parser/jsonschema.py` (`JsonSchemaParser._is_named_schema_definition_path`): a schema path below a definitions container |
| which modules a written module imports when Python runs it, read from its final import plan: for each relative import block, the module its text names from the module's package (a module that writes a package's `__init__.py`, by the path it is written at, names it from that package) and the dotted name of each name it imports, which is the submodule of that name where the module has one | `parser/_passes/_import_edges.py`: `relative_import_targets`, `module_import_edges`, `init_load_edges`, `init_loads`, `_written_package` | callers: `parser/_passes/imports.py` |
| which modules import each other before the imports are planned, and which of their import cycles fail when one of their modules is imported first: a module imports the modules of the models that the field and base types of its models reference and that their schema validator rules name; once the modules of each cycle merge into an `_internal` module, a cycle through it fails unless it is a package and modules below it, which runs first (the cycles left without that package are checked again); importing a module runs the `__init__` module of each package above it first, and with `--all-exports-scope` the `__init__` module of a package imports the modules its exports reach | `parser/_passes/_import_edges.py`: `module_dependency_graph`, `_failing_cycles`, `_failing_import_cycles` (`parser/_init_exports.py:exported_modules`) | callers: `parser/_passes/structure.py` |
| whether a written module fails to import, and what a parse again lays out otherwise: importing a module runs the packages above it first, then its relative import blocks in the order isort, Ruff and the builtin formatter write them (the furthest package first), each importing the module it names and then the submodule of each name the module has, or else reading the name, which a module that still runs binds only if one of its import lines that ran bound it; then the names its definitions read of the modules it imports (`pets.Pet`); a read of a name a running module has not bound fails; where the failure runs an import of the generic base class, the class moves once to the first module that takes it and reaches no other module that takes or imports it, else the modules of the import cycle that holds it merge | `parser/_passes/_import_edges.py`: `written_import_blocks`, `import_plan`, `runs_into_import_cycle`, `failing_import_reads`, `import_cycle_seeds` | callers: `parser/_passes/imports.py` |
| which fields the statement that defines a model evaluates as the module runs: none of a `type` statement, which defers its value; the fields of the functional TypedDict's dict literal, the inherited ones included; the value of any other type alias and the root type of a Pydantic root model; and the annotations of a class where the module does not defer them (row `definition`); the passes that order the models of a module or check what it evaluates read less or more (rows `legacy-class-body-without-alias-values`, `legacy-keep-order-type-statement`, `legacy-evaluated-without-root-model`) | `parser/_passes/_shared.py:definition_reads` | callers: `parser/_passes/imports.py`, `parser/_passes/type_aliases.py` |
| which names a package's `__init__.py` exports under `--all-exports-scope`, and of which modules: the names of a module's models that do not start with `_`, of each module below the package that the scope reaches (`children`: the modules directly below it, `recursive`: every module below it) | `parser/_init_exports.py`: `exported_names`, `exported_modules` | callers: `parser/_passes/structure.py`, `parser/base.py` |
| whether a model names a model of its module at its own or a later position, which the module defines only once the model is defined (a forward reference, or one to the model itself): by the position of the model the reference keys, or of the last model of its short name (row `legacy-forward-by-name`) | `parser/_passes/_shared.py`: `_ModelPositions.names_at_or_after` | callers: `parser/_passes/_shared.py`, `parser/_passes/modules.py`, `parser/_passes/type_aliases.py`, `parser/base.py`; not routed: `model/pydantic_v2/base_model.py` (`assigns_forward_reference_field`): the fields a target before Pydantic 2.11 writes by assignment, a public hook that reads the positions by path |
| the package of the user's implementations that a server package imports: `services`, beside the server package (in its parent package, at the top level for a top-level server package), and the dotted name of another package beside it; the docstrings of the server package's and the `services` package's initializers, which the renderer writes and the API generation reads back from an earlier run (the server package a directory holds, also from the docstring of earlier versions without its name, and the server package that imports the implementations, rewritten when another server package takes them over) | `_fastapi/packages.py`: `SERVICES`, `services_package`, `beside`, `server_docstring`, `generated_server`, `implementations_docstring`, `implementations_owner`, `adopted` | callers: `_api_generation.py`, `_fastapi/render.py` |
| how a JSON Pointer token is escaped, joined, split and decoded, and how the fragment of a `$ref` is read: split at each `/` first, then each token percent-decoded and unescaped, so `a%2Fb` is the one token `a/b` and a leading `%2F` opens the pointer (`pointer_opening`), which the parser reads as the pointer `/` opens (`#%2Fdefinitions/A` is `#/definitions/A`) | `_json_pointer.py`: `escape_token`, `unescape_token`, `join_pointer`, `fragment_pointer`, `pointer_tokens`, `fragment_tokens`, `reference_tokens`, `decode_token` | callers: `_recommend/_metrics.py` (`_identity_steps`), `parser/base.py` (`_source_path_from_reference_path`): they call `fragment_tokens` on a text that is already decoded, which is left out of this decision; layer `json-schema`, layer `parser`, layer `reference`, layer `schema-graph`, layer `shared`, layer `target` |
| whether the fragment of a reference locates by JSON Pointer (an empty one the whole document) or is a plain name that names an anchor, and how long the opening of its pointer is: `/` or its octet `%2F` in a URI fragment, `/` in a decoded one | `_json_pointer.py`: `pointer_opening`, `is_pointer_fragment` | callers: layer `parser`, layer `reference`, layer `schema-graph` |
| which entry of a map of declared URIs an absolute URI names, and the pointer fragment below it: a declared URI (an identifier, an `$anchor` or a `$dynamicAnchor`) its own entry, any other URI whose fragment is a pointer that pointer below the entry of its document part | `_json_pointer.py:uri_entry` | callers: layer `schema-graph`, layer `target` |
| how generated Python spells a call, a subscript, a keyword argument, a tuple, list, set or dict display and an import statement from the texts of their items (the separator, `()` for a subscript without arguments, the comma a lone tuple item needs, `set()` for a set without items, the colon of a dict entry, the equals sign of a keyword its data names, and `import m`, `from m import a, b` and `a as b`), the escapes of the text of a single-quoted literal (the quote, the backslash, the control characters, the null byte and a lone surrogate, which a module cannot hold, and which Pydantic and a msgspec field name cannot hold either (`holds_lone_surrogate`); a raw literal only the quote and the control characters, and only for a text whose closing quote stays the first one a reader meets and that holds no null byte or lone surrogate, which a raw literal cannot escape; a pattern's caller also asks that its control characters keep their meaning as regex escapes), and the text of a docstring (the backslash, a triple quote and the null byte escaped, a lone surrogate replaced by U+FFFD, as no docstring that holds one compiles from Python 3.13; the one-line form, whose last double quote is escaped, and the block form) and of a comment (a lone surrogate replaced by U+FFFD, line endings as LF; an inline comment continues each line with `# `); each writer makes its item and value texts itself, a type renderer decides which types a subscript holds, and a writer of imports which names it imports, in which order and when one takes an alias | `_python_syntax.py`: `call_text`, `subscript_text`, `keyword_argument`, `tuple_display`, `list_display`, `set_display`, `dict_display`, `module_import`, `from_import`, `aliased`, `SINGLE_QUOTED_ESCAPES`, `RAW_SINGLE_QUOTED_ESCAPES`, `QUOTE_AND_CONTROL_ESCAPES`, `raw_single_quoted`, `holds_lone_surrogate`, `escape_docstring`, `format_docstring`, `comment_safe`, `inline_comment_safe` (`model/base.py` keeps their names, and the Jinja filters `escape_docstring` and `format_docstring`) | callers: layer `output-model`, layer `parser`, layer `parser-passes`, layer `regex`, layer `shared`, layer `shared-model`, layer `target` |
| the line endings of a text read as Python's universal newlines read a file: CRLF and a lone CR as LF | `_python_syntax.py:normalize_newlines` | callers: layer `entrypoint`, layer `shared`, layer `target` |
| the generation timestamp a file header names when its run pins none: the current UTC time in whole seconds, as ISO 8601 text | `_generation_timestamp.py:current_timestamp` | callers: `__main__.py`, `_api_generation.py`, `_generation.py` |
| which member of a loaded document a JSON Pointer token names, and which tokens are errors rather than misses: a list item by an RFC 6901 index only (never `-1`, `01` or a character of a string), and a value that is no container has no member; row `canonical` (locations the parser recorded and the target readers: a mapping member by the token, as the parser's `$ref` reads it, else by the integer YAML key the token is the index of; every token that names none is a miss) and `refusing` (the targets of the parser's `$ref`s: a mapping member by the token only, a missing member a `KeyError`, a list token that is no index an error) | `_document_reader.py`: `member`, `member_key` (the key a list or a mapping holds the member of a token under, which `member` reads and the copy-on-write rewrite of `parser/_schema_documents.py:rewrite_schema_resource_refs` writes), `descend` | callers: `_fastapi/source_document.py`, `_openapi_generation.py`, `_recommend/_signals.py`, `_target_binding.py`, `parser/_schema_reading.py`, `parser/openapi_scope.py` |
| how a plain YAML scalar reads that YAML 1.1 reads as a number and YAML 1.2 as text (`_` or `:` in it, such as `16:9` and `18_24`; not `0b101`, `-0x1F` or `017`, which ryaml reads as numbers): as the number PyYAML reads, counted for the generation run; as its text under `--read-yaml-1-1-numbers-as-text`; and, in a parse again of a run that the numbers made invalid, as its text where a string is required (a mapping key, the value of a keyword the document models type as strings: a scalar, a list's items, a map's values) and as its number anywhere else | `util.py`: `_construct_yaml_1_1_number`, `settle_yaml_numbers`, the readings `yaml_number_reading` and `yaml_numbers_read_where_strings_required`; the keywords, `parser/openapi.py:yaml_string_keywords` (the field types of `JsonSchemaObject`, `Discriminator` and the OpenAPI objects) | callers: `_generation.py`, `_source.py`, `parser/base.py` |
| the parse path of the target a JSON Pointer names: the parse path of its document, then `#/` with the pointer's first token, then its other tokens (the path the resolver adds the target's model at) | `parser/jsonschema.py:JsonSchemaParser._pointer_parse_path` | callers: `parser/asyncapi.py` (`AsyncAPIParser._resolve_asyncapi_ref`), `parser/jsonschema.py`; not routed: `parser/openapi.py` (`OpenAPIParser._definition_entry_prefixes`, `OpenAPIParser._process_path_items`), `parser/asyncapi.py` (`AsyncAPIParser._iter_converted_schema_schemas`, `AsyncAPIParser._iter_asyncapi_schemas`), `parser/openapi_scope.py` (`ApiOpenAPIParser.parse_json_pointer`): the paths a parser builds for a container it names itself, and the `#` path of the `api` scope |
| what a loaded document value that is not a mapping reads as: an empty mapping, so a reader finds no members, keys or items in it | `_document_reader.py:as_mapping` | callers: layer `output-model`, layer `parser`, layer `shared`, layer `target` |
| a model's read (request) or write (response) variant (`--read-only-write-only-model-type`): its path, the base path followed by one special token naming the direction, which the parser adds the variant at and the target binding looks the variant up at, and the base path and direction a reader takes back from the last special token; the direction its class-name suffix (`Request`, `Response`) names; and the flag that leaves a property out of it (readOnly for a request variant, writeOnly for a response one) | `reference.py`: `_rw_variant_path`, `_rw_variant_of`, `_rw_direction`, `_rw_variant_flag` | callers: `_client/fields.py`, `_client/plan.py`, `_target_binding.py`, `parser/_rw_split.py`, `parser/base.py` |
| the token of a model the generator makes at a path (a special path, `parser.base.get_special_path`): how it is spelled and built, and whether a path, or a token of one, holds one (a model the generator made, or a place below one: no document holds a schema there) | `reference.py`: `_special_path`, `_is_special_path`, `_special_token_pattern` | callers: `_generation.py`, `_recommend/_metrics.py`, `_target_binding.py`, `parser/_all_of_values.py`, `parser/_api_reference.py`, `parser/_inherited_schemas.py`, `parser/_passes/_shared.py`, `parser/_rw_split.py`, `parser/_tag_plan.py`, `parser/jsonschema.py` |
| the HTTP vocabulary the generator and both generated runtimes read: the status classes (`STATUSES`, `SUCCESS_STATUSES`, `REDIRECT_STATUSES`, `ERROR_STATUSES`), the named statuses (`SWITCHING_PROTOCOLS`, `OK`, `NO_CONTENT`, `NOT_MODIFIED`), the status key a status selects, its range key and the declared response it selects (`status_key`, `range_key`, `declaring`), the key under which an operation declares a response (`response_key`: `default`, a status of three ASCII digits from 100 to 599, or a range `1XX` to `5XX`; any other key, such as an extension `x-note`, an empty key, `0204` or a status with a non-ASCII digit, declares no response to the client, the server, the cache and polling helpers and the wire plan alike), the status an exact or range key names (`exact_status`, `range_start`), which responses carry no content (HEAD, 204, 205, 304 and 1XX: `bodyless`, and for a declared key `response_bodyless`, which reads the key `1XX` as the statuses it holds; the server plan gives its answer to the server render as `ResponseSpec.bodyless` and `PrimarySpec.bodyless`), a media type's essence and kind, media ranges, and the declared media type a received one dispatches to (`most_specific`: exact, its essence, `type/*`, `*/*`, the first without parameters within one, for a client's response, request body and multipart part as for a server's request body); the ASCII digit run a header writes for a count, a delay or a timestamp (`ascii_digits`: a page's total, an upload offset, `Retry-After`, a `Cache-Control` delta, a signature timestamp; each site keeps its sign, bound and conversion), the token and quoted-string of a header field (`TCHARS`, `TOKEN`, `QUOTED`: a media type's parameters, a Link's parameters, Cache-Control's directives), whether text is a token as a whole (`is_token`: a raw call's method, a header field name of a request option, a header or cookie parameter and a server result, a cookie name a cookie parameter writes, the header or cookie name of an apiKey security scheme (`_target_contract.py:api_key_place`), and a client setting that names a header or a subprotocol), the JSON media type (`JSON_MEDIA_TYPE`: the media type a server result without one, a socket message, a JSON form-data part and an OAuth token response take), which header fields a set of lowercase names leaves out, the others kept in order (`fields_without`: the Content-Type a client call relabels, the Content-Length of a compressed body, the framing HTTPX2 writes, the credentials a client strips on a redirect to another origin, a cache entry's replaced fields and its Content-Length, and the credentials the generator drops when a URL input's fetch is redirected to another origin), the quoted-string of a MIME header field as a multipart part's Content-Disposition is read (`LENIENT_QUOTED`), and the text of a parameter value, a quoted string without its quotes and escapes (`unquoted`: a media type's, a Link's and a Content-Disposition's parameters) | `_runtime/model_codecs/media.py` (copied into every client and server package; the generator imports it, the runtime never imports the generator); `_target_contract.py`: `response_key`, `exact_status`, `range_start` (the declared keys only the generator reads) | callers: `_client/plan.py`, `_fastapi/plan.py`, `_target_binding.py`, `_target_operations.py` |
| what a received model codec's failure says of the data, in every client runtime site that decodes through a codec (bodies, parts, events, messages, webhook events): bytes that are not JSON or a value the model refuses (`codec_condition`), the body error each condition becomes (`coded`; a checked binary body reads every failure as a refused value, `syntax=False`), and the response failure a body error becomes (`ResponseDecoder._decoded`) | `_runtime/client/operations.py`: `codec_condition`, `coded`, `ResponseDecoder._decoded` (copied into every client package) | callers: `_runtime/client/multipart_responses.py`, `_runtime/protocols/streams.py`, `_runtime/protocols/webhook_events.py`, `_runtime/protocols/websocket.py` |
| what the runtime reads back from JSON and writes as JSON, so that every site parses JSON text, restores a saved value, writes JSON text and tells JSON numbers alike: the builtin values JSON text parses into (`json_value`; row `constants="refuse"`: NaN and the infinities raise ValueError where a saved value holds the result, a stream's cursor; row `floats="decimal"`: a number with a fraction or an exponent is the Decimal its text spells, a page's total), and the value a saved wire value restores, itself without a codec, else as its codec decodes its JSON (`_restored`), the compact JSON text a value writes with the runtime's own errors, worded alike on every Python version (`json_text`, `json_bytes`), whether a value is a JSON integer or number, a bool being neither (`json_integer`, `json_number`), and the canonical JSON that identifies a value, its members sorted by name (`canonical_json`: a polling state, a pager's end values), and the SHA-256 digest of it (`json_digest`: a pager's continuations and seed, a cache helper's base key) | `_runtime/model_codecs/media.py`: `json_value`, `json_text`, `json_integer`, `json_number` (copied into every client and server package), `_runtime/client/operations.py:_restored` (copied into every client package), `_runtime/protocols/records.py`: `canonical_json`, `json_digest` (copied with every helper) | callers: `_runtime/client/multipart_responses.py`, `_runtime/client/raw.py`, `_runtime/client/timing.py`, `_runtime/client/tool_server.py`, `_runtime/client/tools.py`, `_runtime/model_codecs/parameters.py`, `_runtime/model_codecs/stdlib_dataclasses.py`, `_runtime/model_codecs/stdlib_typeddicts.py`, `_runtime/protocols/cache.py`, `_runtime/protocols/caches.py`, `_runtime/protocols/pagination.py`, `_runtime/protocols/polling.py`, `_runtime/protocols/resume.py`, `_runtime/protocols/routes.py`, `_runtime/protocols/sources.py`, `_runtime/protocols/streams.py`, `_runtime/protocols/uploads.py`, `_runtime/protocols/webhook_events.py`, `_runtime/server/responses.py` |
| how the client runtime reads a URL-encoded or form-data body before its model reads it, so that a form response, a form object and a form-data part are read alike: the ordered name/value pairs URL-encoded bytes hold, each percent-decoded with a plus sign as a space (`form_pairs`: a form response's pairs, `decode_form`'s members), and whether a form-data part is read as JSON, its member being of the JSON kind or the part naming a JSON media type, or as the text of its member's lexical kind in the part's charset (`_text_kind`, `_typed_text`: a form object's members and the parts a codec decodes) | `_runtime/model_codecs/media.py:form_pairs` (copied into every client and server package), `_runtime/client/multipart_responses.py`: `_text_kind`, `_typed_text` (copied with multipart responses) | callers: `_runtime/client/operations.py` |
| how the generated runtimes keep a value built once per object, so that every cache of a native reader, serializer or per-call value is kept alike: keyed by the object's identity, the entry holding the object so that the identity stays its own, built on first use and kept only when the build succeeds (`identity_cached`: a msgspec decoder and a Pydantic TypeAdapter of a type, the extras serializer of an adapter, the client's source of a binary body input and base URL of a server list) | `_runtime/model_codecs/shared.py:identity_cached` (copied into every client package, and into a server package with the extras serializer) | callers: `_runtime/client/body_sources.py`, `_runtime/client/client.py`, `_runtime/model_codecs/msgspec_structs.py`, `_runtime/model_codecs/pydantic_adapters.py`, `_runtime/model_codecs/pydantic_extras.py` |
| what every model codec backend builds alike, so that a backend's codec class writes only how it converts, decodes and serializes: a value from header, form or part text through the backend's own conversion, text that is no JSON literal staying text for a backend that validates it (row `_validates`: msgspec and Pydantic) and refused by the stdlib mappers (`ModelCodec.text`), and a validating backend's model from the field arguments a call gives by wire name, converted as one mapping (`ValidatingCodec.assemble`); the generated type a validating codec keeps, by which its backend reads its native reader (`ValidatingCodec.type`) | `_runtime/model_codecs/shared.py`: `ModelCodec`, `ValidatingCodec` (copied into every client package) | callers: `_runtime/model_codecs/msgspec_structs.py` (`MsgspecCodec`), `_runtime/model_codecs/pydantic_adapters.py` (`AdapterCodec`), `_runtime/model_codecs/stdlib_dataclasses.py` (`DataclassCodec`), `_runtime/model_codecs/stdlib_typeddicts.py` (`TypedDictCodec`): each backend's codec class derives from the shared one |
| what identifies a parameter of a request: its location and name, a header's name without regard to case (RFC 9110); the API walk's duplicate and override identity, the target checks that compare parameters, credentials and helper targets, and the client runtime's helper writes read it; and where a parameter or an apiKey credential of the target contract goes: a parameter's declared location and wire name, which keys its plan, and an apiKey security scheme's location (one of `API_KEY_LOCATIONS`: query, header, cookie) and nonempty name, a token in a header or a cookie (RFC 9110, RFC 6265: `is_token`), which the client, the server and the wire plan read alike; and the parameter a `location:name` key of a parameter-name setting selects, with an empty name for a nameless querystring | `_runtime/model_codecs/parameters.py:parameter_key` (copied into every client and server package; the generator imports it, the runtime never imports the generator); `_target_contract.py`: `parameter_location`, `parameter_place`, `api_key_place`, `parameter_name_key` | callers: `_client/config.py`, `_client/pagination.py`, `_client/plan.py`, `_client/polling.py`, `_client/protocol_plan.py`, `_client/security.py`, `_client/streams.py`, `_client/uploads.py`, `_fastapi/config.py`, `_fastapi/plan.py`, `_openapi_wire_plan.py`, `_runtime/client/client.py`, `_runtime/client/positions.py`, `_runtime/protocols/`, `_target_operations.py`, `parser/openapi.py` |
| what the keys of an OpenAPI document's paths say: which fields of a path item hold an operation (`PATH_ITEM_METHODS`; views: `OPERATION_METHODS`, the fields before OpenAPI 3.2 added `QUERY_METHOD`, which the paths scope, the API walk of an earlier document and the recommender read; `path_item_operations`, the API walk's reading of a path item: the methods, from OpenAPI 3.2 also `QUERY_METHOD` and each entry of `additionalOperations`, which is refused when it is no mapping or names one of the `FIXED_HTTP_METHODS`), which keys of `paths` hold a path item (not `PATHS_PARAMETERS`, the parameters of every path, and no `x-` extension key; row `legacy-object-extension-paths` reads such a key that holds an object as a path, row `legacy-object-parameters-path` of `--skip-path-extension-keys` only a `parameters` key), which paths `--openapi-include-paths` selects (each path and pattern with a leading slash, by `name_selected`) and which component schemas `--openapi-include-schemas` selects (the key, by `fnmatch.fnmatchcase` in `name_selected`), which entries of an operation's Responses Object are responses (its status codes and `default`; an `x-` extension that holds no object is none, and row `legacy-object-extension-responses` reads one that holds an object as a response), and the operation in effect: its own parameters, then those of its path item (after those of `paths`) it does not override, and the document's security requirement unless it declares its own (an empty list included), on a copy that leaves the document unchanged | `_openapi_paths.py`: `PATH_ITEM_METHODS`, `OPERATION_METHODS`, `QUERY_METHOD`, `ADDITIONAL_OPERATIONS`, `FIXED_HTTP_METHODS`, `PATHS_PARAMETERS`, `path_item_operations`, `holds_path_item`, `operation_responses`, `path_selected`, `name_selected`, `rooted_path`, `effective_parameters`, `inherited_security`, `effective_operation` | callers: `_recommend/_signals.py`, `_target_binding.py`, `parser/openapi.py`, `parser/openapi_scope.py` |
| which members of an OpenAPI object of each role (path item, operation, parameter, header, media type, encoding, request body, response, callback, the root and its components) hold other objects, in one, a list or a map, and their role; the component kind of each role a reference can name, and the kinds the api scope declares models for (`API_DECLARATIONS`, with each model's name suffix), which the recommender reads when it measures `--openapi-include-schemas`; the path items a callback maps its expressions to, every expression but an `x-` extension, which the api scope walks; and the schemas an object of a role holds, through the objects between them: a document a reference names at its root holds the object that reference's position expects (OpenAPI: "a document containing a referenceable Object at its root based on the expected type of the reference"), so those schemas declare its `$id` and `$anchor` values (a Reference Object holds none, and an object that holds itself, as a YAML alias does, is descended once on its path) | `_openapi_objects.py`: `OBJECT_MEMBERS`, `COMPONENT_KINDS`, `COMPONENT_ROLES`, `API_DECLARATIONS`, `object_members`, `held_schemas`, `callback_path_items` | callers: `_recommend/_signals.py`, `parser/_schema_documents.py`, `parser/_usage_sides.py` (`path_item_schema_roots`), `parser/openapi_scope.py` |
| what the security of the target contract says, read alike by the wire plan and both targets: an operation's security requirement alternatives in source order, each piece as declared (an alternative that is not a mapping, a key that is not a scalar, scopes that are not a list of strings) and the view that takes only mappings from string scheme names to lists of string scopes (`Requirement`; empty without a `security` fact), the schemes a requirement names (those the document that uses its operation declares, by name), the scopes a requirement may list for a scheme (scope tokens for oauth2 and openIdConnect; role names, any text, for another scheme, and none in OpenAPI 3.0), and the scheme an http security scheme names, in lower case | `_target_contract.py`: `requirement_alternatives`, `security_requirements`, `scope_problem`, `scheme_catalogues`, `operation_schemes`, `http_scheme` | callers: `_client/security.py`, `_fastapi/plan.py`, `_openapi_wire_plan.py` |
| the text a recorded literal of the target contract holds: the value of a string scalar (`LiteralScalar` holding a `str`), and none for any other literal | `_target_contract.py:literal_text` | callers: `_client/sockets.py`, `_fastapi/plan.py`, `_target_operations.py` |
| what a sequence read item by item gives: the value of every item in order, or none for the whole when one item gives none; a lazy reading stops at the first item that gives none, so a caller whose readings must all run (each records its problem, or may raise) reads them into a list first | `_all_or_none.py:all_or_none` | callers: `_client/plan.py`, `_client/webhooks.py`, `_fastapi/plan.py`, `_mro.py`, `_reference_graph.py`, `_target_contract.py`, `_target_types.py`, `http.py`, `input_model.py`; not routed: `_regex_syntax.py` (`lookahead_patterns`): the literal patterns of the lookaheads, as the regex leaf imports only the standard library and `_records` |
| the parts of a request the client runtime writes and reads back, so that what one site writes another reads alike (a credential placed is the credential a redirect strips, a dot segment refused is the segment sent): the schemes of an HTTP URL (`HTTP_SCHEMES`, also the generator's server base), the placeholders of a path or server template (`PLACEHOLDER`, also the server's and the generator's) and the template filled with values (`filled`), the characters the literal text of a path keeps (`PATH_SAFE`) and the encoding that keeps a text's percent-encoded octets (`percent_encoded`), the name of a query field as forms decode it (`query_field`), and the name of a Cookie pair (`cookie_name`) | `_runtime/client/options.py:HTTP_SCHEMES`, `_runtime/client/paths.py:filled`, `_runtime/model_codecs/parameters.py`: `PLACEHOLDER`, `PATH_SAFE`, `percent_encoded`, `_runtime/client/urls.py:query_field`, `_runtime/client/positions.py:cookie_name` (copied into every client package, `parameters.py` into every server package too; the generator imports `options.py` and `parameters.py`, the runtime never imports the generator) | callers: `_client/render.py`, `_runtime/client/auth.py`, `_runtime/client/client.py`, `_runtime/protocols/client.py`, `_runtime/protocols/pagination.py` |
| the text of a credential the client places, so that a credential obeys the rule of its position and both client authentications write Basic alike: the credentials of the Basic scheme (`basic_credentials`: a basic scheme's and an OAuth client's), the octets a cookie value sent as it is may hold (`cookie_octets`, beside `header_text`: a cookie credential's and a cookie parameter's), and the error the failure of an application's credential callable or callback becomes (`provider_failure`: `AuthError` `provider_failed` keeping it as the cause, for the failures the application failure row below wraps) | `_runtime/client/auth.py`: `basic_credentials`, `provider_failure` (copied with any credential scheme); `_runtime/model_codecs/parameters.py:cookie_octets` (copied into every client and server package) | callers: `_runtime/client/oauth.py` |
| what a failure of application code the client runtime calls becomes, so that every feature keeps the application's own SDK error and chains any other exception alike: an SDK error it raises propagates as it is, with its own cause and context, and any other exception is raised as the calling feature's failure, which keeps it as its cause (`called`, `acalled` with the feature's failure: a credential callable's, an OAuth client secret's and a token callback's `provider_failure`, a cache store's `store_failed`) | `_runtime/client/errors.py`: `called`, `acalled` (copied into every client package) | callers: `_runtime/client/auth.py`, `_runtime/client/oauth.py`, `_runtime/protocols/cache.py` |
| what the client generator calls each helper kind, so that a new kind is named in one row: the label documentation and messages give the kind (`SSE`, `upload`), the keyword the kind's methods take its options by (`HELPER_ARGUMENTS` reserves each), and the runtime class of those options | `_client/naming.py:HELPER_KINDS`, `_runtime/protocols/options.py:_KIND_OPTIONS` (the class each kind's `helper_defaults` take; the generator imports it, the runtime never imports the generator) | callers: `_client/polling.py`, `_client/render.py`, `_client/streams.py` |
| what a protocol helper's configuration stands for at run time, so that the validator checks the records the renderer spells: the selector and request target record of each selector and target (`selector_record`, `target_record`: a body pointer, a header and its occurrence or the status; a parameter's location and name, a querystring property or a body member), the frame every WebSocket message of a codec takes with the media kind its payload is typed as (`MESSAGE_CODECS`), and the continuation kinds that count a pagination helper's position (`COUNTED_CONTINUATIONS`: an item offset or a page number, each with a first value, a step and one end evidence, run as a `CountPlan`) | `_client/protocols.py` (`selector_record`, `target_record`, `MESSAGE_CODECS`, `COUNTED_CONTINUATIONS`) | callers: `_client/render.py` |
| how generated code spells a runtime record the generator holds, so that a record's class, keywords and defaults come from the runtime record itself: its class named from the module of the package's runtime copy that defines it, each field the constructor takes by keyword unless it holds the field's default, a record in a field by its own constructor and a tuple item by item, as a call or as the arguments of a module-level plan constant (rows: a member's plan by its positional constructor, its name and kind and `repeated=True` only when it repeats, for the members of a parameter plan, a form and a form-data body read as parts (`member_plan`: `FieldPlan`, `PartPlan`); a security record's schemes by their constants) | `_target_render.py`: `runtime_record`, `record_plan`, `member_plan` | callers: `_client/render.py` (`_Helpers`, `_Registry.branches`, `_Registry.field_arguments`, `_Registry.form`, `_Registry.multipart_members`, `_Registry.retry_metadata`, `_Registry.servers`, `_Security.source`), `_fastapi/render.py`; not routed: `_client/render.py` (`_Registry.sent_plan`): a member of a body sent as parts writes its kind only for JSON and its codec, media types and style by keyword |
| where a protocol helper's schema reference is and the type its value use is read or sent as, so that every helper kind refuses a missing schema alike: the reference's location when its document has the pointer (`location`), the type of the schema's value use in a direction, or `missing` (`schema_type`), and the refusal that names the setting (`missing_schema`: the item_schema, result schema, schema or event_schema) | `_client/protocol_plan.py`: `HelperPlanner.location`, `HelperPlanner.schema_type`, `missing_schema` | callers: `_client/pagination.py`, `_client/streams.py`, `_client/webhooks.py` |
| how an SSE, NDJSON or webhook helper routes its events, so that the planners, the stream plan and the webhook decoder read one configuration alike: the selector its discriminator reads, none for one event schema (`discriminator`), and whether a stream helper gives an event of an unmapped type as an `UnknownEvent` (`StreamSpec.keeps_unknown`) | `_client/streams.py`: `discriminator`, `StreamSpec.keeps_unknown` | callers: `_client/render.py`, `_client/sockets.py`, `_client/webhooks.py` |
| the names a client package's generated modules define for each other, so that the module that defines a name and every module that imports it spell it alike: the constant or function of a family that serves a module's index-th item (`numbered`: an operation's registry plan and security binding `OPERATION_n`, its keywords record `KEYWORDS_n`, a helper's plans `PLAN_n`, `CANCEL_n`, `STREAM_n`, `SOCKET_n` and typed accessors `_items_n`, `_result_n`, `_immediate_n`, a use's model codec `codec_n`), an operation's response alias (`response_alias`), header decoder (`header_decoder`), the constant of its header decoders (`header_constant`: the method name upper-cased, which the types module claims in its scope, as two names can upper-case alike), the classes of a resource and its views in the sync and asyncio modules (`resource_class`), a resource's PascalCase name (the class name of each part of its dotted namespace, joined), the namespaces a resource opens (its outer ones first) and its parts, and the class of a helper namespace (the target's PascalCase parts, then `Protocols`) | `_client/naming.py`: `numbered`, `response_alias`, `header_decoder`, `header_constant`, `resource_class`, `helper_classes`, `namespace_class`; `_client/plan.py`: `Planner._resource_pascal`, `_opened`, `_namespace_parts` | callers: `_client/codec_render.py`, `_client/protocol_plan.py`, `_client/render.py` |
| what a client package declares from its operations and helpers, so that its clients, runtime copies and documentation read one answer: an operation accepting gzip request bodies (`compresses`: the `compression` keyword, the request coding and the compression runtime), the pagination helpers among its helpers (`_pages`) and whether one follows the URLs a server gives (`PaginationSpec.follows`, `_follows`: a next-URL or Link continuation, the `allowed_origins` keyword and the runtime reference), and whether a cache helper is among them (`_caches`) | `_client/runtime.py:compresses`, `_client/pagination.py:PaginationSpec.follows`, `_client/render.py`: `_pages`, `_follows`, `_caches` | - |
| how a target turns its output into files, so that the client and the server render through their roles and copy their runtime alike: the roles a target renders its modules through (a template directory's overrides, or the builtins without one; `roles`) and the copies of the runtime modules it declares with their packages' initializers, in path order, which the coordinator heads and encodes without formatting (`runtime_files`) | `_target_templates.py:roles`, `_api_generation.py:runtime_files` | callers: `_client/render.py`, `_fastapi/render.py` |
| the values a protocol helper's bindings write into a later request, so that every helper reads and checks them alike: each selector's value read from a response that must give it (`required_values`: a missing value and a header read once that the response repeats refused), and a read value that makes a path segment a dot segment once encoded refused as a value the server gave (`refuse_dotted`: a targeted operation's, a pager's or a stream reopen's segments; the caller's own path arguments in a segment keep the texts `callers` gives) | `_runtime/protocols/pagination.py:required_values`, `_runtime/protocols/writes.py`: `dotted_write`, `refuse_dotted` (copied with any helper that has bindings) | callers: `_runtime/protocols/polling.py`, `_runtime/protocols/streams.py`, `_runtime/protocols/uploads.py` |
| where a protocol helper writes values into a later request and which names it writes, so that every helper's plan derives them alike: the operation taking the values as wire values (`targeted_writes`: each binding's and then each extra target's argument position or pointer, its codec skipped, and the path segments a read value is written to; `targeted` without the path segments), and the header and query fields those writes replace, which a call's options must not patch (`header_written`: a header parameter written, by its name in any case; `query_written`: a query parameter written, by its name, but an exploded form or deepObject object parameter by the properties it owns, any name where it accepts additional ones, and a form querystring by the member a pointer names or, written whole, the properties it owns; a path or cookie parameter, another querystring and the body write neither; a helper's writers are every operation it writes, an upload's create call with the size target included) | `_runtime/protocols/writes.py`: `targeted`, `targeted_writes`, `header_written`, `query_written`, `written_fields` (copied with any helper that has bindings) | callers: `_runtime/protocols/pagination.py`, `_runtime/protocols/polling.py`, `_runtime/protocols/streams.py`, `_runtime/protocols/uploads.py` |
| what a protocol helper reads from a response at a selector, so that every helper reads and refuses response values alike: the wire value a body pointer, a header (every occurrence as an array, or one, a repeated one refused as malformed) or the status gives (`selected`, `read_selector`), one that must be given (`required`), the decoded value a helper returns from a response, read by its accessor only after the wire value has the member (`accessed`: a page's items, an operation's immediate or inline result; a missing or null member, or a None the accessor reads, refused), and the rule a null or mistyped value breaks besides an absent one (`unfit`, through `absence`) | `_runtime/protocols/values.py`: `selected`, `read_selector`, `required`, `accessed`, `unfit` (copied with every helper that reads responses) | callers: `_runtime/protocols/pagination.py`, `_runtime/protocols/polling.py`, `_runtime/protocols/routes.py`, `_runtime/protocols/uploads.py`, `_runtime/protocols/webhook_events.py` |
| whether a protocol helper continues from a checkpoint, so that every resumable helper refuses a state alike: its state as a plain JSON copy that the helper's decoder reads (`decoded_state`: a state that is not JSON, or one that does not fit the helper, refused as the state's invalid value), then the server's expiry it saved not past by the client's wall clock (`unexpired`: refused as expired), in that order (`restored`) | `_runtime/protocols/resume.py:restored` (copied with every polling, stream and upload helper) | callers: `_runtime/protocols/polling.py`, `_runtime/protocols/streams.py`, `_runtime/protocols/uploads.py` |
| the bytes the client runtime moves a body in and keeps of one, so that every read, send and download takes the same slices and every error the same prefix: the 64 KiB slice a body is read, sent, compressed and iterated in (`CHUNK`, `pieces`; a compressor is fed through `_fed`, which calls `check` before each slice where an attempt gives one), the 64 KiB an error keeps of a received body (`MAX_ERROR_BODY_BYTES`, also the helpers' `MAX_RAW_PREFIX`; `bounded_body` cuts a body to it, or to a WebSocket's lower message limit, and tells whether it cut), and how a body written to a path becomes the file under its name or leaves none (`_created`, `_committed`, `_discarded`) and how a failed write ends the stream it started (`_Raw._write_failed`) | `_runtime/client/content.py`: `CHUNK`, `pieces`; `_runtime/client/errors.py`: `MAX_ERROR_BODY_BYTES`, `bounded_body`; `_runtime/client/compression.py:_fed`; `_runtime/client/raw.py`: `_created`, `_committed`, `_discarded`, `_Raw._write_failed` (copied into every client package; compression with a declared coding) | callers: `_runtime/protocols/streams.py`, `_runtime/protocols/websocket.py` |
| which native failure proves that its request was never sent, so that a send counts as unsent exactly when a retry may send it again: a failure to connect or to take a connection from the pool (ConnectTimeout, PoolTimeout, ConnectError), with its retry reason | `_runtime/client/native.py:_unsent` (copied into every client package) | - |
| the timeouts a client call runs within, so that every call, helper session and native client bounds its phases and deadlines alike: phase timeouts that give every phase one value (`every_phase`: a number, None for no limit, a WebSocket handshake's cap), resolved phases as an HTTPX2 timeout (`native_phases`: the SDK-owned native client's from `DEFAULT_TIMEOUT`, a stream's with its idle timeout as the read phase), the deadline a total timeout sets from the instant a call or a helper session started (`total_deadline`), and the earliest of several deadlines, the first given of those that end together (`earliest`) | `_runtime/client/timing.py`: `every_phase`, `total_deadline`, `earliest`; `_runtime/client/native.py:native_phases` (copied into every client package) | callers: `_runtime/client/logical.py`, `_runtime/client/options.py`, `_runtime/protocols/client.py`, `_runtime/protocols/streams.py`, `_runtime/protocols/websocket.py` |
| the call layers of a protocol helper, so that every helper merges its limits and refuses a patch alike: the layers each limit of a call is merged from (`helper_layers`: the call's helper options, then its request options, refused when of another type; then the call's helper options before the client's helper defaults of the helper), and the refusal of a call that fixes an idempotency key of the helper's operations or sends a header or query name of a field the helper writes (`refuse_patched`, by the `written_fields` of the helper's writes: among the call's own extra ones, then the client's and its views' default ones; a pager's count position, which the defaults may set for the first request, among the call's own ones only) | `_runtime/protocols/client.py:_ProtocolCore`: `helper_layers`, `refuse_patched`, `fixed_key`, `named` (copied with any helper) | - |
| the values the client runtime takes from an application, so that every option, record and saved value refuses the same ones: a timezone-aware datetime (`is_aware`: a datetime whose offset from UTC is not None; a token set's expiry, a webhook's now, a cache entry's times, a saved server expiry read back), and an option of its declared types or, where a callable may stand in for it, one that can be called (`checked_instance` with `callables`: a scheme credential, an OAuth client secret and refresh callback, a clock source; each site keeps its own field path), and a duration in seconds (`usable_seconds`: a number, no boolean, finite as a float and not negative, zero only where allowed; row `legacy-compare-before-float`; each site raises its own error) | `_runtime/client/timing.py`: `is_aware`, `checked_instance`, `usable_seconds` (copied into every client package) | callers: `_client/protocols.py`, `_runtime/client/auth.py`, `_runtime/client/oauth.py`, `_runtime/protocols/caches.py`, `_runtime/protocols/resume.py`, `_runtime/protocols/webhook_events.py` |
| which config fields hold paths and JSON and what each stage of a run does with them: every path field is read relative to the pyproject.toml directory when it comes from that file (`~` expanded, and inline JSON of a JSON field is a value, not a file, unless a file of that name exists, which the JSON options read first and `--watch` watches: a failed plan's recovery reads each raw value the same way), the command line expands `~` and resolves the ones `cli_resolved` marks, `generate()` expands `~` in the paths a run writes (`OUTPUT_PATH_FIELDS`: the model output, the model metadata and a target's package) and makes the ones `caller_relative` marks absolute against the caller's working directory (`http_local_ref_path` against the output's directory), and `--watch` watches each as the input, a file, a directory or an output; a target's JSON fields are the JSON fields with the prefix of its settings; the default encoding (also of the JSON files option values name) and the default watch delay | `_config_fields.py`: `PATH_FIELDS`, `TARGET_SELECTORS` and the views of them, `names_path`, `names_file`, `json_file`, `option_path` (`~` expanded, a `~user` that names no user refused as an invalid value of the option), `DEFAULT_ENCODING`, `DEFAULT_WATCH_DELAY` | callers: `__main__.py`, `_cli_config.py`, `_project_config.py`, `config.py`, `json_config.py`, `watch_dependencies.py`; not routed: `http.py`, `format.py` (`CodeFormatter`), `parser/protobuf.py`, `parser/xmlschema.py`: the `encoding` parameter defaults of functions, which every caller passes; `_generation.py` (`_prepare_atomic_generation_remote_lock`): the model outputs the lock is checked against; `_target_selection.py`: the settings file and `http_local_ref_path` of a target render |
| whether a profile selection names a profile: an empty name selects none, as no name does, for `--profile`, the `profile` of `load_pyproject_config()` and of a job, and each parent of `extends`; a run that selects none reads, watches, recommends for and names the base table | `_project_config.py:names_profile` | callers: `__main__.py` |
| which option an enabled option turns on, over any value given for that option (`--use-annotated` turns on `--field-constraints`, `--use-type-alias-type` turns on `--use-type-alias`, `--intersect-combined-schema-keywords` turns on `--intersect-allof-keywords`), at every stage that applies option values, and which option of the table turns on each implied option that is on, for the warning where it was turned off | `_option_rules.py`: `IMPLIED_OPTIONS`, `implied_options`, `implied_option_sources`, `enabled_implied_options`, `enable_implied_options` | callers: `_cli_config.py`, `_option_stages.py`, `base_config.py`, `model/__init__.py`, `parser/jsonschema.py`, `preset.py` |
| which class carries the run-level model configuration (`--extra-fields`, `--allow-population-by-field-name`, `--allow-extra-fields`, `--use-attribute-docstrings`, ...) under `--use-generic-base-class`: it goes to the shared base class of an output type that builds one (`pydantic_v2.BaseModel`, `msgspec.Struct`), and the output type that writes it on each class and builds no base class (`pydantic_v2.dataclass`) leaves it out, which the run warns of with the items the type would have written | `model/output.py:prepare_output_model_config`; `model/base.py:DataModel.create_base_class_model` and `DataModel.config_left_without_generic_base_class`; the overrides of `model/pydantic_v2/base_model.py` (`BaseModel.create_base_class_model`), `model/msgspec.py` (`Struct.create_base_class_model`) and `model/pydantic_v2/dataclass.py` (`DataClass.config_left_without_generic_base_class`) | callers: `parser/base.py` |
| which options a run refuses or warns of together (an option that requires another, or a value of it, and two options that conflict), with which text and action (the package's `Error`, a `ValueError` that pydantic reports as an invalid configuration, a printed refusal, a printed warning), at which stage, in which order, and what the CLI reference documents for the same pair: one row per documented relation, the check on one of them; the stages see different values, so a row never changes stage: `base-validator` (every config as it is validated: on the command line the pyproject.toml values alone, then the arguments alone, never the merge), `cli-validator` (the command line's `Config` with the same two inputs, and the table `load_pyproject_config` reads), `cli-after-preset` (the command line's merged values after its preset and implied settings), `run-options` (a command's resolved run with its record; the `--use-specialized-enum` row reads the value given, row `specialized-enum-by-value`), `sentinel` (the stage of `generate()` that gives `--use-missing-sentinel` its target pydantic version, which every command runs too) and `parser-options` (`generate()` as it prepares the options of its parsers); `generate()` checks `base-validator`, `sentinel` and `parser-options` alone (row `cli-only-refusals`); the options and the input kinds a server or client target requires, which the CLI reference states for the option that selects it | `_option_rules.py`: `OPTION_RELATIONS`, `check_option_relations`, `check_option_relation`, `TARGET_REQUIRED_OPTIONS`, `TARGET_INPUTS` | callers: `__main__.py` (`_apply_model_run_options`, `_resolve_cli_config`), `_cli_config.py`, `_generation.py`, `_option_stages.py`, `base_config.py`; not routed: `__main__.py` (`_diff_against_validation_error`, `_reject_batch_input_diff`, `_generation_option_errors`, `_target_usage_errors`, `_run_config`), `_option_rules.py` (`_validate_output_datetime_class`, `_validate_alias_generator`): refusals with their own relation in `CLI_OPTION_META` or none |
| which values the options of a run take before the parser exists, and what a user sees first where a value does not fit: the stages `preset` (the values a preset gives the fields that are not explicit to it; one that does not fit the target Python version is the package's `Error`), `implied-target` (the settings a server or client target needs that neither a source nor an earlier stage gave a value, the preset included), `sentinel` (the target pydantic version of `--use-missing-sentinel`) and `implied-model` (the constraint settings the other settings imply) run in that one order, each on the config the stages before it left; an entry point brings the record of where its values came from (`RunOptions`), names the stages it runs and where its own checks sit, and the stages read the record, never who calls: the implied model settings read the given fields as they were before the preset (row `implied-reads-given-before-preset`); the values of a stage that differ from the config's are applied to a copy, and the record that comes back names every field a stage gave a value, so nothing reads the fields a config has set after it came in; a call that ran `implied-model` ends, after the entry point's checks, with a `UserWarning` for each option that a source turned off (not a pyproject.toml value of an option that the `preset` stage of the call gave a value under a preset of an argument, which replaces it, row `preset-over-pyproject`) and that is on: where an enabled option turns it on, naming that option, where it came from (the preset that set it, the output model type it was set for, or that it was given as well) and how to turn both off (its argument, or its key where pyproject.toml gave it and no argument did); where the option that turns it on is off, as the command line's validator applied the row to the pyproject.toml values before an argument turned that option off (row `validator-stage-rows`), naming the key, the argument and how it is off (the key, or `--read-implied-options-from-merged-values`, under which `implied-model` gives it False, as the merged values say): a run shows it once, as a later resolution reads the resolved value as the given one and a call of other stages alone reports nothing | `_option_stages.py`: `_run_option_stages` (the stages: `_OPTION_STAGES`), `_replaced_options`, `_warn_of_replaced_options`, `_resolve_preset` (the resolution and its `Error`, `_shared_types.py`: `Error`) | callers: `__main__.py`, `_project_config.py`, `_recommend/__init__.py` |
| whether an option of a run was given, by whom and with which value, and which fields an option stage gave a value, so that every reader gets one answer: the given fields (the keys of the arguments and of the pyproject.toml values with profile and job merged, or the fields a `generate()` config has set; never a field that only a preset or an implied setting set), the fields explicit to a preset (the arguments alone when an argument selects the preset, which then replaces the pyproject.toml values: row `preset-over-pyproject`), the value a field was given (an argument's over the pyproject.toml one, or the value a set field of a `generate()` config had when its run started), the merged values, and the fields with a value from a source or from a stage; the record is built before any value is validated, is never written, and is shared by the copies of the config that carries it | `_run_record.py:RunOptions` (`given`, `preset_explicit`, `set_fields`, `merged`, `given_value`, `staged_by`, `after`) | callers: `__main__.py` (`_get_job_config`, `_main`), `_cli_config.py`, `_option_stages.py`, `_project_config.py`; not routed: `_generation.py` (`_parse_generation_run`), `__main__.py` (`_plan_jobs_unchecked`, `_batch_outer_settings`), `_cli_messages.py` (`_recommend_options_conflict`), `_config_export.py` (`_cli_config_values`), `prompt.py` (`_current_options`): they read the arguments of a command from the namespace, or name the source of a Pydantic floor |
| which output model types are Pydantic's (`pydantic_v2.BaseModel`, `pydantic_v2.dataclass`): the outputs that take the MISSING sentinel, that warn of the coming `--use-annotated` default, for which a target that uses the sentinel implies Pydantic 2.14, that write a type alias as `TypeAliasType` before Python 3.12, that take the Pydantic group of a preset, whose target packages depend on Pydantic, and the Pydantic family of `--input-model-ref-strategy reuse-foreign` (also for no output type); and the arguments a dataclass decorator takes, the keys of `DataclassArguments` | `enums.py`: `_PYDANTIC_MODEL_TYPES`, `DataclassArguments` | callers: `_generation.py`, `_option_table.py`, `_target_binding.py`, `model/base.py`; not routed: `_openapi_codec_plan.py` (`PydanticBackend`), `_fastapi/target.py` (`_BACKENDS`): a `Literal` type of the same values and the server's backends |
| the choices of a command-line option that takes the values of an enum: the values of its members, in their order | `_option_table.py:_values` | - |
| which command-line options are those of a command, whose value no config carries (`--help`, `--generate-prompt`, `--job`, ...), so that a config field and the option table cannot drift: the rows marked `config=False`, the others each setting the config field of its dest | `_option_table.py`: `Option.config`, `COMMAND_DESTS` | callers: `_config_export.py`, `prompt.py` |
| which command-line options are deprecated, and the message each one's help (`Deprecated: <message>`) and documentation row (`CLIOptionMeta.deprecated`, `deprecated_message`) give: the `cli-option` entries of the deprecation registry, by the flag each targets | `deprecations.py:cli_deprecations` | callers: `_option_table.py`, `cli_options.py`; not routed: `_cli_config.py`: the warnings an option emits when it is used, by registry id (`warn_deprecated`) |
| the namespace a parse of the command line starts from: colors on, every other option unset, in the namespace the argument parser fills | `arguments.py:_reset_namespace` | callers: `__main__.py`, `_agent_skill_cli.py` |
| which command-line arguments set a config field to a value | `_option_names.py:option_arguments` | callers: `cli_options.py`, `preset.py` |
| the values that preset config items set, keyed by field name, as pyproject.toml spells them (each item's spelling is `PresetConfigItem.pyproject_value`) | `preset.py:_pyproject_values` | callers: `_recommend/__init__.py`, `_recommend/_rules.py` |
| the command-line arguments that set several config fields to values: each field's arguments (`option_arguments`) in the given order, a value that no option can express left out | `_option_names.py:values_arguments` | callers: `cli_options.py` |
| the value a configuration holds for a field as pyproject.toml spells it, the spelling that rule values and configured values are compared in | `_option_names.py:configured_value` | callers: `_recommend/__init__.py`, `_recommend/_rules.py` |
| the config values that recommended options set together: each option's values in order, a later option's value of a field replacing an earlier one's | `_recommend/__init__.py:_merged_values` | - |
| which classes of two generations of a trial are the same class: a key that one class holds on each side, the identity path of its model or the set of its field names (a class with fewer than two fields has none); a renamed pair is renumbered when the names differ in digits only | `_recommend/_metrics.py:_match` | - |
| how the recommender names a trial candidate next to another configuration: that configuration's label (`current`, `preset`, `recommended` or the selected candidate), then `+` or `-` and the decision of the option the candidate adds or removes | `_recommend/__init__.py:_label` | - |
| how the recommender fills a text with the signals of a schema: the counts and facts by name, an empty fact written as `none` | `_recommend/_rules.py:format_text` | callers: `_recommend/_report.py` |
| how a text report of the command line wraps a paragraph: lines of at most 100 columns, never broken at a hyphen, the first line and the others each after its indent | `_message_text.py:wrapped_lines` | callers: layer `shared` |
| the JSON text of a machine-readable output of the command line and of the JSON Schemas of its outputs and config: indented by two spaces, in the style each output was released with, row `ordered` (key order and non-ASCII text kept: the generation, check, batch, command and recommendation payloads, model metadata), `sorted` (sorted keys: the prompt payload and its schema, the remote lock) or `sorted-ascii` (sorted keys, non-ASCII text escaped: the registry and preset listings, the config schema); a document whose array is not held in memory (the jobs of a batch run, the resources of the remote lock) is written item by item in the same bytes | `_json_output.py`: `dump_json`, `schema_document` (`JSON_SCHEMA_DRAFT_2020_12`, re-exported by `model_metadata.py`), `write_streamed_json` | callers: layer `shared` |
| the keys every structured JSON output of the command line starts with, before its `kind`: `version` 1 and `format` `json` | `_json_output.py:OUTPUT_HEAD` (typed by `OutputHead`, which `_Envelope` of `prompt.py` declares as payload fields) | - |
| the payload `--emit-model-metadata` writes: `version` 1, then the generated models (none for a run that collected no metadata) | `model_metadata.py:model_metadata_payload` (typed by `ModelMetadata`) | callers: `parser/base.py` |
| how a registry of the command line (deprecations, experimental features) is listed: its entries as JSON (`sorted-ascii`), a text table (each entry's wrapped note after it where the registry's page sets `table_notes`: experimental features) or a Markdown page with a summary table and the details of each entry, the format `--list-deprecations` / `--list-experimental` names, the JSON items of its `--output-format json` payload, and the release-note sections of a version (a heading and a bullet per entry, only when it has entries) | `_registry_render.py`: `_RegistryPage`, `_render_registry`, `_render_registry_table`, `_render_registry_markdown`, `_render_registry_entries_json`, `_render_release_notes` | callers: `deprecations.py`, `experimental.py` |
| how an option of the command line is found and described: the item of each option (its flags, documentation row, relations, `pyproject.toml` key, the dated presets that set it and the recommender's decision), the query rules and the text and JSON items of `--search-options` | `_option_search.py`: `option_records`, `preset_participation`, `recommender_decision`, `search_options`, `render_option_search`, `label_lines` | callers: `__main__.py` (`_print_option_search`) |
| the JSON Schemas `--output-format-json-schema` prints: their names, in the order of the option's choices, the function that writes each, and where the command line prints it, row `argv` (before the argument parser loads, when the request is the whole command: `config`, `generation`, `model-metadata`, `structured-output`), `parsed` (once the parser has read the command, before `--version`: `generate-prompt`) or `main` (where the command handles `--version`: `recommend-options`); a parsed command with the options of `--install-skill` steps aside from the fast paths, so that every name refuses them without it | `_json_output.py`: `JSON_SCHEMA_NAMES`, `json_schema_path`, `json_schema_text` | callers: `__main__.py` |
| targets: whether a type admits None and how None is stripped (the target half of the null row above; a target never inspects members for `NoneType`) | `model/_decisions/nullability.py` (`written_annotation_null` for an annotation the document writes) | callers: `_target_types.py` |
| targets: the JSON and lexical kind of a type's values (the kind tables of codecs, parameters, forms and parts), and the kind of each strict or constrained Pydantic scalar type, which the lexical kinds and the client's JSON types both read | `_target_types.py:TypeTables.json_kinds` (one table by class, `_LEAF_KINDS` with `CONSTRAINED_SCALARS`, and the vocabularies `schema`, `codec` and `lexical` as rows of `_VOCABULARIES`), `TypeTables.lexical_kind` | callers: `_client/codec_plan.py`, `_client/model_facts.py`, `_json_schema.py`, `_openapi_wire_plan.py`, `_target_binding.py`, `_target_types.py` |
| how a parser builds a field it writes: the field class's constructor (its validation-free form for the `property` row where the class declares one), the configured field options each kind of field takes (a new option reaches every kind unless its row leaves it out; rows `property`, `typename`, `array-root`, `root`, `enum-member`, `bare`, and `legacy-graphql-field`, `legacy-boolean-property`, `legacy-alias-option-only`), the alias or validation aliases and the `--serialization-aliases` entry of a named field; the name, original name and aliases that a copy takes from the placeholder it replaces, and those a field built earlier takes for a new name (rows `required-copy`, `final-class`, `rename`), in the form the field class writes them (`DataModelFieldBase.alias_form`: a field before Pydantic 2.4 writes a non-identifier alias as the serialization alias and a validation alias, as its constructor does, unless its class has a generated base class, whose signature the class takes, so the alias stays `alias=`; `GenerationStore.set_field_identity` and `rename_field` write it, for the class the caller says inherits or the model that holds the field, and `set_base_classes` writes it again for the fields of a model it leaves without a base class, as L3 `delete_duplicate_models` leaves a model whose only base is a root model); whether a required field keeps its default beside `required` under `--use-default` (`use_default_with_required`), where it is built and where a required name makes it required later; the description of a GraphQL enum value, which its member takes in its extras only where `--use-field-description` or `--use-inline-field-description` writes it (a Pydantic field with a description registers the `Field` import, which moves the order of the module imports) | `parser/base.py:Parser._build_field` over `Parser._field_policy` (the constructor of each row with the `Parser._field_option_kwargs` it takes, read once per run), `Parser._field_aliases`, `Parser._take_field_aliases`; `parser/_field_rows.py`: `FieldRow`, `FieldFacts`, `FieldAliasRow`, `FieldIdentity`, `FIELD_OPTIONS_LEFT_OUT`, `field_options_left_out` (the `legacy-*` rows take every option under `--apply-field-options-to-every-field`), `FIELD_ROWS_BUILT_WITHOUT_VALIDATION`, `FIELD_ROWS_WITHOUT_VALIDATION_ALIASES`, `uses_default_with_required`; `parser/_passes/_shared.py:placeholder_identity`; `model/base.py:DataModelFieldBase.alias_form` (the form is written by `model/pydantic_v2/dataclass.py:DataModelFieldBackport` and `parser/generation.py:_write_alias_form`) | callers: `model/__init__.py`, `parser/_field_copies.py`; not routed: `model/pydantic_v2/base_model.py` (`BaseModel.create_typed_extra_field`): the typed extra field of a generated model |
| the method resolution order of generated models and the effective fields a model has with its bases (targets enumerate members through it, not by their own C3): the C3 merge and walk over any item, by rule `first-head` (the generator's order: a conflict takes the first head, a cycle is cut where the walk meets it) or `python` (Python's order, None where Python refuses the class), the descendants-first order of bases, and the member each name resolves to through that order (the first owner that declares it, at the place of the last: msgspec's struct options, the fields of a TypedDict; or, as dataclasses, Pydantic and msgspec collect fields, the field of the first base whose own bases or itself declare it: the fields of every other model and the fields a target binds), with whether a field takes a positional place in the constructor | `_mro.py`: `c3_merge`, `linearize`, `sort_descendants_first`, `resolve_members`, `collect_members`; `model/base.py:linearize_data_models` (the models' order, from the snapshot of their bases) | callers: layer `output-model`, layer `parser`, layer `parser-passes`, layer `shared` |
| which schema parts a model inherits and in what order a reader meets them, hence which ancestor's declaration of a property it takes: the inherited schemas of the bases in C3 order, each as its parts, the schema first (row `c3`: the first declaration of a property wins), or ancestors first, each with its members first (row `ancestor-first`: the order of the fields a request or response variant collects); the parts are the members `all_of_members` reads | `parser/_inherited_schemas.py:walk_inherited_schemas` (the records `_InheritedSchema` and `_BaseList` keep what is read of a reference key and of a tuple of keys) | callers: `parser/jsonschema.py`; not routed: `parser/_rw_split.py` (`join_rw_model_property_flags`), `parser/_schema_validators.py` (`get_input_names_by_property`): open: the read/write flags of a schema from its members as written, and the names a base without a model declares from its own `properties` alone; `parser/_rw_split.py` (`collect_inherited_fields_for_request_response`): another rule: it reads the C3 order and takes for each name the first schema whose own fields hold it |
| Pydantic `extra`, closedness and by-name configuration of a model through its bases (targets read it, never derive it) | `model/pydantic_v2/base_model.py`, `model/pydantic_v2/dataclass.py`: `_applied_config_items` (a model merges its bases' in order, then its own; a dataclass applies its own, else its first base's) | callers: `_fastapi/plan.py`, `_openapi_codec_plan.py`, `_target_binding.py` |
| targets: the structure and spelling of a model type: the model's `TypeExpr`, frozen once at the seam (no target builds, unwraps or inspects a type view for a decision) | `types.py`: `type_expr_of`, `render_type_expr`; planned: `freeze_type` in `_target_types.py` | - |
| targets: the Python builtins a type names bare, which a module's own names must not shadow: the twelve classes a `BuiltinType` names (`bool`, `bytes`, `complex`, `float`, `int`, `str`, `object`, `list`, `set`, `frozenset`, `dict`, `tuple`) | `_target_contract.py:BuiltinName` | callers: `_target_binding.py`, `_target_module.py` |
| targets: the operation plan both targets read (groups, operation and argument names, settings resolution, parameters and defaults, media, bodies, responses, status classes, bodyless statuses, forms, parts, security requirements); where the client and the server differ, a named policy row | `_target_operations.py` (the computations both targets share today: the grouping tag, derived operation and type names, argument names and `--aliases` entries, settings resolution, path placeholder checks, whether a document declares a declaration itself (`declared_in`), a media key's normalized type and its refusal (`declared_media_type`), whether a body or response sends JSON null (`json_null`), whether a body's model reads and writes it, all but raw bytes the models leave unconstrained (`coded_use`), the refusal of a use without a native type or with one no generated module can import (`native_type`, `UNSPELLABLE`, reported at the binding stage by `binding_problem`), the text of an operation's docstring (`operation_docstring`: a configured description, else the operation's summary and description under `--use-schema-description`, else its route after the policy's verb), and the stop of a planning phase (`raise_planned`); the differences are rows of `TargetPolicy`, `CLIENT` and `SERVER`; statuses and media types are the HTTP vocabulary row's) | callers: `_client/codec_plan.py`, `_client/plan.py`, `_client/render.py` (`_Resources.docstring`), `_client/security.py`, `_client/tools.py`, `_fastapi/plan.py`, `_fastapi/render.py` (`ServerRenderer.method`) |
| targets: how a model use's native codec is chosen and copied, alike in both targets: the file a target copies and the module generated code imports from of each model codec runtime module, and the runtime module that writes the extra members of Pydantic dataclasses, which Pydantic never dumps (its files, its own and those of the codec modules it imports, its module, the serializer a client's codecs take and the JSON writer a server's responses dump by) | `_openapi_codec_plan.py`: `codec_file`, `codec_module`, `ExtrasRuntime` (`EXTRAS`) | callers: `_client/codec_plan.py`, `_client/codec_render.py`, `_client/render.py` |
| targets: how the targets read one accepted batch: its type uses and symbols by identity, the field bindings of each symbol in the order its class declares them, the value use of each schema occurrence by its location and direction, the facts of the value an alias or root model stands for (the one member the binder gives it), whether a parameter, header or request body is required (its `required` fact, which the binder records as the parser reads it, a value such as `'yes'` or `1` included, and refuses where the parser does: `_target_binding.py:_read_required`; true for a path parameter a placeholder names; a header records no location or name, which its headers map implies), and the first reference of a declaration that reaches no object or whose document does not load | `_target_contract.py`: `uses_by_id`, `symbols_by_id`, `members_by_consumer`, `schema_uses`, `wrapped_facts`, `wrapped_type`, `is_required`, `unresolved_reference` | callers: `_client/model_facts.py`, `_client/plan.py`, `_client/security.py`, `_fastapi/plan.py`, `_openapi_wire_plan.py`, `_target_types.py` |
| targets: the id of a type use a binding records (`TypeUseId`): the sites a use is located at (its use site, schema and declaration, each in its loaded document), the direction its role reads or sends (`neutral` for a schema's own use), and the neutral value use a schema has of itself, which `schema_uses` binds and the lookups of the extra and helper schemas find by that id | `_target_binding.py:_SchemaUses.use_id` | callers: `_target_binding.py` |
| what the wire declarations of an operation hold, read alike by the wire plan and both targets: the children of a declaration of one kind, in order (`children_of`: a response's media, headers and links, a body's media, a media's encodings, an encoding's headers), the media of an operation's request body, none without one (`request_media`), and the headers the encodings of that body declare (`encoding_headers`) | `_target_contract.py`: `children_of`, `request_media`, `encoding_headers` | callers: `_client/plan.py` (`Planner._headers`, `Planner.media_list`, `_encoded`, `encoding_header_uses`, `form_uses`, `style_uses`), `_client/target.py`, `_fastapi/plan.py`, `_openapi_wire_plan.py` (`_headers`, `_unnamed`, `media_encodings`); not routed: `_openapi_wire_plan.py` (`operation_uses`, `_content_parameter`), `_client/plan.py` (`Planner.media`): the children a use walk descends into, the content of a content parameter and the encodings of a media that need a header only parts carry |
| the style a parameter or a form member's encoding writes and whether it explodes (OpenAPI: the Encoding Object's `style` and `explode` follow the Parameter Object's): the style defaults by the location, and an `explode` that is not given is true for the form and cookie styles | `_openapi_wire_plan.py:_style_of` | not routed: `_fastapi/plan.py` (`_planned`), `_client/plan.py` (`_encoded`): whether an encoding's written facts differ from the defaults |
| which keywords of a schema hold subschemas, the shape of each value (a map of named schemas, a list, one, or one or a list) and the roles each keyword plays (applicator, in place, conditional, child of an array or an object, unmatched, unevaluated, held as a `JsonSchemaObject` field, definitions); a walker that visits another set or order than a role gives keeps it as a named view of the table; the keywords that hold schemas only for references (`DEFINITION_KEYS`) and those whose values are instance data; the subschemas one keyword holds, read by its shape, and the walk over every value of a loaded JSON value (the tool table of a generated client keeps its own copy of the keywords that hold schemas, `_runtime/client/tools.py`: `_NAMING` and `_HOLDING`, as the runtime never imports the generator) | `_json_schema.py`: `SCHEMA_POSITIONS`, `SCHEMA_SHAPES`, `schema_positions`, `DEFINITION_KEYS`, `INSTANCE_DATA_KEYWORDS`, `subschema_entries`, `json_nodes`; views `SCHEMA_MAP_KEYS`, `SCHEMA_VALUE_KEYS`, `COMBINATOR_POSITIONS`, `NAMED_SCHEMA_MAPS`, `MODELED_SCHEMA_MAPS`, `ITEM_POSITIONS`, `NAMESPACE_DEFINITION_KEYS`, `MODEL_VALUE_POSITIONS`, `REF_PRE_PASS_FIELDS`, `REF_PRE_PASS_POSITIONS` | callers: `_client/protocols.py`, `_input_model_transport.py`, `_recommend/_metrics.py`, `_recommend/_signals.py`, `input_model.py`, `input_model_result.py`, `parser/_all_of_values.py`, `parser/_inherited_schemas.py`, `parser/_intersection.py`, `parser/_schema_documents.py`, `parser/_schema_object.py`, `parser/_schema_reading.py`, `parser/_schema_refs.py`, `parser/_schema_validators.py`, `parser/jsonschema.py`, `parser/xmlschema.py` |
| how a block runs with the generator's own warnings ignored (a retry parse, a recommendation trial, a probe of a type: the run the user sees reports them): the warning filters saved, one category (every warning by default) ignored while the block runs, and the filters restored after it | `_warning_control.py:quiet` | callers: `__main__.py`, `_generation.py`, `_recommend/_trial.py`, `parser/_inherited_schemas.py`, `parser/base.py`, `parser/jsonschema.py` |
| whether a warning about a schema is shown: once per parse for each key it reports (the schema's location, with the keywords or patterns it names), recorded in that warning's set of the parser once the warning is shown, so a block whose warnings the filters ignore (`quiet`, as the inherited property map and the request/response walk read schemas) leaves the key to the parse that shows it | `_warning_control.py:first_report` | callers: `parser/jsonschema.py` |
| which frames a warning's `stacklevel` and the caller of `Parser.parse()` skip: the wrappers that `--debug` puts around the functions it traces | `_warning_control.py:is_tracer_frame` | callers: `parser/_pipeline.py` |
| which module the filters of a warning match, for code that moved out of a public module: the module it came from, and the package for a frame in the generation core | `_warning_control.py:warn_at_frame` | callers: `parser/_passes/_warnings.py`, `parser/_pipeline.py` |
| how a message lists items in English: the conjunction before the last item, also after a serial comma from three items on, or between every two items; and the first items of a longer list followed by how many more there are | `_message_text.py:english_list`, `_message_text.py:listed_with_more` | callers: layer `parser`, layer `parser-passes`, layer `requirements`, layer `shared`, layer `target` |
| which form a word of a message takes for a count: the one form for exactly one, else the other (by default the word with `s`, or `es` after an `s`), also with the count written before it | `_message_text.py:for_count`, `_message_text.py:counted` | callers: layer `output-model`, layer `parser`, layer `parser-passes`, layer `shared`, layer `shared-model`, layer `target` |
| how a message, a help text or a registry entry names an extra of the generator: its requirement (`datamodel-code-generator[x]`) and the pip command that installs it, written as a shell runs it (no prompt character), as a code span or as plain text | `_message_text.py:extra_requirement`, `_message_text.py:install_command` | callers: layer `parser`, layer `shared` |
| how a block runs with context variables set (the scopes of an invocation, a parse or a rendering): each variable set to its value in order before the block, and reset by its token in reverse order after it, also when the block raises | `_context_scope.py:context_values` | callers: `_naming_hint.py`, `_parse_memo.py`, `_source.py`, `deprecations.py`, `input_model.py`, `model/base.py`, `parser/_passes/_state.py`, `parser/base.py`, `reference.py`, `util.py`, `watch_dependencies.py` |
| the reason (`Why`) a field's render plan records for an item that more than one output backend writes (the plain or `Annotated` annotation; the default as given, written alone after the annotation, Pydantic's `MISSING`, or none for a required field; the factory of a mutable default or of an optional nested model; a forced assignment; an explicit alias; a constraint the type does not take): its rule, keyword and option, one value each; a reason only one backend writes stays in that backend's module | `model/_render_plan.py` (`PLAIN_ANNOTATION` to `UNTAKEN_BY_TYPE`, beside `Why` and `RuleId`) | callers: `model/base.py`, `model/dataclass.py`, `model/msgspec.py`, `model/pydantic_base.py`, `model/pydantic_v2/base_model.py`, `model/pydantic_v2/dataclass.py`, `model/typed_dict.py` |
| how a message, a warning or the model metadata names the schema object it is about: its location as `document#pointer` with the document URL redacted (`redact_reference`), or the caller's text when it has none; the parse path of a `SchemaParseError`, which redacts each part when it is printed; a message about a text that may hold a lone surrogate names the location, else that of a model, else the model's path, with each lone surrogate written as its escape, which no UTF-8 stream prints | `_url_redaction.py:named_location`, `parser/_schema_object.py:_named_path`, `reference.py:named_schema_location`, `_message_text.py:printable_text` | callers: layer `output-model`, layer `parser`, layer `parser-passes` |
| how the parse of the input sources ends: after the parse in its block, the targets the parsed documents leave (row `resolve`: the targets the sources reserve, `_resolve_unparsed_json_pointer`, for JSON Schema, Avro, XML Schema and Protocol Buffers; OpenAPI's `_resolve_specification_targets`, which parses the models specialized for a dynamic scope first and the models that parameter models use last; AsyncAPI's `_resolve_asyncapi_unparsed_json_pointer`, which reads each target in the document of its context), then `_end_schema_parsing`, and on every path the release of the inherited-field state (`_clear_inherited_field_caches`) and of the local source cache | `parser/jsonschema.py:JsonSchemaParser._parsing_session` | callers: `parser/_schema_documents.py` |
| how a cache of a run or of the process bounds what it keeps: a map of the most recently used keys, where a read of a key it holds makes that key the most recently used (unless the reader refuses the value, as a stale XML Schema entry) and a write drops the least recently used keys past the bound the caller gives, returning what it dropped; a cache that keeps a value only from the second sighting of its key marks the keys it saw in such a map | `_caches.py`: `BoundedLru` (`recent`, `put`), `SeenKeys.mark` | callers: `_source.py`, `http.py`, `model/base.py`, `parser/xmlschema.py`; not routed: `_runtime/protocols/cache_stores.py` (`_Entries`): generated packages copy it, and it never imports the generator |
| which nodes a walk from some starts reaches, and in which order: a stack walk that takes the node pushed last first (the last start first), takes a node unless it took one of the same key before (the node itself, or its key, such as a model's identity or a name), and pushes the nodes the visit of the node returns, in their order; a walk that needs only the set of nodes reads the same walk | `_graph.py:reach` | callers: layer `input-model`, layer `output-model`, layer `parser`, layer `parser-passes`, layer `shared`, layer `target` |
| which nodes reach some seeds: the seeds and every node from which an edge, or a chain of edges, leads to one of them; each user gives the edges (the types of a model's fields and its bases, or its bases alone) | `_graph.py:reaching` | callers: layer `output-model`, layer `parser`, layer `parser-passes`, layer `shared` |
| which loaded document the file part of a reference key names: the document at that file (`_get_ref_body`, which a parser may extend, as OpenAPI indexes the discriminators of each document it loads), or the document being parsed when the part is empty | `parser/_schema_refs.py:ref_file_document` | callers: `parser/jsonschema.py`, `parser/openapi_scope.py` |
| the value a reference key names: the document its file part names (`ref_file_document`), or a tree the reader gives, its fragment split by the parser's reading (`SlashNames`) or by the legacy row of the reader (`PointerReading`), and walked by row `refusing`; the record of a prepared tree keeps it by fragment and reading (`parser/_schema_graph.py:SchemaGraphBuilder.pointer_value`), so every reader of one tree shares it and the walks take a key's node from it | `parser/_schema_refs.py:read_ref_value` (in the loaded document; with `as_schema`, as a schema); `parser/_schema_documents.py:ref_value_in` (in a given tree); `parser/_schema_reading.py:ref_fragment_tokens` | callers: `parser/asyncapi.py`, `parser/jsonschema.py` (`JsonSchemaParser._get_ref_raw_schema`, `JsonSchemaParser._parse_all_of_single_ref`), `parser/openapi.py`; not routed: `parser/_schema_documents.py` (`ref_pointer_parts`), `parser/jsonschema.py` (`JsonSchemaParser._parse_pointer_ref`, `JsonSchemaParser._parse_base_stand_in`, `JsonSchemaParser.resolve_ref`, `JsonSchemaParser._parse_file`), `parser/_schema_refs.py` (`recursive_ref_target`), `parser/openapi_scope.py`: the readers of the parts of a key's pointer, split by the parser's reading |
| the directory references from a loaded document resolve from: the document's directory, read from the file system once per parse, or none for a URL document; and the current base path a context sets again or the resolver's base path enters, set without reading the file system again (the resolver's base path joined to itself, read once per parse) | `parser/_schema_refs.py:schema_document_directory`, `parser/_schema_documents.py:base_path_context` | callers: `parser/asyncapi.py`, `parser/jsonschema.py`, `parser/openapi.py` |
| how a schema refers to one of its definitions by name: `#/<key>/<name>`, with the key `definitions` or `$defs` and the name as the reference writes it (the converters write `definitions`, the schemas of input models and the rewritten local references `$defs`); a reader that tells such a reference by its start reads the same text without a name | `_json_schema.py:definition_ref` | callers: `input_model.py`, `parser/asyncapi.py`, `parser/avro.py`, `parser/jsonschema.py`, `parser/protobuf.py`, `parser/xmlschema.py` |
| which JSON types the types a `type` keyword lists admit: the ones it lists, and `integer` where it lists `number`; the types two lists both admit, in the order of the first (a `number` of the first gives `integer` where the second admits only integers), and those of them that no other of them admits | `_json_schema.py:admitted_types` | callers: `_client/pagination.py`, `parser/_inherited_schemas.py`, `parser/_intersection.py`, `parser/_schema_reading.py`, `parser/_schema_validators.py`; not routed: `_runtime/model_codecs/media.py`: generated packages copy it, and it never imports the generator |
| which types a `type` list holds other than `null`, in their order: each one it lists (a type listed twice counts twice where `has_multiple_types` counts them) or, with `distinct`, one of each (the types a heterogeneous root union under `--field-constraints` counts, and the one type beside `null` whose constraints a schema takes) | `_json_schema.py:non_null_types` | callers: `parser/_all_of_values.py`, `parser/_inherited_schemas.py` (`copy_carries_override`, `merge_inherited_type_shape_dict`), `parser/_intersection.py`, `parser/_schema_object.py`, `parser/_value_keywords.py`, `parser/jsonschema.py` (`JsonSchemaParser._build_constrained_type_union`, `JsonSchemaParser._get_array_union_non_array_types`, `JsonSchemaParser._get_data_type`, `JsonSchemaParser._iter_non_object_union_types`, `JsonSchemaParser._should_skip_root_field_constraints_for_multiple_types`, `JsonSchemaParser._with_open_enum_type`); not routed: `parser/jsonschema.py` (`JsonSchemaParser._has_shared_numeric_union_constraints`, `JsonSchemaParser._get_type_array_data_type`), `parser/_schema_reading.py` (`_object_map_other_types`), `parser/_inherited_schemas.py` (`get_inherited_schema_types`): tests of every listed type against a set that holds `null`, which read no order; `parser/_inherited_schemas.py` (`is_inherited_type_narrowing`), `_client/pagination.py`: it keeps `null` where the value writes it |
| the type of a member of a `type` list other than `null` that is not the object of its own model: where the constraints of the schema are localized into the members, the annotated alias that takes those of them that apply to the member's type (where none apply, the type it takes otherwise); otherwise the map of an object member whose map values the run types, and any other member's type and format without constraints | `parser/jsonschema.py:JsonSchemaParser._type_list_branch` | callers: `parser/jsonschema.py` (`JsonSchemaParser._add_array_union_non_array_types`, `JsonSchemaParser._build_constrained_type_union`, `JsonSchemaParser._iter_non_object_union_types`); not routed: `parser/jsonschema.py` (`JsonSchemaParser._get_constrained_data_type`, `JsonSchemaParser.get_data_type`): the members beside an object map that keep their constraints |
| which models the passes leave out as unused, by identity: the passes between the module loop and unused-model removal leave out every unused model of the run (`run_unused_models`), the render preparation of a module the unused models it added, and the nested-default-factory decision and unused-model removal the unused models whose module writes the list they leave (`unused_model_lists`, which says whether it does) | `parser/_passes/_shared.py`: `UnusedModels`, `run_unused_models`, `unused_model_lists` | callers: `parser/_passes/decide.py`, `parser/_passes/imports.py`, `parser/_passes/modules.py`, `parser/_passes/defaults.py`, `parser/_passes/type_aliases.py`, `parser/_passes/render_prep.py` |
| how the client runtime reads received text: the bytes in the charset their raw content type names, UTF-8 when it names none or an unknown one, a byte that charset cannot decode raising `UnicodeDecodeError` for each reader to turn into its own failure | `_runtime/client/media.py:charset_text` (copied into every client package) | callers: `_runtime/client/multipart_responses.py`, `_runtime/client/operations.py`, `_runtime/client/raw.py` |
| how the generator fetches the text of a URL input or of a remote reference: with the HTTP options of the config or the parser that asks for it (the headers each request sends, TLS verification, the query parameters of the first request, its timeout or the default one, whether a private network host may be named, the encoding the body is read in, and its HTTP backend unless a parser's session brings its own client stack and response observer) | `http.py:_get_configured_body` | callers: `_generation.py`, `_recommend/__init__.py`, `parser/base.py` |
| how an operation that replaced an entry of a process-wide mapping puts it back: the entry saved before (`mapping.get(key, ABSENT)`), or no entry when the mapping held none | `_process_state.py`: `ABSENT`, `restore_entry` | callers: `dynamic.py` (`_execute_multi_module`), `input_model.py`; not routed: `dynamic.py` (`_execute_single_module`), `format.py` (`_restore_watch_package`): a single dynamic module under a name no module holds, and the parent package attribute a failed formatter refresh puts back |
| whether an annotation of an input model names a class itself: no generic alias or other special form (`get_origin` gives none) and a `type` | `input_model.py:_plain_class` | - |
| whether an object is a Pydantic model class: a `type` that subclasses `BaseModel`, `BaseModel` itself included | `input_model.py:_model_class` | not routed: `dynamic.py`: the models of a generated module are classes already |
| the family of a class of an input model: an enum, a Pydantic model, a class with typed fields that is no Pydantic model (a dataclass, of the Pydantic family where it is one of Pydantic; a TypedDict; a msgspec Struct), or another | `input_model.py`: `_get_type_family`, `_typed_fields_family` (the classes with typed fields) | - |
| the JSON Schema a root class of an input model is written to, and the generator that writes it: a Pydantic model, a dataclass or a TypedDict, with the Python types JSON Schema cannot express added | `input_model.py:_model_schema_with_python_types` | - |
| the typed fields of a class of an input model: the fields Pydantic holds for it (the `model_fields` of a Pydantic model, asked of `_model_class`: an attribute of that name on another class is a field of its own; under `--read-input-model-dataclass-fields-by-alias` also those of a Pydantic dataclass) and the annotation of each field: of those fields for a Pydantic model, else the type hints of the class; a native field path reads the raw annotations of the class instead (its own only, `Annotated` kept, strings under `from __future__ import annotations`), as the generated code that evaluates the path does | `input_model.py`: `_pydantic_fields`, `_model_field_annotations` | - |
| how an annotation of an input model is descended: the annotation, then each argument below it (`get_args`) in written order, with the argument indexes that lead to it; the metadata of an `Annotated` is an argument like any other | `input_model.py:_annotation_nodes` | - |
| the local path a file URI names (RFC 8089): the path of the URI, percent-decoded, a host other than `localhost` making it a UNC share, its query and fragment left out | `_paths.py:file_uri_path` | callers: `_target_documents.py`, `parser/_schema_documents.py`, `parser/jsonschema.py` |
| the exit code of each outcome of the command line: 0 done, 1 a difference found (a check or an input diff), 2 an error, 3 interrupted | `enums.py`: `_ExitCode` (`OK`, `DIFF`, `ERROR`, `INTERRUPTED`) | callers: `_shared_types.py` (`Exit`): the public enum of the exit codes takes its members from the home; `__main__.py` (`_print_json_schema`), `_agent_skill_cli.py`, `_target_cli.py`; not routed: `__main__.py` (`<module>`): the `sys.exit(0)` of the module-level fast paths (`--version`, `--help`, the prompt) run before its import block |
| the schema default the property a field is built from declares, as the field keeps it for default value overrides: its value, none declared (`_RAW_SCHEMA_DEFAULT_UNDEFINED`) or no record (a run without overrides, a field no property builds) | `parser/_passes/_keys.py:raw_schema_default`, `declares_raw_schema_default` | callers: `parser/_passes/_shared.py`; not routed: `parser/jsonschema.py` (`JsonSchemaParser.get_object_field`), `parser/_field_copies.py` (`_copy_resolved_inherited_field`): the writes of the record |
| whether the schema at a key splits under `--read-only-write-only-model-type request-response`, as the parser caches it: one answer for both variants, `Request` and `Response`, which split together | `parser/_rw_split.py:_cache_request_response_split` | not routed: `parser/jsonschema.py` (`JsonSchemaParser._register_root_model_as`): a root model's split records each variant after preparing it |
| which JSON types a `type` keyword lists, in order: the one a string names, or the string items of a list, and none for any other value | `_json_schema.py:declared_types` | callers: `_recommend/_signals.py`, `parser/_all_of_values.py`, `parser/_inherited_schemas.py`, `parser/_intersection.py`, `parser/_schema_object.py`, `parser/_schema_validators.py`, `parser/_value_keywords.py`, `parser/jsonschema.py` |
| whether a generation class is one of the built-ins: a model, field or type class that the model package defines (its module is under `datamodel_code_generator.model.`), not a custom one | `model/base.py:_model_package_class` | callers: `parser/base.py`; not routed: `model/_render_plan.py` (`_package_class`), `model/pydantic_v2/version.py`, `parser/_inheritance_check.py`: another rule: whether a class is one of the package's at all, a built-in Pydantic v2 model, and the backend modules the inheritance check names |
| whether a built-in template is rendered with its compiled renderer, whose output equals the Jinja output: the class is one of the built-ins and no custom template directory is set; a custom class or a custom template directory renders it with Jinja, and so does a model rendered with positional arguments | `model/base.py:_builtin_renderer` | callers: `model/pydantic_v2/base_model.py` |
| the type a Python type expression spells: the expression bound for the target (`parser/_type_overrides.py:bind_python_type`: its names and the imports they take), written as the bound expression rendered, with the bound type as its `python_type` | `parser/_type_overrides.py:python_type_data_type` | callers: `parser/jsonschema.py`; not routed: `parser/_passes/_import_aliases.py` (`_alias_data_type_structured_imports`): another rule: the import aliases a bound type takes later, rewritten through the store |
| the arguments a code formatter of generated modules takes from the model settings: the target Python version, string wrapping, quotes (`skip_string_normalization` unless `--use-double-quotes`), the custom formatters and their arguments, the encoding, the formatters, the built-in line length, and whether imports used only for type checking move into `TYPE_CHECKING` blocks (unset, the model class and whether the output has several modules decide) | `format.py:_model_formatter_arguments` | callers: `_api_generation.py`, `_generation.py`, `parser/base.py` |
| whether a name can name the shared schema validator base class (`--schema-validator-base-class-name`): a name the target Python binds (row `target` of `is_python_name`), or none given; the message when it cannot | `base_config.py:_schema_validator_base_class_name_error` | callers: `_cli_config.py`, `config.py`, `parser/base.py` |
| whether a reference or an input names a URL, not a path: it starts with `https://`, `http://` or `file://`, the schemes the generator fetches | `_url_redaction.py:is_url` (also `reference.is_url`) | callers: `__main__.py`, `_cli_config.py`, `parser/_schema_documents.py`, `parser/_schema_object.py`, `parser/_schema_refs.py`, `parser/_union_tags.py`, `parser/jsonschema.py`, `reference.py` |
| the field whose default an override of an inherited field takes where its class defers the inherited default: the inherited field where `--allof-merge-mode` inherits `default` (`parser/_intersection.py:inherits_keyword`) and the override declares no default, else the override | `parser/_passes/_shared.py:inherited_default_source` | callers: `parser/_rw_split.py`, `parser/jsonschema.py` |
| the schema version a document is read by and its features (whether the keywords beside a `$ref` apply, `ref_sibling_keywords`: every draft but draft 4, 6 and 7, OpenAPI 3.1 and later, AsyncAPI 3, and `auto`): the configured version unless `auto`, else the one the document declares (`$schema`, `openapi`, `asyncapi`), else that of the document that loads it, else the document's own content; a JSON Schema document a specification loads keeps the specification's own fields | `parser/schema_version.py:document_dialect` (`DocumentDialect`, the draft flags of `_DRAFT_FLAG_CHANGES`; `configured_version`, the configured version unless `auto`, which the Protocol Buffers and XML Schema parsers read too) | callers: `_recommend/_signals.py`, `parser/_schema_documents.py`, `parser/jsonschema.py`, `parser/protobuf.py`, `parser/xmlschema.py` |
| which fields of an AsyncAPI 2 channel hold an operation, in order: `publish`, then `subscribe` | `_document_reader.py:CHANNEL_OPERATIONS` | callers: `_asyncapi_connections.py`, `_recommend/_signals.py`, `parser/asyncapi.py` |
| what a read of nested schemas ends in when it exceeds the Python recursion limit: the error "Schema nesting is too deep to generate", for a document whose schemas nest too deep and for one that holds a schema in itself through a YAML alias | `_document_reader.py:nesting_limit` | callers: `_recommend/__init__.py`, `parser/_passes/settle.py` |
| which schema a media type object holds, and whether it is its `itemSchema`: the `schema`, else the `itemSchema` of OpenAPI 3.2; a key set to null holds nothing, so `schema: null` reads the `itemSchema` as an absent `schema` does | `_openapi_objects.py:media_schema` | callers: `_recommend/_signals.py`, `parser/openapi.py`, `parser/openapi_scope.py` |
| whether an AsyncAPI value is a Multi Format Schema Object, the wrapper of a schema in its `schema`: a mapping with a `schemaFormat`, or one whose keys other than `x-` extensions and keys that are no string are `schema` alone; an OpenAPI or JSON Schema document has no such wrapper, so a `schema` key there is an unknown keyword | `_document_reader.py:_is_multi_format_schema_object` | - |
| the schema an AsyncAPI Multi Format Schema Object holds and the `schemaFormat` it is read in: its `schema`, in its own `schemaFormat`, else in the one it inherits (a message's, for its payload), so an empty or null `schemaFormat` inherits too | `_document_reader.py:held_schema` | callers: `_asyncapi_connections.py`, `_recommend/_signals.py`, `parser/_schema_documents.py`, `parser/asyncapi.py` |
| the order an AsyncAPI operation or message and its traits apply in, the strongest last: the traits in their order, then the object, whose own fields win; under AsyncAPI 2, which merges each trait into the object by JSON Merge Patch, the object first, so each trait's fields win (row `legacy-own-headers-win-v2` keeps the message's own headers winning in the models under both versions) | `_document_reader.py:trait_layers` | callers: `_asyncapi_connections.py`, `parser/asyncapi.py` |
| the media type an AsyncAPI `schemaFormat` or `contentType` names: its text before any `;` parameter, stripped and lowercased, so `application/vnd.apache.avro+json;version=1.9.0` names `application/vnd.apache.avro+json` | `_document_reader.py:schema_format_media_type` | callers: `_asyncapi_connections.py`, `parser/asyncapi.py` |
| the kind of schema an AsyncAPI `schemaFormat` names: the kind `SCHEMA_FORMAT_KIND_BY_MEDIA_TYPE` gives its media type (`asyncapi`, `jsonschema`, `openapi`, `avro`, `protobuf` or `xmlschema`), `asyncapi` where none is given, and none for a media type the table does not list | `parser/asyncapi.py:schema_format_kind` | callers: `_asyncapi_connections.py`, `_recommend/_signals.py` |
| the array schema OpenAPI 3.2 `itemSchema` stands for: an array whose items are the item schema, for the media type object a document is read from as a validated object and as a raw one | `_openapi_objects.py:item_schema_array` | callers: `_recommend/_signals.py`, `parser/openapi.py`; not routed: `parser/openapi_scope.py`, `_target_binding.py`: they project the stream array over a generated item declaration |
| the data type a media type object's schema parses into: the schema `_get_media_schema` reads (its `schema`, or the array `itemSchema` stands for), parsed at the path of the media type, the special path of `itemSchema` for that array, with the location of a boolean schema; none for a media type with no schema | `parser/openapi.py:OpenAPIParser._parse_media_schema` | callers: `parser/openapi.py` |
| how the walk reads a declared schema: as the value it declares (`value`) or as the array of the items of a stream (`item_stream_array`, the `itemSchema` of a media type) | `_site_facts.py:Projection` | callers: `_target_binding.py`, `_target_contract.py`, `parser/openapi_scope.py` |
| where the walk finds a declared schema: among the schemas of a document (`schema`), in a parameter (`parameter`), in a request or a response body (`request_body`, `response_body`), in a response header (`response_header`) or in a header of the encoding of a request or a response body (`request_encoding_header`, `response_encoding_header`) | `_site_facts.py:TypeUseRole` | callers: `_target_binding.py`, `_target_contract.py`, `parser/openapi_scope.py`; not routed: `_json_schema.py` (`SchemaRole`): another rule: what a subschema keyword does |
| the reference a discriminator mapping value names: a value with a `/` or a `#` is a reference or a path and stays as it is, any other value is a schema name of `#/components/schemas/` (a bare file name is a schema name too) | `_document_reader.py:discriminator_mapping_ref` | callers: `_fastapi/source_document.py`, `parser/openapi.py` |
| the directory the documents that a JSON option value names resolve against: the directory of the JSON file it names (a relative file joined to the given directory, the directory of a link kept as given), else the directory its settings come from (the working directory for options, the pyproject.toml directory for its keys) | `json_config.py:document_base` | callers: `_project_config.py`, `_target_cli.py` |
| what both JSON reports of a target record of it: its package, the runtime dependencies of the generated project and the settings the run implied | `_target_cli.py:_payload_fields` | - |
| which `generate()` field takes the value of a command-line option whose field it names differently: `use_default` is `apply_default_values_for_required_fields`, `force_optional` is `force_optional_for_required_fields` and `default_values` is `default_value_overrides` | `_option_names.py:GENERATE_FIELD_NAMES` | callers: `__main__.py`, `_project_config.py` |
| whether a `--url` input allows the remote references it names: an unset `--allow-remote-refs` is on | `__main__.py:_imply_remote_refs` | - |
| the words of a recommendation that its JSON report spells as the recommender does: the mode (`quick` or `full`), where the input was read from (`file`, `url`, `stdin`, `directory` or `input-model`), a config value as pyproject.toml spells it (a bool, a string or a list of strings) and why a configured value stays although a rule suggests another (`explicit`, `preset` or `newer-preset`) | `_recommend_vocabulary.py`: `RecommendMode`, `InputSource`, `OptionValue`, `DisagreementKind` | callers: `_recommend/`, `_recommend/__init__.py`, `_recommend/_rules.py`, `_recommend/_trial.py`, `_structured_output.py`; not routed: `_option_table.py` (`_recommend_mode`): the modes the argument parser accepts, which it keeps a copy of |
<!-- END AUTO-GENERATED DECISION HOMES -->

**Keeping a decision in its home.** A new site goes through the home: build the facts in an adapter and call the core,
or, for a decision with no home yet, add the home with the change instead of a second copy. An adapter is a place that
reads raw facts and hands them to the core; calling the core needs no adapter. Each row of the table above is a record
of `scripts/decision_homes.py`: its three cells and its homes, the definitions of its core where they are defined, and
its sites, the defs, classes and modules its adapters cell names. `scripts/build_architecture_docs.py` writes the table
from those records, and `tests/test_decision_homes.py` fails for a home or site that `src/` does not define and for one
its cell does not name. Who may call a home is not a list of today's callers: a home that only its own module calls is
a private name, which Ruff checks (`SLF001`, `PLC2701`), a home in a private module is kept to its package by the
import rules of the layers, and the decisions of `model/_decisions/` are imported only by `model`, `parser`, the
modules of the root package and the client's codec plan (heki's `model-decisions-import`,
`scripts/heki_contracts/model_decisions.toml`). The builder homes that L1 states (the parse method each position chooses from its dispatch table, the one builder of object
maps, the resolver that names models) are records of the same file (`BUILDER_HOMES`), each with its passage of this
page, which the test checks. heki's contracts report a parse
method a table row holds that is called anywhere but where the tables are built, a table read outside its position's
builder (its `choose` included) other than by a scope that only asks it for `typed_children`, and a call with an
output's mark made outside its builder and the parts it hands the output to, each also through a host Protocol that
declares the member: anywhere, a `Reference` (or a subclass) built by its constructor, `model_construct` or
`model_validate`; a call of the class also covers its `model_construct`, `model_validate` and `model_copy`. A call
on a receiver heki cannot type (an unannotated parameter) is not seen; today's bypasses are in
`scripts/heki_baseline.toml`. A mark that binds a parameter to a constant, under `parser/` a `DataType` (or a subclass)
built with `is_dict=True` or `_container_flags` asked for the `"dict"` slot, is a test of
`tests/test_build_heki_contracts_script.py` (heki has no argument-list target): a call that `heki inspect --project`
ties to the class or function, or that names the member on any receiver, and binds the parameter to the constant by
keyword, by position or through a `**` dict display. A flag dict handed on before it reaches the call is not seen;
today's bypasses are its `BUILDER_MARK_SITES`, which the ratchet counts.

**Legacy rows.** A `legacy-*` row names an exception that keeps the output of an earlier release. Every row that `src/`
names has one record in `scripts/legacy_rows.py`: what it keeps, what deletes it (`fix`: the issue whose fix does, or
`keep` for output that stays the default for good), the option that writes the new form instead, if any, and the
arguments of a generation that reaches it. `scripts/build_architecture_docs.py` writes this table from those records,
and `tests/test_legacy_rows.py` fails for a row that `src/` names without a record and for a record of a row that
`src/` does not name. It runs each witness once (Python 3.12 and later) and fails for a row whose witness runs no line
that reads it and for a row whose option changes nothing the witness writes or prints. The lines that read a row are
those that test it: in a function, its name compared (`==`, `in`), matched by a `case` or handed to a call. Only a row
that no line tests is read where a string of a function names it otherwise, where a function whose docstring names it
starts, or where a module constant that names it is loaded; such rows are listed in `UNTESTED`, which may only shrink.
A table or collection of rows, an annotation, and a class or module docstring read none
(`scripts/legacy_row_reads.py`). A new exception to a home is a new named row, never an anonymous `if`.

<!-- BEGIN AUTO-GENERATED LEGACY ROWS -->
| Row | Keeps | Fix |
| --- | --- | --- |
| `legacy-exact-ints-as-floats` | the schema models read an int constraint as a float where one equals it and is written as it | keep |
| `legacy-default-values-skip-true-properties` | without `--apply-default-values-to-true-properties`, a property whose schema is `true` takes no default from `--default-values`, in the class that declares it and in a child that restates an inherited property as `true` (`parser/jsonschema.py:JsonSchemaParser._true_property_default_state`) | keep |
| `legacy-generic-base-drops-configured-bases` | without `--keep-bases-beside-generic-base-class`, the generated base class of `--use-generic-base-class` replaces the bases of a model none of whose bases is a generated model, so a class that `--base-class-map`, `customBasePath` or `--base-class` names, or that an `--external-ref-mapping` or `x-python-import` schema the model extends stands for, is not inherited and its import stays unused (`parser/_passes/cross_module.py:_bases_beside_generic`) | keep |
| `legacy-generic-base-names-dropped-class-binding` | where the import of a class no base names binds the alias of the library base of the generated base class of `--use-generic-base-class` (`_BaseModel`, `_Struct`), as the import of a `--base-class` class that row `legacy-generic-base-drops-configured-bases` drops does, and a field names the library base too, the generated base class keeps naming the alias and inherits the class of whichever import binds it last (`parser/_python_type_imports.py:_StructuredImportAliasState.base_binding_row`) | #7436 |
| `legacy-standard-primitive-types-without-decoder` | without `--use-str-for-formats-msgspec-cannot-decode`, `--use-standard-primitive-types` writes `IPv4Address`, `IPv6Address`, `IPv4Network`, `IPv6Network` and `Path` for the formats `ipv4`, `ipv6`, `ipv4-network`, `ipv6-network` and `path` of msgspec output, which msgspec decodes only with a `dec_hook` (`types.py:DataTypeManager.use_str_for_formats_msgspec_cannot_decode`) | keep |
| `legacy-msgspec-float-bounds` | without `--read-msgspec-union-bounds-exactly`, the check of a msgspec union reads the bound of a float member as the float it is, so an integral bound past `2**53` is the integer of its binary value (`int(1e300)`), where the schema models read the decimal that is written (`10**300`), and the int member of a union can keep a constraint that rejects an integer the float member accepts | keep |
| `legacy-mapped-tags-only` | without `--use-unmapped-variant-tag-values`, a discriminated variant a mapping key names takes only its mapping keys, not the other values its tag field admits that no key and no other variant claim (`model/_decisions/tag_value.py:variant_tags`) | keep |
| `legacy-tag-type-from-earlier-union` | without `--read-mapping-keys-by-schema-tag-type`, a variant's tags are read against the tag field it declares, which an earlier union may have written as its `Literal`, else the nearest one it inherits from an ancestor whose tag field no union wrote, so a mapping key reads as text or as an integer by the order of the unions, and as text where the field names a root model or a type alias of an integer (`parser/_tag_plan.py:_declared_type`, `declared_tag_type`) | keep |
| `legacy-nested-enum-members-untagged` | under `--use-enum-values-in-discriminator`, a variant that a union lists through a nested discriminated union and whose tag field holds the members of an Enum takes no tag, so that union stays a plain union, as in 0.97.0 (`model/_decisions/tag_value.py:variant_tags`) | keep |
| `legacy-branch-own-tags` | without `--infer-union-discriminators`, msgspec output reads the tag of each branch of a union only from the branch or the schema its local `$ref` names, never from its `allOf` members, and counts a null branch, so such a union stays untagged and warns that msgspec cannot decode it (`parser/_union_tags.py:UnionTagReading`) | keep |
| `legacy-rw-parsed-facts` | without `--dedupe-request-response-variants`, the read/write facts and graph node of a key come from a temporary parse of its fields, the walk reads every reference of a key, and every model collects its inherited fields to decide its split | keep |
| `legacy-rw-unowned-parent-fields` | without `--dedupe-request-response-variants`, the inline models of an allOf parent's own fields are parsed at no owner path | keep |
| `legacy-rw-base-reads-imported-fields` | without `--use-x-python-import-for-every-ref`, under request-response an allOf base splits the model that inherits it where the base reaches a readOnly or writeOnly property through a field that an import types: the walk reads a base, and the base readers of the split read it, with every field naming its schema's model (`_rw_split.imported_field_reading`) | keep |
| `legacy-python-import-modelled-targets` | without `--use-x-python-import-for-every-ref`, the import types the sites that name a schema with `x-python-import` as their one class only where the schema got no model, read as that class by the definitions of its document; a schema that a JSON pointer or a whole-document `$ref` parsed into a model keeps it at those sites | keep |
| `legacy-rw-allof-before-custom-type` | the request/response walk reads a root model whose schema holds an allOf beside a `$ref`, a `customTypePath` or a type list whose branches take annotated aliases as built from its allOf (the models of the allOf's lightweight type, not its members), where the parser builds its root type from the `$ref`, the custom type or the type list (`_root_type_row`) | keep |
| `legacy-rw-extra-items-as-written` | the request/response walk reads the TypedDict extra_items type of additionalProperties as written, not with its false allOf values read as `set_additional_properties` reads them | keep |
| `legacy-merge-row` | a `$ref` with siblings and an inherited property override are the earlier merge (`concatenating_row` / `inherited_override_row`) | keep |
| `legacy-document-order` | without `--read-allof-parents-in-mro-order`, the C3 merge of an inherited schema reads the allOf parents of each schema in document order (`inherited_schema_parents`), so with `allOf: [A, B]` and `B = allOf: [A, ...]` it takes the farther base `A` first and a property both declare takes `A`'s declaration, not the nearer base's as the class does | keep |
| `legacy-dfs-inline-first` | without `--read-inherited-property-schemas-in-mro-order`, whether some ancestor declares a property that a model only requires (`get_inherited_field_schema`, a row of `walk_inherited_schemas`) is read from the members of each allOf as written, depth first from each base: a schema, its inline members with their own references, then the schemas its `$ref` members name. It is no order of its own: it answers as row `c3` does wherever `all_of_members` reads the members as written. Under `--intersect-combined-schema-keywords`, where the property map follows an alias member to the schema its `$ref` names (`alias_target`) and reads the keywords beside a `$ref` member, it does neither, so a model written before its parents writes such a field without its description or constraints, or as `Any`, and not as it does when written after them. Where the base that leads to the declaration is dropped as a root model (row `legacy-ref-member-union-dropped`, without `--distribute-allof-over-unions`), a declaration that is found defers to a field no base has and the field is not written (#5305), so under `--intersect-combined-schema-keywords` the field of a declaration behind an alias member, which this row writes with the type `_get_inherited_field_type` finds, is not written when row `c3` is asked. The option asks row `c3`; once that is the only reading and row `legacy-ref-member-union-dropped` is gone, `_walk_inline_first` and `JsonSchemaParser._inherited_declaration_row` go | keep |
| `legacy-direct-then-grandparents` | the type of a property a model only requires and `get_inherited_field_schema` finds no declaration of (`_get_inherited_field_type`, a row of `walk_inherited_schemas`) is read from the generated fields of the bases, then of the parents of the first base whose allOf names parents (registering their references), one level per call: so a model written before its parent takes the type of a field that only the model of a parent's parent holds, such as one that a `$ref` beside keywords or a conditional schema gives it, and only along the first base that has parents. On the way the property each base declares itself, as written without its inline members, is typed too: without `--read-inherited-property-schemas-in-mro-order` that is the type, without its description, of a declaration `legacy-dfs-inline-first` missed; under the option row `c3` has found every such declaration | keep |
| `legacy-ref-sibling-parent-read-alone` | without `--read-allof-parents-as-their-models`, the readers of the schemas a model inherits (`model_schema_at`) read a parent that is a `$ref` with sibling keywords by its sibling keywords alone, while its model is built from their merge with the schema its `$ref` names: a model written before such a parent types a property it only requires `Any`, a property it narrows `Any`, and leaves optional a property the `$ref` target requires (#6868) | keep |
| `legacy-inherited-required-names-unwritten` | without `--read-allof-parents-as-their-models`, a model writes no field for a name that only the schemas it inherits require (`JsonSchemaParser._optional_inherited_required_names`), so the class takes the field from a base as the output collects fields, optional where that base declares it optional: `allOf: [PetBase, Named]` with only `Named` requiring `name` accepts a payload without `name` (#7331) | keep |
| `legacy-root-site-members-as-written` | without `--read-allof-parents-as-their-models`, the allOf root model row (`handle_allof_root_model_with_constraints`) reads the members as written, not as `all_of_members` reads them, so under `--intersect-combined-schema-keywords` an allOf of a `$ref` alias of an object model and a member that adds only a `type` or `required` names is a root model of a dict, without the fields of the schema the alias names (#7309) | keep |
| `legacy-inherited-reads-at-first-ask` | the ancestors of an inherited schema (`get_inherited_schema_ancestor_paths`), the C3 order of a list of bases (`linearize_inherited_schema_refs`) and the names that order requires (`get_inherited_required_names`) keep the answer of their first ask until L1 ends, whatever document asks later. Where an option makes `all_of_members` read the version of the document being parsed, the document that asks first decides them for all: under `--intersect-combined-schema-keywords`, with a base whose allOf holds a `$ref` beside `required` and `properties`, the model of a draft-07 document that inherits the base requires those names (the property the draft-07 document redeclares is required) when a 2020-12 document inheriting it is parsed before, and not when the draft-07 document is parsed first | #7197 |
| `legacy-typed-dicts-copy-unresolved-parent-placeholders` | a TypedDict listed before its parent, in a module processed before the parent's, copies a key that it restates or requires and that the parent requires as the parent holds it then, without a type, where the other output types resolve it through the parent's own bases (`parser/_passes/_shared.py:_reads_through_unresolved_bases`); the copy narrows the parent's key, so the cross-module flatten makes the TypedDict declare the keys of its bases without them, or, where it keeps its bases, the key is typed `None` | keep |
| `legacy-lookahead-patterns` | patterns are joined by lookaheads with no warning; an allOf member merge keeps the later pattern | keep |
| `legacy-all-of-site-form` | allOf value sites keep their earlier form with no conflict warning (a model without fields only where their parts admit an object), the root field of a site whose parts some value meets writing their keywords (`_all_of_values.legacy_site_keywords`); a `$ref` member's sibling `enum`/`const` does not narrow its literals | keep |
| `legacy-all-of-null-as-written` | null is read as written where allOf parts meet (null members beside a `type` without null, an allOf map member's `type` keeps its null, a `None` merged enum value fits) | keep |
| `legacy-combined-branch-row` | without `--intersect-combined-schema-keywords`, a branch of an `anyOf` or `oneOf` is its merge with the keywords beside it, the branch's value of a keyword winning (`all_of_member_row` without bounds) | keep |
| `legacy-enum-outside-type-kept` | without `--intersect-combined-schema-keywords`, an `enum` value that the merged `type` rejects stays where parts meet | keep |
| `legacy-schema-maps-merged-as-schemas` | without `--intersect-combined-schema-keywords`, an inherited property override (and an allOf of maps) merges a `properties` or `patternProperties` map as a schema, so names spelled like a keyword the merge mode does not inherit, or `nullable`, are dropped | keep |
| `legacy-type-narrowing-override-deferred` | without `--intersect-combined-schema-keywords`, a partial override without constraints is a copy of the inherited field, which keeps the inherited type and drops at most its null, also where the override narrows the type further | keep |
| `legacy-type-shape-length-from-max-items` | without `--intersect-combined-schema-keywords`, the type shape of `--allof-merge-mode none` keeps the length of a tuple only from an explicit `maxItems` equal to `minItems` | keep |
| `legacy-all-of-ref-siblings-ignored` | without `--intersect-combined-schema-keywords`, an allOf member that is a `$ref` with sibling keywords is read as the `$ref` alone, also where the dialect reads the siblings as parts | keep |
| `legacy-all-of-alias-member-base` | without `--intersect-combined-schema-keywords`, an allOf member naming a schema that is only a `$ref` takes that alias as its base, which later passes drop as a root model | keep |
| `legacy-all-of-union-null-dropped` | without `--intersect-combined-schema-keywords`, the union of the variants an allOf member's `anyOf` or `oneOf` gives admits no null, also where every part admits it | keep |
| `legacy-all-of-required-names-dropped` | without `--intersect-combined-schema-keywords`, a field, an item or a branch whose allOf names one model and adds only `required` names to it, through a member or beside the allOf, is that model, which does not require them (`JsonSchemaParser._adds_required_names`) | keep |
| `legacy-ref-branch-without-site-parts` | without `--distribute-allof-over-unions`, a `$ref` branch of an `anyOf` or `oneOf` takes the `properties` and `required` beside it, not the allOf members (which an inline branch takes) nor the value keywords beside it, and the subtypes of a discriminated `$ref` branch take none of the allOf members | keep |
| `legacy-operation-all-of-before-union` | without `--distribute-allof-over-unions`, an OpenAPI request or response body with an allOf beside an `anyOf` or `oneOf` is parsed by its allOf and the union is dropped | keep |
| `legacy-union-parts-joined` | without `--distribute-allof-over-unions`, every `anyOf` and `oneOf` of an allOf is parsed at the site's path and their branches join one union, each with the other parts; a discriminated `$ref` branch of them is left out | keep |
| `legacy-ref-member-union-dropped` | without `--distribute-allof-over-unions`, an allOf member naming an allOf that holds an `anyOf` or `oneOf` is a base, which later passes drop as a root model | keep |
| `legacy-value-union-members-unread` | without `--distribute-allof-over-unions`, the value branches of an allOf's `anyOf` and `oneOf` are read only where every combination admits no object and the site writes a model: a field writes `Any`, a field of one `$ref` member that type, and an allOf of object branches leaves them out | keep |
| `legacy-union-branch-of-union-as-one` | without `--distribute-allof-over-object-branches`, a branch of an allOf's `anyOf` or `oneOf` that is itself a union, by a `$ref` or written there, or an alias of another schema, is one model (`JsonSchemaParser._branch_models`): a root model that later passes drop from the variant's bases, so the variant checks none of its fields, or no variant at all for an inline union (#6869); it warns | keep |
| `legacy-union-variant-required-names-inherited` | without `--distribute-allof-over-object-branches`, a union variant of an allOf takes a name that another part requires as its bases hold it (`JsonSchemaParser._union_model_restated_names`): optional where its branch declares it optional, and `Any` where the class of the other members holds it first (#6867) | keep |
| `legacy-all-of-object-merge-row` | without `--intersect-merged-allof-members`, allOf members merged into one object are their merge row: of a property several of them declare, the later `type`, `nullable` and `multipleOf` win, two type lists join and a later `true` replaces the schema, and the allOf members of a member are dropped | keep |
| `legacy-all-of-root-first-typed-member` | without `--intersect-merged-allof-members`, a named allOf of one `$ref` to a value schema and value members is the first typed of them with the constraints of all, the `enum` of another member dropped | keep |
| `legacy-all-of-enum-root-self-alias` | without `--intersect-merged-allof-members`, a named allOf whose merged root is an enum written as a class names itself where no output reads the annotations (standard dataclasses), which later passes type `Any` | keep |
| `legacy-all-of-map-counts-dropped` | without `--intersect-merged-allof-members`, an allOf of a `$ref` to a map and members that add only property counts or `propertyNames` is a model without fields at a definition, and the reference elsewhere | keep |
| `legacy-all-of-base64-reference-layered` | without `--intersect-merged-allof-members`, a length or `pattern` an allOf site adds to a `$ref` to base64 text is written beside the reference, checked on the decoded value | keep |
| `legacy-all-of-literal-keeps-python-re-reference` | under `--use-site-models-for-constrained-refs`, an allOf site that adds an `enum` or `const` to a `$ref` whose `pattern` needs Python's `re` (a lookaround, or syntax Rust rejects) keeps the referenced type and does not enforce the listed values, on every output, where the site of a pattern the default engine runs becomes an enum of them (`parser/_all_of_values.py:drops_holder_engine_reference`) | #7887 |
| `legacy-map-union-of-dicts` | without `--use-single-dict-for-object-maps`, patternProperties give a union of dicts, one per rendered value type, with no inexact-map warning (msgspec, which cannot decode it, gets the one dict) | keep |
| `legacy-map-pattern-keys-only` | without `--use-single-dict-for-object-maps`, an additionalProperties schema beside patternProperties types no key; the dict admits the keys of its patterns only | keep |
| `legacy-map-null-left-to-field` | without `--use-single-dict-for-object-maps`, the dict of an object map takes neither the null of its type array or `nullable` nor its property counts, which stay on the field (a type array of object and null is a union holding the dict); only the typed values of `--use-typed-nullable-map-values` make one dict, optional where its type array lists null, joined with the other types | keep |
| `legacy-validated-pattern-maps` | without `--check-pattern-maps-strictly`, the root dict of a map the patternProperties validator checks has `str` keys and counts no pattern, a declared key whose simple schema a pattern rejects witnesses the check, and the model of an object without properties joins no other type of its type array | keep |
| `legacy-map-roots-keep-alias` | without `--keep-constrained-map-roots-as-classes`, the root model of an object map keeps the model type it is given, so under `--use-root-model-type-alias` it stays an alias that drops its `minProperties` and `maxProperties`, a value pattern that needs the `python-re` regex engine and the rules of `--generate-schema-validators`, while every other constrained root is a class (`parser/jsonschema.py:JsonSchemaParser.parse_object`) | keep |
| `legacy-configured-root-model-leaves-every-child` | without `--keep-root-model-bases-of-fieldless-children`, a root model in the configured representation leaves the bases of every model that inherits it, also of one that adds no field and no other base, so `{description, allOf: [$ref Labels]}` over a map root is an empty class that parses `{'a': 'x'}` to `{}`, while a root model class written in its place (under `--use-root-model-type-alias`) stays the base of such a child, also of one whose schema forbids other keys (`parser/_passes/_shared.py:root_model_base_hold`) | #7628 |
| `legacy-nullable-as-type-list` | OpenAPI `nullable` is read as a type list only after the first `_get_data_type` of a schema (a list item is nullable under a root model and not elsewhere) | #5120 |
| `legacy-merged-reference-null` | a reference whose schema admits null takes the null of the model it names after a merge, so it loses the None when that model rejects null, unless `--keep-reference-null-on-merged-models` keeps the null of its schema | #4816 |
| `legacy-root-model-type-only` | a root model ignores `nullable` and reads only its `type` | #5426 |
| `legacy-ref-target-null-type-only` | a reference reads only a `type` of null (or strict `nullable`) of its target, not a type list | keep |
| `legacy-map-copied-nullable` | a `nullable` copied into a combined branch leaves its map without null (the owner kept it) | keep |
| `legacy-item-null-by-form` | without `--keep-null-of-nullable-items`, under `--strict-nullable` an array item, a tuple item or a map value that is a scalar or an object keeps the null its `nullable` declares, and one that is an array, a map or an `allOf` of one `$ref` rejects null | keep |
| `legacy-mixed-union-key-root-models` | without `--use-root-types-for-mixed-union-map-keys`, a map key that is a union with a member that is no RootModel (`str`, a `constr` call, a `Literal`, `Any`, an enum) keeps the RootModel class of its other members, which Pydantic cannot hash, so a key only the RootModel matches raises `TypeError`, and a key both match is read by the other member (`parser/_passes/modules.py:type_dict_keys_by_root_types`) | keep |
| `legacy-redeclared-hiding-field-keeps-name` | without `--rename-redeclared-fields-hiding-types`, a field that a subclass redeclares keeps its name where the field of its base is renamed because it is named like its type (`Pet_1` with `alias='Pet'`), so the subclass holds two fields that read the key (`parser/_passes/modules.py:follow_hiding_field_renames`) | keep |
| `legacy-field-hides-type-from-checkers` | without `--rename-fields-hiding-types-from-type-checkers`, a msgspec or dataclass field that the class body assigns keeps its name and its type's name where they are equal, which a type checker reads as the field (`parser/_passes/modules.py:renames_hiding_fields`) | keep |
| `legacy-root-type-nullable-ungated` | a root field is nullable by `nullable` without `--strict-nullable` | #5054 |
| `legacy-multiple-types-nullable-not-recorded` | a type list with an object records only the type list's null; `--read-nullable-beside-type-list` reads `nullable` too | keep |
| `legacy-array-nullable-ungated` | an array field is nullable by `nullable` without `--strict-nullable` | #5054 |
| `legacy-array-enum-class-only` | the enum beside a `type` list holding `array` is written as an Enum class without asking `should_parse_enum_as_literal` (`JsonSchemaParser._enum_site_form`), so `--enum-field-as-literal all` leaves it a class | keep |
| `legacy-title-alias-literal-unread-as-const` | under `--use-title-as-name` a titled enum is written as a type alias where its `Literal` would be, without reading it as the const beside it first (`JsonSchemaParser._enum_site_form`), so an untyped titled enum that `--use-single-value-enum-as-const` reads as its const still gets an alias | keep |
| `legacy-enum-literal-value-only` | a `Literal` enum admits null by its null value alone | #5054 |
| `legacy-msgspec-top-level-null-as-written` | msgspec reads `is_optional` for the top-level None before render preparation writes rendered nullability | keep |
| `legacy-member-null-from-hint-text` | a union takes the None of a member by rendering the member's hint | keep |
| `legacy-l3-import-nullability` | L3 deduplication renders write nullability that overrides and constructor ordering read | keep |
| `legacy-consumed-at-object-property` | a zero-bound class consumes its keyword only at an object property; `--omit-redundant-constraints` omits it everywhere | keep |
| `legacy-root-tuple-lengths` | under `--field-constraints` a root field keeps the lengths its schema declares for a fixed tuple, and takes no item counts for it, where an object property and the array builder leave them out; msgspec then warns that `Meta` takes no length on a tuple | keep |
| `legacy-property-counts-beside-models` | an object property whose type is a model keeps the item counts that `contains` and boolean `items` imply for the written type to decide (a type alias of an array and a collapsed array take them; a model whose value takes none, such as a root model, leaves them out with a warning, also in the Pydantic outputs since #6035); a root field writes none there | #6051 |
| `legacy-root-records-by-option` | a root field records the constraints it leaves out (and their warning) and those its type decides only under `--field-constraints`, where an object property records them once it takes any | keep |
| `legacy-all-of-root-format-kinds` | without `--keep-string-keywords-beside-formats`, an allOf root keeps, silently, the keywords of the kinds its format names, so a date or UUID format drops the string keywords of the root also where the output writes it as `str` | keep |
| `legacy-undeclared-keywords-off-literal` | the `Literal` of a const or enum takes no keyword of an undeclared kind | keep |
| `legacy-override-keeps-string-keywords` | `--type-overrides` keeps the string keywords the replaced type took | #5987 |
| `legacy-class-override-keeps-container` | without `--type-overrides-replace-whole-type`, a class path of `--type-overrides` keeps the container of the field's own type node, so an object map is written as a dict of the class (`dict[str, dict]` for `builtins.dict`), and every override keeps the item or property counts of the array or map it replaces whatever its type counts | #5987 |
| `legacy-content-media-type-string-is-text` | without `--use-bytes-for-content-media-type`, a string of an OpenAPI document that has a `contentMediaType` and no `contentEncoding`, raw binary content the generated clients and servers send as a file, is typed `str` (`JsonSchemaParser._get_schema_type`), where a `format: binary` string is `bytes` | keep |
| `legacy-float-const-unbounded` | without `--use-bounds-for-float-const`, a finite float `const`, which no `Literal` holds, is typed `float` (`JsonSchemaParser._get_const_data_type`), which admits every other number, with a warning, where Pydantic and msgspec output could fix it by an equal `minimum` and `maximum` | keep |
| `legacy-spelled-union-takes-schema-type` | without `--use-x-python-type-as-written`, an `x-python-type` union spelled `Optional[...]` or `Union[...]` counts as compatible with every type the schema declares (`JsonSchemaParser._compatible_python_class`), so the field takes the schema's type, where the same union spelled `X \| Y` types it | keep |
| `legacy-x-python-type-container-takes-slot-class` | without `--use-x-python-type-as-written`, an `x-python-type` that names a container class compatible with the schema gives the node only its slot (`JsonSchemaParser._get_python_type_flags`), so the slot's class is written: `list` for a `tuple`, `Sequence` for a `MutableSequence`, `set` for a `MutableSet`, `frozenset` for an `AbstractSet` and `Mapping` for a `MutableMapping`, which `--use-generic-container-types` and `--use-unique-items-as-set` rewrite as they rewrite any other | keep |
| `legacy-anyurl-keeps-string-keywords` | without `--keep-string-keywords-beside-formats`, `AnyUrl` takes every string keyword and Pydantic then drops them all at render, and a reference site adds to a field whose value is an alias of `AnyUrl` only the keywords of the type table, with a warning | keep |
| `legacy-format-types-drop-string-keywords` | without `--keep-string-keywords-beside-formats`, a Pydantic string whose format is written as `EmailStr`, `Base64Str` or `AnyUrl` is written without its `minLength`, `maxLength` and `pattern`, silently, unless `--field-constraints` writes them | keep |
| `legacy-length-keywords-across-kinds` | without `--read-length-keywords-by-type`, a declared array holds `minLength`/`maxLength` and a declared string `minItems`/`maxItems`, written as length bounds, also where the field forms write the array branch of a union with a string beside `maxLength` as an item count | #5821 |
| `legacy-lenient-base64-str` | without `--use-strict-str-for-base64`, `--strict-types str` leaves a `format: byte` string `Base64Str`, or the `str` that `EncodedStr` decodes under `--use-encoded-str-for-constrained-base64` (`_constraint_applicability.strict_encoded_str`), which accept bytes where a strict string refuses them | keep |
| `legacy-reference-takes-every-keyword` | a type that names a model takes every keyword where the L1 field assembly and msgspec read it, as the model's own type decides them, where the decision phase and a Pydantic field when it is written read the model (a root model, an object model or a plain enum takes none) | keep |
| `legacy-value-base-changing-a-member` | the 0.86.0 `IntEnum` or `(T, Enum)` base that changes a member value (`2.5` becomes `2`); `--keep-enum-member-values` keeps the values | keep |
| `legacy-msgspec-decodable-value-base` | msgspec keeps the 0.86.0 value base so that the class decodes its members | keep |
| `legacy-inherited-first-base-class` | an enum merged from allOf takes the class of the first enum | keep |
| `legacy-inherited-specialized-without-member-check` | a merged enum keeps the `IntEnum` or `StrEnum` of the first and, since 0.87.0, leaves out the members it cannot hold | keep |
| `legacy-merged-enum-specialized-only` | merging the enums that a model inherits reads the value type of the first from its class alone (`StrEnum`, `IntEnum`), so where the first is a `(T, Enum)` the merged enum keeps the members `T` cannot hold | keep |
| `legacy-const-drops-null` | a required or defaulted const drops the null its schema admits | #4873 |
| `legacy-const-without-literal-not-null` | an optional const that no `Literal` holds is not nullable but defaults to None | #4804 |
| `legacy-msgspec-const-not-null` | a msgspec const is never nullable and takes no default | #5054 |
| `legacy-one-literal-drops-type-null` | a one-literal default drops the null of a type list that a tag keeps | #5054 |
| `legacy-non-array-first` | the branches beside `array` of a type array go before it | keep |
| `legacy-replacement-last` | the member that collapse replaces goes last in its union | keep |
| `legacy-graphql-template` | the GraphQL union template writes `Union[...]` whatever the union operator | keep |
| `legacy-graphql-field` | a GraphQL field takes neither `--use-frozen-field` nor `--use-default-factory-for-optional-nested-models` (an optional nested model defaults to `None`); `--apply-field-options-to-every-field` gives it every option | #5588 |
| `legacy-boolean-property` | a property whose schema is `true` or `false` takes neither `--use-serialize-as-any`, `--use-default-kwarg` (it writes `Field(None, ...)`), `--use-frozen-field` nor `--use-default-factory-for-optional-nested-models`; `--apply-field-options-to-every-field` gives it every option | #5588 |
| `legacy-alias-option-only` | a required name without a property or an inherited field, and the tag field the discriminator pass appends, take `--use-serialization-alias` only of the field options (no `Annotated` under `--use-annotated`); `--apply-field-options-to-every-field` gives them every option | #5588 |
| `legacy-dedup-before-strip` | rendering compares a member's text before stripping its None | keep |
| `legacy-missing-appended` | Pydantic writes `MISSING` after the hint and keeps a nested union | keep |
| `legacy-any-key` | the msgspec layout prediction of L4 matches mapping paths by all four key kinds | keep |
| `legacy-hash-order` | the redeclared tag field is picked in string-hash order when both its names are tag fields | keep |
| `legacy-literal-only` | L6 reads a redeclared tag field only as a one-value `Literal` | keep |
| `legacy-nested-root-model-tag` | L5 reads the tag field of a variant a nested choice gives a union, and of an inline variant, without the root model or type alias its type names, so such a union stays plain; reading it there would make Pydantic reject a payload of a variant whose tag is optional | #6044 |
| `legacy-literal-property-replaces-declared` | the L1 tag property replaces a declared one | keep |
| `legacy-python-equality` | `1 == True` share a tag at L5 and L6 but not at L1 | keep |
| `legacy-exact-type-key` | an enum member lookup keys a value outside the numbers under its exact type (`_json_schema.py:json_value_key`, `exact_types`), so a `str` subclass is another value than the equal `str`: under `--set-default-enum-member`, a schema built in Python whose `enum` lists the members of a `StrEnum` keeps the default `'red'`, where JSON equality writes the member `E.red` | keep |
| `legacy-python-equality-fallback` | an enum member lookup compares the items of an array or object as Python does (`_json_schema.py:json_value_key`, `python_items`): under `--set-default-enum-member`, `enum: [{"a": 1}, {"a": 2}]` with the default `{"a": true}` writes `E.value_0`, where JSON equality keeps `{'a': True}`, and a YAML `enum: [[.nan], [2]]` with the items default `[[.nan]]` keeps `[[float('nan')]]`, where JSON equality writes `[E.list__nan_]` | keep |
| `legacy-python-name` | msgspec `tag_field` by Python name without `--use-msgspec-tagged-unions` or `--tag-msgspec-by-payload-name` | keep |
| `legacy-same-name-dedup` | same-name deduplication leaves union tags out and renders models under their own class name | #4816 |
| `legacy-collapse-reuse` | collapse-reuse skips root models, renders each round anew and tells bases apart by reference | #4834 |
| `legacy-tree-scope` | tree-scope reuse compares models by its own key | #4834 |
| `legacy-reuse-model` | `--reuse-model` compares models by its own key | keep |
| `legacy-stale-dedup-keys` | users compare a dedup key memoized by an earlier pass | keep |
| `legacy-graphql-affix-only` | GraphQL names get affixes only: no uniqueness, map, strategy or singularization | keep |
| `legacy-recursion-follows-path` | recursion facts follow paths through `_internal` relocation | keep |
| `legacy-keyless-reference-by-path` | a reference that no model was built with names the model at its path | keep |
| `legacy-module-follows-path` | module entries follow paths | keep |
| `legacy-keep-order-short-name` | a false dependency on a same-named model of another module | keep |
| `legacy-forward-by-name` | the quoted forward references of render preparation and the update actions of a module find a model's position by its short name, so the update actions also count a same-named model of another module | keep |
| `legacy-replaced-root-shares-path` | a collapsed root and its inner model name each other | keep |
| `legacy-nested-factory-at-read` | the assignment is read with the nested factories it has then, before L6 records the recursive paths | keep |
| `legacy-nested-factory-order-before-nullability` | a Pydantic dataclass under `--strip-default-none` keeps the required-fields answer of the first read | keep |
| `legacy-warning-reads-parsed-bases` | the Pydantic 2.13 signature warning and the keyword-only fix of the msgspec structs that opted out of a tag read a model's bases as listed after `--type-overrides` replaced some, so a replaced base counts no fields, where constructor ordering reads the generated model it stood for (`constructor_base_models`) | keep |
| `legacy-struct-conflicts-at-collected-places` | a msgspec struct is written `kw_only=True` where a required field follows a default at the places dataclasses give the fields, also where msgspec, which puts each struct's keyword-only fields last, would create it without (`parser/_passes/_shared.py:get_constructor_conflicts`) | keep |
| `legacy-reference-only` | the field renames of `change_field_name` read the references a field's annotation names, not the enum of member literals, so a discriminator field that the union of a module processed earlier typed `Literal[Kind.cat]` keeps the name `Kind` of that enum, where the other readers of the names a model writes (`_written_type_names`) see the enum | keep |
| `legacy.L-NF` | the import snapshot reads fields as if the nested factory were written | keep |
| `legacy-stdlib-annotated` | a stdlib dataclass `field(...)` under `--use-annotated` counts as unassigned | keep |
| `legacy-collapse-internal-module-import` | a model of an `_internal` module that a type inlined into a module names (collapsed root types, dict keys typed by root types) is named through the `_internal` module, which the module imports (`field_internal.Pet`), where the module's own types import the model from it | keep |
| `legacy.alias-order` | import names in the order that L5 and L6 repairs asked for them | keep |
| `legacy.enum-member-import-bindings` | an enum's `Field` import is bound but not written | keep |
| `legacy.pdc-annotated-strip` | a Pydantic dataclass drops the `Annotated` import whenever it must see the field's metadata, also when the field's type writes `Annotated`; the `Annotated` of the discriminator a type takes before `MISSING` joins it stays | keep |
| `legacy-run-alias-generator-import` | a BaseModel keeps importing the run's `--alias-generator` where it does not render it, so that class naming is unchanged | keep |
| `legacy-reparse-for-final-names` | the L1 rows read the name a model is created under; when a yielding name changed and an L1 key names the created or the final name, the whole input is parsed again with the final names | keep |
| `legacy-number-before-case` | under `--capitalise-enum-members` a member whose capitalized name is taken is numbered without its casing (`a_1` beside `A`, `FieldNameResolver.get_valid_name`), unless `--capitalise-numbered-enum-members` cases it too (`A_1`) | keep |
| `legacy-first-character-of-path-key` | a paths key loses its first character when its operation models are named, a leading slash or not (`pets` names `EtsGetResponse`, `OpenAPIParser._process_path_items`), unless `--keep-first-character-of-path-keys` strips only a leading slash, as for webhook names | keep |
| `legacy-content-parameter-copy` | a parameter whose `content` media schema is a Reference Object reads a copy of the schema it names: an object gets a model of its own (`Page1Request` beside `PageRequest` under `--read-only-write-only-model-type request-response`), a scalar its inline type with the default and description of the target (`OpenAPIParser._content_parameter_schema`), unless `--keep-content-parameter-refs` keeps the `$ref`, as a parameter's own schema does | #6322 |
| `legacy-converter-placeholder-title` | an AsyncAPI payload in Avro or XML Schema that names no type of its own takes the converter's title `Model` (`convert_avro_schema_data`, `_convert_xml_schema_data`), which its field writes and `--use-title-as-name` names its class by, unless `--name-converted-payloads-by-message` drops it, so the payload is named after its message as a JSON Schema payload is | keep |
| `legacy-string-occurs-tests` | the XSD converter tells whether a particle may occur, is optional or repeats by comparing its `maxOccurs` and `minOccurs` with the strings "0" and "1" (`parser/xmlschema.py:_occurs`), while the item counts read the integers (`_safe_int`), so an element with `minOccurs="00"` is required and gets no `minItems` | keep |
| `legacy-one-inline-trait-headers` | an AsyncAPI message's headers are its own, else those of the one trait that is no reference and defines them, else those of a referenced trait, which keep their component model; a second inline trait with headers is an error (`AsyncAPIParser._iter_trait_schemas`), unless `--merge-message-trait-headers` merges the headers of every trait in order and then the message's own, as JSON Merge Patches (`_merge_patch`) | keep |
| `legacy-own-headers-win-v2` | under `--merge-message-trait-headers` the headers of an AsyncAPI 2 message's own win over those of its traits, as under AsyncAPI 3 (`AsyncAPIParser._message_headers` passes `own_wins=True` to `_document_reader.py:trait_layers`), where AsyncAPI 2 merges each trait into the message by JSON Merge Patch and the connection reader lets the trait win (`_asyncapi_connections.py:_layers`) | keep |
| `legacy-whole-name-singular` | the item model of an array is named by singularizing its whole name as one word (`actions_caches` names `ActionsCach`, `ModelResolver._singular_name`), unless `--singularize-last-word-of-item-names` singularizes only its last word (`ActionsCache`) | keep |
| `legacy-singular-of-singular-words` | the item model of an array whose name ends in a word with no plural form is named by singularizing that word as inflect 7.5.0 does (`home_address` names `HomeAddres`, `equipment` names `EquipmentItem`, `ModelResolver._singular_name`); until inflect leaves the dependencies an install of inflect 7.6.0 or later, or before 5.6.2, keeps the names that inflect gives, unless `--keep-singular-words-in-item-names` keeps the word (`HomeAddressItem`, `Equipment`) | keep |
| `legacy-module-suffix-model` | the `module` scheme of L3 `replace_duplicate_name_in_module` gives a taken name the suffix `Model` without reading the `--duplicate-name-suffix` map, unless `--use-duplicate-name-suffix-for-every-collision` reads it (row `map-or-model`) | keep |
| `legacy-variant-takes-parent-name` | a branch of a union that no tag, title or `--infer-union-variant-names` names takes the union's name (`composed_name`, role `variant-parent`), so its model is numbered after the union's, or prefixed with it under `--naming-strategy full-path` (`StreamEventStreamEvent`) | #4826 |
| `legacy-first-come` | the first model to ask the L1 resolver for a name takes it and a later one is numbered, in the order L1 reaches them, whatever each is (a definition, an inline model, a variant), so a definition can be numbered after an inline model of its name (`ModelResolver.add`) | #4825 |
| `legacy-external-only-primary-first` | under `--naming-strategy primary-first` only a reference of another file gives its name to a primary definition; an inline model of the same file that took the name first keeps it, and the definition is numbered (`Package1`, `ModelResolver._rename_external_ref_with_same_name`) | #4825 |
| `legacy-ref-drops-duplicate-name` | a name `add_ref` generates keeps no duplicate name, so under `--naming-strategy primary-first` a reference of another file that is numbered when a `$ref` names it (`other.Pet1`, where a definition of the main file already holds `Pet`) is not given its name back where its module leaves it free, while one that took the name first and that the definition renames later is (`other.Pet`), so the name follows the order of the main file (`ModelResolver._add_ref_at`) | #6855 |
| `legacy-closest-registered-parent` | the parent whose name `--naming-strategy full-path` and `parent-prefixed` put before a model's is the closest path a reference holds when the model is named, not the model it is built for, so a definition that no `$ref` named first takes the root model's name (`ModelCustomer`, `ModelResolver._find_parent_reference`) | #4855 |
| `legacy-fixed-definition-patterns` | the resolver tells a primary definition by the text of its path, a direct child of `#/definitions/`, `#/components/schemas/` or `#/$defs/` (`ModelResolver._is_primary_definition`), not by the definition containers the parser reads (`JsonSchemaParser._is_named_schema_definition_path`) | keep |
| `legacy-allof-members-under-holder` | the union members of an allOf beside a `oneOf` or `anyOf` are named after the allOf's holder and numbered after it (`Event1`, `Event2`), not after their branches (`JsonSchemaParser._parse_all_of_union_model`) | #4847 |
| `legacy-module-restore` | once L3 has made the classes of a module unique, a model the resolver numbered takes back the name it asked for where the module leaves it free, the first such model first (`replace_duplicate_name_in_module`, `NamingPlan.base_of`) | keep |
| `legacy-both-prefixes` | under `--parent-scoped-naming` with `--naming-strategy full-path` an inline model takes the parent's name twice, the `full-path` prefix before the `parent-prefixed` one (`ModelResolver._parent_prefixed`); the names of generated API code take both too (`ModelResolver._naming_rows`) | #5666 |
| `legacy-predicted-rename` | the later holders of a root model that the `parent` strategy collapsed keep naming it where the run renames colliding types and both models are written in one module, until `settle_kept_parent_roots` reads the final class names | keep |
| `legacy-decide-in-union-module` | a discriminated union is tagged when its module is processed, not after the module loop | keep |
| `legacy-tag-from-earlier-union` | a variant keeps the tags of the first union that tags it, unless `--merge-shared-variant-tags` gives it every tag the unions give it | keep |
| `legacy-inline-variants-at-first-ask` | the inline variants that take the tag they inherit are decided at the first collapse or apply that asks | keep |
| `legacy-predicted-tag-names` | L4 layout flattening reads a superset of the msgspec tag fields (`possible_tag_names`) | keep |
| `legacy-collapse-python-name-mode` | the union that `--collapse-root-models` inlines as list items is checked by the Python names of its variants' tag fields, where L5 checks one that writes `discriminator=` by the schema's names; it writes `discriminator=` by the Python name the property takes in any class, which a union whose choices do not all carry that tag replaces, once every module wrote its tags, by the decision of its site (`parser/_tag_plan.py:iter_unbuildable_inlined_unions`) | keep |
| `legacy-collapse-any-discriminator` | the union that `--collapse-root-models` inlines as list items keeps `discriminator=` where its discriminator is written as a string or names an empty property (`parser/_tag_plan.py:collapsed_item_site`), which L5 reads as no union site (`union_site`) and never tags | keep |
| `legacy-collapse-discriminator-in-list-items-only` | without `--keep-discriminators-on-collapsed-root-models`, the union of a discriminated union root model that `--collapse-root-models` inlines keeps `discriminator=` only on a field that names the root and on a list item, so beside null or other types, as a map value or as a list item admitting null it is the plain union `A \| B` (`parser/_passes/modules.py:inlined_root_discriminator`) | keep |
| `legacy-one-member-site-keeps-its-combinator` | without `--read-one-member-combinators-as-their-member`, an allOf of one schema (beside `true` or metadata-only members) or an anyOf or oneOf of one schema keeps a union, model or wrapper of its own, which may leave out the bounds of a referenced type under `--field-constraints` and `--collapse-root-models`, the item constraints of a wrapped array, a bound beside the combinator and a `type` beside an allOf of `true` (`parser/_all_of_values.py:one_member_site_schema`); with it these sites keep that form too: a `$ref` member to a model (an allOf of it is a subclass), a `$ref` member with value keywords beside it, a `$dynamicRef` or `$recursiveRef` member, and a `$ref` member beside `nullable` only, whose site would lose the target's bounds under `--strict-nullable` (#7846); an allOf of one `patternProperties` object is written as an empty model without it, and with it as the pattern-key dict the object is written as in its place, which rejects keys no pattern names unless `--generate-schema-validators` is given | keep |
| `legacy-inherited-enum-by-default-name` | the check of a discriminated union finds the Enum typing the tag field a variant inherits by the Python name the property takes in any class (`parser/_tag_plan.py:_find_tag_enum`), where L5 writes the tag by the name the variants share (`shared_site_names`): a base whose field is named otherwise, as a property named like its Enum is, types no tag in the check; the union such a base gives variants with one tag is now written without `discriminator=` (`settle_site`, `dropped-shared-tag`), so its module imports, and its variants keep the tag field with every member | #6865 |
| `legacy-root-most-first` | the tag fields a variant inherits are read from the root-most ancestor down (`parser/_tag_plan.py:_inherited_models`, the order of `DataModel.iter_all_fields`) for the Python name the variants of a union share, the tag and tag field of a variant a nested choice gives a union, the tag field of the one variant a union names and the tags an inline variant inherits (read before its own), where the generated class has the field of the nearest ancestor and the other readers take that one (`nearest-first`); a union whose nested variant thus keeps an optional tag in the field its class has is now written without `discriminator=` (`settle_site`, `dropped-nested-untagged`), so its module imports, and the variant keeps its tag fields (#6875) | keep |
| `legacy-direct-bases-first` | the Enum typing the tag field a variant inherits is read from its direct bases in their order, then from the other ancestors nearest first (`parser/_tag_plan.py:_inherited_tag_enum`), so a later direct base comes before the ancestors of an earlier one, which the generated class resolves first | keep |
| `legacy-struct-hash-last-base-first` | under `--use-unique-items-as-set`, whether a msgspec struct hashes (`model/msgspec.py:Struct._class_hash`) reads `frozen` and `eq` from the chain that takes the last base first (`_struct_chain(order="graph")`), where msgspec takes each from the first base first (the `listed` chain, as `array_like` does): where two bases set `frozen` differently, a set may be written of structs msgspec cannot hash. This is today's order, kept: the two orders differ only in a configuration nobody writes (opposite `frozen` on two parents of one struct) | keep |
| `legacy-unique-sets-level-order` | under `--use-unique-items-as-set-by-value`, the fields a set item model has with its bases are read nearest first, each name from the first model that declares it (`parser/_unique_sets.py:_ByValue.fields`, `ReferenceGraph.level_order`), also beside the fields of its C3 order, which the generated class takes and `--read-set-item-fields-in-class-order` reads too: a name a base two levels up and a later direct base both declare is read from the later base as well, so where only that field does not hash the items stay a list (the class's field hashes) | keep |
| `legacy-unique-sets-class-fields-unread` | without `--read-set-item-fields-in-class-order`, whether a set item model hashes by value under `--use-unique-items-as-set-by-value` reads only the fields its bases declare nearest first (`parser/_unique_sets.py:_ByValue.fields`), not those of its C3 order, which the generated class takes: where a base two levels up and a later direct base both declare a field and the class takes the one that does not hash, the uniqueItems array is a set its items cannot be added to (#6997) | keep |
| `legacy-cycle-through-scalar` | the check for a `$ref` cycle (`parser/_schema_refs.py:is_ref_circular`) counts a pointer that walks through a scalar as a target that cannot be loaded, so a `$ref` to it keeps its siblings unmerged, where the other readers of a pointer find nothing there | keep |
| `legacy-cycle-walk-reads-values-whole` | the check for a `$ref` cycle (`parser/_schema_refs.py:walk_ref_cycle`, `_json_schema.py:subschema_entries` with `whole`) reads the value of a subschema keyword other than a map whole when it is an object or an array, whatever shape the keyword gives it, and the arrays in an array: under `not: [{"$ref": "#/definitions/A"}]` in `A`, a `$ref` to `A` with siblings keeps them unmerged, where the other walkers read no subschema there | keep |
| `legacy-read-document-every-key` | the read of a whole document (`parser/_schema_reading.py:_document_child_entries`, under `--use-single-value-enum-as-const`, `--read-format-as-annotation` or `--read-kubernetes-extensions`) reads every key of a schema object but the data keywords and extensions, also one `_DOCUMENT_KEYWORDS` does not list: a schema under an unknown keyword that a `$ref` names (`#/definitions/Settings/meta/mode`) is read, where `$ref` edges read the listed keywords only | keep |
| `legacy-split-pointer-tokens` | the OpenAPI object a reference names (`OpenAPIParser.get_ref_model`: a path item, parameter, request body or response) is read by a pointer split at every `/`, so a name that a pointer holding `~1` or `://` writes with an unescaped `/` names nothing and a fragment that no `/` opens names the whole document, where the other readers of a pointer join such a name into the key the object holds (`parser/_schema_reading.py:ref_fragment_tokens`); the lone `$ref` of an allOf is split the same way (row `legacy-all-of-ref-in-parsed-document`) | keep |
| `legacy-all-of-ref-in-parsed-document` | without `--read-single-allof-refs-in-their-documents`, the target of the lone `$ref` of an allOf (`JsonSchemaParser._parse_all_of_single_ref`: where it holds an enum, the schema's type is the referenced model; where it is `true`, a root model; where it is `false`, the schema is refused) is read in the document being parsed (`raw_obj`), from the reference as it is spelled after its first two characters, split at every `/` (row `legacy-split-pointer-tokens`), so the `$ref` of a schema of another document reads the input document at that pointer (where that holds no enum, the referenced enum is written as a copy, where one file gives a root model over it) and a plain name (`#code`, an `$anchor`) reads the root's key `ode`, where the other readers read the document and the pointer of the reference's key; with the option it is read at that key (`read_ref_value`) | keep |
| `legacy-drop-empty-tokens` | an AsyncAPI reference (`AsyncAPIParser._resolve_asyncapi_ref`) and the check for a `$ref` cycle (row `legacy-cycle-through-scalar`) are read by a pointer split at every `/` without its empty tokens, so `#/a//b` names `#/a/b` and a name that a pointer holding `~1` or `://` writes with an unescaped `/` names nothing; the target of a reference into another document (`JsonSchemaParser._parse_file`, split by the parser's reading in `resolve_ref`) also drops its empty tokens, so `other.json#/definitions//Item` parses `#/definitions/Item` under a key no reference holds; the other readers of a pointer keep the empty tokens and join such a name into the key the object holds (`parser/_schema_reading.py:ref_fragment_tokens`) | keep |
| `legacy-compare-before-float` | the duration limits of the client options (`_runtime/client/timing.py:checked_seconds`) and an OAuth token response's `expires_in` (`_runtime/client/oauth.py:_expiry`) compare the value with the largest float before reading it, so an integer just past it, which rounds to it, is refused where the other durations read it as the largest float | keep |
| `legacy-dataclass-overwrites-engine` | a `pydantic_v2.dataclass` that needs Python's `re` writes `python-re` over a `regex_engine` its config names (`--extra-template-data`), which a `pydantic_v2.BaseModel` keeps | #5637 |
| `legacy-dataclass-follows-every-reference` | a `pydantic_v2.dataclass` takes Python's `re` for a pattern of any model its fields reach through references (`_own_patterns_select_python`, `_FOLLOWS_PATTERN_REFERENCES`): a model or dataclass with a config of its own and a type alias whose patterns the target compiles count too, where the models that use a type alias read only the string patterns of the aliases they reach (`models_reaching_string_pattern_aliases`) | keep |
| `legacy-dataclass-own-config-drops-taken-config` | a `pydantic_v2.dataclass` that writes a config of its own (an option such as `--allow-population-by-field-name`, `--extra-template-data`, or `regex_engine` that its own patterns, the type aliases it reaches or a lone surrogate select) writes only its own items, so it stops applying the config of its first dataclass base (`extra`, `--extra-template-data` items); the engine the patterns of its bases select keeps those items of a dataclass without a config of its own (#7452) | #7497 |
| `legacy-python-engine-marks-every-built-base` | a Pydantic v2 model whose config selects `python-re` marks every base it builds with it, so a base whose own config applies the default engine leaves out a pattern Python's `re` rejects, for its other users too, and the model redeclares none of its fields (`finalize_type_alias_users`, `_config_scopes`) | #7579 |
| `legacy-defaults-build-only-the-field-model` | a dataclass default is built as a model only where it is one object for a model the field's type names, from the object as it is, so the models a list, tuple or mapping default holds stay dicts; the `build_default_values` pass decides it with `_DataclassConstruction.released_value` (model/dataclass.py) and records the call as a render fact, so `field.default` still holds the object a custom template reads | #7749 |
| `legacy-custom-type-config-at-init` | a Pydantic v2 model whose fields hold a `customTypePath` type when it is created writes `arbitrary_types_allowed` (`build_base_config_parameters`), whatever the class the path names, and keeps it where `--type-overrides` later replaces the type; once the field types are final, every model that builds such a class with the config it applies gets the key too (a dataclass from a base, a field that takes a collapsed root's class, a type alias's body; `_PydanticV2Model._allow_arbitrary_types`), a root model excepted (`legacy-custom-type-root-keeps-subscript`); the classes of an input model decide there too | keep |
| `legacy-custom-type-root-keeps-subscript` | a Pydantic v2 root model whose value is a class that `customTypePath` names is written `RootModel[<class>]` without `arbitrary_types_allowed`, as in 0.104.0, so a class Pydantic builds only with the key fails to import; with the option the root takes `RootModel[Any]`, the key and the class on `root` (`_counts_classes_named_by_text`, `JsonSchemaParser._custom_type`) | #7593 |
| `legacy-flat-bare-loads` | the check of module imports named like a builtin counts every name node of a rendered model as a bare load of it: stores, and names that a function, lambda or comprehension of a custom template binds itself | keep |
| `legacy-abstract-containers-as-unions` | the keywords a field's type consumes or enforces itself read a `Sequence` or `Mapping` through to its members, like a union, where every other container is its own leaf | #5821 |
| `legacy-object-extension-paths` | the paths scope's walk (`OpenAPIParser._process_path_items`) reads a `parameters` or `x-` key of `paths` that holds an object as a path, and so does the recommender (`_recommend/_signals.py`: `_path_operations` for the paths and webhooks scopes, `_count_operations` for the size note of the other scopes), while the api scope's walk and the recommender's reading of it skip it; under `--skip-path-extension-keys` both read row `legacy-object-parameters-path` instead, which skips every `x-` key as the api scope does and reads only a `parameters` key that holds an object as a path | #5746 |
| `legacy-object-parameters-path` | under `--skip-path-extension-keys`, the paths scope's walk (`OpenAPIParser._process_path_items`) and the recommender's reading of it skip every `x-` key of `paths`, as the api scope does, but still read a `parameters` key of `paths` that holds an object as a path, as 0.89.0 did, where the api scope skips it | keep |
| `legacy-object-extension-responses` | a `x-` key of an operation's Responses Object that holds an object is read as a response by the paths scope's walk (the `Operation` model) and the API walk (`_walk_api_operation`), as they always have, so the models of its content are generated, while the key of any other value is skipped, which no response can be | keep |
| `legacy-ascii-table-keys` | the notice of the settings a target implied quotes a table key that is no bare key (a job or profile name such as `ジョブ`) with `\u` escapes, where `--generate-pyproject-config` and the recommender write its characters as they are | keep |
| `legacy-keyword-directory-kept` | a directory of the input named like a keyword (`class`) keeps its name as one named by an identifier does, so a module that imports it is refused, where a directory that is no identifier is written as a file's name is | #6054 |
| `legacy-class-body-without-alias-values` | the order of the models whose class body evaluates others (`_sort_models_by_class_body_references`, the unresolved models of `sort_data_models`) reads the fields of a root model only, not the value of a type alias, the fields of the functional TypedDict or annotations the module evaluates | keep |
| `legacy-keep-order-type-statement` | `--keep-model-order` reads the value of a `type` statement, which Python defers, and the fields of the functional TypedDict only where it reads the annotations of a class, which are deferred only by `from __future__ import annotations`, not by the target | keep |
| `legacy-evaluated-without-root-model` | the check of the root models that name themselves reads a Pydantic root model as a class, the own fields of the functional TypedDict where it reads the annotations of a class, and the bases of a class only then; like `--keep-model-order`, it reads them unless `from __future__ import annotations` defers them, whatever the target defers | keep |
| `legacy-ref-spelling-keys` | without `--read-escaped-ref-pointers`, a reference is keyed by its spelling and a model by its parse path joined as written, so a pointer that escapes a character names a copy of the declaration it reads, named after the escaped text, and a pointer that writes `/` unescaped inside a name names the declaration whose path joins to the same text | #4952 |
| `legacy-merged-site-per-path` | without `--use-one-model-per-ref-site`, an object `$ref` with sibling keywords is parsed as its merged target at each path that reaches it, so the copies of such a `$ref` that a merged target holds are parsed again below it, one nested parse per hop | #5079 |
| `legacy-dynamic-anchor-parse-index` | without `--read-dynamic-anchors-in-document-order`, a plain-name `$dynamicRef` that its dynamic scope does not bind names the first `$dynamicAnchor` of its name that the parse has registered so far, else resolves through its edge, so the answer depends on the order the parse meets the schemas in | #5131 |
| `legacy-anchor-parse-index` | a plain name the walk of the definitions registered with the model resolver (`parse_id`: an `$id` or `$anchor` at the positions of the reference pre-pass) names the schema registered last there, also where the registry names another one, such as the last declaration in document order of a name several schemas of a document declare | #5131 |
| `legacy-external-anchor-search` | a plain name in a reference to another document (`parser/_schema_documents.py:normalize_external_ref`) that no duplicate-name reading answers names the `$anchor` of that name, as written, that the released search of the document reached (`legacy_external_anchor_search`, over the declarations and the passed-over `$anchor`s of `DocumentRecord.resources` in the document's prepared tree): through the subschemas each keyword holds from the root, a namespace of definitions and what it holds outside its definitions included, not into the members of a version namespace of definitions or an implicit resource and not past a schema below the root with a `$id` member, the first on its stack (`stack_position`: an ancestor before what it holds, else the member written later); a `$dynamicAnchor` or an identifier that is a fragment names nothing, where the registry names them | keep |
| `legacy-namespace-declarations-passed` | without `--read-refs-in-their-resources`, the walk of a document's schema resources (`iter_schema_resource_children`, L0) reads a member of a definitions container that has no schema keywords and holds definitions as a namespace, for its entries alone: its `$id`, `$anchor` and `$dynamicAnchor` and those of its other subschemas declare nothing (only `passed_anchors` lists its `$anchor`s for row `legacy-external-anchor-search`), so a pointer inside a bundled `$defs` member with its own `$id` is read against the enclosing resource (#6946); with the option every member is a schema the walk visits | keep |
| `legacy-component-schema-resources` | without `--read-refs-in-their-resources`, the implicit schema resources of an OpenAPI document (`implicit_schema_resources`, L0) are the schemas under `components/schemas` and those of a document a reference names as an object, so a schema an operation, a webhook or another component kind holds inline is no resource: its `$id` and anchors declare nothing and a pointer below its `$id` is read against the document (#7179); with the option every Schema Object the document holds (`held_schemas` of its root) | keep |
| `legacy-held-resource-fetched` | without `--read-refs-in-their-resources`, a reference whose key is a URL that another document of the run declares (`held_resource_location`) loads the document at that URL wherever that load finds one (`loads_document`), and a lenient (OpenAPI) document keeps such a reference for the load with a warning (`resolve_lenient_resource_ref`), as in 0.100.0; where the load finds nothing the held schema is read (#7159); with the option the held schema is read without a request | keep |
| `legacy-inputs-prepared-as-parsed` | without `--read-refs-in-their-resources`, each document of a directory or list input is prepared (L0) when it is parsed (`JsonSchemaParser._prepare_input_documents`), so a reference of one input to a URL another input declares finds it only where that input was parsed before; with the option every input is prepared before the first is parsed | keep |
| `legacy-first-read-dialect` | without `--read-schema-version-per-document`, the readings of a schema version are the run's: the `$ref`-sibling gate of the allOf, literal-narrowing and validator readers and the schema features (`schema_features`) are those of the document parsed at each one's first read, the gate detected as JSON Schema for every parser class (an OpenAPI or AsyncAPI document reads as draft 7 unless it holds `$defs`); whether siblings merge as parts is that of the input document being parsed, also for the schemas of a document a reference loads | keep |
| `legacy-count-ref-member-as-written` | without `--read-schema-version-per-document`, the property-count validator reads `minProperties`/`maxProperties` beside an allOf `$ref` member in every schema version, where the other validator walkers read them only in a version that applies the keywords beside a `$ref` | keep |
| `legacy-closing-ref-siblings-with-applicators` | without `--read-ref-siblings-in-closed-allof-members`, the check whether an `unevaluatedProperties: false` allOf member closes the object (`parser/_all_of_values.py:_closes_unevaluated_properties`) reads the keywords beside an allOf `$ref` of the schemas the member evaluates only where that `$ref` member holds an applicator (`allOf`, `anyOf`, `oneOf`, `if`), `patternProperties`, `additionalProperties` or `unevaluatedProperties`, so a `dependentSchemas` or `$dynamicRef` alone beside it does not keep the member from closing the object; the validator walkers, and the check with the option, read every such member that has a keyword beside its `$ref` | keep |
| `legacy-dedup-keys-without-unique-items` | without `--use-unique-items-as-set-by-value`, the dedup and reuse keys leave out which arrays declare `uniqueItems`, which they compare as the lists they still are | keep |
| `legacy-unique-items-decided-before-collapse` | without `--use-unique-items-as-set-by-value`, `--use-unique-items-as-set` writes its sets in L5, before root models collapse, type overrides apply and the other modules are processed, and a set item model hashes by identity; only the class of the models the items name is read after collapse (`replace_unhashable_unique_set_to_list`) | keep |
| `legacy-collapse-enum-literal-aliases` | without `--keep-enum-literal-aliases`, collapse inlines the `Literal` type alias of an enum definition at its uses | keep |
| `legacy-collapse-beside-lists-and-dicts` | under `--field-constraints` without `--keep-constrained-root-models-in-every-container`, collapse keeps a constrained root model beside a list, a dict or a union only, and inlines it into a `Sequence`, `Mapping` or set | keep |
| `legacy-self-reference-array-untyped` | without `--keep-self-referencing-array-items` (and always in msgspec output, which cannot decode a type alias that names itself through no Struct), a plain array whose items name the array itself is rewritten like a type list that lists the array beside other types, so its items are lost (`RootModel[list]`) and the rewritten root field is built without `--use-serialize-as-any` | keep |
| `legacy-native-path-last-argument-first` | the native field path of a generic specialization that one field of an input model names more than once is the path of its last argument (`tuple[Box[P], Box[P]]` gives `.__args__[1]`), and of the classes one field names the first is followed first: `input_model.py:_native_generic_field_paths` reads each field from its last argument to its first, where the annotation walk (`_annotation_nodes`) is in written order | keep |
| `legacy-typed-root-standard-schema` | without `--keep-typed-input-model-root-python-types`, a dataclass or TypedDict root of an input model is written as the JSON Schema of Pydantic's standard generator spells it, which drops the `Callable` branch of a union (`int \| Callable` is `int`, and `int \| str` on the reuse path) and writes `type[X]` as `Any`, where a Pydantic model root keeps both (`input_model.py:_model_schema_with_python_types`) | keep |
| `legacy-input-model-validation-alias-property` | the `x-python-type` an input model writes for a field Pydantic holds goes to the property its validation alias names, not to the one Pydantic writes for it: a model read by name (`validate_by_alias=False`) types an aliased `set` field by its schema as `list`; the fields JSON Schema cannot type pair with the written property (`input_model.py:_model_properties`) | #7829 |
| `legacy-str-subclass-host-repr` | `represent_python_value` writes a `str` subclass that keeps the `repr()` of `str` (a `$ref` value that `--field-include-all-keys` writes into `json_schema_extra`) by the running interpreter's `repr()`, which escapes the characters its Unicode version does not print, where `stable_repr` writes them as the newest target prints them: on a host Python older than 3.15 (Unicode below 17; the target version does not select the interpreter) a `$ref` to a definition whose name holds U+A7CE, a letter of Unicode 17, is written with the escape `\ua7ce` beside the definition's key, which prints the letter | #6906 |
| `legacy-host-identifier-runtime-names` | a name of a runtime class (`_python_type_runtime.py:_runtime_symbol`) with a part the running interpreter does not read as an identifier is opaque text, where the nodes take the names of the newest target: on Python 3.14 an input model field typed by a class created at run time with U+A7CE, a letter of Unicode 17, in its name is written as its dotted path, without its import | #6907 |
| `legacy-wire-null-unknown-type` | the JSON types that a helper selector of a generated client reads of a property without a decided `nullable` hold the null its own type accepts as `_Models.preexisting_null` reads it: no null value of an enum (`enum: [a, null]`) and none of a type it cannot read (a custom type, an `x-python-type`, a configured import, `Any`, a reference that binds no symbol), where `TypeTables.takes_null` reads both | keep |
| `legacy-imported-container-text` | the schema and lexical vocabularies of `TypeTables.json_kinds` read a container class imported from a module (an abstract class or a `typing` alias) that a type names alone, as `--type-overrides` with `--type-overrides-replace-whole-type` does (`collections.abc.Mapping`), as a string, where the codec reads its slot | keep |
| `legacy-running-packages-load` | the refusal of a class beside a module of its name in its package reads an import of the module by an ancestor package, which has started before the package's `__init__.py`, as a load of that `__init__.py`, and writes the output where the classes do not evaluate their annotations as they are defined (output other than Pydantic, with deferred annotations) (`parser/_passes/_import_edges.py:init_loads`, `parser/_passes/imports.py:_class_named_like_submodule`) | keep |
| `legacy-forwarder-export-loads` | the refusal of a class beside a module of its name in its package reads the `__init__.py` that an import cycle merge leaves as a forwarder of the class with the `--all-exports-scope` re-exports it does not write, as a load of the module, and writes the output there as 0.90.0 and later do; the modules that read the module import its models from it (#7573) (`parser/_passes/_import_edges.py:init_load_edges`, `parser/_passes/imports.py:_class_named_like_submodule`, `parser/_passes/imports.py:submodules_hidden_by_packages`) | keep |
| `legacy-subtypes-hide-mapping` | without `--use-mapped-variants-beside-subtypes`, the union of a `$ref` to an OpenAPI discriminator base that has allOf subtypes holds only the subtypes, so a schema its mapping names that does not allOf the base is left out (`parser/openapi.py:OpenAPIParser._discriminator_union_refs`) | keep |
<!-- END AUTO-GENERATED LEGACY ROWS -->

**Scope on schema objects, not parse paths.** When an option applies to part of a document, the walk that defines the
part marks the schema objects in scope where the document is rewritten (L0), and L1 checks the mark on the object it
parses. Parse paths are not document locations: legacy OpenAPI `paths` and `parameters` scopes, `$ref` merged with
sibling keywords, `$ref` targets inside extension keys and properties whose names start with `x-` all produce paths
that a path-based test misreads. The mark has to survive every step that builds a new object from a marked one:
copy-on-write rewrites (`parser/_schema_documents.py`: `_read_schema_objects`, `rewrite_schema_resource_refs`),
`_validate_schema_object`, `_merge_ref_with_schema`, synthetic enums, allOf and combined-schema merges, and OpenAPI
operation copies.
`--use-single-value-enum-as-const` has
such a mark: its L0 walk marks every schema object that holds a `const` after the rewrite, written or rewritten, with
`x-datamodel-code-generator-read-as-const`, and L1 `parser/_value_keywords.py:extract_const_enum_from_combined` reads it
as `read_as_const`. That it survives each of these steps is not verified. The schema location of [Metadata Output](#metadata-output) is a mark
of the same kind that each of these steps carries; the test suite checks with
`DATAMODEL_CODE_GENERATOR_CHECK_SCHEMA_LOCATIONS=1` only that every model has one at the end of L1, not that it is the
right one.

### Case Notes

- **[#4834](https://github.com/datamodel-code-generator/datamodel-code-generator/issues/4834)** (set and list models
  merged): L3 deduplication (`delete_duplicate_models` with `--collapse-reuse-models`, `reuse_model_tree_scope`)
  compares renderings in which unique-items arrays still read `list`, because `replace_unique_list_to_set` runs later
  in L5. Dedup should compare a fact that is final at L1, the unique-items intent of the field's own schema and of the
  nodes that record it (`reference.py:unique_items_of`), instead of the container.
  A container rule that also reads item hashability (item models, their fields, ClassVars and bases) can only be exact
  in L6, after `apply_generic_base_class` and before `mark_set_item_models_hashable`.
- **[#4828](https://github.com/datamodel-code-generator/datamodel-code-generator/issues/4828)** (`default: {}` that
  leaves out required fields): today `set_validate_default_on_fields` decides per module in L5 that such a default is
  validated. The referenced model's required fields depend on discriminator tags (required literals, msgspec ClassVars),
  model-level type overrides and models of other modules, which are final only after the module loop. The decision is
  one L6 pass after `apply_generic_base_class` that skips `unused_models`; constructor ordering then has to run again
  for the models whose defaults it drops, as `fix_tag_opt_out_field_ordering` does for msgspec.
- **[#4874](https://github.com/datamodel-code-generator/datamodel-code-generator/issues/4874)** (scope of
  `--use-single-value-enum-as-const`): the L0 rewrite defined the scope, and the L1 decision in `_parse_schema_obj`
  (`_extract_const_enum_from_combined` turning a oneOf/anyOf of rewritten consts into a synthetic enum) needed it. The
  fix (#4926, #4927) put a mark on schema objects set by the L0 walk instead of testing the parse path.
- **[#4873](https://github.com/datamodel-code-generator/datamodel-code-generator/issues/4873)** (nullable one-value
  enums under `--use-single-value-enum-as-const`): the L1 const path does not carry `nullable`. `_get_data_type` returns
  `_get_const_data_type` before the `strict_nullable and obj.nullable` step, and `process_const` in
  `DataModelFieldBase.__init__` decides nullability while the field is built (`decide_literal_default`, row
  `legacy-const-drops-null`). Until one pass after the L5 loop decides the nullability of const fields from where null
  comes from (`nullable`, type list, enum member, merging site), the L0 rewrite keeps a schema with `nullable: true` and
  a value other than null as an enum. Known limits until then:
  - `_merge_ref_with_schema` types a `$ref` with sibling keywords as a const when the site or the target was rewritten,
    and drops `nullable` from the other side: `{$ref: P, nullable: true, maxLength: 5}` and
    `{$ref: P, nullable: true, enum: [p]}` with `P` an enum of one value, and `{$ref: N, enum: [n]}` with `N` nullable,
    are typed `Literal[...]` without `None`, as a written `const` beside `nullable` is.
  - A nullable discriminator tag is typed as without the option (`Literal['dog'] | None` under `--strict-nullable`):
    pydantic models and pydantic dataclasses fail at import under `--strict-nullable` or `--use-missing-sentinel`, and
    msgspec leaves that variant untagged, so the union cannot decode it.
  - The rewrite reads only `nullable: true`; other values that `JsonSchemaObject` reads as true, such as `"true"`, are
    rewritten and lose null.
  - `parser/_value_keywords.py:extract_const_enum_from_combined` merges no branch of a oneOf/anyOf in which one branch
    keeps its enum, so the other one-value branches stay `Literal[...]` beside it (`A | Literal['b']`); msgspec cannot
    decode that union, nor the `A | A1` it gets without the option.
- **[#4496](https://github.com/datamodel-code-generator/datamodel-code-generator/issues/4496)** (object maps):
  `parse_pattern_properties` grouped the patterns by the rendered hint of their value types (`type_hint`) at L1, before
  names, reuse and collapse are final, and returned a union of one dict per group, which rejects every object that
  mixes the groups and which msgspec cannot decode at all. Each map position built its dict on its own, so a type array
  lost its null at the root, in array items and in map values and lost its other types, and `_get_data_type` and
  `_parse_nullable_map` wrapped the dict of a type array of object and null in a union, where the property counts of a
  field no longer reach it. One builder (`_parse_object_map`) now builds every map from raw keywords of the map
  object, which are final at L1, and composes the value types without reading their renderings. One dict cannot give
  different keys different value types: where the patterns declare different value schemas, or the object admits keys
  that match no pattern, the builder warns once per schema location.
- **[#4931](https://github.com/datamodel-code-generator/datamodel-code-generator/issues/4931)** (property counts of
  validated pattern maps): `parse_object` built the root field of a dict root model from a copy of the object
  without `patternProperties`, so `_get_property_count_constraints` saw a closed object without patterns
  (`max_length=0`: every non-empty object rejected), and typed its keys `str` although `propertyNames` constrains
  them. Under `--check-pattern-maps-strictly` the field of a validated pattern map reads every keyword that counts
  keys from the object itself and takes its keys from `propertyNames`, the object models of the validators join the
  other types of a type array, and a pattern checks every declared key whose schema does not imply its own
  (`parser/_schema_validators.py:pattern_checks_declared_key`); without it the 0.86.0 field, the object models without the other types and the
  0.86.0 proof of a pattern that checks a declared key (`parser/_schema_validators.py:pattern_rejects_declared_value`)
  are kept. The builder's key and null rules reach the field under `--use-single-dict-for-object-maps`.
- **[#4835](https://github.com/datamodel-code-generator/datamodel-code-generator/issues/4835)** (keys outside the
  patterns): `parse_pattern_properties` took no `additionalProperties`, so an open pattern map typed only the keys of
  its patterns and rejected every other key, although the schema types them by `additionalProperties`. The builder
  now hands it the keyword; a schema that asserts something admits the other keys and joins the value union, and an
  absent, `true` or empty one keeps the keys of the patterns.
- **[#4803](https://github.com/datamodel-code-generator/datamodel-code-generator/issues/4803)** (a `const` beside an
  `enum`): the L1 enum route was taken before the const was read, and only fields that write a const as `Literal`
  (`process_const` in `DataModelFieldBase.__init__`) narrowed the enum, so items, map values, union branches, msgspec
  fields and definitions kept every value. Both keywords are raw facts, final when the schema object reaches its route,
  so each route decides there: a value is typed as the const, and its enum class is still built as written, because
  users import it; a model built for the schema object itself is built from a copy that keeps the admitted values. A
  narrowed definition no longer deduplicates in L3 with an inline enum that lists every value, which then keeps a name
  of its own.
- **[#4822](https://github.com/datamodel-code-generator/datamodel-code-generator/issues/4822)** (missing `Any` import
  after collapse): same-module collapse shares the root type's `data_types` list between the root model and every site
  that inlined it. A later collapse that replaces a member calls `set_nested_data_types` on the member's `parent` (the
  root model's node), which rebinds only that node's list and detaches the old member; the other holders keep the
  emptied node. The index records shared nodes (`shared_data_type_fact_ids`) but not shared lists, so a pass that
  replaces such a node must find all its holders and replace it in each owner.
- **[#4877](https://github.com/datamodel-code-generator/datamodel-code-generator/issues/4877)** (msgspec layout
  conflicts): `flatten_conflicting_base_layouts` flattens conflicting Structs in L4, because flattening changes field
  sets and bases that L5 reads (constructor ordering, discriminator tags, reuse). Whether to flatten depends on tags and
  reuse results that L5 and L6 produce, so it predicts them (`find_possible_tag_names`, and
  `find_possible_reuse_duplicates`, which compares type, bases and field names instead of renderings). A conflict that
  remains, because a prediction was a superset (a base taken for the duplicate of another that reuse then did not
  merge, [#6998](https://github.com/datamodel-code-generator/datamodel-code-generator/issues/6998), or a discriminator
  field that stayed a slot), is flattened once every module is processed
  (`parser/_passes/cross_module.py:flatten_conflicting_final_layouts`, with the layouts as the output has them, bases
  with fewer ancestors first). A class whose layout the generator does not read may hold any slot: a configured base,
  a model that a type override replaces (at L4, whose fields then take no slot and whose generated bases it
  does not inherit), or a base that the output imports in
  place of a generated model (at L6: a type override, `x-python-import` or `--external-ref-mapping`, recorded with
  its stand-in; L4 reads an `x-python-import` or `--external-ref-mapping` base as the generated stand-in it still is
  then). Both passes flatten only a conflict that is certain whatever such classes hold: one of its two slot owners
  inherits from no such class (`model/msgspec.py:Struct._find_layout_conflict`); two owners that both do may share
  the slots of those classes, and the model keeps its bases. A conflict that remains is rejected when the module is
  rendered (`model/msgspec.py:Struct._validate_base_layouts` through `render_module_code`), which reads only the
  configured bases as classes it does not read, and an imported base as a class without slots. Making those facts final
  earlier, as a discriminator tag plan and reuse groups computed before L5, lets the L4 flattening read plans instead
  of predictions.
- **`--strip-default-none` constructor order** (Pydantic dataclasses, msgspec Structs): two readers answered "does the
  class body give this field a default?" differently. The Pydantic dataclass template keeps `= None` when the rendered
  type admits None, and msgspec Structs write `UNSET` or `None` for every optional field, while the constructor
  classifiers treated every stripped `None` default as no default, so a field without a default could follow one with
  a default. The L1 construction key reads only facts known when the model is built, and a `None` default that the
  option may keep counts as no default there, because rendered nullability is final only at L7. L5
  `fix_constructor_field_ordering_early` runs before the modules processed later have written theirs, so it counts
  defaults the same way. L6 `fix_constructor_field_ordering` decides with the template rule (the assignment facts,
  through `DataType.admits_none`) and moves a kept `None` after the fields without a default, where the output stays
  valid whichever way the `= None` resolves at render. msgspec reads one predicate in both places, as a Struct never strips its
  defaults. Ordering decides from the field types and `Field()` arguments the class body renders, so a module applies
  `--type-overrides` to the field types of the models it keeps before `fix_constructor_field_ordering`
  ([#4949](https://github.com/datamodel-code-generator/datamodel-code-generator/issues/4949),
  [#4955](https://github.com/datamodel-code-generator/datamodel-code-generator/issues/4955)). Ordering runs after
  the decision phase for every module, so it reads a base in a module processed later with that module's overrides
  applied, too ([#4914](https://github.com/datamodel-code-generator/datamodel-code-generator/issues/4914) step 3). A
  base class that an override replaces stays the generated model for ordering, as the generator cannot see the
  replacing class's fields: `apply_base_class_type_overrides` keeps the generated model each replaced base stood
  for, and ordering reads it. A base that names a stand-in (L1) is replaced the same way, by the import the stand-in
  stands for, once every module is processed (`apply_base_stand_in_imports`).

## References And Names

`ModelResolver` is the naming and reference authority. It tracks the current root, base path, base URL, root IDs, and
known references while parsers traverse documents. It also applies naming options such as aliases, `model_name_map`,
prefixes, suffixes, duplicate suffixes, enum member normalization, and field name safety.

A reference is keyed by its spelling as the parser normalized it, and a model by the parse path it is made at, joined
as written (row `legacy-ref-spelling-keys`), so a `$ref` that escapes a character of its pointer (`~1`, `~0`, `%20`)
names another key than the declaration it reads. Under `--read-escaped-ref-pointers` the parser takes
`parser/_api_reference.py:EscapedPointerModelResolver`, which keys both by the reference tokens of the pointer, as
the `api` scope's `ApiModelResolver` does (`canonical_ref`, `canonical_path`, row `fragment` of `KeyForm`: read
leniently, written by `_json_pointer.py:fragment_pointer`, so a pointer that needs no escape keeps its text), names a
model a reference adds after the decoded last token, makes the parse path of a pointer's target from the tokens the
pointer encodes (`JsonSchemaParser._pointer_path_tokens`), and matches a `--model-name-map` key that names a path in
any spelling (`_written_path_key`).

`Reference.children` still links references back to users, but newer parser post-processing should prefer
`GenerationIndex` when it needs dependency facts. The index records live models and avoids depending on legacy side
effects alone.

## Output Backends

Parsers do not hard-code Pydantic, dataclass, TypedDict, or msgspec classes. `get_data_model_types()` returns a
`DataModelSet` for the selected `DataModelType`. That set injects:

- the model class
- the root model or type alias class
- the field class
- the type manager
- optional reference dumping behavior
- GraphQL scalar and union model classes

The same parser output can therefore render into different Python model styles while sharing the same reference and
module-generation pipeline.

## Layer Dependency Rules

The pipeline is also a dependency boundary. Configuration and entry points select behavior, parsers normalize source
formats, and output models own rendering-framework behavior. Keep these rules when adding features or optimizing hot
paths:

- Parser modules may depend on neutral `DataModel`, `DataModelFieldBase`, and declared capability hooks. They must not
  import or identify concrete Pydantic, dataclass, TypedDict, or msgspec output implementations.
- Output-specific constructor, forward-reference, runtime-validation, import-conflict, and rendering behavior belongs
  to the output model that implements it. The parser calls the neutral capability without switching on backend names.
  This includes annotation representation, TypedDict provider selection, configuration assembly, and access to
  prepared output metadata. Existing custom-template keys and extension capabilities remain compatibility contracts;
  moving their preparation between layers must preserve generated code, insertion order, and option precedence.
- Output models inject reserved-field and generated-import conflict handling through `FIELD_NAME_RESOLVER_CLASS`;
  `ModelResolver` owns only neutral normalization and lazily creates the selected resolver.
  Legacy resolver imports and default `ModelResolver` policies resolve those output-owned providers lazily.
- Reusable graph, detection, enum, cache, JSON Schema reference rewriting, and parser retry-signal helpers belong in
  neutral package modules. Code outside `parser/` must not import private parser modules or private symbols from public
  parser modules, such as `parser.mcp._rewrite_schema_refs`.
- Input-model conversion reads output-family compatibility from the output selection registry. It must not maintain a
  second `DataModelType`-to-backend mapping.
- Input-model build tokens must resolve to neutral `input_model_result` schema annotations before parser construction.
  Parsers consume that IR and must not import the private input-model transport. The former token table and parser
  factory remain lazy private compatibility paths and are not allocated by normal generation.
- Configuration must not acquire new parser or concrete output-backend dependencies. Historical concrete defaults are
  narrowly allowlisted until they can be migrated without changing the public `ParserConfig` surface.
- Entry points project source and reference settings into a frozen `ParserSourceContext` attached to their lightweight,
  already-validated config; direct parser APIs retain typed configuration and validation.
- What generated code requires of its target is one frozen table in `_requirements.py`: each construct's library and
  minimum version, what an unset Pydantic target means for it, and the `typing_extensions` backport an older Python
  target imports. The version gates of the parsers and the model backends, `PythonVersion.has_*`, the StrEnum gates of
  presets and the CLI, the Pydantic checks of server and client targets, and the backport import constants read it
  instead of comparing versions. Not yet rows: the Pydantic target that `base_config.implied_target_settings` implies
  for server and client targets, the Python minimum of `_api_generation`, the PEP 695 placeholder check of the
  built-in formatter, and the per-version type backports of `_python_type_import_registry`.
- Which constraint keywords each type takes is one static table in `_constraint_applicability.py` (see One home per
  decision): the public tables of `DataTypeManager` and its Pydantic and msgspec subclasses, and the keyword groups
  `types.py` exports, are views of its rows.

heki holds the imports of these rules: `scripts/heki_contracts/layers.toml` holds one `[[import-boundaries]]` contract
per rule, its importers the modules of a layer (`scripts/_package_layers.py` classifies a module by reading them
there), and every import counts, lazy, by name and under `TYPE_CHECKING` too; an import heki cannot name is
reported (`IMP202`), so the baseline counts the imports of modules only the run knows: a relative import that leaves
the top-level package, and a call that may be `importlib.import_module` or `__import__` through another object or a
name bound to it on one path only. A private name imported from a parser module is an `IMP201` of the
`private-parser-import` boundary. The architecture contracts of the same file hold what an
import boundary cannot name: parser code reads no member only a backend reads (`getattr` and `hasattr` included),
asks the target version for no TypedDict construct, names no backend module by a `module=` argument or by the
`__module__` of a class a backend derives from (three functions read it to tell this package's classes from others,
and the contract allows them), and selects no output family; input-model code selects none either; shared model code
reads no module of `sys.modules` (two functions that complete a model with the names of its own module read it, and
the contract allows them); the functions of the configuration read no backend name, and its module body may read the
pydantic v2 backend that holds the defaults of `ParserConfig` (it may read any of its names until heki attributes the
body of a class to the class); the entry point reaches no private member of a parser except in `_build_parser` (the
contract allows that function); and no module reads a name through the bound root package. No
module of the package imports the package root, and none but `__main__.py` imports `__main__` (rule `root-import`):
every import form, relative ones,
`TYPE_CHECKING` and function-local ones included, and a read of a root name through a bound root package fail; the root
re-exports the names of the modules that define them for users, so the package imports each name from its module. A
submodule read through the root (`from datamodel_code_generator import enums`) is a module import where the root binds
no name of the same spelling. Entrypoint, parser, configuration,
input-model, reference, model-composition, output-model, shared-model, schema graph, parser pass, requirement-table,
constraint-table and subschema-position-table files are classified explicitly. The composition
root may select concrete backends, while shared-model modules must remain neutral: they cannot import a concrete backend or resolve one through
`sys.modules`, including module-name constants and aliases. The requirement table may import only the standard library,
`typing_extensions`, `_records`, `_message_text` and `enums`, the constraint table only those and the requirement table, `_json_schema.py`, the table of subschema positions every schema
walker reads (by shape or through a view of its roles) and the kind and equality of JSON values, only the standard library, `typing_extensions` and
`_json_pointer.py`, the JSON Pointer token codec, itself a leaf of the standard library that
every layer may import, as are `_python_syntax.py`, the writer of Python calls, subscripts, keyword arguments, displays, import statements and the text of single-quoted literals, docstrings and comments, `_free_names.py`, the numbering of names a scope already holds, `_name_words.py`, the class name made from the words of a text, `_graph_links.py`, the children of a `Reference` that `reference.py`, `types.py` and the model package keep while they import each other, `_container_kinds.py`, the container slots of a type tree node and the kinds of slot decisions treat alike, `_module_paths.py`, the path the output writes a module's file at, the module a written Python file holds, the dotted name of a name in a module, whether a module lies below a package and the relative import one module writes for a name of another, and `_openapi_paths.py`, the operation fields of a path item, the keys of `paths` that hold one, the paths `--openapi-include-paths` selects and the operation in effect, and the schema graph (`parser/_schema_graph.py`, L0) only those and `reference`: the parsers
pass it their rules. Pass modules
(`parser/_passes/`) follow the parser rules and import no parser module but the generation store, the import ledger,
`_python_type_imports`, the leaf modules `_graph_ids`, `_model_shapes` and `_field_rows`, the tag plan of `_tag_plan`, the
`--all-exports-scope` exports of `_init_exports`, the pipeline steps of `_pipeline` with the phases of `_facts`, the
decisions of `_phases`, and each other, not even for typing: a pass
of one layer is a function in that layer's module (`settle.py`, `structure.py`, `plans.py`, `modules.py`,
`cross_module.py`, `decide.py`, `render_prep.py`, `imports.py`) that takes the parser through the layer's
`Protocol` (`SettleHost`, `StructureHost`, `PlansHost`, `ModulesHost`, `CrossModuleHost`, `DecideHost`,
`RenderPrepHost`, `ImportsHost`; the parse segment takes `ParseHost`, in `modules.py` importing other modules' models,
reuse, collapse, discriminator tags, the module loop and the rule aliases take the narrower `ImportFromHost`,
`ReuseHost`, `CollapseHost`, `DiscriminatorHost`, `ModuleLoopHost` and `RuleAliasHost`, and in `imports.py` the finish
passes and the rendering take `FinishHost` and `RenderHost`), the tables of `parser/_passes/_tables.py` take it through
`PipelineHost`, which joins those, a warning whose `stacklevel` names a frame in a pass module keeps `parser.base` as
the module that warning filters match and names the frame past the wrappers that `--debug` puts around the pass
functions (`parser/_passes/_warnings.py`, whose `warn_as_module` keeps the module of a parser for the code its concern
modules `parser/_<concern>.py` took over, and `snooper_to_methods` traces the functions of those modules that take the
parser as `parser`; the module helpers that two or more of those modules use live in `parser/_schema_reading.py`, below
them all; the JSON Schema concern modules import one another only downward, in the order `_schema_documents`,
`_schema_refs`, `_value_keywords`, `_lightweight_types`, `_all_of_values`, `_object_maps`, `_rw_split`,
`_inherited_schemas`, `_schema_validators`, `_union_tags`, and none imports the public module: each module's host lists
the hosts of the lower modules it calls as bases, and a lower module reaches a higher one's function through its own
host), a helper that passes of more than one layer call
is a function in `parser/_passes/_shared.py` that takes parser state as arguments or through a narrow `Protocol`, and
the run state they share lives in `parser/_passes/_state.py` (with `ParseConfig`, `ModuleContext` and `Result`, whose
module is public, as type parameters), so no pass imports `parser/base.py`. The code of `parser/base.py` that needs
no `Parser`, or only a narrow host of it, lives below it the same way (`parser/_field_copies.py`: the field copies
behind the `_copy_model_field` and `_copy_inherited_field` hooks; `parser/_inheritance_check.py`: the inheritance check
behind the `_check_model_inheritance` hook, through `InheritanceCheckHost`; `parser/_type_overrides.py`: the
`--type-overrides` and `x-python-type` binding (`bind_python_type`, `apply_override_to_field` and the other functions), called directly through `TypeOverridesHost`; `parser/_init_exports.py`: the `--all-exports-scope`
exports of an `__init__.py` behind the `_init_export_imports` hook, through `InitExportsHost`;
`parser/_stdout_repair.py`: the repair of stdout output whose inferred dotted modules one stream cannot hold, behind
`Parser._inspect_invalid_dotted_stdout` and `_apply_forced_invalid_dotted_stdout_repair`, which the passes call,
through `StdoutRepairHost`; `parser/base.py` re-exports what other modules import
from it). This keeps
backend-specific lifecycle and cache ownership with the backend or composition root, without blocking neutral module
registry access such as `sys.modules[model_type.__module__]`. Private parser lifecycle access and reference-owned
backend policy therefore cannot hide in the shared layer. Its legacy allowlist is keyed by file, enclosing symbol, rule,
and target; extra occurrences fail, and removed dependencies make stale entries fail so the exception cannot silently
become permanent. The same check runs in pre-commit and pytest with actionable diagnostics.

The generator's internal immutable records (the plans, facts, keys and rows of the pipeline, not public API and not the
generated runtime) are declared with `@record` from `_records.py`: a slotted dataclass that `ty` treats as frozen, so
every assignment to a field is a type error, while the run time adds no `__setattr__` guard to each `__init__`
(hash and equality stay by value). A record whose tests expect the run time to reject an assignment
(`PythonTypeAnnotation`, the schema feature sets of `parser/schema_version.py`) keeps `dataclass(frozen=True)`.
The internal state that a run fills in as it goes (`_PipelineRun`, `TagPlan`, `GenerationFacts`, ...) is declared
with `@mutable_record`, which builds the class that `dataclass` without `frozen` builds (assignable, unhashable with
`eq`) the same way.

## Rendering And Formatting

Every `DataModel` renders through a Jinja2 template. Built-in templates live in
`src/datamodel_code_generator/model/template`. A custom template directory can override a built-in template by path.

Imports are collected separately from rendering through `Import` and `Imports`. The import layer handles grouping,
aliases, reference-bound imports, future imports, unused import removal, and `__all__` generation.
`model/_field_imports.py` decides the imports a field's type hint needs (`DataModelFieldBase.imports`): the imports of
its data type with the typing names its hint writes, read through the field's own members so that subclass overrides
apply; `DataModelFieldBase` keeps each of these methods as a delegator.
A model's rendered text names its module's imports through the bindings the IMPORTS passes give them:
`model/_rendered_names.py` rewrites the names a field annotation or default loads and every bare load of a
builtin the module imports under an alias, and tells the two passes that alias builtins which names a text loads
bare (the one that aliases module imports named like a builtin by row `legacy-flat-bare-loads`). It parses a
rendered text at its own offsets (`_parsed`), finds the class of a model's name in it (`_class_bodies`) and the name
nodes of an expression (`_names_of`), for itself, for the field collisions the IMPORTS pass reads
(`model/output.py:_model_field_name_collisions`) and for the typing names of an annotation (`model/_field_imports.py`).
A type that writes its text through its runtime imports (`model/pydantic_v2/types.py:_RuntimeAnnotatedDataType`, the
`Annotated` constraints and base64 bytes of Pydantic) names each by the binding of the runtime import of that name
(`_binding`), the constrained base falling back to its own name.

`CodeFormatter` then applies the configured formatter pipeline. The formatter layer supports the built-in formatter,
black, isort, ruff check, ruff format, and user-supplied custom formatters.

## Metadata Output

When `--emit-model-metadata` is enabled, `Parser.parse()` describes each generated model by the location of the schema
object it is built from. `generate()` then serializes the resulting payload through `model_metadata.py`. The JSON Schema
for that payload is stored in `src/datamodel_code_generator/resources/model_metadata.schema.json` and exposed through
`--output-format-json-schema model-metadata`.

`source_ref` is the document as reference paths name it, `#`, and the RFC 6901 JSON Pointer of the schema object from
that document's root (`~` as `~0`, `/` as `~1`, no percent-encoding): a JSON Pointer string, not a URI fragment, never
relative to an `$id` and never a parse path. The document of a single input file is written as the empty name, whether
the parser read the file or got its text after detecting its type (`parser/base.py:_metadata_location`, which also
names the identity paths `generate_with_metadata()` matches against). `source_path` holds the decoded tokens. Several models can share one
location (read and write variants of one schema, models copied through a `$ref`, a combined class and its branch), so
`module` and `class_name` identify a model. Converted inputs (Avro, XML Schema, Protocol Buffers, payloads AsyncAPI
converts) point into the converted JSON Schema; a converted AsyncAPI payload is located at the payload it comes from.
GraphQL has no JSON document, so its models keep their reference paths, as does a model that a custom parser builds
from a copy of a schema object.

The location is a fact recorded in L0 and L1:

- **L0.** `_index_document` makes each loaded document a tree and indexes every JSON container of it by identity in the
  location table of the schema graph (`parser/_schema_graph.py:SchemaGraphBuilder.index_document`). A container met at a
  second position (a PyYAML alias, an object an API dict input shares, a mirror file served for several URLs) is copied
  for that position and its holders copy on write, so the location does not depend on the YAML loader or the caller; a
  container that is its own ancestor keeps a back edge to its copy. AsyncAPI indexes its document at load, and a
  converted payload schema is mounted at the payload's location (`_mount_converted_schema`).
- **Carrier.** `JsonSchemaObject.schema_location` (`parser/_schema_object.py`) lives in the object's `__dict__`, not in
  its fields. The object takes it from the document object or located dump (`_LocatedDict`) it is validated from,
  through the schema graph that `Parser.parse` publishes in a `ContextVar` (`SCHEMA_GRAPH`): `_located_model_schema` (the model's `__get_pydantic_core_schema__`)
  wraps the field validation inside the model schema, so every validation of the model locates it, in any field, a
  subclass's own included, and through `TypeAdapter`. `MediaObject` takes its location the same way. A model validator
  in wrap mode would rename the model in pydantic's error locations (`function-wrap[...]` instead of
  `JsonSchemaObject`). During a parse, `model_dump` returns located dumps whose schema children remember their own
  sources. An object a copy step builds stands for one source object by rule: the use site of a `$ref` with siblings,
  the union branch, the allOf holder, the holder of a synthetic enum or of an `itemSchema` array, or the member
  property it normalizes. A dict a merge helper builds from two sources takes the location of the side the helper lets
  win. A boolean schema, which cannot carry a location, takes it from its holder.
- **Copy steps** the location survives, besides those under "Scope on schema objects": L0 unsharing,
  `openapi.py:RawMediaObject` (the media object's own `schema` value is used), lists joined and dicts merged in
  `parser/_intersection.py`: `concatenating_row`, `all_of_member_row`, `inherited_override_row`, and
  `parser/_inherited_schemas.py:merge_inherited_type_shape_dict` (and the
  nested schemas `intersect_keywords` rewrites in their result, copied with the location they had there), combined
  classes in `_parse_object_common_part`, inherited normalizations in `merge_properties_with_parent_constraints`,
  array type-union branches, OpenAPI operation copies for path-level parameters and global `security` (the operation's
  location is passed as an argument), the dangling-reference fallback (located at the missing target), and converted
  AsyncAPI payloads.
- **L1.** `_record_schema_object(reference, obj)` stores the location and the frames of the models being built on the
  `Reference` object, so later changes of `Reference.path` (L3 `_internal` modules, L5 collapse renames) do not lose
  it. The operation parameters model takes the operation's location; read and write variants take the base schema's.
  `location_of(reference)` reads it. When two different schema objects reach one Reference because their parse paths
  collide (the anyOf branches of several allOf members, #4853), either location could disagree with the model's
  content, so the Reference keeps none and is marked as conflicting, and so does the class built for an allOf union
  member from such a Reference; their metadata keeps the reference path, as a model without a location does.

With `DATAMODEL_CODE_GENERATOR_CHECK_SCHEMA_LOCATIONS=1`, which `tests/conftest.py` sets for the test suite, a parse of
a JSON document raises at the end of L1 when a model has no location and is not marked as conflicting, so a copy step
that loses a location fails in CI. The check sees only whether a location is present, not whether it is right. The
recommender (`_recommend/_metrics.py`) matches classes by their internal identity paths, passed beside the metadata and
never written, and describes their locations from the JSON Pointer tokens.

Messages name the same location, as `document#pointer` with the document URL redacted
(`_url_redaction.py:named_location`): the
`SchemaParseError` that `_validate_schema_object` raises for a schema value it cannot read, the unsatisfiable-schema errors
(`parser/_all_of_values.py:raise_unsatisfiable_schema` takes the schema whose `allOf` or `anyOf` leaves no value), the
warnings about schemas whose parts no value satisfies, an `enum` that lists no value, patterns no regular expression
joins and object maps one dict cannot express, the `Schema path:` warnings
of `--schema-version-mode strict`, and "A Parser can not resolve classes" (`location_of` of each model). A value that
is not a JSON object (a boolean schema, or a scalar where a schema belongs) takes the location of its holder from the
code that reads it there (`_validate_member`, `_parse_raw_at`). Where no location is known (a copy a custom parser
validates, a GraphQL model), a message keeps the parse path or reference it printed before.

## Runtime Dynamic Models

`generate_dynamic_models()` uses the normal `generate()` API to produce code, executes that code in temporary modules,
and returns real Pydantic v2 model classes. Multi-module output is topologically sorted by relative imports before
execution. The result is cached by schema and config hash when caching is enabled.

## Performance-Sensitive Paths

Recent work has focused on reducing work without changing the generation model:

- fast CLI paths avoid importing heavy modules
- `format.py` keeps format-related types in a lighter helper module
- local schema sources are reused during `$ref` resolution
- YAML unsupported-tag scanning is skipped when no unsupported tag marker is present
- JSON Schema constraint extraction avoids dumping whole schema objects when only selected constraint keys are needed
- simple field import collection avoids rendering a full type hint when `DataType` facts are sufficient

These optimizations keep the architecture stable: parsers still build the same graph, and renderers still produce the
same code, but hot paths do less incidental work.

## Keeping This Page Synchronized

Run this before release or whenever parser routes, output backends, config models, or formatter names change:

```bash
python scripts/build_architecture_docs.py
```

CI can validate the generated section without rewriting files:

```bash
python scripts/build_architecture_docs.py --check
```

The repository test suite includes this check through `tests/test_build_architecture_docs_script.py`, so pull requests
fail when the generated inventory is stale. The `generated-docs` tox environment also runs this script before
`build_llms_txt.py`, which keeps the architecture page and LLM documentation in the same release-time sync flow.
