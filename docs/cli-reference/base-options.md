# 📁 Base Options

## 📋 Options

| Option | Description |
|--------|-------------|
| [`--emit-model-metadata`](#emit-model-metadata) | Write a separate JSON map from the final generated models, m... |
| [`--encoding`](#encoding) | Specify character encoding for input and output files. |
| [`--external-ref-mapping`](#external-ref-mapping) | Map external `$ref` files to Python packages. |
| [`--http-backend`](#http-backend) | Select the HTTP client backend for remote schemas. |
| [`--ignore-ref-siblings-by-schema-version`](#ignore-ref-siblings-by-schema-version) | Read a `$ref` as its target alone where the schema version i... |
| [`--input`](#input) | Specify the input schema file path. |
| [`--input-file-type`](#input-file-type) | Specify the input file type for code generation. |
| [`--input-model`](#input-model) | Import a Python type or dict schema from a module or Python ... |
| [`--input-model-ref-strategy`](#input-model-ref-strategy) | Strategy for referenced types when using --input-model. |
| [`--keep-typed-input-model-root-python-types`](#keep-typed-input-model-root-python-types) | Write a dataclass or TypedDict root with the Python types of... |
| [`--output`](#output) | Specify the destination path for generated Python code. |
| [`--preset`](#preset) | Apply an immutable built-in option preset. |
| [`--read-dynamic-anchors-in-document-order`](#read-dynamic-anchors-in-document-order) | Resolve a `$dynamicRef` to the first `$dynamicAnchor` of its... |
| [`--read-escaped-ref-pointers`](#read-escaped-ref-pointers) | Read the escapes of a `$ref` JSON pointer as the characters ... |
| [`--read-ids-with-empty-fragment`](#read-ids-with-empty-fragment) | Read an `$id` that ends with an empty fragment as the docume... |
| [`--read-input-model-dataclass-fields-by-alias`](#read-input-model-dataclass-fields-by-alias) | Read the fields of a Pydantic dataclass by their aliases wit... |
| [`--read-input-models-by-identity`](#read-input-models-by-identity) | Tell the classes --input-model reaches apart by the class, n... |
| [`--read-one-member-combinators-as-their-member`](#read-one-member-combinators-as-their-member) | Read an allOf, anyOf or oneOf of one schema as that schema w... |
| [`--read-ref-siblings-in-closed-allof-members`](#read-ref-siblings-in-closed-allof-members) | Read every keyword beside a `$ref` that a closed allOf membe... |
| [`--read-refs-in-their-resources`](#read-refs-in-their-resources) | Read each `$ref` in the schema resource that encloses it, an... |
| [`--read-schema-version-per-document`](#read-schema-version-per-document) | Read each document by the schema version it declares. |
| [`--read-single-allof-refs-in-their-documents`](#read-single-allof-refs-in-their-documents) | Read the target of an allOf of one `$ref` in the document th... |
| [`--read-yaml-1-1-numbers-as-text`](#read-yaml-1-1-numbers-as-text) | Read the unquoted YAML values that only YAML 1.1 reads as nu... |
| [`--reuse-every-reached-input-model-type`](#reuse-every-reached-input-model-type) | Reach the types to reuse through every model kind and write ... |
| [`--schema-version`](#schema-version) | Schema version to use for parsing. |
| [`--schema-version-mode`](#schema-version-mode) | Schema version validation mode. |
| [`--url`](#url) | Fetch a schema from a URL with custom HTTP headers. |

---

## 🍳 Recipes

### Generate a local schema file

Pin the input type and destination when the source extension is ambiguous or generated output needs a stable path.

**Options:** [`--input`](#input), [`--input-file-type`](#input-file-type), [`--output`](#output)

### Fetch a protected remote schema

Use URL input together with HTTP request controls for schemas served behind headers or slower endpoints.

**Options:** [`--url`](#url), [`--http-headers`](general-options.md#http-headers), [`--http-timeout`](general-options.md#http-timeout)

---

## `--emit-model-metadata` {#emit-model-metadata}

Write a separate JSON map from the final generated models, modules, fields, and type hints to the JSON Pointer locations of their source schemas. Several models can share one location, such as read and write variants of one schema, so the module and class name identify a model.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input model_metadata.json --emit-model-metadata model-map.json --module-split-mode single --disable-timestamp # (1)!
    ```

    1. :material-arrow-left: `--emit-model-metadata` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Root title",
      "type": "object",
      "properties": {
        "method": {
          "const": "thread/started"
        },
        "payload": {
          "$ref": "#/$defs/MetadataPayload"
        }
      },
      "required": ["method", "payload"],
      "$defs": {
        "MetadataPayload": {
          "title": "Payload title",
          "type": "object",
          "properties": {
            "id": {
              "type": "integer"
            }
          },
          "required": ["id"]
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  model_metadata.json

    from __future__ import annotations

    from typing import Literal

    from pydantic import BaseModel

    from . import metadata_payload


    class RootTitle(BaseModel):
        method: Literal['thread/started']
        payload: metadata_payload.MetadataPayload
    ```

    <!-- fmt: on -->

    **Generated metadata (`model-map.json`):**

    <!-- fmt: off -->

    ```json
    {
      "version": 1,
      "models": [
        {
          "class_name": "RootTitle",
          "name": "RootTitle",
          "module": "root_title",
          "source_ref": "#",
          "source_path": [],
          "title": "Root title",
          "fields": [
            {
              "name": "method",
              "alias": "method",
              "original_name": "method",
              "type": "Literal['thread/started']",
              "required": true
            },
            {
              "name": "payload",
              "alias": "payload",
              "original_name": "payload",
              "type": "metadata_payload.MetadataPayload",
              "required": true
            }
          ]
        },
        {
          "class_name": "MetadataPayload",
          "name": "MetadataPayload",
          "module": "metadata_payload",
          "source_ref": "#/$defs/MetadataPayload",
          "source_path": [
            "$defs",
            "MetadataPayload"
          ],
          "title": "Payload title",
          "fields": [
            {
              "name": "id",
              "alias": "id",
              "original_name": "id",
              "type": "int",
              "required": true
            }
          ]
        }
      ]
    }
    ```

    <!-- fmt: on -->

---

## `--encoding` {#encoding}

Specify character encoding for input and output files.

The `--encoding` flag sets the character encoding used when reading
the schema file and writing the generated Python code. This is useful
for schemas containing non-ASCII characters (e.g., Japanese, Chinese).
Default is UTF-8, which is the standard encoding for JSON and most modern text files.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input encoding_test.json --encoding utf-8 # (1)!
    ```

    1. :material-arrow-left: `--encoding` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "日本語Model",
      "description": "モデルの説明文",
      "type": "object",
      "properties": {
        "名前": {
          "type": "string",
          "description": "ユーザー名"
        },
        "年齢": {
          "type": "integer"
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  encoding_test.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from pydantic import BaseModel, Field


    class 日本語Model(BaseModel):
        名前: str | None = Field(None, description='ユーザー名')
        年齢: int | None = None
    ```

    <!-- fmt: on -->

---

## `--external-ref-mapping` {#external-ref-mapping}

Map external `$ref` files to Python packages.

Use `--external-ref-mapping FILE_PATH=PYTHON_PACKAGE` to import referenced models from an existing package,
instead of generating duplicate classes from external schema files. An `allOf` of a mapped `$ref` and keywords that
add no field, such as `maxLength` or `description`, is typed by the import too; its other keywords are not kept, as
with a local `$ref`.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input api.yaml --input-file-type openapi --external-ref-mapping common.yaml=mypackage.shared.models # (1)!
    ```

    1. :material-arrow-left: `--external-ref-mapping` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```yaml
    openapi: "3.0.3"
    info:
      title: API
      version: "1.0.0"
    paths: {}
    components:
      schemas:
        UserResponse:
          type: object
          properties:
            user:
              $ref: "common.yaml#/components/schemas/User"
            request_id:
              type: string
          required:
            - user
            - request_id
        ErrorResponse:
          type: object
          properties:
            error:
              $ref: "common.yaml#/components/schemas/Error"
            timestamp:
              type: string
              format: date-time
          required:
            - error
            - timestamp
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  api.yaml
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from mypackage.shared.models import Error, User
    from pydantic import AwareDatetime, BaseModel


    class UserResponse(BaseModel):
        user: User
        request_id: str


    class ErrorResponse(BaseModel):
        error: Error
        timestamp: AwareDatetime
    ```

    <!-- fmt: on -->

---

## `--http-backend` {#http-backend}

Select the HTTP client backend for remote schemas.

`--http-backend auto` selects stable HTTPX when its client module is installed
and selects experimental HTTPX2 only when that module is absent. Explicit
`httpx` or `httpx2` selections require that exact backend. Explicit selections
and paired dependency errors do not fall back.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input pet_simple.json --http-backend auto # (1)!
    ```

    1. :material-arrow-left: `--http-backend` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Pet",
      "type": "object",
      "properties": {
        "id": {
          "type": "integer"
        },
        "name": {
          "type": "string"
        },
        "tag": {
          "type": "string"
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  http://localhost/schema.json

    from __future__ import annotations

    from pydantic import BaseModel


    class Pet(BaseModel):
        id: int | None = None
        name: str | None = None
        tag: str | None = None
    ```

    <!-- fmt: on -->

---

## `--ignore-ref-siblings-by-schema-version` {#ignore-ref-siblings-by-schema-version}

Read a `$ref` as its target alone where the schema version ignores the keywords beside it.

JSON Schema draft 4, 6 and 7, OpenAPI 3.0 and AsyncAPI 2 ignore every keyword beside a `$ref`. Without the option
those keywords overlay the referenced schema: a sibling `format: binary` types the field `bytes`, a sibling
`maxLength` constrains it, and a sibling `uniqueItems` makes it a set under `--use-unique-items-as-set`. With
`--ignore-ref-siblings-by-schema-version` the field is typed by the referenced schema alone, and annotations beside
the `$ref`, such as `description` or `default`, are left out too. Versions that apply the keywords beside a `$ref`
(2019-09 and later, OpenAPI 3.1 and later, AsyncAPI 3) read them as before. The version is the one
`--read-schema-version-per-document` reads, else that of the document being parsed. A schema converted from Avro,
XML Schema or Protocol Buffers, also as an AsyncAPI payload, keeps the keywords its converter writes beside a `$ref`,
such as the default of a field typed by a named type.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input ref_siblings_ignored_oas30.yaml --ignore-ref-siblings-by-schema-version # (1)!
    ```

    1. :material-arrow-left: `--ignore-ref-siblings-by-schema-version` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```yaml
    openapi: 3.0.3
    info:
      title: Keywords beside a Reference Object
      version: '1'
    paths: {}
    components:
      schemas:
        Text:
          type: string
        Holder:
          type: object
          properties:
            data:
              $ref: '#/components/schemas/Text'
              format: binary
            note:
              $ref: '#/components/schemas/Text'
              description: A note
              maxLength: 3
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  ref_siblings_ignored_oas30.yaml

        from __future__ import annotations

        from pydantic import BaseModel, RootModel


        class Text(RootModel[str]):
            root: str


        class Holder(BaseModel):
            data: Text | None = None
            note: Text | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  ref_siblings_ignored_oas30.yaml

        from __future__ import annotations

        from pydantic import BaseModel, Field, RootModel, constr


        class Text(RootModel[str]):
            root: str


        class Holder(BaseModel):
            data: bytes | None = None
            note: constr(max_length=3) | None = Field(None, description='A note')
        ```

        <!-- fmt: on -->

---

## `--input` {#input}

Specify the input schema file path.

The `--input` flag specifies the path to the schema file (JSON Schema,
OpenAPI, GraphQL, etc.). Multiple input files can be specified to merge
schemas. Required unless using `--url` to fetch schema from a URL.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input pet_simple.json --output output.py # (1)!
    ```

    1. :material-arrow-left: `--input` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Pet",
      "type": "object",
      "properties": {
        "id": {
          "type": "integer"
        },
        "name": {
          "type": "string"
        },
        "tag": {
          "type": "string"
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  pet_simple.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from pydantic import BaseModel


    class Pet(BaseModel):
        id: int | None = None
        name: str | None = None
        tag: str | None = None
    ```

    <!-- fmt: on -->

---

## `--input-file-type` {#input-file-type}

Specify the input file type for code generation.

The `--input-file-type` flag explicitly sets the input format.

**Important distinction:**

- Use `jsonschema`, `openapi`, `asyncapi`, `graphql`, `mcp-tools`, `xmlschema`,
  `protobuf`, or `avro` for **schema definition files**
- Use `json`, `yaml`, or `csv` for **raw sample data** to automatically infer a schema

For example, if you have a JSON Schema written in YAML format, use `--input-file-type jsonschema`,
not `--input-file-type yaml`. The `yaml` type treats the file as raw data and infers a schema from it.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input pet.json --input-file-type json # (1)!
    ```

    1. :material-arrow-left: `--input-file-type` - the option documented here

??? example "Examples"

    === "JSON"

        **Input Schema:**

        ```json
        {
          "Pet": {
            "name": "dog",
            "age": 2
          }
        }
        ```

        **Output:**

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  pet.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel, Field


        class Pet(BaseModel):
            name: str
            age: int


        class Model(BaseModel):
            Pet_1: Pet = Field(..., alias='Pet')
        ```

        <!-- fmt: on -->

    === "YAML"

        **Input Schema:**

        ```yaml
        Pet:
          name: cat
          age: 3
        ```

        **Output:**

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  pet.yaml
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel, Field


        class Pet(BaseModel):
            name: str
            age: int


        class Model(BaseModel):
            Pet_1: Pet = Field(..., alias='Pet')
        ```

        <!-- fmt: on -->

---

## `--input-model` {#input-model}

Import a Python type or dict schema from a module or Python file.

Use the format `module:Object` or `path/to/file.py:Object` to specify the type.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input schema.json --input-model mymodule:MyModel # (1)!
    ```

    1. :material-arrow-left: `--input-model` - the option documented here

<!-- BEGIN AUTO-GENERATED DOC EXAMPLE: cli-reference.base-options.input-model.example -->
??? example "Examples"

    **Command:**
    <!-- fmt: off -->

    ```bash
    datamodel-codegen \
      --input-model tests.data.python.input_model.typeddict_models:User \
      --output model.py
    ```

    <!-- fmt: on -->

    **Input Model (`tests/data/python/input_model/typeddict_models.py`):**
    <!-- fmt: off -->

    ```python
    """TypedDict models for --input-model tests."""

    from typing_extensions import TypedDict


    class User(TypedDict):
        """User TypedDict with basic fields."""

        name: str
        age: int
    ```

    <!-- fmt: on -->

    **Output:**
    <!-- fmt: off -->

    ```python
    from __future__ import annotations

    from pydantic import BaseModel, Field


    class User(BaseModel):
        name: str = Field(..., title='Name')
        age: int = Field(..., title='Age')
    ```

    <!-- fmt: on -->
<!-- END AUTO-GENERATED DOC EXAMPLE: cli-reference.base-options.input-model.example -->

---

## `--input-model-ref-strategy` {#input-model-ref-strategy}

Strategy for referenced types when using --input-model.

The `--input-model-ref-strategy` option determines whether to regenerate or import
referenced types. Use `regenerate-all` (default) to regenerate all types,
`reuse-foreign` to import types from different families (like enums when generating
dataclasses) while regenerating same-family types, or `reuse-all` to import all
referenced types directly.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input schema.json --input-model-ref-strategy reuse-foreign # (1)!
    ```

    1. :material-arrow-left: `--input-model-ref-strategy` - the option documented here

??? example "Examples"

    **Output:**

---

## `--keep-typed-input-model-root-python-types` {#keep-typed-input-model-root-python-types}

Write a dataclass or TypedDict root with the Python types of a Pydantic model root.

`--input-model` writes a Pydantic model with the Python types JSON Schema cannot spell: a `Callable` branch of a union
and a `type[X]` field keep their types. Outside the reuse path, a dataclass or TypedDict root takes the JSON Schema
Pydantic's standard generator writes for it instead, which drops the `Callable` branch (`retries: int`) and writes
`type[int]` as `Any`.
With this option such a root is written as a Pydantic model root is, so the output keeps both.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input schema.json --input-model mymodule:Settings --keep-typed-input-model-root-python-types # (1)!
    ```

    1. :material-arrow-left: `--keep-typed-input-model-root-python-types` - the option documented here

??? example "Examples"

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  <stdin>

        from __future__ import annotations

        from collections.abc import Callable
        from typing import Type

        from pydantic import BaseModel, Field


        class Settings(BaseModel):
            retries: int | Callable = Field(..., title='Retries')
            kind: Type[int] = Field(..., title='Kind')
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  <stdin>

        from __future__ import annotations

        from typing import Any

        from pydantic import BaseModel, Field


        class Settings(BaseModel):
            retries: int = Field(..., title='Retries')
            kind: Any = Field(..., title='Kind')
        ```

        <!-- fmt: on -->

---

## `--output` {#output}

Specify the destination path for generated Python code.

The `--output` flag specifies where to write the generated Python code.
It can be either a file path (single-file output) or a directory path
(multi-file output for modular schemas). If omitted, the generated code
is written to stdout.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input pet_simple.json --output output.py # (1)!
    ```

    1. :material-arrow-left: `--output` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Pet",
      "type": "object",
      "properties": {
        "id": {
          "type": "integer"
        },
        "name": {
          "type": "string"
        },
        "tag": {
          "type": "string"
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  pet_simple.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from pydantic import BaseModel


    class Pet(BaseModel):
        id: int | None = None
        name: str | None = None
        tag: str | None = None
    ```

    <!-- fmt: on -->

---

## `--preset` {#preset}

Apply an immutable built-in option preset.

The `standard-py312-20260619` preset enables the recommended modern Python output style for
new projects. The preset name pins generated Python syntax and backports.

**Related:** [`--target-python-version`](model-customization.md#target-python-version)

**See also:** [pyproject.toml Configuration](../pyproject_toml.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input person.json --preset standard-py312-20260619 # (1)!
    ```

    1. :material-arrow-left: `--preset` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Person",
      "type": "object",
      "properties": {
        "firstName": {
          "type": "string",
          "description": "The person's first name."
        },
        "lastName": {
          "type": ["string", "null"],
          "description": "The person's last name."
        },
        "age": {
          "description": "Age in years which must be equal to or greater than zero.",
          "type": "integer",
          "minimum": 0
        },
        "friends": {
          "type": "array"
        },
        "comment": {
          "type": "null"
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  person.json

    from __future__ import annotations

    from typing import Annotated, Any

    from pydantic import BaseModel, ConfigDict, Field


    class Person(BaseModel):
        model_config = ConfigDict(
            populate_by_name=True,
        )
        first_name: Annotated[
            str | None, Field(alias='firstName', description="The person's first name.")
        ] = None
        last_name: Annotated[
            str | None, Field(alias='lastName', description="The person's last name.")
        ] = None
        age: Annotated[
            int | None,
            Field(
                description='Age in years which must be equal to or greater than zero.',
                ge=0,
            ),
        ] = None
        friends: list[Any] | None = None
        comment: Annotated[None, Field(None)] = None
    ```

    <!-- fmt: on -->

---

## `--read-dynamic-anchors-in-document-order` {#read-dynamic-anchors-in-document-order}

Resolve a `$dynamicRef` to the first `$dynamicAnchor` of its name in document order.

A plain-name `$dynamicRef` that its dynamic scope does not bind names a `$dynamicAnchor` of its name in its document.
Without this option that is the first one the parse has met, so the answer depends on the order of the schemas: with
`Holder` written before the components `First` and `Second` that both declare `$dynamicAnchor: T`, `#T` resolves to
`Second`, written after them to `First`. With it the document as loaded decides: the first declaration in document
order. A `$ref` or `$dynamicRef` to a plain name several schemas of a document declare, which JSON Schema leaves
undefined and which warns either way, names the first declaration too, where it names the last without the option.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input dynamic_ref_anchor_parse_order.yaml --read-dynamic-anchors-in-document-order # (1)!
    ```

    1. :material-arrow-left: `--read-dynamic-anchors-in-document-order` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```yaml
    openapi: 3.1.0
    info:
      title: dynamic anchor parse order
      version: "1"
    paths: {}
    components:
      schemas:
        Holder:
          type: object
          properties:
            item:
              $dynamicRef: "#T"
        First:
          $dynamicAnchor: T
          type: object
          properties:
            first:
              type: integer
        Second:
          $dynamicAnchor: T
          type: object
          properties:
            second:
              type: string
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  dynamic_ref_anchor_parse_order.yaml

        from __future__ import annotations

        from pydantic import BaseModel


        class First(BaseModel):
            first: int | None = None


        class Second(BaseModel):
            second: str | None = None


        class Holder(BaseModel):
            item: First | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  dynamic_ref_anchor_parse_order.yaml

        from __future__ import annotations

        from pydantic import BaseModel


        class First(BaseModel):
            first: int | None = None


        class Second(BaseModel):
            second: str | None = None


        class Holder(BaseModel):
            item: Second | None = None
        ```

        <!-- fmt: on -->

---

## `--read-escaped-ref-pointers` {#read-escaped-ref-pointers}

Read the escapes of a `$ref` JSON pointer as the characters they encode.

A pointer writes `/` in a name as `~1`, `~` as `~0`, and, in a URI fragment, any other character percent-encoded
(`%20` for a space). Without this option a reference keeps the escaped text as the key of its target, so the definition
it names, keyed by its name, gets a copy named after the escaped text (`Line20Item` beside `LineItem`, `Tax1rate`
beside `TaxRate`), which the field takes. With it every spelling of a pointer names the one model of its target, keyed
as the `api` scope keys it; a model a reference adds is named after the decoded name, and a `--model-name-map` key that
names a path matches it in any spelling, in the `api` scope too, where the first of the keys that spell one path renames
it. A `/` written unescaped inside a name is a separator then, as JSON Pointer reads it, also after a `~1`, so such a
pointer warns as a dangling reference, unless the name holds `://`, which is still read whole.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input escaped_ref_pointers.json --read-escaped-ref-pointers # (1)!
    ```

    1. :material-arrow-left: `--read-escaped-ref-pointers` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Order",
      "type": "object",
      "properties": {
        "spaced": {"$ref": "#/$defs/Line%20Item"},
        "slashed": {"$ref": "#/$defs/tax~1rate"},
        "tilded": {"$ref": "#/$defs/note~0text"},
        "percent": {"$ref": "#/$defs/50%25"},
        "raw": {"$ref": "#/$defs/Line Item"},
        "items": {"type": "array", "items": {"$ref": "#/$defs/Line%20Item"}}
      },
      "$defs": {
        "Line Item": {"type": "object", "properties": {"sku": {"type": "string"}}, "required": ["sku"]},
        "tax/rate": {"type": "object", "properties": {"rate": {"type": "number"}}},
        "note~text": {"type": "object", "properties": {"body": {"type": "string"}}},
        "50%": {"type": "object", "properties": {"share": {"type": "integer"}}}
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  escaped_ref_pointers.json

        from __future__ import annotations

        from pydantic import BaseModel


        class LineItem(BaseModel):
            sku: str


        class TaxRate(BaseModel):
            rate: float | None = None


        class NoteText(BaseModel):
            body: str | None = None


        class Field50(BaseModel):
            share: int | None = None


        class Order(BaseModel):
            spaced: LineItem | None = None
            slashed: TaxRate | None = None
            tilded: NoteText | None = None
            percent: Field50 | None = None
            raw: LineItem | None = None
            items: list[LineItem] | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  escaped_ref_pointers.json

        from __future__ import annotations

        from pydantic import BaseModel


        class LineItem(BaseModel):
            sku: str


        class TaxRate(BaseModel):
            rate: float | None = None


        class NoteText(BaseModel):
            body: str | None = None


        class Field50(BaseModel):
            share: int | None = None


        class Field5025(BaseModel):
            share: int | None = None


        class Line20Item(BaseModel):
            sku: str


        class Note0text(BaseModel):
            body: str | None = None


        class Tax1rate(BaseModel):
            rate: float | None = None


        class Order(BaseModel):
            spaced: Line20Item | None = None
            slashed: Tax1rate | None = None
            tilded: Note0text | None = None
            percent: Field5025 | None = None
            raw: LineItem | None = None
            items: list[Line20Item] | None = None
        ```

        <!-- fmt: on -->

---

## `--read-ids-with-empty-fragment` {#read-ids-with-empty-fragment}

Read an `$id` that ends with an empty fragment as the document that declares it.

JSON Schema draft 7 allows the root `$id` to be written with or without an empty fragment
(`https://example.com/item.json#` or `https://example.com/item.json`); both name the same resource. Without this
option the generator records the `$id` as written, so a `$ref` to it in the same document
(`https://example.com/item.json#`, or a pointer after it) loads the document at that URL from the network: the run
fails where the server returns a copy the generator refuses, where nothing can be fetched, and where the output is
one file and the fetched copy is a second module; with an output directory the fetched copy is written as a second
module, as in 0.96.0. Such a run warns before it loads the document and names this option. With
`--read-ids-with-empty-fragment` the `$id` is read as the URI without the empty fragment, so the reference resolves
inside the document and nothing is fetched.

**Related:** [`--allow-remote-refs`](general-options.md#allow-remote-refs)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input ninjs_1_0.json --read-ids-with-empty-fragment # (1)!
    ```

    1. :material-arrow-left: `--read-ids-with-empty-fragment` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "$id": "http://www.iptc.org/std/ninjs/ninjs-schema_1.0.json#",
      "title": "NewsItem",
      "type": "object",
      "properties": {
        "uri": {"type": "string"},
        "associations": {
          "type": "object",
          "additionalProperties": {"$ref": "http://www.iptc.org/std/ninjs/ninjs-schema_1.0.json#"}
        }
      },
      "required": ["uri"]
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  ninjs_1_0.json

    from __future__ import annotations

    from pydantic import BaseModel


    class NewsItem(BaseModel):
        uri: str
        associations: dict[str, NewsItem] | None = None


    NewsItem.model_rebuild()
    ```

    <!-- fmt: on -->

---

## `--read-input-model-dataclass-fields-by-alias` {#read-input-model-dataclass-fields-by-alias}

Read the fields of a Pydantic dataclass by their aliases with --input-model.

`--input-model` gives each field the Python type of its model, such as `deque[int]`, where JSON Schema cannot spell
it. A Pydantic dataclass is read by its annotations, keyed by field name, so a field with an alias takes the type its
JSON Schema spells (`list[int]`) instead. With this option the fields of a Pydantic dataclass are read with their
aliases, as those of a model, so an aliased field keeps its Python type like one without.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input schema.json --input-model mymodule:Outer --read-input-model-dataclass-fields-by-alias # (1)!
    ```

    1. :material-arrow-left: `--read-input-model-dataclass-fields-by-alias` - the option documented here

??? example "Examples"

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  <stdin>
        #   timestamp: 1985-10-26T08:21:00+00:00

        from __future__ import annotations

        from collections import deque

        from pydantic import BaseModel, Field


        class Inner(BaseModel):
            myItems: deque[int] | None = Field(None, title='Myitems')
            other_items: deque[int] | None = Field(None, title='Other Items')


        class Outer(BaseModel):
            inner: Inner
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  <stdin>
        #   timestamp: 1985-10-26T08:21:00+00:00

        from __future__ import annotations

        from collections import deque

        from pydantic import BaseModel, Field


        class Inner(BaseModel):
            myItems: list[int] | None = Field(None, title='Myitems')
            other_items: deque[int] | None = Field(None, title='Other Items')


        class Outer(BaseModel):
            inner: Inner
        ```

        <!-- fmt: on -->

---

## `--read-input-models-by-identity` {#read-input-models-by-identity}

Tell the classes --input-model reaches apart by the class, not by its name.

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
on.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input schema.json --input-model v2:Order --read-input-models-by-identity # (1)!
    ```

    1. :material-arrow-left: `--read-input-models-by-identity` - the option documented here

??? example "Examples"

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  <stdin>

        from __future__ import annotations

        from enum import Enum

        from pydantic import BaseModel, Field


        class Customer(BaseModel):
            name: str = Field(..., title='Name')
            country: str | None = Field(None, title='Country')


        class Status(Enum):
            open = 'open'
            refunded = 'refunded'


        class Customer2(BaseModel):
            name: str = Field(..., title='Name')


        class Status2(Enum):
            open = 'open'


        class Order2(BaseModel):
            id: int = Field(..., title='Id')
            customer: Customer2
            status: Status2


        class Order(Order2):
            customer: Customer
            status: Status
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  <stdin>

        from __future__ import annotations

        from enum import Enum

        from pydantic import BaseModel, Field


        class Customer(BaseModel):
            name: str = Field(..., title='Name')


        class Status(Enum):
            open = 'open'


        class Order(BaseModel):
            id: int = Field(..., title='Id')
            customer: Customer
            status: Status


        class OrderModel(Order):
            pass
        ```

        <!-- fmt: on -->

---

## `--read-one-member-combinators-as-their-member` {#read-one-member-combinators-as-their-member}

Read an allOf, anyOf or oneOf of one schema as that schema with the keywords beside it.

A schema often wraps one schema in a combinator to put a description, a default or a bound beside it
(`anyOf: [{$ref: Rating}]`, `allOf: [{type: array, ...}]`). Earlier releases kept a union, model or wrapper of its own
for such a site, which could leave keywords out: the bounds of the referenced type under `--field-constraints` and
`--collapse-root-models`, the item constraints of a wrapped array, a bound beside the combinator, or a `type` beside
an allOf of `true`. With this option the site is typed as the schema written in its place. A member that is a `$ref`
to a model (an allOf of it is a subclass), a `$ref` with value keywords beside it, a `$dynamicRef` and a `$ref` beside
`nullable` only keep their form.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input one_member_combinators.json --field-constraints --collapse-root-models --read-one-member-combinators-as-their-member # (1)!
    ```

    1. :material-arrow-left: `--read-one-member-combinators-as-their-member` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Model",
      "type": "object",
      "properties": {
        "plain": {"$ref": "#/$defs/Rating"},
        "anyRef": {"anyOf": [{"$ref": "#/$defs/Rating"}], "description": "a rating"},
        "oneRef": {"oneOf": [{"$ref": "#/$defs/Rating"}]},
        "allRef": {"allOf": [{"$ref": "#/$defs/Rating"}], "description": "a rating"},
        "refMax": {"$ref": "#/$defs/Rating", "maximum": 3},
        "anyRefMax": {"anyOf": [{"$ref": "#/$defs/Rating"}], "maximum": 3},
        "loneMax": {"allOf": [true, {"type": "integer", "minimum": 2, "maximum": 4}], "maximum": 3},
        "arrDirect": {"type": "array", "items": {"type": "string", "maxLength": 3}},
        "allArr": {"allOf": [{"type": "array", "items": {"type": "string", "maxLength": 3}}]},
        "strDirect": {"type": "string", "maxLength": 3},
        "trueType": {"type": "string", "maxLength": 3, "allOf": [{"$ref": "#/$defs/Anything"}]},
        "sub": {"$ref": "#/$defs/Sub"},
        "refEnum": {"allOf": [{"$ref": "#/$defs/Choice", "enum": ["a"]}]},
        "sameEnum": {"allOf": [{"$ref": "#/$defs/Choice"}], "enum": ["a", "b"], "description": "the same choice"},
        "subsetEnum": {"allOf": [{"$ref": "#/$defs/Choice"}], "enum": ["a"]},
        "trueOnly": {"allOf": [true], "type": "string", "maxLength": 3},
        "metaOnly": {"oneOf": [{"description": "an inner note"}], "type": "integer", "maximum": 3, "description": "a bounded integer"},
        "node": {"anyOf": [{"$dynamicRef": "#node"}], "description": "a node"},
        "dated": {"anyOf": [{"$ref": "#/$defs/Date"}], "description": "a date"},
        "datedMax": {"allOf": [{"$ref": "#/$defs/Date"}], "maxLength": 12}
      },
      "$defs": {
        "Rating": {"type": "integer", "minimum": 2, "maximum": 4},
        "Anything": true,
        "Obj": {"type": "object", "properties": {"a": {"type": "string"}}},
        "Sub": {"allOf": [{"$ref": "#/$defs/Obj"}], "description": "a subclass of Obj"},
        "Choice": {"type": "string", "enum": ["a", "b"]},
        "Node": {"$dynamicAnchor": "node", "type": "object", "properties": {"v": {"type": "integer"}}},
        "Capped": {"anyOf": [{"$ref": "#/$defs/Rating"}], "maximum": 3},
        "Date": {"x-python-import": {"module": "datetime", "name": "date"}}
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  one_member_combinators.json

        from __future__ import annotations

        from datetime import date
        from enum import Enum
        from typing import Any

        from pydantic import BaseModel, Field, RootModel


        class ArrDirectItem(RootModel[str]):
            root: str = Field(..., max_length=3)


        class AllArrItem(RootModel[str]):
            root: str = Field(..., max_length=3)


        class SubsetEnum(Enum):
            a = 'a'


        class Anything(RootModel[Any]):
            root: Any


        class Obj(BaseModel):
            a: str | None = None


        class Sub(Obj):
            pass


        class Choice(Enum):
            a = 'a'
            b = 'b'


        class Node(BaseModel):
            v: int | None = None


        class Capped(RootModel[int]):
            root: int = Field(..., ge=2, le=3)


        class Model(BaseModel):
            plain: int | None = Field(None, ge=2, le=4)
            anyRef: int | None = Field(None, description='a rating', ge=2, le=4)
            oneRef: int | None = Field(None, ge=2, le=4)
            allRef: int | None = Field(None, description='a rating', ge=2, le=4)
            refMax: int | None = Field(None, ge=2, le=3)
            anyRefMax: int | None = Field(None, ge=2, le=3)
            loneMax: int | None = Field(None, ge=2, le=3)
            arrDirect: list[ArrDirectItem] | None = None
            allArr: list[AllArrItem] | None = None
            strDirect: str | None = Field(None, max_length=3)
            trueType: str | None = Field(None, max_length=3)
            sub: Sub | None = None
            refEnum: Choice | None = None
            sameEnum: Choice | None = Field(None, description='the same choice')
            subsetEnum: SubsetEnum | None = None
            trueOnly: str | None = Field(None, max_length=3)
            metaOnly: int | None = Field(None, description='a bounded integer', le=3)
            node: Node | None = Field(None, description='a node')
            dated: date | None = Field(None, description='a date')
            datedMax: date | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  one_member_combinators.json

        from __future__ import annotations

        from datetime import date
        from enum import Enum
        from typing import Any

        from pydantic import BaseModel, Field, RootModel


        class ArrDirectItem(RootModel[str]):
            root: str = Field(..., max_length=3)


        class Obj(BaseModel):
            a: str | None = None


        class Sub(Obj):
            pass


        class Choice(Enum):
            a = 'a'
            b = 'b'


        class Node(BaseModel):
            v: int | None = None


        class Capped(RootModel[int]):
            root: int = Field(..., ge=2, le=3)


        class Model(BaseModel):
            plain: int | None = Field(None, ge=2, le=4)
            anyRef: int | None = Field(None, description='a rating')
            oneRef: int | None = None
            allRef: int | None = Field(None, description='a rating', ge=2, le=4)
            refMax: int | None = Field(None, ge=2, le=3)
            anyRefMax: int | None = None
            loneMax: int | None = None
            arrDirect: list[ArrDirectItem] | None = None
            allArr: list[str] | None = None
            strDirect: str | None = Field(None, max_length=3)
            trueType: Any | None = None
            sub: Sub | None = None
            refEnum: Choice | None = None
            sameEnum: Choice | None = Field(None, description='the same choice')
            subsetEnum: Choice | None = None
            trueOnly: str | None = Field(None, max_length=3)
            metaOnly: int | None = Field(None, description='a bounded integer')
            node: Node | None = Field(None, description='a node')
            dated: date | None = Field(None, description='a date')
            datedMax: date | None = None
        ```

        <!-- fmt: on -->

---

## `--read-ref-siblings-in-closed-allof-members` {#read-ref-siblings-in-closed-allof-members}

Read every keyword beside a `$ref` that a closed allOf member evaluates.

An allOf member with `unevaluatedProperties: false` closes the model where the schemas it evaluates name every
property they evaluate. Without this option the keywords beside an allOf `$ref` of those schemas are read only where
that `$ref` member holds an applicator (`allOf`, `anyOf`, `oneOf`, `if`), `patternProperties`, `additionalProperties`
or `unevaluatedProperties`, as in 0.97.0: a `dependentSchemas` beside the `$ref`, which evaluates `owner` once `status`
is present, is not read, so the model forbids extra keys and rejects `{"status": "x", "owner": "y"}`, which the schema
accepts. With it they are read as the schema validators read them, wherever the schema version applies the keywords
beside a `$ref`, so the member does not close the model and the payload validates.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input allof_unevaluated_closed_member_ref_siblings.json --read-ref-siblings-in-closed-allof-members # (1)!
    ```

    1. :material-arrow-left: `--read-ref-siblings-in-closed-allof-members` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Filters",
      "type": "object",
      "$defs": {
        "Base": {
          "type": "object",
          "properties": {
            "status": {
              "type": "string"
            }
          }
        }
      },
      "properties": {
        "status": {
          "type": "string"
        }
      },
      "allOf": [
        {
          "unevaluatedProperties": false,
          "allOf": [
            {
              "$ref": "#/$defs/Base",
              "dependentSchemas": {
                "status": {
                  "properties": {
                    "owner": {
                      "type": "string"
                    }
                  }
                }
              }
            }
          ]
        }
      ]
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  allof_unevaluated_closed_member_ref_siblings.json

        from __future__ import annotations

        from pydantic import BaseModel


        class Base(BaseModel):
            status: str | None = None


        class Filters(Base):
            status: str | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  allof_unevaluated_closed_member_ref_siblings.json

        from __future__ import annotations

        from pydantic import BaseModel, ConfigDict


        class Base(BaseModel):
            status: str | None = None


        class Filters(Base):
            model_config = ConfigDict(
                extra='forbid',
            )
            status: str | None = None
        ```

        <!-- fmt: on -->

---

## `--read-refs-in-their-resources` {#read-refs-in-their-resources}

Read each `$ref` in the schema resource that encloses it, and every `$id`, `$anchor` and
`$dynamicAnchor` wherever a document holds schemas.

A `$defs` member with its own `$id` is a schema resource: a pointer written inside it, such as `#/$defs/Code`, names
that resource's `$defs`. Without this option a `$defs` member that holds definitions but no schema keywords is read
for its entries alone, so its `$id` declares nothing and the pointer names the root's `Code`; the field then accepts
the root's values instead of the resource's. The option also reads a schema an OpenAPI operation, webhook or component
holds inline as a resource of its own, names the schema a plain-name anchor of another document declares (a
`$dynamicAnchor`, an anchor in a version namespace, a draft-07 `$id: "#name"`, an OpenAPI component's `$anchor`), and
never fetches a URL a document of the run declares; without it those give `Any` models or a request, as in 0.100.0.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input embedded_resource_definitions.json --read-refs-in-their-resources # (1)!
    ```

    1. :material-arrow-left: `--read-refs-in-their-resources` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Main",
      "type": "object",
      "properties": {
        "status": {"$ref": "https://example.com/wrap.json#/$defs/Status"},
        "nested": {"$ref": "#/$defs/Wrap/$defs/Status"},
        "alias": {"$ref": "https://example.com/wrap.json#/$defs/Alias"}
      },
      "$defs": {
        "Code": {"type": "string", "enum": ["x", "y"]},
        "Wrap": {
          "$id": "https://example.com/wrap.json",
          "$defs": {
            "Status": {"type": "object", "properties": {"code": {"$ref": "#/$defs/Code"}}},
            "Alias": {"allOf": [{"$ref": "#/$defs/Code"}]},
            "Code": {"type": "string", "enum": ["a", "b"]}
          }
        }
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  embedded_resource_definitions.json

        from __future__ import annotations

        from enum import Enum

        from pydantic import BaseModel, RootModel


        class Code(Enum):
            x = 'x'
            y = 'y'


        class CodeModel(Enum):
            a = 'a'
            b = 'b'


        class Status(BaseModel):
            code: CodeModel | None = None


        class Alias(RootModel[CodeModel]):
            root: CodeModel


        class Main(BaseModel):
            status: Status | None = None
            nested: Status | None = None
            alias: Alias | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  embedded_resource_definitions.json

        from __future__ import annotations

        from enum import Enum

        from pydantic import BaseModel, RootModel


        class Code(Enum):
            x = 'x'
            y = 'y'


        class Alias(RootModel[Code]):
            root: Code


        class Code1(Enum):
            a = 'a'
            b = 'b'


        class Status(BaseModel):
            code: Code | None = None


        class Main(BaseModel):
            status: Status | None = None
            nested: Status | None = None
            alias: Alias | None = None
        ```

        <!-- fmt: on -->

---

## `--read-schema-version-per-document` {#read-schema-version-per-document}

Read each document by the schema version it declares.

Without the option the schema version of the document parsed first decides, for every document of a run, whether the
keywords beside a `$ref` apply and which features of its version are read (`const`, `prefixItems`, `$id`, `$defs`).
With `--read-schema-version-per-document` each document is read by the version its `$schema`, `openapi` or `asyncapi`
field declares; a referenced document that declares none takes the version of the document whose reference loads it,
and an input document that declares none is read as it is on its own. Here the draft-07 document ignores the `maximum`
beside its allOf `$ref`, as draft 7 says, and the 2020-12 root keeps it. An OpenAPI 3.1 document reads the keywords
beside a `$ref` as JSON Schema 2020-12 does, and the property-count rule of `--generate-schema-validators` leaves out a
`minProperties` beside an allOf `$ref` of a draft-07 document. An explicit `--schema-version` reads every document by
that version, with or without the option, except that without it the schema validators of
`--generate-schema-validators` read an OpenAPI or AsyncAPI document as draft 7.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input root.json --read-schema-version-per-document # (1)!
    ```

    1. :material-arrow-left: `--read-schema-version-per-document` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Root",
      "type": "object",
      "properties": {
        "legacy": {
          "$ref": "legacy_draft07.json#/definitions/Score"
        },
        "score": {
          "$ref": "#/$defs/Score"
        }
      },
      "$defs": {
        "Positive": {
          "type": "integer",
          "minimum": 1
        },
        "Score": {
          "allOf": [
            {
              "$ref": "#/$defs/Positive",
              "maximum": 10
            }
          ]
        }
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  root.json

        from __future__ import annotations

        from pydantic import BaseModel, RootModel, conint


        class Positive(RootModel[conint(ge=1)]):
            root: conint(ge=1)


        class Score(RootModel[conint(ge=1, le=10)]):
            root: conint(ge=1, le=10)


        class ScoreModel(RootModel[Positive]):
            root: Positive


        class Root(BaseModel):
            legacy: ScoreModel | None = None
            score: Score | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  root.json

        from __future__ import annotations

        from pydantic import BaseModel, RootModel, conint


        class Score(RootModel[conint(ge=1, le=10)]):
            root: conint(ge=1, le=10)


        class Positive(RootModel[conint(ge=1)]):
            root: conint(ge=1)


        class Root(BaseModel):
            legacy: Score | None = None
            score: Score | None = None
        ```

        <!-- fmt: on -->

---

## `--read-single-allof-refs-in-their-documents` {#read-single-allof-refs-in-their-documents}

Read the target of an allOf of one `$ref` in the document that holds the schema.

A schema whose `allOf` is one local `$ref` alone (`Status: {allOf: [{$ref: "#/definitions/Code"}]}`) is typed by
its target: a root model over the referenced enum (`Status(RootModel[Code])`), a root model over a `true` target, or
refused when the target is `false`. Without this option the target is read at the same pointer of the input
document, not of the document that holds the schema, and a plain-name anchor such as `#code` is read as a pointer
that names nothing. In a file the input refers to, such a schema is then written as a copy of the enum
(`class Status(Enum)`), or as a root model when the input document happens to hold an enum at that pointer, and a
`false` there refuses the valid file; an anchor reference gives a copy of the enum in one file too, as in 0.96.0.
With `--read-single-allof-refs-in-their-documents` the target is read as every other `$ref` is read, so the schema
takes the form the same schemas take in one file. The copy and the root model accept the same values; the option
changes the classes written, and a referenced `true` target that was written as an empty model now accepts every
value, as the schema does.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input main.json --read-single-allof-refs-in-their-documents # (1)!
    ```

    1. :material-arrow-left: `--read-single-allof-refs-in-their-documents` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Main",
      "type": "object",
      "properties": {
        "status": {"$ref": "other.json#/definitions/Status"}
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  main.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from enum import Enum

        from pydantic import BaseModel, RootModel


        class Code(Enum):
            a = 'a'
            b = 'b'


        class Status(RootModel[Code]):
            root: Code


        class Main(BaseModel):
            status: Status | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  main.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from enum import Enum

        from pydantic import BaseModel


        class Code(Enum):
            a = 'a'
            b = 'b'


        class Status(Enum):
            a = 'a'
            b = 'b'


        class Main(BaseModel):
            status: Status | None = None
        ```

        <!-- fmt: on -->

---

## `--read-yaml-1-1-numbers-as-text` {#read-yaml-1-1-numbers-as-text}

Read the unquoted YAML values that only YAML 1.1 reads as numbers as their text.

PyYAML reads YAML 1.1, where an unquoted value of digits joined by `_` (`18_24`, `1_000`) or by `:` in base 60
(`16:9` is 969, `00:00:00.00` is 0.0) is a number. OpenAPI names YAML 1.2, which reads such a value as a string, as the
optional `ryaml` reader does. With this option they are their text everywhere: in `enum`, `default`, `const`,
`examples`, extensions and YAML data input, so an enum of aspect ratios keeps the values `'16:9'` and `'4:3'`.

Without it they are the numbers YAML 1.1 reads, as before, except in a document that these numbers make invalid: where
a string is required (a `pattern`, `format`, `title` or `description`, a component, path or property name, an item of
`required`) such a document is read again with these values as their text, and with the numbers elsewhere.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input ratio.yaml --read-yaml-1-1-numbers-as-text # (1)!
    ```

    1. :material-arrow-left: `--read-yaml-1-1-numbers-as-text` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```yaml
    openapi: 3.0.0
    info: {title: t, version: '1'}
    paths: {}
    components:
      schemas:
        VideoAspectRatio:
          type: string
          enum:
            - 16:9
            - 4:3
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  ratio.yaml
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from enum import Enum


        class VideoAspectRatio(Enum):
            field_16_9 = '16:9'
            field_4_3 = '4:3'
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  ratio.yaml
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from enum import Enum


        class VideoAspectRatio(Enum):
            field_969 = 969
            field_243 = 243
        ```

        <!-- fmt: on -->

---

## `--reuse-every-reached-input-model-type` {#reuse-every-reached-input-model-type}

Reach the types to reuse through every model kind and write no copy of an imported type.

With `--input-model-ref-strategy reuse-all` or `reuse-foreign` the types an input model reaches are imported from its
module instead of generated. Reuse follows the fields of Pydantic models only, so a type reached through a dataclass
field is still generated: `Color`, which only the dataclass `Box` uses, is written although `Box` is imported
(reuse-all), or written beside the imported `Size` (reuse-foreign). A field whose Python type the output keeps, such as
`Mapping[str, Item]`, imports `Item`, and a copy of `Item` (`ItemModel`) is written too. With this option reuse follows
the fields of dataclasses, TypedDicts and msgspec Structs too, and a type that the Python type of a field imports is
reused instead of copied, so references to it name the import.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input schema.json --input-model mymodule:Order --input-model-ref-strategy reuse-foreign --reuse-every-reached-input-model-type # (1)!
    ```

    1. :material-arrow-left: `--reuse-every-reached-input-model-type` - the option documented here

??? example "Examples"

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  <stdin>
        #   timestamp: 1985-10-26T08:21:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel

        from reached_types import Color, Size


        class Box(BaseModel):
            color: Color


        class Order(BaseModel):
            box: Box
            size: Size
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  <stdin>
        #   timestamp: 1985-10-26T08:21:00+00:00

        from __future__ import annotations

        from enum import Enum

        from pydantic import BaseModel

        from reached_types import Size


        class Color(Enum):
            red = 'red'
            blue = 'blue'


        class Box(BaseModel):
            color: Color


        class Order(BaseModel):
            box: Box
            size: Size
        ```

        <!-- fmt: on -->

---

## `--schema-version` {#schema-version}

Schema version to use for parsing.

The `--schema-version` option specifies the schema version to use instead of auto-detection.
Valid values depend on input type: JsonSchema (draft-04, draft-06, draft-07, 2019-09, 2020-12)
or OpenAPI (3.0, 3.1, 3.2). Default is 'auto' (detected from $schema or openapi field).

!!! tip "Usage"

    ```bash
    datamodel-codegen --input simple_string.json --schema-version draft-07 # (1)!
    ```

    1. :material-arrow-left: `--schema-version` - the option documented here

??? example "Examples"

    === "OpenAPI"

        **Input Schema:**

        ```yaml
        openapi: "3.0.0"
        info:
          version: 1.0.0
          title: Swagger Petstore
          license:
            name: MIT
        servers:
          - url: http://petstore.swagger.io/v1
        paths:
          /pets:
            get:
              summary: List all pets
              operationId: listPets
              tags:
                - pets
              parameters:
                - name: limit
                  in: query
                  description: How many items to return at one time (max 100)
                  required: false
                  schema:
                    type: integer
                    format: int32
              responses:
                '200':
                  description: A paged array of pets
                  headers:
                    x-next:
                      description: A link to the next page of responses
                      schema:
                        type: string
                  content:
                    application/json:
                      schema:
                        $ref: "#/components/schemas/Pets"
                default:
                  description: unexpected error
                  content:
                    application/json:
                      schema:
                        $ref: "#/components/schemas/Error"
                        x-amazon-apigateway-integration:
                          uri:
                            Fn::Sub: arn:aws:apigateway:${AWS::Region}:lambda:path/2015-03-31/functions/${PythonVersionFunction.Arn}/invocations
                          passthroughBehavior: when_no_templates
                          httpMethod: POST
                          type: aws_proxy
            post:
              summary: Create a pet
              operationId: createPets
              tags:
                - pets
              responses:
                '201':
                  description: Null response
                default:
                  description: unexpected error
                  content:
                    application/json:
                      schema:
                        $ref: "#/components/schemas/Error"
                        x-amazon-apigateway-integration:
                          uri:
                            Fn::Sub: arn:aws:apigateway:${AWS::Region}:lambda:path/2015-03-31/functions/${PythonVersionFunction.Arn}/invocations
                          passthroughBehavior: when_no_templates
                          httpMethod: POST
                          type: aws_proxy
          /pets/{petId}:
            get:
              summary: Info for a specific pet
              operationId: showPetById
              tags:
                - pets
              parameters:
                - name: petId
                  in: path
                  required: true
                  description: The id of the pet to retrieve
                  schema:
                    type: string
              responses:
                '200':
                  description: Expected response to a valid request
                  content:
                    application/json:
                      schema:
                        $ref: "#/components/schemas/Pets"
                default:
                  description: unexpected error
                  content:
                    application/json:
                      schema:
                        $ref: "#/components/schemas/Error"
            x-amazon-apigateway-integration:
              uri:
                Fn::Sub: arn:aws:apigateway:${AWS::Region}:lambda:path/2015-03-31/functions/${PythonVersionFunction.Arn}/invocations
              passthroughBehavior: when_no_templates
              httpMethod: POST
              type: aws_proxy
        components:
          schemas:
            Pet:
              required:
                - id
                - name
              properties:
                id:
                  type: integer
                  format: int64
                  default: 1
                name:
                  type: string
                tag:
                  type: string
            Pets:
              type: array
              items:
                $ref: "#/components/schemas/Pet"
            Users:
              type: array
              items:
                required:
                  - id
                  - name
                properties:
                  id:
                    type: integer
                    format: int64
                  name:
                    type: string
                  tag:
                    type: string
            Id:
              type: string
            Rules:
              type: array
              items:
                type: string
            Error:
              description: error result
              required:
                - code
                - message
              properties:
                code:
                  type: integer
                  format: int32
                message:
                  type: string
            apis:
              type: array
              items:
                type: object
                properties:
                  apiKey:
                    type: string
                    description: To be used as a dataset parameter value
                  apiVersionNumber:
                    type: string
                    description: To be used as a version parameter value
                  apiUrl:
                    type: string
                    format: uri
                    description: "The URL describing the dataset's fields"
                  apiDocumentationUrl:
                    type: string
                    format: uri
                    description: A URL to the API console for each API
            Event:
              type: object
              description: Event object
              properties:
                name:
                  type: string
            Result:
                type: object
                properties:
                  event:
                    $ref: '#/components/schemas/Event'
        ```

        **Output:**

        > **Error:** File not found: openapi/api.py

    === "JSON Schema"

        **Input Schema:**

        ```json
        {
          "$schema": "http://json-schema.org/draft-07/schema",
          "type": "object",
          "properties": {"s": {"type": ["string"]}},
          "required": ["s"]
        }
        ```

        **Output:**

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  simple_string.json

        from __future__ import annotations

        from pydantic import BaseModel


        class Model(BaseModel):
            s: str
        ```

        <!-- fmt: on -->

---

## `--schema-version-mode` {#schema-version-mode}

Schema version validation mode.

The `--schema-version-mode` option controls how schema version validation is performed.
'lenient' (default): accept all features regardless of version.
'strict': warn on features outside the declared/detected version.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input simple_string.json --schema-version-mode lenient # (1)!
    ```

    1. :material-arrow-left: `--schema-version-mode` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema",
      "type": "object",
      "properties": {"s": {"type": ["string"]}},
      "required": ["s"]
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  simple_string.json

    from __future__ import annotations

    from pydantic import BaseModel


    class Model(BaseModel):
        s: str
    ```

    <!-- fmt: on -->

---

## `--url` {#url}

Fetch a schema from a URL with custom HTTP headers.

The `--url` flag specifies a remote URL to fetch the schema from instead of
a local file. The `--http-headers` flag adds request headers in
`HeaderName:HeaderValue` format.

!!! tip "Usage"

    ```bash
    datamodel-codegen --url https://api.example.com/schema.json --http-headers "Authorization:Bearer token" # (1)!
    ```

    1. :material-arrow-left: `--url` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Pet",
      "type": "object",
      "properties": {
        "id": {
          "type": "integer"
        },
        "name": {
          "type": "string"
        },
        "tag": {
          "type": "string"
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  https://api.example.com/schema.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from pydantic import BaseModel


    class Pet(BaseModel):
        id: int | None = None
        name: str | None = None
        tag: str | None = None
    ```

    <!-- fmt: on -->

---
