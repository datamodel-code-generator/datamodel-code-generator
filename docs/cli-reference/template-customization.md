# 🎨 Template Customization

## 📋 Options

| Option | Description |
|--------|-------------|
| [`--additional-imports`](#additional-imports) | Add custom imports to generated output files. |
| [`--check-pattern-maps-strictly`](#check-pattern-maps-strictly) | Check every key of the pattern maps that `--generate-schema-... |
| [`--class-decorators`](#class-decorators) | Add custom decorators to generated model classes. |
| [`--custom-file-header`](#custom-file-header) | Add custom header text to the generated file. |
| [`--custom-file-header-mode`](#custom-file-header-mode) | Choose how a custom file header combines with generated prov... |
| [`--custom-file-header-path`](#custom-file-header-path) | Add custom header content from file to generated code. |
| [`--custom-formatters`](#custom-formatters) | Apply custom Python code formatters to generated output. |
| [`--custom-formatters-kwargs`](#custom-formatters-kwargs) | Pass custom arguments to custom formatters via inline JSON o... |
| [`--custom-template-dir`](#custom-template-dir) | Use custom Jinja2 templates for model generation. |
| [`--disable-appending-item-suffix`](#disable-appending-item-suffix) | Disable appending 'Item' suffix to array item types. |
| [`--disable-timestamp`](#disable-timestamp) | Disable timestamp in generated file header for reproducible ... |
| [`--enable-command-header`](#enable-command-header) | Include command-line options in file header for reproducibil... |
| [`--enable-generated-header-marker`](#enable-generated-header-marker) | Include the @generated marker in file header for generated-c... |
| [`--enable-version-header`](#enable-version-header) | Include tool version information in file header. |
| [`--extra-template-data`](#extra-template-data) | Pass custom template variables via inline JSON or a JSON fil... |
| [`--formatters`](#formatters) | Specify code formatters to apply to generated output. |
| [`--generate-schema-validators`](#generate-schema-validators) | Generate experimental Pydantic v2 model validators for JSON ... |
| [`--no-formatters`](#no-formatters) | Select no formatter for the generated output. |
| [`--no-treat-dot-as-module`](#no-treat-dot-as-module) | Keep dots in schema names as underscores for flat output. |
| [`--no-use-type-checking-imports`](#no-use-type-checking-imports) | Keep generated model imports available at runtime when using... |
| [`--rename-submodules-hidden-by-classes`](#rename-submodules-hidden-by-classes) | Rename a submodule named like a class of its package. |
| [`--schema-validator-base-class-name`](#schema-validator-base-class-name) | Set the generated shared Pydantic v2 schema runtime validato... |
| [`--schema-validator-check-instances`](#schema-validator-check-instances) | Check a model instance by the schema rules of the model that... |
| [`--schema-validator-type`](#schema-validator-type) | Select the schema-derived runtime validator backend. |
| [`--strict-dotted-module-names`](#strict-dotted-module-names) | Require canonical Python identifiers when inferring dotted m... |
| [`--treat-dot-as-module`](#treat-dot-as-module) | Treat dots in schema names as module separators. |
| [`--use-double-quotes`](#use-double-quotes) | Use double quotes for string literals in generated code. |
| [`--use-exact-imports`](#use-exact-imports) | Import exact types instead of modules. |
| [`--use-type-checking-imports`](#use-type-checking-imports) | Allow Ruff to move typing-only imports into TYPE_CHECKING bl... |
| [`--validators`](#validators) | Add custom field validators to generated Pydantic v2 models. |
| [`--wrap-string-literal`](#wrap-string-literal) | Wrap long string literals across multiple lines. |

---

## 🍳 Recipes

### Control generated file headers

Choose a header source and remove volatile timestamp content for reproducible output.

**Options:** [`--custom-file-header`](#custom-file-header), [`--custom-file-header-path`](#custom-file-header-path), [`--disable-timestamp`](#disable-timestamp)

### Inject project-specific code

Add imports, decorators, or custom templates when generated classes must fit local framework conventions.

**Options:** [`--additional-imports`](#additional-imports), [`--class-decorators`](#class-decorators), [`--custom-template-dir`](#custom-template-dir)

---

## `--additional-imports` {#additional-imports}

Add custom imports to generated output files.

The `--additional-imports` flag allows you to specify custom imports as a
comma-delimited list that will be added to the generated output file. This
is useful when using custom types defined in external modules (e.g.,
"datetime.datetime,datetime.date,mymodule.myclass.MyCustomPythonClass").

**See also:** [Custom Class Decorators](../class-decorators.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input additional-imports.graphql --additional-imports datetime.datetime,datetime.date,mymodule.myclass.MyCustomPythonClass # (1)!
    ```

    1. :material-arrow-left: `--additional-imports` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```graphql
    scalar Date
    
    "DateTime (ISO8601, example: 2020-01-01T10:11:12+00:00)"
    scalar DateTime
    
    scalar MyCustomClass
    
    type A {
      a: Date!
      b: DateTime!
      c: MyCustomClass!
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  additional-imports.graphql
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from datetime import date, datetime
    from typing import Literal

    from mymodule.myclass import MyCustomPythonClass
    from pydantic import BaseModel, Field
    from typing_extensions import TypeAliasType

    Boolean = TypeAliasType("Boolean", bool)
    """
    The `Boolean` scalar type represents `true` or `false`.
    """


    Date = TypeAliasType("Date", date)


    DateTime = TypeAliasType("DateTime", datetime)
    """
    DateTime (ISO8601, example: 2020-01-01T10:11:12+00:00)
    """


    MyCustomClass = TypeAliasType("MyCustomClass", MyCustomPythonClass)


    String = TypeAliasType("String", str)
    """
    The `String` scalar type represents textual data, represented as UTF-8 character sequences. The String type is most often used by GraphQL to represent free-form human-readable text.
    """


    class A(BaseModel):
        a: Date
        b: DateTime
        c: MyCustomClass
        typename__: Literal['A'] | None = Field('A', alias='__typename')

        @property
        def __typename(self) -> Literal['A'] | None:
            return self.typename__
    ```

    <!-- fmt: on -->

---

## `--check-pattern-maps-strictly` {#check-pattern-maps-strictly}

Check every key of the pattern maps that `--generate-schema-validators` validates.

Without the option the schema validators check a pattern map as in 0.86.0: a declared property skips the
`patternProperties` that match its name unless a simple witness shows the pattern rejects one of its values, and the
dict root of an object without `properties` counts its keys as if the patterns admitted none (`max_length=0` beside
`additionalProperties: false`, so every non-empty object is rejected). With `--check-pattern-maps-strictly`, a
declared property is also checked against every matching pattern whose schema its own does not imply, the dict root
counts every key a pattern admits and takes its keys from `propertyNames`, and the model of an object without
`properties` keeps the other types of its `type` array. The option has no effect without
`--generate-schema-validators`.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input strict_pattern_maps.json --generate-schema-validators --check-pattern-maps-strictly # (1)!
    ```

    1. :material-arrow-left: `--check-pattern-maps-strictly` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Model",
      "type": "object",
      "properties": {
        "headers": {
          "type": "object",
          "properties": {
            "x-id": {
              "type": "string"
            }
          },
          "patternProperties": {
            "^x-": {
              "type": "string",
              "maxLength": 3
            }
          }
        },
        "labels": {
          "type": "object",
          "patternProperties": {
            "^l-": {
              "type": "integer"
            }
          },
          "additionalProperties": false,
          "minProperties": 1
        }
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  strict_pattern_maps.json

        from __future__ import annotations

        import re
        from collections.abc import Mapping as _Mapping
        from typing import Any, ClassVar

        from pydantic import (
            BaseModel,
            ConfigDict,
            Field,
            RootModel,
            TypeAdapter,
            constr,
            model_validator,
        )


        class _JsonSchemaRuntimeValidationBase(BaseModel):
            __json_schema_pattern_properties__: ClassVar[tuple[Any, ...]] = ()

            @model_validator(mode='before')
            @classmethod
            def _validate_json_schema_runtime_rules(cls, data: Any) -> Any:
                data = cls._validate_json_schema_pattern_properties(data)
                return data

            @classmethod
            def _validate_json_schema_pattern_properties(cls, data: Any) -> Any:
                if not (isinstance(data, dict) or isinstance(data, _Mapping)):
                    return data
                values = data
                for rule in cls.__json_schema_pattern_properties__:
                    pattern_adapters = None
                    additional_adapter = None
                    for key, value in data.items():
                        declared = key in rule['declared_properties']
                        if any(
                            re.search(pattern, key) for pattern in rule['rejected_patterns']
                        ):
                            raise ValueError(
                                f'Property {key!r} is not allowed by patternProperties'
                            )
                        matched = False
                        for index, (pattern, value_type) in enumerate(
                            rule['pattern_properties'],
                        ):
                            if not re.search(pattern, key):
                                continue
                            matched = True
                            if pattern_adapters is None:
                                pattern_adapters = {}
                            if (adapter := pattern_adapters.get(index)) is None:
                                adapter = TypeAdapter(value_type)
                                pattern_adapters[index] = adapter
                            validated = adapter.validate_python(value)
                        if declared:
                            continue
                        if matched:
                            if values is data:
                                values = dict(data)
                            values[key] = validated
                            continue
                        if rule['additional_property_type'] is not None:
                            if additional_adapter is None:
                                additional_adapter = TypeAdapter(
                                    rule['additional_property_type'],
                                )
                            if values is data:
                                values = dict(data)
                            values[key] = additional_adapter.validate_python(value)
                            continue
                        if not rule['allow_unmatched']:
                            raise ValueError(f'Unexpected property {key!r}')
                return values


        class Headers(_JsonSchemaRuntimeValidationBase):
            model_config = ConfigDict(
                extra='allow',
            )

            __json_schema_pattern_properties__: ClassVar[tuple[Any, ...]] = (
                {
                    'declared_properties': ('x-id',),
                    'rejected_patterns': (),
                    'pattern_properties': (('^x-', constr(max_length=3)),),
                    'additional_property_type': None,
                    'allow_unmatched': True,
                },
            )

            x_id: str | None = Field(None, alias='x-id')


        class Labels(_JsonSchemaRuntimeValidationBase, RootModel[dict[str, Any]]):
            __json_schema_pattern_properties__: ClassVar[tuple[Any, ...]] = (
                {
                    'declared_properties': (),
                    'rejected_patterns': (),
                    'pattern_properties': (('^l-', int),),
                    'additional_property_type': None,
                    'allow_unmatched': False,
                },
            )

            root: dict[str, Any] = Field(..., min_length=1)


        class Model(BaseModel):
            headers: Headers | None = None
            labels: Labels | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  strict_pattern_maps.json

        from __future__ import annotations

        import re
        from collections.abc import Mapping as _Mapping
        from typing import Any, ClassVar

        from pydantic import (
            BaseModel,
            ConfigDict,
            Field,
            RootModel,
            TypeAdapter,
            constr,
            model_validator,
        )


        class _JsonSchemaRuntimeValidationBase(BaseModel):
            __json_schema_pattern_properties__: ClassVar[tuple[Any, ...]] = ()

            @model_validator(mode='before')
            @classmethod
            def _validate_json_schema_runtime_rules(cls, data: Any) -> Any:
                data = cls._validate_json_schema_pattern_properties(data)
                return data

            @classmethod
            def _validate_json_schema_pattern_properties(cls, data: Any) -> Any:
                if not (isinstance(data, dict) or isinstance(data, _Mapping)):
                    return data
                values = data
                for rule in cls.__json_schema_pattern_properties__:
                    pattern_adapters = None
                    additional_adapter = None
                    for key, value in data.items():
                        if key in rule['declared_properties']:
                            continue
                        if any(
                            re.search(pattern, key) for pattern in rule['rejected_patterns']
                        ):
                            raise ValueError(
                                f'Property {key!r} is not allowed by patternProperties'
                            )
                        matched = False
                        for index, (pattern, value_type) in enumerate(
                            rule['pattern_properties'],
                        ):
                            if not re.search(pattern, key):
                                continue
                            matched = True
                            if pattern_adapters is None:
                                pattern_adapters = {}
                            if (adapter := pattern_adapters.get(index)) is None:
                                adapter = TypeAdapter(value_type)
                                pattern_adapters[index] = adapter
                            value = adapter.validate_python(value)
                        if matched:
                            if values is data:
                                values = dict(data)
                            values[key] = value
                            continue
                        if rule['additional_property_type'] is not None:
                            if additional_adapter is None:
                                additional_adapter = TypeAdapter(
                                    rule['additional_property_type'],
                                )
                            if values is data:
                                values = dict(data)
                            values[key] = additional_adapter.validate_python(value)
                            continue
                        if not rule['allow_unmatched']:
                            raise ValueError(f'Unexpected property {key!r}')
                return values


        class Headers(_JsonSchemaRuntimeValidationBase):
            model_config = ConfigDict(
                extra='allow',
            )

            __json_schema_pattern_properties__: ClassVar[tuple[Any, ...]] = (
                {
                    'declared_properties': ('x-id',),
                    'rejected_patterns': (),
                    'pattern_properties': (('^x-', constr(max_length=3)),),
                    'additional_property_type': None,
                    'allow_unmatched': True,
                },
            )

            x_id: str | None = Field(None, alias='x-id')


        class Labels(_JsonSchemaRuntimeValidationBase, RootModel[dict[str, Any]]):
            __json_schema_pattern_properties__: ClassVar[tuple[Any, ...]] = (
                {
                    'declared_properties': (),
                    'rejected_patterns': (),
                    'pattern_properties': (('^l-', int),),
                    'additional_property_type': None,
                    'allow_unmatched': False,
                },
            )

            root: dict[str, Any] = Field(..., max_length=0, min_length=1)


        class Model(BaseModel):
            headers: Headers | None = None
            labels: Labels | None = None
        ```

        <!-- fmt: on -->

---

## `--class-decorators` {#class-decorators}

Add custom decorators to generated model classes.

The `--class-decorators` option adds custom decorators to all generated model classes.
This is useful for integrating with serialization libraries like `dataclasses_json`.

Use with `--additional-imports` to add the required imports for the decorators.
The `@` prefix is optional and will be added automatically if missing.

**Related:** [`--additional-imports`](#additional-imports), [`--output-model-type`](model-customization.md#output-model-type)

**See also:** [Custom Class Decorators](../class-decorators.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input simple_frozen_test.json --output-model-type dataclasses.dataclass --class-decorators @dataclass_json --additional-imports dataclasses_json.dataclass_json # (1)!
    ```

    1. :material-arrow-left: `--class-decorators` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "type": "object",
      "title": "User",
      "properties": {
        "name": {
          "type": "string"
        },
        "age": {
          "type": "integer"
        },
        "email": {
          "type": "string",
          "format": "email"
        }
      },
      "required": ["name", "age"]
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  simple_frozen_test.json
    #   timestamp: 1985-10-26T08:21:00+00:00

    from __future__ import annotations

    from dataclasses import dataclass

    from dataclasses_json import dataclass_json


    @dataclass_json
    @dataclass
    class User:
        name: str
        age: int
        email: str | None = None
    ```

    <!-- fmt: on -->

---

## `--custom-file-header` {#custom-file-header}

Add custom header text to the generated file.

The `--custom-file-header` flag replaces the default "generated by datamodel-codegen"
header with custom text. This is useful for adding copyright notices, license
headers, or other metadata to generated files.

**See also:** [Options That Replace Post-Processing](../post-processing-options.md)

**Option relationships:**

- **Conflicts:** [`--custom-file-header-path`](template-customization.md#custom-file-header-path) - `--custom-file-header` can not be used with `--custom-file-header-path`.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input no_alias.json --custom-file-header "# Copyright 2024 MyCompany" # (1)!
    ```

    1. :material-arrow-left: `--custom-file-header` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Person",
      "type": "object",
      "properties": {
        "first-name": {
          "type": "string"
        },
        "last-name": {
          "type": "string"
        },
        "email_address": {
          "type": "string"
        }
      },
      "required": ["first-name", "last-name"]
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # Copyright 2024 MyCompany

        from __future__ import annotations

        from pydantic import BaseModel, Field


        class Person(BaseModel):
            first_name: str = Field(..., alias='first-name')
            last_name: str = Field(..., alias='last-name')
            email_address: str | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  no_alias.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel, Field


        class Person(BaseModel):
            first_name: str = Field(..., alias='first-name')
            last_name: str = Field(..., alias='last-name')
            email_address: str | None = None
        ```

        <!-- fmt: on -->

---

## `--custom-file-header-mode` {#custom-file-header-mode}

Choose how a custom file header combines with generated provenance.

The `prepend` mode places a license or copyright header before the generated filename,
timestamp, version, and command metadata. The default `replace` mode preserves existing behavior.

**Related:** [`--custom-file-header`](#custom-file-header), [`--custom-file-header-path`](#custom-file-header-path), [`--enable-version-header`](#enable-version-header)

**See also:** [Options That Replace Post-Processing](../post-processing-options.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input simple_string.json --custom-file-header "# Copyright {year}" --custom-file-header-mode prepend --disable-timestamp --enable-version-header # (1)!
    ```

    1. :material-arrow-left: `--custom-file-header-mode` - the option documented here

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
    # Copyright {year}
    #
    # generated by datamodel-codegen:
    #   filename:  simple_string.json
    #   version:   0.0.0

    from __future__ import annotations

    from pydantic import BaseModel


    class Model(BaseModel):
        s: str
    ```

    <!-- fmt: on -->

---

## `--custom-file-header-path` {#custom-file-header-path}

Add custom header content from file to generated code.

The `--custom-file-header-path` flag allows you to specify a file containing
custom header content (like copyright notices, linting directives, or module docstrings)
to be inserted at the top of generated Python files.

**Option relationships:**

- **Conflicts:** [`--custom-file-header`](template-customization.md#custom-file-header) - `--custom-file-header-path` can not be used with `--custom-file-header`.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input api.yaml --custom-file-header-path custom_file_header.txt # (1)!
    ```

    1. :material-arrow-left: `--custom-file-header-path` - the option documented here

??? example "Examples"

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

    <!-- fmt: off -->

    ```python
    # multiline custom ;
    # header ;
    # file ;

    from __future__ import annotations

    from pydantic import AnyUrl, BaseModel, Field, RootModel


    class Pet(BaseModel):
        id: int
        name: str
        tag: str | None = None


    class Pets(RootModel[list[Pet]]):
        root: list[Pet]


    class User(BaseModel):
        id: int
        name: str
        tag: str | None = None


    class Users(RootModel[list[User]]):
        root: list[User]


    class Id(RootModel[str]):
        root: str


    class Rules(RootModel[list[str]]):
        root: list[str]


    class Error(BaseModel):
        code: int
        message: str


    class Api(BaseModel):
        apiKey: str | None = Field(
            None, description='To be used as a dataset parameter value'
        )
        apiVersionNumber: str | None = Field(
            None, description='To be used as a version parameter value'
        )
        apiUrl: AnyUrl | None = Field(
            None, description="The URL describing the dataset's fields"
        )
        apiDocumentationUrl: AnyUrl | None = Field(
            None, description='A URL to the API console for each API'
        )


    class Apis(RootModel[list[Api]]):
        root: list[Api]


    class Event(BaseModel):
        name: str | None = None


    class Result(BaseModel):
        event: Event | None = None
    ```

    <!-- fmt: on -->

---

## `--custom-formatters` {#custom-formatters}

Apply custom Python code formatters to generated output.

The `--custom-formatters` flag allows you to specify custom Python functions
that will be applied to format the generated code. The formatter is specified
as a module path (e.g., "mymodule.formatter_function"). This is useful for
adding custom comments, modifying code structure, or applying project-specific
formatting rules beyond what black/isort provide.

**See also:** [Custom Code Formatters](../custom-formatters.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input custom-scalar-types.graphql --custom-formatters tests.data.python.custom_formatters.add_comment # (1)!
    ```

    1. :material-arrow-left: `--custom-formatters` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```graphql
    scalar Long
    
    type A {
      id: ID!
      duration: Long!
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  custom-scalar-types.graphql
    #   timestamp: 2019-07-26T00:00:00+00:00

    # a comment
    from __future__ import annotations

    from typing import Literal

    from pydantic import BaseModel, Field
    from typing_extensions import TypeAliasType

    Boolean = TypeAliasType("Boolean", bool)
    """
    The `Boolean` scalar type represents `true` or `false`.
    """


    ID = TypeAliasType("ID", str)
    """
    The `ID` scalar type represents a unique identifier, often used to refetch an object or as key for a cache. The ID type appears in a JSON response as a String; however, it is not intended to be human-readable. When expected as an input type, any string (such as `"4"`) or integer (such as `4`) input value will be accepted as an ID.
    """


    Long = TypeAliasType("Long", str)


    String = TypeAliasType("String", str)
    """
    The `String` scalar type represents textual data, represented as UTF-8 character sequences. The String type is most often used by GraphQL to represent free-form human-readable text.
    """


    class A(BaseModel):
        duration: Long
        id: ID
        typename__: Literal['A'] | None = Field('A', alias='__typename')

        @property
        def __typename(self) -> Literal['A'] | None:
            return self.typename__
    ```

    <!-- fmt: on -->

---

## `--custom-formatters-kwargs` {#custom-formatters-kwargs}

Pass custom arguments to custom formatters via inline JSON or a JSON file path.

The `--custom-formatters-kwargs` flag accepts an inline JSON object or a path to a JSON file containing
custom configuration for custom formatters (used with --custom-formatters).
The file should contain a JSON object mapping formatter names to their kwargs.

Note: This option is primarily used with --custom-formatters to pass
configuration to user-defined formatter modules.

**See also:** [Custom Code Formatters](../custom-formatters.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input pet_simple.json --custom-formatters-kwargs formatter_kwargs.json # (1)!
    ```

    1. :material-arrow-left: `--custom-formatters-kwargs` - the option documented here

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

## `--custom-template-dir` {#custom-template-dir}

Use custom Jinja2 templates for model generation.

The `--custom-template-dir` option allows you to specify a directory containing custom Jinja2 templates
to override the default templates used for generating data models. This enables full customization of
the generated code structure and formatting. Use with `--extra-template-data` to pass additional data
to the templates.

**See also:** [Custom Templates](../custom_template.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input api.yaml --custom-template-dir templates --extra-template-data openapi/extra_data.json # (1)!
    ```

    1. :material-arrow-left: `--custom-template-dir` - the option documented here

<!-- BEGIN AUTO-GENERATED DOC EXAMPLE: cli-reference.template-customization.custom-template-dir.example -->
??? example "Examples"

    **Input Schema (`api.yaml`):**
    <!-- fmt: off -->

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

    <!-- fmt: on -->

    **Template (`templates/pydantic/BaseModel.jinja2`):**
    <!-- fmt: off -->

    ```jinja2
    {% for decorator in decorators -%}
    {{ decorator }}
    {% endfor -%}
    class {{ class_name }}({{ base_class }}):{% if comment is defined %}  # {{ comment }}{% endif %}
    {%- if not fields %}
        pass
    {%- endif %}
    {%- for field in fields -%}
        {%- if field.required %}
        {{ field.name }}: {{ field.type_hint }}
        {%- else %}
        {{ field.name }}: {{ field.type_hint }} = {{ field.default }}
        {%- endif %}
        {%- if field.docstring %}
        """
        {{ field.docstring }}
        """
        {%- endif %}
    {%- endfor -%}
    ```

    <!-- fmt: on -->

    **Extra Template Data (`openapi/extra_data.json`):**
    <!-- fmt: off -->

    ```json
    {
      "Pet": {
        "comment": "1 2, 1 2, this is just a pet",
        "config":{
          "arbitrary_types_allowed": "True",
          "coerce_numbers_to_str": "True"}
      }
    }
    ```

    <!-- fmt: on -->

    **Output:**
    <!-- fmt: off -->

    ```python
    from __future__ import annotations

    from pydantic import AnyUrl, BaseModel, ConfigDict, Field, RootModel


    class Pet(BaseModel):  # 1 2, 1 2, this is just a pet
        model_config = ConfigDict(
            arbitrary_types_allowed=True,
            coerce_numbers_to_str=True,
        )
        id: int
        name: str
        tag: str | None = None


    class Pets(RootModel[list[Pet]]):
        root: list[Pet]


    class User(BaseModel):
        id: int
        name: str
        tag: str | None = None


    class Users(RootModel[list[User]]):
        root: list[User]


    class Id(RootModel[str]):
        root: str


    class Rules(RootModel[list[str]]):
        root: list[str]


    class Error(BaseModel):
        code: int
        message: str


    class Api(BaseModel):
        apiKey: str | None = Field(
            None, description='To be used as a dataset parameter value'
        )
        apiVersionNumber: str | None = Field(
            None, description='To be used as a version parameter value'
        )
        apiUrl: AnyUrl | None = Field(
            None, description="The URL describing the dataset's fields"
        )
        apiDocumentationUrl: AnyUrl | None = Field(
            None, description='A URL to the API console for each API'
        )


    class Apis(RootModel[list[Api]]):
        root: list[Api]


    class Event(BaseModel):
        name: str | None = None


    class Result(BaseModel):
        event: Event | None = None
    ```

    <!-- fmt: on -->
<!-- END AUTO-GENERATED DOC EXAMPLE: cli-reference.template-customization.custom-template-dir.example -->

---

## `--disable-appending-item-suffix` {#disable-appending-item-suffix}

Disable appending 'Item' suffix to array item types.

The `--disable-appending-item-suffix` flag configures the code generation behavior.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input api_constrained.yaml --disable-appending-item-suffix --field-constraints # (1)!
    ```

    1. :material-arrow-left: `--disable-appending-item-suffix` - the option documented here

??? example "Examples"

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
                minimum: 0
                maximum: 100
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
              minimum: 0
              maximum: 9223372036854775807
            name:
              type: string
              maxLength: 256
            tag:
              type: string
              maxLength: 64
        Pets:
          type: array
          items:
            $ref: "#/components/schemas/Pet"
          maxItems: 10
          minItems: 1
          uniqueItems: true
        UID:
          type: integer
          minimum: 0
        Users:
          type: array
          items:
            required:
              - id
              - name
              - uid
            properties:
              id:
                type: integer
                format: int64
                minimum: 0
              name:
                type: string
                maxLength: 256
              tag:
                type: string
                maxLength: 64
              uid:
                $ref: '#/components/schemas/UID'
              phones:
                type: array
                items:
                  type: string
                  minLength: 3
                maxItems: 10
              fax:
                type: array
                items:
                  type: string
                  minLength: 3
              height:
                type:
                  - integer
                  - number
                minimum: 1
                maximum: 300
              weight:
                type:
                  - number
                  - integer
                minimum: 1.0
                maximum: 1000.0
              age:
                type: integer
                minimum: 0.0
                maximum: 200.0
                exclusiveMinimum: true
              rating:
                type: number
                minimum: 0
                exclusiveMinimum: true
                maximum: 5
    
        Id:
          type: string
        Rules:
          type: array
          items:
            type: string
        Error:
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
                minLength: 1
                description: "The URL describing the dataset's fields"
              apiDocumentationUrl:
                type: string
                format: uri
                description: A URL to the API console for each API
        Event:
          type: object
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

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  api_constrained.yaml
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from pydantic import AnyUrl, BaseModel, Field, RootModel


    class Pet(BaseModel):
        id: int = Field(..., ge=0, le=9223372036854775807)
        name: str = Field(..., max_length=256)
        tag: str | None = Field(None, max_length=64)


    class Pets(RootModel[list[Pet]]):
        root: list[Pet] = Field(..., max_length=10, min_length=1)


    class UID(RootModel[int]):
        root: int = Field(..., ge=0)


    class Phone(RootModel[str]):
        root: str = Field(..., min_length=3)


    class Fax(RootModel[str]):
        root: str = Field(..., min_length=3)


    class User(BaseModel):
        id: int = Field(..., ge=0)
        name: str = Field(..., max_length=256)
        tag: str | None = Field(None, max_length=64)
        uid: UID
        phones: list[Phone] | None = Field(None, max_length=10)
        fax: list[Fax] | None = None
        height: int | float | None = Field(None, ge=1.0, le=300.0)
        weight: float | int | None = Field(None, ge=1.0, le=1000.0)
        age: int | None = Field(None, gt=0, le=200)
        rating: float | None = Field(None, gt=0.0, le=5.0)


    class Users(RootModel[list[User]]):
        root: list[User]


    class Id(RootModel[str]):
        root: str


    class Rules(RootModel[list[str]]):
        root: list[str]


    class Error(BaseModel):
        code: int
        message: str


    class Api(BaseModel):
        apiKey: str | None = Field(
            None, description='To be used as a dataset parameter value'
        )
        apiVersionNumber: str | None = Field(
            None, description='To be used as a version parameter value'
        )
        apiUrl: AnyUrl | None = Field(
            None, description="The URL describing the dataset's fields"
        )
        apiDocumentationUrl: AnyUrl | None = Field(
            None, description='A URL to the API console for each API'
        )


    class Apis(RootModel[list[Api]]):
        root: list[Api]


    class Event(BaseModel):
        name: str | None = None


    class Result(BaseModel):
        event: Event | None = None
    ```

    <!-- fmt: on -->

---

## `--disable-timestamp` {#disable-timestamp}

Disable timestamp in generated file header for reproducible output.

The `--disable-timestamp` flag configures the code generation behavior.

**See also:** [CI/CD Integration](../ci-cd.md), [Options That Replace Post-Processing](../post-processing-options.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input pattern.json --disable-timestamp # (1)!
    ```

    1. :material-arrow-left: `--disable-timestamp` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Info",
      "type": "object",
      "properties": {
        "hostName": {
          "type": "string",
          "format": "hostname"
        },
        "arn": {
          "type": "string",
          "pattern": "(^arn:([^:]*):([^:]*):([^:]*):(|\\*|[\\d]{12}):(.+)$)|^\\*$"
        },
        "tel": {
          "type": "string",
          "pattern": "^(\\([0-9]{3}\\))?[0-9]{3}-[0-9]{4}$"
        },
        "comment": {
            "type": "string",
            "pattern": "[^\\x08\\f\\n\\r\\t\\\\a+.?'\"|()]+$"
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  pattern.json

    from __future__ import annotations

    from pydantic import BaseModel, constr


    class Info(BaseModel):
        hostName: (
            constr(
                pattern=r'^(([a-zA-Z0-9]|[a-zA-Z0-9][a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])\.)*([A-Za-z0-9]|[A-Za-z0-9][A-Za-z0-9\-]{0,61}[A-Za-z0-9])$'
            )
            | None
        ) = None
        arn: (
            constr(pattern=r'(^arn:([^:]*):([^:]*):([^:]*):(|\*|[\d]{12}):(.+)$)|^\*$')
            | None
        ) = None
        tel: constr(pattern=r'^(\([0-9]{3}\))?[0-9]{3}-[0-9]{4}$') | None = None
        comment: constr(pattern='[^\\x08\\f\\n\\r\\t\\\\a+.?\'"|()]+$') | None = None
    ```

    <!-- fmt: on -->

---

## `--enable-command-header` {#enable-command-header}

Include command-line options in file header for reproducibility.

The `--enable-command-header` flag adds the full command-line used to generate
the file to the header, making it easy to reproduce the generation. `--http-headers` and `--http-query-parameters`
values are shown as `<redacted>`, and `--url` like the `filename` line without its userinfo, query or fragment.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input api.yaml --enable-command-header # (1)!
    ```

    1. :material-arrow-left: `--enable-command-header` - the option documented here

??? example "Examples"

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

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  api.yaml
    #   timestamp: 2019-07-26T00:00:00+00:00
    #   command:   datamodel-codegen [COMMAND]

    from __future__ import annotations

    from pydantic import AnyUrl, BaseModel, Field, RootModel


    class Pet(BaseModel):
        id: int
        name: str
        tag: str | None = None


    class Pets(RootModel[list[Pet]]):
        root: list[Pet]


    class User(BaseModel):
        id: int
        name: str
        tag: str | None = None


    class Users(RootModel[list[User]]):
        root: list[User]


    class Id(RootModel[str]):
        root: str


    class Rules(RootModel[list[str]]):
        root: list[str]


    class Error(BaseModel):
        code: int
        message: str


    class Api(BaseModel):
        apiKey: str | None = Field(
            None, description='To be used as a dataset parameter value'
        )
        apiVersionNumber: str | None = Field(
            None, description='To be used as a version parameter value'
        )
        apiUrl: AnyUrl | None = Field(
            None, description="The URL describing the dataset's fields"
        )
        apiDocumentationUrl: AnyUrl | None = Field(
            None, description='A URL to the API console for each API'
        )


    class Apis(RootModel[list[Api]]):
        root: list[Api]


    class Event(BaseModel):
        name: str | None = None


    class Result(BaseModel):
        event: Event | None = None
    ```

    <!-- fmt: on -->

---

## `--enable-generated-header-marker` {#enable-generated-header-marker}

Include the @generated marker in file header for generated-code tooling.

The `--enable-generated-header-marker` flag marks generated output for tools that
recognize the `@generated` marker.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input api.yaml --enable-generated-header-marker # (1)!
    ```

    1. :material-arrow-left: `--enable-generated-header-marker` - the option documented here

??? example "Examples"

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

    <!-- fmt: off -->

    ```python
    # @generated by datamodel-codegen:
    #   filename:  api.yaml
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from pydantic import AnyUrl, BaseModel, Field, RootModel


    class Pet(BaseModel):
        id: int
        name: str
        tag: str | None = None


    class Pets(RootModel[list[Pet]]):
        root: list[Pet]


    class User(BaseModel):
        id: int
        name: str
        tag: str | None = None


    class Users(RootModel[list[User]]):
        root: list[User]


    class Id(RootModel[str]):
        root: str


    class Rules(RootModel[list[str]]):
        root: list[str]


    class Error(BaseModel):
        code: int
        message: str


    class Api(BaseModel):
        apiKey: str | None = Field(
            None, description='To be used as a dataset parameter value'
        )
        apiVersionNumber: str | None = Field(
            None, description='To be used as a version parameter value'
        )
        apiUrl: AnyUrl | None = Field(
            None, description="The URL describing the dataset's fields"
        )
        apiDocumentationUrl: AnyUrl | None = Field(
            None, description='A URL to the API console for each API'
        )


    class Apis(RootModel[list[Api]]):
        root: list[Api]


    class Event(BaseModel):
        name: str | None = None


    class Result(BaseModel):
        event: Event | None = None
    ```

    <!-- fmt: on -->

---

## `--enable-version-header` {#enable-version-header}

Include tool version information in file header.

The `--enable-version-header` flag configures the code generation behavior.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input api.yaml --enable-version-header # (1)!
    ```

    1. :material-arrow-left: `--enable-version-header` - the option documented here

??? example "Examples"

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

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  api.yaml
    #   timestamp: 2019-07-26T00:00:00+00:00
    #   version:   0.0.0

    from __future__ import annotations

    from pydantic import AnyUrl, BaseModel, Field, RootModel


    class Pet(BaseModel):
        id: int
        name: str
        tag: str | None = None


    class Pets(RootModel[list[Pet]]):
        root: list[Pet]


    class User(BaseModel):
        id: int
        name: str
        tag: str | None = None


    class Users(RootModel[list[User]]):
        root: list[User]


    class Id(RootModel[str]):
        root: str


    class Rules(RootModel[list[str]]):
        root: list[str]


    class Error(BaseModel):
        code: int
        message: str


    class Api(BaseModel):
        apiKey: str | None = Field(
            None, description='To be used as a dataset parameter value'
        )
        apiVersionNumber: str | None = Field(
            None, description='To be used as a version parameter value'
        )
        apiUrl: AnyUrl | None = Field(
            None, description="The URL describing the dataset's fields"
        )
        apiDocumentationUrl: AnyUrl | None = Field(
            None, description='A URL to the API console for each API'
        )


    class Apis(RootModel[list[Api]]):
        root: list[Api]


    class Event(BaseModel):
        name: str | None = None


    class Result(BaseModel):
        event: Event | None = None
    ```

    <!-- fmt: on -->

---

## `--extra-template-data` {#extra-template-data}

Pass custom template variables via inline JSON or a JSON file path.

The `--extra-template-data` flag allows you to provide additional variables
from an inline JSON object or JSON file that can be used in custom templates to configure generated
model settings like Config classes, enabling customization beyond standard options.

**See also:** [Custom Templates](../custom_template.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input api.yaml --extra-template-data openapi/extra_data.json # (1)!
    ```

    1. :material-arrow-left: `--extra-template-data` - the option documented here

??? example "Examples"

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

    === "Pydantic v2"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  api.yaml
        #   timestamp: 1985-10-26T08:21:00+00:00

        from __future__ import annotations

        from pydantic import AnyUrl, BaseModel, ConfigDict, Field, RootModel


        class Pet(BaseModel):  # 1 2, 1 2, this is just a pet
            model_config = ConfigDict(
                arbitrary_types_allowed=True,
                coerce_numbers_to_str=True,
            )
            id: int
            name: str
            tag: str | None = None


        class Pets(RootModel[list[Pet]]):
            root: list[Pet]


        class User(BaseModel):
            id: int
            name: str
            tag: str | None = None


        class Users(RootModel[list[User]]):
            root: list[User]


        class Id(RootModel[str]):
            root: str


        class Rules(RootModel[list[str]]):
            root: list[str]


        class Error(BaseModel):
            code: int
            message: str


        class Api(BaseModel):
            apiKey: str | None = Field(
                None, description='To be used as a dataset parameter value'
            )
            apiVersionNumber: str | None = Field(
                None, description='To be used as a version parameter value'
            )
            apiUrl: AnyUrl | None = Field(
                None, description="The URL describing the dataset's fields"
            )
            apiDocumentationUrl: AnyUrl | None = Field(
                None, description='A URL to the API console for each API'
            )


        class Apis(RootModel[list[Api]]):
            root: list[Api]


        class Event(BaseModel):
            name: str | None = None


        class Result(BaseModel):
            event: Event | None = None
        ```

        <!-- fmt: on -->

---

## `--formatters` {#formatters}

Specify code formatters to apply to generated output.

The `--formatters` flag specifies which code formatters to apply to
the generated Python code. Available formatters are: builtin, black,
isort, ruff-check, ruff-format. The current default is [black, isort].
For projects using Ruff, select --formatters ruff-check ruff-format to match project lint and formatting settings.
Use --formatters builtin when you use no external formatter or prioritize generation speed.
Keep --formatters black isort to preserve existing formatting. Explicit formatters override presets.
The future builtin default reduces installation dependencies and version constraints; Black/isort remain required today.
See the formatter guides for installation and custom-template limitations.

**See also:** [CI/CD Integration](../ci-cd.md), [Formatter behavior](../formatter-behavior.md), [Code Formatting](../formatting.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input pet_simple.json --formatters isort # (1)!
    ```

    1. :material-arrow-left: `--formatters` - the option documented here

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

## `--generate-schema-validators` {#generate-schema-validators}

Generate experimental Pydantic v2 model validators for JSON Schema runtime rules.

The `--generate-schema-validators` option emits schema-derived model validators
for object constraints that cannot be represented as type hints alone, including
minProperties/maxProperties on named object models, patternProperties on
composed object models, required-only oneOf/anyOf groups, simple
if/then/else required-property conditions and the minimum, maximum,
exclusiveMinimum and exclusiveMaximum that their then/else branches put on
properties, uniqueItems array validation, and the JSON type of const and enum
values: a boolean for a numeric value and a number for a boolean one, which
Python's `True == 1` lets through, are rejected.
The oneOf, anyOf and `not` groups of required names that a then or else branch
holds, directly or through its allOf members and a `$ref` within the same
document, are checked for the branch the condition selects, as are the required
names of the branch. A `not` of an anyOf of required-only schemas forbids each
group. A branch with any other form of these keywords, a conditional inside a
branch and a `false` branch get no group check.
A property, array item or map value typed as a class through a `$ref` whose
siblings the draft applies, or through an allOf with a `$ref` member and no model
of its own, is checked for the required names, oneOf, anyOf and `not` groups and
if/then/else branches that sit beside the `$ref`, where the referenced schema
does not hold them itself. The names are the input names of the referenced class
once it is generated, else the names of the schema; with
`--allow-population-by-field-name`, `--alias-generator` or
`--use-serialization-alias` such a site gets no check and a warning that names it. A site in a union that
has another object branch is not checked either.
An object that lists no properties and so has no model of its own (a property,
array item, map or pattern property value, a `$defs` entry written as a
`RootModel` of a mapping, or the root) is checked the same way for its own
required names, oneOf, anyOf and `not` groups and if/then/else branches, by the
names of the input; with the three options above one typed as a union of models
(its oneOf or anyOf branches are classes, however they are composed) is left
unchecked in the same way.
The minContains (1 when absent) and maxContains of a contains are checked by
counting the items the contains schema accepts, read as JSON Schema reads it,
where that schema, its subschemas and the schemas it references hold only type,
const, enum, pattern, minLength, maxLength, minimum, maximum, exclusiveMinimum,
exclusiveMaximum, multipleOf, required, properties, additionalProperties,
minProperties, maxProperties, allOf, anyOf, oneOf, not and a `$ref` within the
same document besides metadata; an item counts once, however many members of an
anyOf it matches. A contains with any other keyword (such as `patternProperties`
or `format`) or a multipleOf that is not an integer gets no count check, nor
does one that reads property names under `--allow-population-by-field-name`. One
with anyOf, oneOf or not gets none with `--no-alias`,
`--use-serialization-alias`, `--external-ref-mapping` or a custom schema runtime
validation helper template, nor in a tuple (`prefixItems`), in a definition
written as a type alias or in one that stays a root model under
`--collapse-root-models`, nor, in OpenAPI 3.1 without
`--read-schema-version-per-document`, with keywords beside a `$ref`. An item
that is not a JSON value, such as a model instance, may match, so it never gets
an array rejected.
The schemas that the then and else branches of an object model give to its
properties are checked, beyond the bounds above, where the if, the branch and
the schemas they reference hold only what a contains may hold. Each
if/then/else is checked against the whole input, so its error stands at the
model, not at the property, and JSON types are strict there: "7" is no integer.
A null counts as a property that may be unset, since a dump writes None for one,
and a value that is not a JSON value may match. An input that gives an aliased
property of the model itself by its field name is not checked. The values inside
a property are read by the names of the schema, so one with field names, as in a
dump without `by_alias`, can be refused. A dump also holds the defaults of the
unset fields and lacks a property that only a branch declares, where the model
drops it: it is refused where the branch refuses such a default or requires such
a property. The branches are not checked with `--no-alias`, `--alias-generator`,
`--use-serialization-alias`, a list of aliases for a name,
`--external-ref-mapping`, `--type-overrides`,
`--read-only-write-only-model-type` or a custom schema runtime validation helper
template, nor, in OpenAPI 3.1 without `--read-schema-version-per-document`, with
keywords beside a `$ref`. With `--allow-population-by-field-name` those that
read names inside a property, or a name that the class spells otherwise, are not
checked.
A warning names the rules of the schema that no generated validator checks, or
checks only in part, such as a `dependentRequired` or a `then` branch with
`items`, with the first places of each. It names a contains with anyOf, oneOf
or not in a definition too, which the class of the definition checks but a
property can take without that class. The warning does not find every such rule.
For example, it leaves out a then or else that a class checks where a value is
typed without that class, such as the values of a map that can also be null, or
the mapping that a `$ref` with other keywords beside it can become. It also
leaves out that only one branch of a `oneOf` typed as a union matches, the
`propertyNames` of a map, and value and type keywords in allOf
members and unions.
This feature is experimental and may change as JSON Schema coverage is expanded.

With standard models and templates, required names absent from generated fields
are checked against the raw object input. This also preserves required names
that are not declared in `properties` when validating overlapping open object
patterns. `--force-optional` retains its existing behavior. Custom base classes,
custom templates, and extra template data retain their previous handling of
undeclared required names.

When generating uniqueItems validation, presence-only conditions or
not-required groups, do not override
`pydantic_v2/schema_runtime_validation_helpers.jinja2`; custom helper overrides
are unsupported there and generation fails fast.
For other schemas, a `--custom-template-dir` that overrides that file gets the
checks 0.106.0 wrote, and generation warns that the oneOf, anyOf and `not`
groups inside a then or else branch, the checks of a site typed as a referenced
class and the groups of a `not` of an anyOf are not generated.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input schema_validators.json --generate-schema-validators --output-model-type pydantic_v2.BaseModel --disable-timestamp # (1)!
    ```

    1. :material-arrow-left: `--generate-schema-validators` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "$defs": {
        "First": {
          "type": "object",
          "properties": {
            "first": {
              "type": "string"
            }
          },
          "required": ["first"]
        },
        "Second": {
          "type": "object",
          "properties": {
            "second": {
              "type": "string"
            }
          },
          "required": ["second"]
        },
        "PatternBag": {
          "type": "object",
          "patternProperties": {
            "^[A-Z][A-Za-z0-9_]*$": {
              "$ref": "#/$defs/Second"
            }
          },
          "additionalProperties": false
        },
        "PatternTarget": {
          "allOf": [
            {
              "$ref": "#/$defs/First"
            },
            {
              "$ref": "#/$defs/PatternBag"
            }
          ]
        },
        "DirectPatternBag": {
          "type": "object",
          "patternProperties": {
            "^item_[0-9]+$": {
              "type": "integer"
            }
          },
          "additionalProperties": false
        },
        "ValidatorOnlyChild": {
          "allOf": [
            {
              "$ref": "#/$defs/First"
            },
            {
              "type": "object",
              "patternProperties": {
                "^extra_[A-Za-z]+$": {
                  "type": "integer"
                }
              },
              "additionalProperties": false
            }
          ]
        },
        "ValidatorOnlyPatternRef": {
          "allOf": [
            {
              "$ref": "#/$defs/First"
            }
          ],
          "patternProperties": {
            "^ref_extra_[A-Za-z]+$": {
              "type": "integer"
            }
          },
          "additionalProperties": false
        },
        "OneOfContact": {
          "type": "object",
          "properties": {
            "email": {
              "type": "string"
            },
            "phone": {
              "type": "string"
            }
          },
          "oneOf": [
            {
              "required": ["email"]
            },
            {
              "required": ["phone"]
            }
          ]
        },
        "AnyOfContact": {
          "type": "object",
          "properties": {
            "email": {
              "type": "string"
            },
            "phone": {
              "type": "string"
            }
          },
          "anyOf": [
            {
              "required": ["email"]
            },
            {
              "required": ["phone"]
            }
          ]
        },
        "ConditionalPayload": {
          "type": "object",
          "properties": {
            "kind": {
              "type": "string"
            }
          },
          "if": {
            "properties": {
              "kind": {
                "const": "metric"
              }
            },
            "required": ["kind"]
          },
          "then": {
            "properties": {
              "metric": {
                "type": "integer"
              }
            },
            "required": ["metric"]
          },
          "else": {
            "properties": {
              "note": {
                "type": "string"
              }
            },
            "required": ["note"]
          }
        },
        "RequiredOnlyGuard": {
          "type": "object",
          "properties": {
            "flag": {
              "type": "string"
            }
          },
          "oneOf": [
            {},
            {
              "required": []
            }
          ]
        }
      },
      "$ref": "#/$defs/PatternTarget"
    }
    ```

    **Output:**

    > **Error:** File not found: jsonschema/schema_validators.py

---

## `--no-formatters` {#no-formatters}

Select no formatter for the generated output.

The `--no-formatters` flag selects none of the `--formatters` choices: neither the default formatters nor those a
preset selects run, while `--custom-formatters` still do. It is the command-line form of `formatters = []` in
pyproject.toml, and `--generate-cli-command` writes that setting as `--no-formatters`.

**Related:** [`--formatters`](#formatters)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input pet_simple.json --no-formatters # (1)!
    ```

    1. :material-arrow-left: `--no-formatters` - the option documented here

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

## `--no-treat-dot-as-module` {#no-treat-dot-as-module}

Keep dots in schema names as underscores for flat output.

The `--no-treat-dot-as-module` flag prevents splitting dotted schema names.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input treat_dot_as_module_single --no-treat-dot-as-module # (1)!
    ```

    1. :material-arrow-left: `--no-treat-dot-as-module` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    # model.schema.json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "User",
      "type": "object",
      "properties": {
        "name": {
          "type": "string"
        },
        "age": {
          "type": "integer"
        }
      },
      "required": ["name"]
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # __init__.py
    # generated by datamodel-codegen:
    #   filename:  treat_dot_as_module_single
    #   timestamp: 2019-07-26T00:00:00+00:00

    # model_schema.py
    # generated by datamodel-codegen:
    #   filename:  model.schema.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from pydantic import BaseModel


    class User(BaseModel):
        name: str
        age: int | None = None
    ```

    <!-- fmt: on -->

---

## `--no-use-type-checking-imports` {#no-use-type-checking-imports}

Keep generated model imports available at runtime when using Ruff fixes.

The `--no-use-type-checking-imports` flag prevents Ruff from moving generated model imports
into `TYPE_CHECKING` blocks. This is useful for modular Pydantic output where referenced
models need to be importable at runtime without calling `model_rebuild()` manually.
In the multi-module Pydantic + `ruff-check` case, runtime imports are preserved by default.
`--use-type-checking-imports` opts back into the old TYPE_CHECKING-only behavior, which can
require manual `model_rebuild()` calls for cross-module runtime references.

**Related:** [`--formatters`](#formatters), [`--use-exact-imports`](#use-exact-imports), [`--use-type-checking-imports`](#use-type-checking-imports)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input modular.yaml --output-model-type pydantic_v2.BaseModel --formatters ruff-check ruff-format --no-use-type-checking-imports --disable-timestamp # (1)!
    ```

    1. :material-arrow-left: `--no-use-type-checking-imports` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```yaml
    openapi: "3.0.0"
    info:
      version: 1.0.0
      title: Modular Swagger Petstore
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
                    $ref: "#/components/schemas/collections.Pets"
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
                    $ref: "#/components/schemas/collections.Pets"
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
        models.Species:
          type: string
          enum:
            - dog
            - cat
            - snake
        models.Pet:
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
            species:
              $ref: '#/components/schemas/models.Species'
        models.User:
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
        collections.Pets:
          type: array
          items:
            $ref: "#/components/schemas/models.Pet"
        collections.Users:
          type: array
          items:
            $ref: "#/components/schemas/models.User"
        optional:
          type: string
        Id:
          type: string
        collections.Rules:
          type: array
          items:
            type: string
        Error:
          required:
            - code
            - message
          properties:
            code:
              type: integer
              format: int32
            message:
              type: string
        collections.apis:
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
              stage:
                type: string
                enum: [
                  "test",
                  "dev",
                  "stg",
                  "prod"
                ]
        models.Event:
          type: object
          properties:
            name:
              anyOf:
                - type: string
                - type: number
                - type: integer
                - type: boolean
                - type: object
                - type: array
                  items:
                    type: string
        Result:
          type: object
          properties:
            event:
              $ref: '#/components/schemas/models.Event'
        foo.bar.Thing:
          properties:
            attributes:
              type: object
        foo.bar.Thang:
          properties:
            attributes:
              type: array
              items:
                type: object
        foo.bar.Clone:
          allOf:
            - $ref: '#/components/schemas/foo.bar.Thing'
            - type: object
              properties:
                others:
                  type: object
                  properties:
                     name:
                       type: string
    
        foo.Tea:
          properties:
            flavour:
              type: string
            id:
              $ref: '#/components/schemas/Id'
        Source:
          properties:
            country:
              type: string
        foo.Cocoa:
          properties:
            quality:
              type: integer
        bar.Field:
          type: string
          example: green
        woo.boo.Chocolate:
          properties:
            flavour:
              type: string
            source:
              $ref: '#/components/schemas/Source'
            cocoa:
              $ref: '#/components/schemas/foo.Cocoa'
            field:
              $ref: '#/components/schemas/bar.Field'
        differentTea:
          type: object
          properties:
            foo:
              $ref: '#/components/schemas/foo.Tea'
            nested:
              $ref: '#/components/schemas/nested.foo.Tea'
        nested.foo.Tea:
          properties:
            flavour:
              type: string
            id:
              $ref: '#/components/schemas/Id'
            self:
              $ref: '#/components/schemas/nested.foo.Tea'
            optional:
              type: array
              items:
                $ref: '#/components/schemas/optional'
        nested.foo.TeaClone:
          properties:
            flavour:
              type: string
            id:
              $ref: '#/components/schemas/Id'
            self:
              $ref: '#/components/schemas/nested.foo.Tea'
            optional:
              type: array
              items:
                $ref: '#/components/schemas/optional'
        nested.foo.List:
          type: array
          items:
            $ref: '#/components/schemas/nested.foo.Tea'
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  _internal

    from __future__ import annotations

    from pydantic import BaseModel, RootModel

    from . import models


    class Optional(RootModel[str]):
        root: str


    class Id(RootModel[str]):
        root: str


    class Error(BaseModel):
        code: int
        message: str


    class Result(BaseModel):
        event: models.Event | None = None


    class Source(BaseModel):
        country: str | None = None


    class DifferentTea(BaseModel):
        foo: Tea | None = None
        nested: Tea_1 | None = None


    class Tea(BaseModel):
        flavour: str | None = None
        id: Id | None = None


    class Cocoa(BaseModel):
        quality: int | None = None


    class Tea_1(BaseModel):
        flavour: str | None = None
        id: Id | None = None
        self: Tea_1 | None = None
        optional: list[Optional] | None = None


    class TeaClone(BaseModel):
        flavour: str | None = None
        id: Id | None = None
        self: Tea_1 | None = None
        optional: list[Optional] | None = None


    class List(RootModel[list[Tea_1]]):
        root: list[Tea_1]


    DifferentTea.model_rebuild()
    Tea_1.model_rebuild()
    ```

    <!-- fmt: on -->

---

## `--rename-submodules-hidden-by-classes` {#rename-submodules-hidden-by-classes}

Rename a submodule named like a class of its package.

A dotted schema name such as `pkg.Warn.Detail` beside `pkg.Warn` writes the class `Warn` in `pkg/__init__.py` and the
module `pkg/Warn.py`. Importing the module binds the name `Warn` of the package to the module in place of the class, so
the models that name either fail to decode. With this option the module, and the modules below it, take the first
free name with trailing underscores (`pkg/Warn_.py`, or `pkg/Warn__.py` beside a module `pkg/Warn_.py`), also where
the directories of a directory input name it; the class keeps its name. The class names are the final ones: where a
later rename gives a class the name of a submodule (`--field-type-collision-strategy rename-type`, an import that
shadows the class, `--collapse-root-models-name-strategy parent`), that submodule is renamed, and a submodule whose
class a later rename moves off its name keeps its name.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input submodule_named_like_package_class.json --output-model-type pydantic_v2.BaseModel --rename-submodules-hidden-by-classes # (1)!
    ```

    1. :material-arrow-left: `--rename-submodules-hidden-by-classes` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "$defs": {
        "pkg.Report": {"type": "object", "properties": {"warn": {"$ref": "#/$defs/pkg.Warn"}}},
        "pkg.Warn": {"type": "object", "properties": {"count": {"type": "integer"}}},
        "pkg.Warn.Detail": {
          "type": "object",
          "properties": {"message": {"type": "string"}, "note": {"$ref": "#/$defs/pkg.Warn.Deep.Note"}}
        },
        "pkg.Warn.Deep.Note": {"type": "object", "properties": {"text": {"type": "string"}}},
        "pkg.Warn_.Other": {"type": "object", "properties": {"flag": {"type": "boolean"}}},
        "pkg.api.Order": {
          "type": "object",
          "properties": {"detail": {"$ref": "#/$defs/pkg.Warn.Detail"}, "other": {"$ref": "#/$defs/pkg.Warn_.Other"}}
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # __init__.py
    # generated by datamodel-codegen:
    #   filename:  submodule_named_like_package_class.json

    from __future__ import annotations

    from typing import Any

    from pydantic import RootModel


    class Model(RootModel[Any]):
        root: Any

    # pkg/Warn_.py
    # generated by datamodel-codegen:
    #   filename:  submodule_named_like_package_class.json

    from __future__ import annotations

    from pydantic import BaseModel


    class Other(BaseModel):
        flag: bool | None = None

    # pkg/Warn__/Deep.py
    # generated by datamodel-codegen:
    #   filename:  submodule_named_like_package_class.json

    from __future__ import annotations

    from pydantic import BaseModel


    class Note(BaseModel):
        text: str | None = None

    # pkg/Warn__/__init__.py
    # generated by datamodel-codegen:
    #   filename:  submodule_named_like_package_class.json

    from __future__ import annotations

    from pydantic import BaseModel

    from . import Deep


    class Detail(BaseModel):
        message: str | None = None
        note: Deep.Note | None = None

    # pkg/__init__.py
    # generated by datamodel-codegen:
    #   filename:  submodule_named_like_package_class.json

    from __future__ import annotations

    from pydantic import BaseModel


    class Warn(BaseModel):
        count: int | None = None


    class Report(BaseModel):
        warn: Warn | None = None

    # pkg/api.py
    # generated by datamodel-codegen:
    #   filename:  submodule_named_like_package_class.json

    from __future__ import annotations

    from pydantic import BaseModel

    from . import Warn_, Warn__


    class Order(BaseModel):
        detail: Warn__.Detail | None = None
        other: Warn_.Other | None = None
    ```

    <!-- fmt: on -->

---

## `--schema-validator-base-class-name` {#schema-validator-base-class-name}

Set the generated shared Pydantic v2 schema runtime validator base class name.

The `--schema-validator-base-class-name` option changes the name of the generated
shared base class that owns schema-derived runtime validators. It is only used when
`--generate-schema-validators` emits shared validator code.

**Related:** [`--generate-schema-validators`](#generate-schema-validators)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input schema_validators_custom_base_class_name.json --generate-schema-validators --schema-validator-base-class-name SharedSchemaValidatorBase --output-model-type pydantic_v2.BaseModel --disable-timestamp # (1)!
    ```

    1. :material-arrow-left: `--schema-validator-base-class-name` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "title": "CustomBaseClassName",
      "type": "object",
      "patternProperties": {
        "^item_[0-9]+$": {
          "type": "integer"
        }
      },
      "additionalProperties": false
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  schema_validators_custom_base_class_name.json

    from __future__ import annotations

    import re
    from collections.abc import Mapping as _Mapping
    from typing import Any, ClassVar

    from pydantic import BaseModel, ConfigDict, TypeAdapter, model_validator


    class SharedSchemaValidatorBase(BaseModel):
        __json_schema_pattern_properties__: ClassVar[tuple[Any, ...]] = ()

        @model_validator(mode='before')
        @classmethod
        def _validate_json_schema_runtime_rules(cls, data: Any) -> Any:
            data = cls._validate_json_schema_pattern_properties(data)
            return data

        @classmethod
        def _validate_json_schema_pattern_properties(cls, data: Any) -> Any:
            if not (isinstance(data, dict) or isinstance(data, _Mapping)):
                return data
            values = data
            for rule in cls.__json_schema_pattern_properties__:
                pattern_adapters = None
                additional_adapter = None
                for key, value in data.items():
                    if key in rule['declared_properties']:
                        continue
                    if any(
                        re.search(pattern, key) for pattern in rule['rejected_patterns']
                    ):
                        raise ValueError(
                            f'Property {key!r} is not allowed by patternProperties'
                        )
                    matched = False
                    for index, (pattern, value_type) in enumerate(
                        rule['pattern_properties'],
                    ):
                        if not re.search(pattern, key):
                            continue
                        matched = True
                        if pattern_adapters is None:
                            pattern_adapters = {}
                        if (adapter := pattern_adapters.get(index)) is None:
                            adapter = TypeAdapter(value_type)
                            pattern_adapters[index] = adapter
                        value = adapter.validate_python(value)
                    if matched:
                        if values is data:
                            values = dict(data)
                        values[key] = value
                        continue
                    if rule['additional_property_type'] is not None:
                        if additional_adapter is None:
                            additional_adapter = TypeAdapter(
                                rule['additional_property_type'],
                            )
                        if values is data:
                            values = dict(data)
                        values[key] = additional_adapter.validate_python(value)
                        continue
                    if not rule['allow_unmatched']:
                        raise ValueError(f'Unexpected property {key!r}')
            return values


    class CustomBaseClassName(SharedSchemaValidatorBase):
        model_config = ConfigDict(
            extra='allow',
        )

        __json_schema_pattern_properties__: ClassVar[tuple[Any, ...]] = (
            {
                'declared_properties': (),
                'rejected_patterns': (),
                'pattern_properties': (('^item_[0-9]+$', int),),
                'additional_property_type': None,
                'allow_unmatched': False,
            },
        )
    ```

    <!-- fmt: on -->

---

## `--schema-validator-check-instances` {#schema-validator-check-instances}

Check a model instance by the schema rules of the model that holds it.

`--generate-schema-validators` (or `--schema-validator-type pydantic-v2`) writes validators for rules that a type
cannot express, such as a `not: {required: ...}` beside a `$ref`, `contains` with `maxContains`, or `uniqueItems`. They
read dicts and JSON text. A value given as an already built model, such as `Order(owner=User(name="a", password="x"))`,
is not read, except that `uniqueItems` compares such values with `==`. With `--schema-validator-check-instances`, the
model that holds the instance also checks it, as the JSON that `model_dump(mode="json", by_alias=True)` writes at that
moment. Dicts and JSON text are checked as before, and the instance itself is kept as it was given.

`model_dump` can leave out the members that were not given (`exclude_unset=True`), the ones that are `None`
(`exclude_none=True`) and the ones equal to their default (`exclude_defaults=True`). The check reads the JSON of each of
these and of each combination, and refuses the call only if every one of them breaks a rule. It does not read the JSON
with all members: there an optional member is always present, as `null`, so a rule that asks for one would never refuse.

Not checked are an instance whose `model_dump` fails, such as one holding bytes that are not text, or returns no dict;
an instance in a set or a generator; one that `model_construct` puts into a model; and an instance that is itself the
input of a model (other than a root model), such as an object that a FastAPI endpoint returns for its `response_model`.

The check runs when the outer model is built, or when a field is assigned under `validate_assignment`, so it also
refuses calls whose final JSON would be valid:

- a member that is only left out when the JSON is written: `order.model_dump(exclude={"owner": {"password"}})`, an
  `include=`, or FastAPI's `response_model_exclude`, where the endpoint then answers with status 500;
- a value that changes after the check: `order.owner.password = None`, `order.model_copy(update=...)`, a validator of
  the field (`before` or `after`, also from `--validators`), or an `after` validator or a serializer of the outer model;
- an instance of a subclass, or of another class under `from_attributes`, with a member that a rule names: the outer
  model writes only the members of the field's own type;
- an instance whose class has its own `model_dump` that writes other members than the outer model does, or ignores the
  `exclude_...` arguments;
- `uniqueItems` with instances that differ only in a `format: password` member, which JSON writes as stars;
- with `--no-alias`, `--serialization-aliases`, or several names for a member in `--aliases`: a rule that asks for a
  name of the schema that the model does not write;
- an instance that is valid only with every member written, such as one that has a required member only as the `null`
  of a member that was not given. Give that `None` yourself and it counts as present.

Clean the object before you put it into the outer model, or leave the option off.

The check writes every held instance as JSON, so building a model from many instances takes several times as long (for
2,000 small ones about 7 ms instead of 1 ms); dicts and JSON text take up to a quarter longer.

With `--allow-population-by-field-name`, which every dated preset sets, the rules beside a `$ref` and the `contains`
rules that name members are not generated and a warning says so, so an instance is not checked by them either. Add
`--no-allow-population-by-field-name` to a preset to generate them.

The option works for `pydantic_v2.BaseModel` output and needs `--generate-schema-validators` or
`--schema-validator-type`. Without them, or where a `--custom-template-dir` writes the validators with its own
`pydantic_v2/schema_runtime_validation_helpers.jinja2`, it has no effect and a warning says so. It cannot be used with
`--use-serialization-alias`. It is experimental, as `--generate-schema-validators` is.

**Option relationships:**

- **Requires:** [`--generate-schema-validators`](template-customization.md#generate-schema-validators) enabled - `--schema-validator-check-instances` has no effect without `--generate-schema-validators` or `--schema-validator-type`.
- **Conflicts:** [`--use-serialization-alias`](field-customization.md#use-serialization-alias) - `--schema-validator-check-instances` can not be used with `--use-serialization-alias`: the rules then name the Python fields, not the members of the JSON.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input schema_validator_check_instances.json --generate-schema-validators --schema-validator-check-instances # (1)!
    ```

    1. :material-arrow-left: `--schema-validator-check-instances` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Order",
      "type": "object",
      "properties": {
        "owner": {
          "allOf": [
            {
              "$ref": "#/$defs/User"
            },
            {
              "not": {
                "required": [
                  "password"
                ]
              }
            }
          ]
        },
        "lines": {
          "type": "array",
          "items": {
            "$ref": "#/$defs/Line"
          },
          "contains": {
            "type": "object",
            "properties": {
              "gift": {
                "const": true
              }
            },
            "required": [
              "gift"
            ]
          },
          "minContains": 0,
          "maxContains": 1
        }
      },
      "$defs": {
        "User": {
          "type": "object",
          "properties": {
            "name": {
              "type": "string"
            },
            "password": {
              "type": "string"
            }
          },
          "required": [
            "name"
          ]
        },
        "Line": {
          "type": "object",
          "properties": {
            "sku": {
              "type": "string"
            },
            "gift": {
              "type": "boolean"
            }
          },
          "required": [
            "sku"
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
        #   filename:  schema_validator_check_instances.json

        from __future__ import annotations

        import re
        from collections.abc import Mapping as _Mapping
        from enum import Enum as _Enum
        from typing import Any, ClassVar

        from pydantic import BaseModel, model_validator


        class _JsonSchemaRuntimeValidationBaseCore(BaseModel):
            @classmethod
            def _validate_json_schema_group_rules(
                cls,
                data: Any,
                group_rules: tuple[Any, ...],
                conditional_rules: tuple[Any, ...],
            ) -> None:
                if not (isinstance(data, dict) or isinstance(data, _Mapping)):
                    return
                for keyword, groups in group_rules:
                    present = sum(
                        all(any(name in data for name in names) for names in group)
                        for group in groups
                    )
                    if keyword == 'oneOf' and present != 1:
                        raise ValueError(
                            'Expected exactly one required property group to be present'
                        )
                    if keyword == 'anyOf' and not present:
                        raise ValueError(
                            'Expected at least one required property group to be present'
                        )
                    if keyword == 'not' and present:
                        raise ValueError('Expected required property group to be absent')
                    if keyword == 'required' and present != len(groups):
                        raise ValueError('Required properties are missing')
                    if keyword == 'conditional' and present != len(groups):
                        raise ValueError('Conditional required properties are missing')
                for rule in conditional_rules:
                    branch = (
                        'then'
                        if cls._json_schema_condition_matches(data, rule['condition'])
                        else 'else'
                    )
                    cls._validate_json_schema_group_rules(
                        data,
                        (
                            ('conditional', rule[f'{branch}_required_groups']),
                            *rule.get(f'{branch}_group_rules', ()),
                        ),
                        (),
                    )

            @classmethod
            def _json_schema_json_value(cls, value: Any) -> Any:
                if isinstance(value, _Enum):
                    return cls._json_schema_json_value(value.value)
                if isinstance(value, (list, tuple)):
                    return type(value)(cls._json_schema_json_value(item) for item in value)
                if isinstance(value, dict) or isinstance(value, _Mapping):
                    return {
                        key: cls._json_schema_json_value(item) for key, item in value.items()
                    }
                return value

            @classmethod
            def _json_schema_conditional_any(cls, value: Any, expected: Any) -> bool:
                value = cls._json_schema_json_value(value)
                return any(cls._json_schema_conditional_equal(value, item) for item in expected)

            @classmethod
            def _json_schema_conditional_equal(cls, value: Any, expected: Any) -> bool:
                match expected:
                    case bool():
                        return isinstance(value, bool) and value == expected
                    case int() | float():
                        return not isinstance(value, bool) and value == expected
                    case dict():
                        return (
                            (isinstance(value, dict) or isinstance(value, _Mapping))
                            and len(value) == len(expected)
                            and all(
                                key in value
                                and cls._json_schema_conditional_equal(value[key], item)
                                for key, item in expected.items()
                            )
                        )
                    case list():
                        return (
                            isinstance(value, list)
                            and len(value) == len(expected)
                            and all(
                                cls._json_schema_conditional_equal(item, other)
                                for item, other in zip(value, expected, strict=True)
                            )
                        )
                return value == expected

            @model_validator(mode='before')
            @classmethod
            def _validate_json_schema_instances(cls, data: Any) -> Any:
                if hasattr(data, 'model_dump') and not cls.__pydantic_root_model__:
                    return data
                rules = (
                    'required_group_rules',
                    'conditional_bounds',
                    'unique_items',
                    'contains',
                    'required_groups_paths',
                )
                errors: list[ValueError] = []
                for form in range(1, 8):
                    if (written := cls._json_schema_written(data, form)) is data:
                        return data
                    try:
                        for rule in rules:
                            if (
                                validate := getattr(cls, f'_validate_json_schema_{rule}', None)
                            ) is not None:
                                validate(written)
                        return data
                    except ValueError as error:
                        errors.append(error)
                raise errors[0]

            @classmethod
            def _json_schema_written(cls, value: Any, form: int) -> Any:
                if value is None or isinstance(value, (str, int, float)):
                    return value
                if hasattr(value, 'model_dump'):
                    unset, none, defaults = bool(form & 1), bool(form & 2), bool(form & 4)
                    left_out = {
                        'exclude_unset': unset,
                        'exclude_none': none,
                        'exclude_defaults': defaults,
                    }
                    try:
                        written = value.model_dump(
                            mode='json', by_alias=True, warnings=False, **left_out
                        )
                    except Exception:  # noqa: BLE001
                        return value
                    return (
                        written
                        if isinstance(written, dict)
                        or getattr(value, '__pydantic_root_model__', False)
                        else value
                    )
                if isinstance(value, (list, tuple)):
                    items = [cls._json_schema_written(item, form) for item in value]
                    return (
                        value
                        if all(item is held for item, held in zip(items, value, strict=True))
                        else items
                    )
                if isinstance(value, dict) or isinstance(value, _Mapping):
                    members = {
                        name: cls._json_schema_written(item, form)
                        for name, item in value.items()
                    }
                    return (
                        value
                        if all(members[name] is item for name, item in value.items())
                        else members
                    )
                return value


        class _JsonSchemaRuntimeValidationBaseCoreContains(
            _JsonSchemaRuntimeValidationBaseCore
        ):
            __json_schema_contains__: ClassVar[tuple[tuple[object, ...], ...]] = ()

            @model_validator(mode='before')
            @classmethod
            def _validate_json_schema_contains(cls, data: Any) -> Any:
                for path, counts in cls.__json_schema_contains__:
                    cls._validate_json_schema_contains_path(data, path, 0, counts)
                return data

            @classmethod
            def _validate_json_schema_contains_path(
                cls,
                value: Any,
                path: tuple[object, ...],
                position: int,
                counts: tuple[object, ...],
            ) -> None:
                if position == len(path):
                    if not isinstance(value, (list, tuple)):
                        return
                    matcher, min_contains, max_contains, refs = counts
                    matches = [
                        cls._json_schema_contains_matches(item, matcher, refs) for item in value
                    ]
                    if (
                        min_contains is not None
                        and len(matches) - matches.count(False) < min_contains
                    ):
                        raise ValueError(
                            f'Expected at least {min_contains} items to match contains'
                        )
                    if max_contains is not None and matches.count(True) > max_contains:
                        raise ValueError(
                            f'Expected at most {max_contains} items to match contains'
                        )
                    return

                match path[position]:
                    case None:
                        if not isinstance(value, (list, tuple)):
                            return
                        for item in value:
                            cls._validate_json_schema_contains_path(
                                item, path, position + 1, counts
                            )
                    case ('__json_schema_array_tail__', int() as start):
                        if not isinstance(value, (list, tuple)):
                            return
                        for item in value[start:]:
                            cls._validate_json_schema_contains_path(
                                item, path, position + 1, counts
                            )
                    case int() as index:
                        if isinstance(value, (list, tuple)) and index < len(value):
                            cls._validate_json_schema_contains_path(
                                value[index], path, position + 1, counts
                            )
                    case '__json_schema_mapping_values__':
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        for item in value.values():
                            cls._validate_json_schema_contains_path(
                                item, path, position + 1, counts
                            )
                    case ('__json_schema_mapping_pattern_values__', str() as pattern, None):
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        for name, item in value.items():
                            if re.search(pattern, name):
                                cls._validate_json_schema_contains_path(
                                    item, path, position + 1, counts
                                )
                    case (
                        '__json_schema_mapping_additional_values__',
                        tuple() as declared_name_groups,
                        tuple() as patterns,
                    ):
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        declared_names = {
                            next((name for name in names if name in value), None)
                            for names in declared_name_groups
                        }
                        for name, item in value.items():
                            if name in declared_names or any(
                                re.search(pattern, name) for pattern in patterns
                            ):
                                continue
                            cls._validate_json_schema_contains_path(
                                item, path, position + 1, counts
                            )
                    case tuple() as input_names:
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        for name in input_names:
                            if name in value:
                                cls._validate_json_schema_contains_path(
                                    value[name], path, position + 1, counts
                                )
                                return

            @classmethod
            def _json_schema_contains_matches(
                cls, item: Any, matcher: tuple[tuple[str, Any], ...], refs: tuple[Any, ...]
            ) -> bool | None:
                item = cls._json_schema_json_value(item)
                if not cls._json_schema_contains_has_kind(item):
                    return None
                return cls._json_schema_contains_match(item, matcher, refs)

            @classmethod
            def _json_schema_contains_has_kind(cls, value: Any) -> bool:
                return value is None or isinstance(
                    value, (bool, int, float, str, list, tuple, dict, _Mapping)
                )

            @classmethod
            def _json_schema_contains_is_json(cls, value: Any) -> bool:
                if value is None or isinstance(value, (bool, int, float, str)):
                    return True
                if isinstance(value, list):
                    return all(cls._json_schema_contains_is_json(item) for item in value)
                if isinstance(value, dict):
                    return all(
                        isinstance(name, str) and cls._json_schema_contains_is_json(item)
                        for name, item in value.items()
                    )
                return False

            @classmethod
            def _json_schema_contains_all(cls, outcomes: list[bool | None]) -> bool | None:
                if False in outcomes:
                    return False
                return None if None in outcomes else True

            @classmethod
            def _json_schema_contains_match(
                cls, item: Any, matcher: Any, refs: tuple[Any, ...]
            ) -> bool | None:
                if isinstance(matcher, bool):
                    return matcher
                return cls._json_schema_contains_all(
                    [
                        cls._json_schema_contains_keyword(item, keyword, expected, refs)
                        for keyword, expected in matcher
                    ]
                )

            @classmethod
            def _json_schema_contains_keyword(
                cls, item: Any, keyword: str, expected: Any, refs: tuple[Any, ...]
            ) -> bool | None:
                number = isinstance(item, (int, float)) and not isinstance(item, bool)
                string = isinstance(item, str)
                mapping = isinstance(item, dict)
                match keyword:
                    case '$ref':
                        return cls._json_schema_contains_match(item, refs[expected], refs)
                    case 'allOf':
                        return cls._json_schema_contains_all(
                            [
                                cls._json_schema_contains_match(item, schema, refs)
                                for schema in expected
                            ]
                        )
                    case _ if not cls._json_schema_contains_has_kind(item):
                        return None
                    case 'type':
                        return any(
                            (name == 'null' and item is None)
                            or (name == 'boolean' and isinstance(item, bool))
                            or (
                                name == 'integer'
                                and number
                                and (isinstance(item, int) or item.is_integer())
                            )
                            or (name == 'number' and number)
                            or (name == 'string' and string)
                            or (name == 'array' and isinstance(item, (list, tuple)))
                            or (
                                name == 'object'
                                and (isinstance(item, dict) or isinstance(item, _Mapping))
                            )
                            for name in expected
                        )
                    case 'const' | 'enum' if not cls._json_schema_contains_is_json(item):
                        return None
                    case 'const':
                        return cls._json_schema_conditional_equal(item, expected)
                    case 'enum':
                        return any(
                            cls._json_schema_conditional_equal(item, value)
                            for value in expected
                        )
                    case 'pattern' | 'minLength' | 'maxLength' if string:
                        return not (
                            (keyword == 'pattern' and not re.search(expected, item))
                            or (keyword == 'minLength' and len(item) < expected)
                            or (keyword == 'maxLength' and len(item) > expected)
                        )
                    case (
                        'minimum'
                        | 'exclusiveMinimum'
                        | 'maximum'
                        | 'exclusiveMaximum'
                        | 'multipleOf'
                    ) if number:
                        return not (
                            (keyword == 'minimum' and item < expected)
                            or (keyword == 'exclusiveMinimum' and item <= expected)
                            or (keyword == 'maximum' and item > expected)
                            or (keyword == 'exclusiveMaximum' and item >= expected)
                            or (
                                keyword == 'multipleOf'
                                and (
                                    not (item / expected).is_integer()
                                    if isinstance(expected, float)
                                    else item % expected != 0
                                )
                            )
                        )
                    case 'required' if mapping:
                        return all(name in item for name in expected)
                    case 'properties' if mapping:
                        return cls._json_schema_contains_all(
                            [
                                cls._json_schema_contains_match(item[name], schema, refs)
                                for name, schema in expected
                                if name in item
                            ]
                        )
                    case 'additionalProperties' if mapping:
                        declared_names, schema = expected
                        return cls._json_schema_contains_all(
                            [
                                (
                                    cls._json_schema_contains_match(value, schema, refs)
                                    if isinstance(name, str)
                                    else None
                                )
                                for name, value in item.items()
                                if name not in declared_names
                            ]
                        )
                    case 'minProperties' | 'maxProperties' if mapping:
                        return not (
                            (keyword == 'minProperties' and len(item) < expected)
                            or (keyword == 'maxProperties' and len(item) > expected)
                        )
                return True


        class _JsonSchemaRuntimeValidationBase(_JsonSchemaRuntimeValidationBaseCoreContains):
            __json_schema_required_groups_paths__: ClassVar[tuple[tuple[object, ...], ...]] = ()

            @model_validator(mode='before')
            @classmethod
            def _validate_json_schema_required_groups_paths(cls, data: Any) -> Any:
                for path, rules in cls.__json_schema_required_groups_paths__:
                    cls._validate_json_schema_required_groups_paths_path(data, path, 0, rules)
                return data

            @classmethod
            def _validate_json_schema_required_groups_paths_path(
                cls,
                value: Any,
                path: tuple[object, ...],
                position: int,
                rules: tuple[object, ...],
            ) -> None:
                if position == len(path):
                    cls._validate_json_schema_group_rules(value, *rules)
                    return

                match path[position]:
                    case None:
                        if not isinstance(value, (list, tuple)):
                            return
                        for item in value:
                            cls._validate_json_schema_required_groups_paths_path(
                                item, path, position + 1, rules
                            )
                    case ('__json_schema_array_tail__', int() as start):
                        if not isinstance(value, (list, tuple)):
                            return
                        for item in value[start:]:
                            cls._validate_json_schema_required_groups_paths_path(
                                item, path, position + 1, rules
                            )
                    case int() as index:
                        if isinstance(value, (list, tuple)) and index < len(value):
                            cls._validate_json_schema_required_groups_paths_path(
                                value[index], path, position + 1, rules
                            )
                    case '__json_schema_mapping_values__':
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        for item in value.values():
                            cls._validate_json_schema_required_groups_paths_path(
                                item, path, position + 1, rules
                            )
                    case ('__json_schema_mapping_pattern_values__', str() as pattern, None):
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        for name, item in value.items():
                            if re.search(pattern, name):
                                cls._validate_json_schema_required_groups_paths_path(
                                    item, path, position + 1, rules
                                )
                    case (
                        '__json_schema_mapping_additional_values__',
                        tuple() as declared_name_groups,
                        tuple() as patterns,
                    ):
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        declared_names = {
                            next((name for name in names if name in value), None)
                            for names in declared_name_groups
                        }
                        for name, item in value.items():
                            if name in declared_names or any(
                                re.search(pattern, name) for pattern in patterns
                            ):
                                continue
                            cls._validate_json_schema_required_groups_paths_path(
                                item, path, position + 1, rules
                            )
                    case tuple() as input_names:
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        for name in input_names:
                            if name in value:
                                cls._validate_json_schema_required_groups_paths_path(
                                    value[name], path, position + 1, rules
                                )
                                return


        class User(BaseModel):
            name: str
            password: str | None = None


        class Line(BaseModel):
            sku: str
            gift: bool | None = None


        class Order(_JsonSchemaRuntimeValidationBase):
            __json_schema_contains__: ClassVar[tuple[tuple[object, ...], ...]] = (
                (
                    (('lines',),),
                    (
                        (
                            ('type', ('object',)),
                            ('required', ('gift',)),
                            ('properties', (('gift', (('const', True),)),)),
                        ),
                        None,
                        1,
                        (),
                    ),
                ),
            )

            __json_schema_required_groups_paths__: ClassVar[tuple[tuple[object, ...], ...]] = (
                ((('owner',),), ((('not', ((('password',),),)),), ())),
            )

            owner: User | None = None
            lines: list[Line] | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  schema_validator_check_instances.json

        from __future__ import annotations

        import re
        from collections.abc import Mapping as _Mapping
        from enum import Enum as _Enum
        from typing import Any, ClassVar

        from pydantic import BaseModel, model_validator


        class _JsonSchemaRuntimeValidationBaseCore(BaseModel):
            @classmethod
            def _validate_json_schema_group_rules(
                cls,
                data: Any,
                group_rules: tuple[Any, ...],
                conditional_rules: tuple[Any, ...],
            ) -> None:
                if not (isinstance(data, dict) or isinstance(data, _Mapping)):
                    return
                for keyword, groups in group_rules:
                    present = sum(
                        all(any(name in data for name in names) for names in group)
                        for group in groups
                    )
                    if keyword == 'oneOf' and present != 1:
                        raise ValueError(
                            'Expected exactly one required property group to be present'
                        )
                    if keyword == 'anyOf' and not present:
                        raise ValueError(
                            'Expected at least one required property group to be present'
                        )
                    if keyword == 'not' and present:
                        raise ValueError('Expected required property group to be absent')
                    if keyword == 'required' and present != len(groups):
                        raise ValueError('Required properties are missing')
                    if keyword == 'conditional' and present != len(groups):
                        raise ValueError('Conditional required properties are missing')
                for rule in conditional_rules:
                    branch = (
                        'then'
                        if cls._json_schema_condition_matches(data, rule['condition'])
                        else 'else'
                    )
                    cls._validate_json_schema_group_rules(
                        data,
                        (
                            ('conditional', rule[f'{branch}_required_groups']),
                            *rule.get(f'{branch}_group_rules', ()),
                        ),
                        (),
                    )

            @classmethod
            def _json_schema_json_value(cls, value: Any) -> Any:
                if isinstance(value, _Enum):
                    return cls._json_schema_json_value(value.value)
                if isinstance(value, (list, tuple)):
                    return type(value)(cls._json_schema_json_value(item) for item in value)
                if isinstance(value, dict) or isinstance(value, _Mapping):
                    return {
                        key: cls._json_schema_json_value(item) for key, item in value.items()
                    }
                return value

            @classmethod
            def _json_schema_conditional_any(cls, value: Any, expected: Any) -> bool:
                value = cls._json_schema_json_value(value)
                return any(cls._json_schema_conditional_equal(value, item) for item in expected)

            @classmethod
            def _json_schema_conditional_equal(cls, value: Any, expected: Any) -> bool:
                match expected:
                    case bool():
                        return isinstance(value, bool) and value == expected
                    case int() | float():
                        return not isinstance(value, bool) and value == expected
                    case dict():
                        return (
                            (isinstance(value, dict) or isinstance(value, _Mapping))
                            and len(value) == len(expected)
                            and all(
                                key in value
                                and cls._json_schema_conditional_equal(value[key], item)
                                for key, item in expected.items()
                            )
                        )
                    case list():
                        return (
                            isinstance(value, list)
                            and len(value) == len(expected)
                            and all(
                                cls._json_schema_conditional_equal(item, other)
                                for item, other in zip(value, expected, strict=True)
                            )
                        )
                return value == expected


        class _JsonSchemaRuntimeValidationBaseCoreContains(
            _JsonSchemaRuntimeValidationBaseCore
        ):
            __json_schema_contains__: ClassVar[tuple[tuple[object, ...], ...]] = ()

            @model_validator(mode='before')
            @classmethod
            def _validate_json_schema_contains(cls, data: Any) -> Any:
                for path, counts in cls.__json_schema_contains__:
                    cls._validate_json_schema_contains_path(data, path, 0, counts)
                return data

            @classmethod
            def _validate_json_schema_contains_path(
                cls,
                value: Any,
                path: tuple[object, ...],
                position: int,
                counts: tuple[object, ...],
            ) -> None:
                if position == len(path):
                    if not isinstance(value, (list, tuple)):
                        return
                    matcher, min_contains, max_contains, refs = counts
                    matches = [
                        cls._json_schema_contains_matches(item, matcher, refs) for item in value
                    ]
                    if (
                        min_contains is not None
                        and len(matches) - matches.count(False) < min_contains
                    ):
                        raise ValueError(
                            f'Expected at least {min_contains} items to match contains'
                        )
                    if max_contains is not None and matches.count(True) > max_contains:
                        raise ValueError(
                            f'Expected at most {max_contains} items to match contains'
                        )
                    return

                match path[position]:
                    case None:
                        if not isinstance(value, (list, tuple)):
                            return
                        for item in value:
                            cls._validate_json_schema_contains_path(
                                item, path, position + 1, counts
                            )
                    case ('__json_schema_array_tail__', int() as start):
                        if not isinstance(value, (list, tuple)):
                            return
                        for item in value[start:]:
                            cls._validate_json_schema_contains_path(
                                item, path, position + 1, counts
                            )
                    case int() as index:
                        if isinstance(value, (list, tuple)) and index < len(value):
                            cls._validate_json_schema_contains_path(
                                value[index], path, position + 1, counts
                            )
                    case '__json_schema_mapping_values__':
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        for item in value.values():
                            cls._validate_json_schema_contains_path(
                                item, path, position + 1, counts
                            )
                    case ('__json_schema_mapping_pattern_values__', str() as pattern, None):
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        for name, item in value.items():
                            if re.search(pattern, name):
                                cls._validate_json_schema_contains_path(
                                    item, path, position + 1, counts
                                )
                    case (
                        '__json_schema_mapping_additional_values__',
                        tuple() as declared_name_groups,
                        tuple() as patterns,
                    ):
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        declared_names = {
                            next((name for name in names if name in value), None)
                            for names in declared_name_groups
                        }
                        for name, item in value.items():
                            if name in declared_names or any(
                                re.search(pattern, name) for pattern in patterns
                            ):
                                continue
                            cls._validate_json_schema_contains_path(
                                item, path, position + 1, counts
                            )
                    case tuple() as input_names:
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        for name in input_names:
                            if name in value:
                                cls._validate_json_schema_contains_path(
                                    value[name], path, position + 1, counts
                                )
                                return

            @classmethod
            def _json_schema_contains_matches(
                cls, item: Any, matcher: tuple[tuple[str, Any], ...], refs: tuple[Any, ...]
            ) -> bool | None:
                item = cls._json_schema_json_value(item)
                if not cls._json_schema_contains_has_kind(item):
                    return None
                return cls._json_schema_contains_match(item, matcher, refs)

            @classmethod
            def _json_schema_contains_has_kind(cls, value: Any) -> bool:
                return value is None or isinstance(
                    value, (bool, int, float, str, list, tuple, dict, _Mapping)
                )

            @classmethod
            def _json_schema_contains_is_json(cls, value: Any) -> bool:
                if value is None or isinstance(value, (bool, int, float, str)):
                    return True
                if isinstance(value, list):
                    return all(cls._json_schema_contains_is_json(item) for item in value)
                if isinstance(value, dict):
                    return all(
                        isinstance(name, str) and cls._json_schema_contains_is_json(item)
                        for name, item in value.items()
                    )
                return False

            @classmethod
            def _json_schema_contains_all(cls, outcomes: list[bool | None]) -> bool | None:
                if False in outcomes:
                    return False
                return None if None in outcomes else True

            @classmethod
            def _json_schema_contains_match(
                cls, item: Any, matcher: Any, refs: tuple[Any, ...]
            ) -> bool | None:
                if isinstance(matcher, bool):
                    return matcher
                return cls._json_schema_contains_all(
                    [
                        cls._json_schema_contains_keyword(item, keyword, expected, refs)
                        for keyword, expected in matcher
                    ]
                )

            @classmethod
            def _json_schema_contains_keyword(
                cls, item: Any, keyword: str, expected: Any, refs: tuple[Any, ...]
            ) -> bool | None:
                number = isinstance(item, (int, float)) and not isinstance(item, bool)
                string = isinstance(item, str)
                mapping = isinstance(item, dict)
                match keyword:
                    case '$ref':
                        return cls._json_schema_contains_match(item, refs[expected], refs)
                    case 'allOf':
                        return cls._json_schema_contains_all(
                            [
                                cls._json_schema_contains_match(item, schema, refs)
                                for schema in expected
                            ]
                        )
                    case _ if not cls._json_schema_contains_has_kind(item):
                        return None
                    case 'type':
                        return any(
                            (name == 'null' and item is None)
                            or (name == 'boolean' and isinstance(item, bool))
                            or (
                                name == 'integer'
                                and number
                                and (isinstance(item, int) or item.is_integer())
                            )
                            or (name == 'number' and number)
                            or (name == 'string' and string)
                            or (name == 'array' and isinstance(item, (list, tuple)))
                            or (
                                name == 'object'
                                and (isinstance(item, dict) or isinstance(item, _Mapping))
                            )
                            for name in expected
                        )
                    case 'const' | 'enum' if not cls._json_schema_contains_is_json(item):
                        return None
                    case 'const':
                        return cls._json_schema_conditional_equal(item, expected)
                    case 'enum':
                        return any(
                            cls._json_schema_conditional_equal(item, value)
                            for value in expected
                        )
                    case 'pattern' | 'minLength' | 'maxLength' if string:
                        return not (
                            (keyword == 'pattern' and not re.search(expected, item))
                            or (keyword == 'minLength' and len(item) < expected)
                            or (keyword == 'maxLength' and len(item) > expected)
                        )
                    case (
                        'minimum'
                        | 'exclusiveMinimum'
                        | 'maximum'
                        | 'exclusiveMaximum'
                        | 'multipleOf'
                    ) if number:
                        return not (
                            (keyword == 'minimum' and item < expected)
                            or (keyword == 'exclusiveMinimum' and item <= expected)
                            or (keyword == 'maximum' and item > expected)
                            or (keyword == 'exclusiveMaximum' and item >= expected)
                            or (
                                keyword == 'multipleOf'
                                and (
                                    not (item / expected).is_integer()
                                    if isinstance(expected, float)
                                    else item % expected != 0
                                )
                            )
                        )
                    case 'required' if mapping:
                        return all(name in item for name in expected)
                    case 'properties' if mapping:
                        return cls._json_schema_contains_all(
                            [
                                cls._json_schema_contains_match(item[name], schema, refs)
                                for name, schema in expected
                                if name in item
                            ]
                        )
                    case 'additionalProperties' if mapping:
                        declared_names, schema = expected
                        return cls._json_schema_contains_all(
                            [
                                (
                                    cls._json_schema_contains_match(value, schema, refs)
                                    if isinstance(name, str)
                                    else None
                                )
                                for name, value in item.items()
                                if name not in declared_names
                            ]
                        )
                    case 'minProperties' | 'maxProperties' if mapping:
                        return not (
                            (keyword == 'minProperties' and len(item) < expected)
                            or (keyword == 'maxProperties' and len(item) > expected)
                        )
                return True


        class _JsonSchemaRuntimeValidationBase(_JsonSchemaRuntimeValidationBaseCoreContains):
            __json_schema_required_groups_paths__: ClassVar[tuple[tuple[object, ...], ...]] = ()

            @model_validator(mode='before')
            @classmethod
            def _validate_json_schema_required_groups_paths(cls, data: Any) -> Any:
                for path, rules in cls.__json_schema_required_groups_paths__:
                    cls._validate_json_schema_required_groups_paths_path(data, path, 0, rules)
                return data

            @classmethod
            def _validate_json_schema_required_groups_paths_path(
                cls,
                value: Any,
                path: tuple[object, ...],
                position: int,
                rules: tuple[object, ...],
            ) -> None:
                if position == len(path):
                    cls._validate_json_schema_group_rules(value, *rules)
                    return

                match path[position]:
                    case None:
                        if not isinstance(value, (list, tuple)):
                            return
                        for item in value:
                            cls._validate_json_schema_required_groups_paths_path(
                                item, path, position + 1, rules
                            )
                    case ('__json_schema_array_tail__', int() as start):
                        if not isinstance(value, (list, tuple)):
                            return
                        for item in value[start:]:
                            cls._validate_json_schema_required_groups_paths_path(
                                item, path, position + 1, rules
                            )
                    case int() as index:
                        if isinstance(value, (list, tuple)) and index < len(value):
                            cls._validate_json_schema_required_groups_paths_path(
                                value[index], path, position + 1, rules
                            )
                    case '__json_schema_mapping_values__':
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        for item in value.values():
                            cls._validate_json_schema_required_groups_paths_path(
                                item, path, position + 1, rules
                            )
                    case ('__json_schema_mapping_pattern_values__', str() as pattern, None):
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        for name, item in value.items():
                            if re.search(pattern, name):
                                cls._validate_json_schema_required_groups_paths_path(
                                    item, path, position + 1, rules
                                )
                    case (
                        '__json_schema_mapping_additional_values__',
                        tuple() as declared_name_groups,
                        tuple() as patterns,
                    ):
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        declared_names = {
                            next((name for name in names if name in value), None)
                            for names in declared_name_groups
                        }
                        for name, item in value.items():
                            if name in declared_names or any(
                                re.search(pattern, name) for pattern in patterns
                            ):
                                continue
                            cls._validate_json_schema_required_groups_paths_path(
                                item, path, position + 1, rules
                            )
                    case tuple() as input_names:
                        if not (isinstance(value, dict) or isinstance(value, _Mapping)):
                            return
                        for name in input_names:
                            if name in value:
                                cls._validate_json_schema_required_groups_paths_path(
                                    value[name], path, position + 1, rules
                                )
                                return


        class User(BaseModel):
            name: str
            password: str | None = None


        class Line(BaseModel):
            sku: str
            gift: bool | None = None


        class Order(_JsonSchemaRuntimeValidationBase):
            __json_schema_contains__: ClassVar[tuple[tuple[object, ...], ...]] = (
                (
                    (('lines',),),
                    (
                        (
                            ('type', ('object',)),
                            ('required', ('gift',)),
                            ('properties', (('gift', (('const', True),)),)),
                        ),
                        None,
                        1,
                        (),
                    ),
                ),
            )

            __json_schema_required_groups_paths__: ClassVar[tuple[tuple[object, ...], ...]] = (
                ((('owner',),), ((('not', ((('password',),),)),), ())),
            )

            owner: User | None = None
            lines: list[Line] | None = None
        ```

        <!-- fmt: on -->

---

## `--schema-validator-type` {#schema-validator-type}

Select the schema-derived runtime validator backend.

The `--schema-validator-type pydantic-v2` option enables the current generated
Pydantic v2 model-validator backend for JSON Schema rules that cannot be
represented as type hints alone. The explicit type keeps the CLI ready for
additional validator backends without adding them in this release.

**Related:** [`--generate-schema-validators`](#generate-schema-validators)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input schema_validators.json --schema-validator-type pydantic-v2 --output-model-type pydantic_v2.BaseModel --disable-timestamp # (1)!
    ```

    1. :material-arrow-left: `--schema-validator-type` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "$defs": {
        "First": {
          "type": "object",
          "properties": {
            "first": {
              "type": "string"
            }
          },
          "required": ["first"]
        },
        "Second": {
          "type": "object",
          "properties": {
            "second": {
              "type": "string"
            }
          },
          "required": ["second"]
        },
        "PatternBag": {
          "type": "object",
          "patternProperties": {
            "^[A-Z][A-Za-z0-9_]*$": {
              "$ref": "#/$defs/Second"
            }
          },
          "additionalProperties": false
        },
        "PatternTarget": {
          "allOf": [
            {
              "$ref": "#/$defs/First"
            },
            {
              "$ref": "#/$defs/PatternBag"
            }
          ]
        },
        "DirectPatternBag": {
          "type": "object",
          "patternProperties": {
            "^item_[0-9]+$": {
              "type": "integer"
            }
          },
          "additionalProperties": false
        },
        "ValidatorOnlyChild": {
          "allOf": [
            {
              "$ref": "#/$defs/First"
            },
            {
              "type": "object",
              "patternProperties": {
                "^extra_[A-Za-z]+$": {
                  "type": "integer"
                }
              },
              "additionalProperties": false
            }
          ]
        },
        "ValidatorOnlyPatternRef": {
          "allOf": [
            {
              "$ref": "#/$defs/First"
            }
          ],
          "patternProperties": {
            "^ref_extra_[A-Za-z]+$": {
              "type": "integer"
            }
          },
          "additionalProperties": false
        },
        "OneOfContact": {
          "type": "object",
          "properties": {
            "email": {
              "type": "string"
            },
            "phone": {
              "type": "string"
            }
          },
          "oneOf": [
            {
              "required": ["email"]
            },
            {
              "required": ["phone"]
            }
          ]
        },
        "AnyOfContact": {
          "type": "object",
          "properties": {
            "email": {
              "type": "string"
            },
            "phone": {
              "type": "string"
            }
          },
          "anyOf": [
            {
              "required": ["email"]
            },
            {
              "required": ["phone"]
            }
          ]
        },
        "ConditionalPayload": {
          "type": "object",
          "properties": {
            "kind": {
              "type": "string"
            }
          },
          "if": {
            "properties": {
              "kind": {
                "const": "metric"
              }
            },
            "required": ["kind"]
          },
          "then": {
            "properties": {
              "metric": {
                "type": "integer"
              }
            },
            "required": ["metric"]
          },
          "else": {
            "properties": {
              "note": {
                "type": "string"
              }
            },
            "required": ["note"]
          }
        },
        "RequiredOnlyGuard": {
          "type": "object",
          "properties": {
            "flag": {
              "type": "string"
            }
          },
          "oneOf": [
            {},
            {
              "required": []
            }
          ]
        }
      },
      "$ref": "#/$defs/PatternTarget"
    }
    ```

    **Output:**

    > **Error:** File not found: jsonschema/schema_validators.py

---

## `--strict-dotted-module-names` {#strict-dotted-module-names}

Require canonical Python identifiers when inferring dotted module paths.

The `--strict-dotted-module-names` flag applies only to automatic module inference.

**See also:** [Module Structure and Exports](../module-exports.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input invalid_dotted_schema_name.yaml --strict-dotted-module-names # (1)!
    ```

    1. :material-arrow-left: `--strict-dotted-module-names` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```yaml
    openapi: 3.0.0
    info:
      title: Invalid dotted schema name
      version: 1.0.0
    paths: {}
    components:
      schemas:
        Shipment:
          type: object
          properties:
            trackingNumber:
              type: string
        SaveTrifectaV2.1:
          type: object
          properties:
            shipment:
              type: object
              properties:
                trackingNumber:
                  type: string
        SaveRequest:
          type: object
          properties:
            shipment:
              $ref: '#/components/schemas/Shipment'
            trifecta:
              $ref: '#/components/schemas/SaveTrifectaV2.1'
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  invalid_dotted_schema_name.yaml
    #   timestamp: 1985-10-26T08:21:00+00:00

    from __future__ import annotations

    from pydantic import BaseModel


    class Shipment(BaseModel):
        trackingNumber: str | None = None


    class SaveTrifectaV21(BaseModel):
        shipment: Shipment | None = None


    class SaveRequest(BaseModel):
        shipment: Shipment | None = None
        trifecta: SaveTrifectaV21 | None = None
    ```

    <!-- fmt: on -->

---

## `--treat-dot-as-module` {#treat-dot-as-module}

Treat dots in schema names as module separators.

The `--treat-dot-as-module` flag configures the code generation behavior.

**See also:** [Module Structure and Exports](../module-exports.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input treat_dot_as_module_single --treat-dot-as-module # (1)!
    ```

    1. :material-arrow-left: `--treat-dot-as-module` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    # model.schema.json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "User",
      "type": "object",
      "properties": {
        "name": {
          "type": "string"
        },
        "age": {
          "type": "integer"
        }
      },
      "required": ["name"]
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # __init__.py
    # generated by datamodel-codegen:
    #   filename:  treat_dot_as_module_single
    #   timestamp: 2019-07-26T00:00:00+00:00

    # model/__init__.py
    # generated by datamodel-codegen:
    #   filename:  treat_dot_as_module_single
    #   timestamp: 2019-07-26T00:00:00+00:00

    # model/schema.py
    # generated by datamodel-codegen:
    #   filename:  model.schema.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from pydantic import BaseModel


    class User(BaseModel):
        name: str
        age: int | None = None
    ```

    <!-- fmt: on -->

---

## `--use-double-quotes` {#use-double-quotes}

Use double quotes for string literals in generated code.

The --use-double-quotes option formats all string literals in the generated
Python code with double quotes instead of the default single quotes. This
helps maintain consistency with codebases that prefer double-quote formatting.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input all_of_any_of_base_class_ref.json --use-double-quotes # (1)!
    ```

    1. :material-arrow-left: `--use-double-quotes` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$id": "https://example.com/schemas/MapState.json",
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "MapState",
      "allOf": [
        {
          "anyOf": [
            {
              "type": "object",
              "properties": {
                "latitude": {"type": "number", "minimum": -90, "maximum": 90},
                "longitude": {"type": "number", "minimum": -180, "maximum": 180},
                "zoom": {"type": "number", "minimum": 0, "maximum": 25, "default": 0},
                "bearing": {"type": "number"},
                "pitch": {"type": "number", "minimum": 0, "exclusiveMaximum": 90},
                "dragRotate": {"type": "boolean"},
                "mapSplitMode": {"type": "string", "const": "SINGLE_MAP"},
                "isSplit": {"type": "boolean", "const": false, "default": false}
              },
              "required": ["latitude", "longitude", "pitch", "mapSplitMode"]
            },
            {
              "type": "object",
              "properties": {
                "latitude": {"$ref": "#/allOf/0/anyOf/0/properties/latitude"},
                "longitude": {"$ref": "#/allOf/0/anyOf/0/properties/longitude"},
                "zoom": {"$ref": "#/allOf/0/anyOf/0/properties/zoom"},
                "bearing": {"$ref": "#/allOf/0/anyOf/0/properties/bearing"},
                "pitch": {"$ref": "#/allOf/0/anyOf/0/properties/pitch"},
                "dragRotate": {"$ref": "#/allOf/0/anyOf/0/properties/dragRotate"},
                "mapSplitMode": {"type": "string", "const": "SWIPE_COMPARE"},
                "isSplit": {"type": "boolean", "const": true, "default": true}
              },
              "required": ["latitude", "longitude", "pitch", "mapSplitMode"]
            }
          ]
        },
        {
          "anyOf": [
            {
              "type": "object",
              "properties": {
                "mapViewMode": {"type": "string", "const": "MODE_2D"}
              },
              "required": ["mapViewMode"]
            },
            {
              "type": "object",
              "properties": {
                "mapViewMode": {"type": "string", "const": "MODE_3D"}
              },
              "required": ["mapViewMode"]
            }
          ]
        }
      ]
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  all_of_any_of_base_class_ref.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from typing import Literal

    from pydantic import BaseModel, Field, RootModel, confloat


    class MapState1(BaseModel):
        map_view_mode: Literal["MODE_2D"] = Field(..., alias="mapViewMode")


    class MapState2(BaseModel):
        latitude: Latitude
        longitude: Longitude
        zoom: Zoom | None = Field(0, validate_default=True)
        bearing: Bearing | None = None
        pitch: Pitch
        drag_rotate: DragRotate | None = Field(None, alias="dragRotate")
        map_split_mode: Literal["SWIPE_COMPARE"] = Field(..., alias="mapSplitMode")
        is_split: Literal[True] = Field(True, alias="isSplit")


    class MapState3(BaseModel):
        pass


    class MapState4(MapState1, MapState3):
        pass


    class MapState5(MapState2, MapState3):
        pass


    class MapState6(MapState4):
        pass


    class MapState7(MapState5):
        pass


    class MapState(RootModel[MapState4 | MapState5 | MapState6 | MapState7]):
        root: MapState4 | MapState5 | MapState6 | MapState7 = Field(..., title="MapState")


    class Bearing(RootModel[float]):
        root: float


    class DragRotate(RootModel[bool]):
        root: bool


    class Latitude(RootModel[confloat(ge=-90.0, le=90.0)]):
        root: confloat(ge=-90.0, le=90.0)


    class Longitude(RootModel[confloat(ge=-180.0, le=180.0)]):
        root: confloat(ge=-180.0, le=180.0)


    class Pitch(RootModel[confloat(ge=0.0, lt=90.0)]):
        root: confloat(ge=0.0, lt=90.0)


    class Zoom(RootModel[confloat(ge=0.0, le=25.0)]):
        root: confloat(ge=0.0, le=25.0) = 0


    MapState2.model_rebuild()
    MapState5.model_rebuild()
    MapState7.model_rebuild()
    MapState.model_rebuild()
    ```

    <!-- fmt: on -->

---

## `--use-exact-imports` {#use-exact-imports}

Import exact types instead of modules.

The `--use-exact-imports` flag changes import style from module imports
to exact type imports. For example, instead of `from . import foo` then
`foo.Bar`, it generates `from .foo import Bar`. This can make the generated
code more explicit and easier to read.

Note: This option primarily affects modular output where imports between
modules are generated. For single-file output, the difference is minimal.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input pet_simple.json --use-exact-imports # (1)!
    ```

    1. :material-arrow-left: `--use-exact-imports` - the option documented here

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

## `--use-type-checking-imports` {#use-type-checking-imports}

Allow Ruff to move typing-only imports into TYPE_CHECKING blocks.

The `--use-type-checking-imports` flag explicitly re-enables Ruff's TYPE_CHECKING import moves
for multi-module Pydantic output where runtime imports might otherwise be preserved by default.

**Related:** [`--formatters`](#formatters), [`--no-use-type-checking-imports`](#no-use-type-checking-imports), [`--use-exact-imports`](#use-exact-imports)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input modular.yaml --output-model-type pydantic_v2.BaseModel --formatters ruff-check ruff-format --use-type-checking-imports --disable-timestamp # (1)!
    ```

    1. :material-arrow-left: `--use-type-checking-imports` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```yaml
    openapi: "3.0.0"
    info:
      version: 1.0.0
      title: Modular Swagger Petstore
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
                    $ref: "#/components/schemas/collections.Pets"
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
                    $ref: "#/components/schemas/collections.Pets"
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
        models.Species:
          type: string
          enum:
            - dog
            - cat
            - snake
        models.Pet:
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
            species:
              $ref: '#/components/schemas/models.Species'
        models.User:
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
        collections.Pets:
          type: array
          items:
            $ref: "#/components/schemas/models.Pet"
        collections.Users:
          type: array
          items:
            $ref: "#/components/schemas/models.User"
        optional:
          type: string
        Id:
          type: string
        collections.Rules:
          type: array
          items:
            type: string
        Error:
          required:
            - code
            - message
          properties:
            code:
              type: integer
              format: int32
            message:
              type: string
        collections.apis:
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
              stage:
                type: string
                enum: [
                  "test",
                  "dev",
                  "stg",
                  "prod"
                ]
        models.Event:
          type: object
          properties:
            name:
              anyOf:
                - type: string
                - type: number
                - type: integer
                - type: boolean
                - type: object
                - type: array
                  items:
                    type: string
        Result:
          type: object
          properties:
            event:
              $ref: '#/components/schemas/models.Event'
        foo.bar.Thing:
          properties:
            attributes:
              type: object
        foo.bar.Thang:
          properties:
            attributes:
              type: array
              items:
                type: object
        foo.bar.Clone:
          allOf:
            - $ref: '#/components/schemas/foo.bar.Thing'
            - type: object
              properties:
                others:
                  type: object
                  properties:
                     name:
                       type: string
    
        foo.Tea:
          properties:
            flavour:
              type: string
            id:
              $ref: '#/components/schemas/Id'
        Source:
          properties:
            country:
              type: string
        foo.Cocoa:
          properties:
            quality:
              type: integer
        bar.Field:
          type: string
          example: green
        woo.boo.Chocolate:
          properties:
            flavour:
              type: string
            source:
              $ref: '#/components/schemas/Source'
            cocoa:
              $ref: '#/components/schemas/foo.Cocoa'
            field:
              $ref: '#/components/schemas/bar.Field'
        differentTea:
          type: object
          properties:
            foo:
              $ref: '#/components/schemas/foo.Tea'
            nested:
              $ref: '#/components/schemas/nested.foo.Tea'
        nested.foo.Tea:
          properties:
            flavour:
              type: string
            id:
              $ref: '#/components/schemas/Id'
            self:
              $ref: '#/components/schemas/nested.foo.Tea'
            optional:
              type: array
              items:
                $ref: '#/components/schemas/optional'
        nested.foo.TeaClone:
          properties:
            flavour:
              type: string
            id:
              $ref: '#/components/schemas/Id'
            self:
              $ref: '#/components/schemas/nested.foo.Tea'
            optional:
              type: array
              items:
                $ref: '#/components/schemas/optional'
        nested.foo.List:
          type: array
          items:
            $ref: '#/components/schemas/nested.foo.Tea'
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  _internal

    from __future__ import annotations

    from typing import TYPE_CHECKING

    from pydantic import BaseModel, RootModel

    if TYPE_CHECKING:
        from . import models


    class Optional(RootModel[str]):
        root: str


    class Id(RootModel[str]):
        root: str


    class Error(BaseModel):
        code: int
        message: str


    class Result(BaseModel):
        event: models.Event | None = None


    class Source(BaseModel):
        country: str | None = None


    class DifferentTea(BaseModel):
        foo: Tea | None = None
        nested: Tea_1 | None = None


    class Tea(BaseModel):
        flavour: str | None = None
        id: Id | None = None


    class Cocoa(BaseModel):
        quality: int | None = None


    class Tea_1(BaseModel):
        flavour: str | None = None
        id: Id | None = None
        self: Tea_1 | None = None
        optional: list[Optional] | None = None


    class TeaClone(BaseModel):
        flavour: str | None = None
        id: Id | None = None
        self: Tea_1 | None = None
        optional: list[Optional] | None = None


    class List(RootModel[list[Tea_1]]):
        root: list[Tea_1]


    DifferentTea.model_rebuild()
    Tea_1.model_rebuild()
    ```

    <!-- fmt: on -->

---

## `--validators` {#validators}

Add custom field validators to generated Pydantic v2 models.

The `--validators` option takes an inline JSON object or JSON file defining validators per model.
Each validator specifies the field(s) to validate, the validation function
to import, and optionally the mode (before/after/wrap/plain).
This allows injecting custom validation logic into generated models.

**See also:** [Field Validators](../validators.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input field_validators.json --validators tests/data/jsonschema/field_validators_config.json --output-model-type pydantic_v2.BaseModel --use-annotated --disable-timestamp # (1)!
    ```

    1. :material-arrow-left: `--validators` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "User",
      "type": "object",
      "properties": {
        "name": {
          "type": "string"
        },
        "email": {
          "type": "string",
          "format": "email"
        },
        "age": {
          "type": "integer",
          "minimum": 0
        }
      },
      "required": ["name", "email"]
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  field_validators.json

    from __future__ import annotations

    from typing import Annotated, Any

    from myapp.validators import validate_email, validate_name
    from pydantic import BaseModel, EmailStr, Field, ValidationInfo, field_validator


    class User(BaseModel):
        name: str
        email: EmailStr
        age: Annotated[int | None, Field(ge=0)] = None

        @field_validator('name', mode='before')
        @classmethod
        def validate_name_validator(cls, v: Any, info: ValidationInfo) -> Any:
            return validate_name(v, info)

        @field_validator('email', mode='after')
        @classmethod
        def validate_email_validator(cls, v: Any, info: ValidationInfo) -> Any:
            return validate_email(v, info)
    ```

    <!-- fmt: on -->

---

## `--wrap-string-literal` {#wrap-string-literal}

Wrap long string literals across multiple lines.

The `--wrap-string-literal` flag breaks long string literals (like descriptions)
across multiple lines for better readability, instead of having very long
single-line strings in the generated code.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input long_description.json --wrap-string-literal # (1)!
    ```

    1. :material-arrow-left: `--wrap-string-literal` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "LongDescription",
      "type": "object",
      "properties": {
        "summary": {
          "type": "string",
          "description": "summary for object"
        },
        "description": {
          "type": "string",
          "description": "datamodel-code-generator. This code generator creates pydantic model from an openapi file and others."
        },
        "multi_line": {
          "description": "datamodel-code-generator\nThis code generator creates pydantic model from an openapi file and others.\n\n\nSupported source types\nOpenAPI 3 (YAML/JSON, OpenAPI Data Type)\nJSON Schema (JSON Schema Core/JSON Schema Validation)\nJSON/YAML/CSV Data (it will be converted to JSON Schema)\nPython dictionary (it will be converted to JSON Schema)",
          "type": "string"
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  long_description.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from pydantic import BaseModel, Field


    class LongDescription(BaseModel):
        summary: str | None = Field(None, description='summary for object')
        description: str | None = Field(
            None,
            description=(
                'datamodel-code-generator. This code generator creates pydantic model from'
                ' an openapi file and others.'
            ),
        )
        multi_line: str | None = Field(
            None,
            description=(
                'datamodel-code-generator\nThis code generator creates pydantic model from'
                ' an openapi file and others.\n\n\nSupported source types\nOpenAPI 3'
                ' (YAML/JSON, OpenAPI Data Type)\nJSON Schema (JSON Schema Core/JSON Schema'
                ' Validation)\nJSON/YAML/CSV Data (it will be converted to JSON'
                ' Schema)\nPython dictionary (it will be converted to JSON Schema)'
            ),
        )
    ```

    <!-- fmt: on -->

---
