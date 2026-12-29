# 🏷️ Field Customization

## 📋 Options

| Option | Description |
|--------|-------------|
| [`--aliases`](#aliases) | Apply custom field and class name aliases via inline JSON or... |
| [`--capitalize-enum-members`](#capitalize-enum-members) | Capitalize enum member names to UPPER_CASE format. |
| [`--capitalize-numbered-enum-members`](#capitalize-numbered-enum-members) | Capitalize the numbered name an enum member takes when its n... |
| [`--default-values`](#default-values) | Override field default values via inline JSON or a JSON file... |
| [`--deserialize-default-values`](#deserialize-default-values) | Deserialize selected direct scalar field defaults into their... |
| [`--empty-enum-field-name`](#empty-enum-field-name) | Name for empty string enum field values. |
| [`--extra-fields`](#extra-fields) | Configure how generated models handle extra fields not defin... |
| [`--field-constraints`](#field-constraints) | Generate Field() with validation constraints from schema. |
| [`--field-extra-keys`](#field-extra-keys) | Include specific extra keys in Field() definitions. |
| [`--field-extra-keys-without-x-prefix`](#field-extra-keys-without-x-prefix) | Include schema extension keys in Field() without requiring '... |
| [`--field-include-all-keys`](#field-include-all-keys) | Include all schema keys in Field() json_schema_extra. |
| [`--field-type-collision-strategy`](#field-type-collision-strategy) | Rename type class instead of field when names collide (Pydan... |
| [`--infer-union-discriminators`](#infer-union-discriminators) | Write a oneOf or anyOf whose branches each pin a tag as a di... |
| [`--infer-union-variant-names`](#infer-union-variant-names) | Name inline oneOf/anyOf branch models after the value of the... |
| [`--keep-constraints-of-items-and-map-values`](#keep-constraints-of-items-and-map-values) | Keep the rules of array items and map values that a property... |
| [`--keep-string-keywords-beside-formats`](#keep-string-keywords-beside-formats) | Keep the string keywords beside a format Pydantic writes as ... |
| [`--merge-shared-variant-tags`](#merge-shared-variant-tags) | Give a variant that discriminated unions tag differently eve... |
| [`--name-allof-union-members-after-branches`](#name-allof-union-members-after-branches) | Name the classes an allOf gives the branches of a oneOf or a... |
| [`--no-alias`](#no-alias) | Disable Field alias generation for non-Python-safe property ... |
| [`--no-deserialize-default-values`](#no-deserialize-default-values) | Keep serialized schema defaults instead of deserializing sel... |
| [`--omit-redundant-constraints`](#omit-redundant-constraints) | Do not write a constraint again beside a type that already e... |
| [`--original-field-name-delimiter`](#original-field-name-delimiter) | Specify delimiter for original field names when using snake-... |
| [`--read-length-keywords-by-type`](#read-length-keywords-by-type) | Read the string and the array keywords for their own kind on... |
| [`--read-mapping-keys-by-schema-tag-type`](#read-mapping-keys-by-schema-tag-type) | Read discriminator mapping keys as values of the tag type th... |
| [`--read-msgspec-union-bounds-exactly`](#read-msgspec-union-bounds-exactly) | Decide the bounds of the int member of a msgspec union on th... |
| [`--read-object-keywords-by-type`](#read-object-keywords-by-type) | Read the keywords that constrain objects only beside an `any... |
| [`--remove-special-field-name-prefix`](#remove-special-field-name-prefix) | Remove the special prefix from field names. |
| [`--rename-fields-hiding-types-from-type-checkers`](#rename-fields-hiding-types-from-type-checkers) | Tell a field named like its type from that type for type che... |
| [`--rename-redeclared-fields-hiding-types`](#rename-redeclared-fields-hiding-types) | Give a field that a subclass redeclares the name its base's ... |
| [`--serialization-aliases`](#serialization-aliases) | Apply custom Pydantic v2 serialization aliases via inline JS... |
| [`--set-default-enum-member`](#set-default-enum-member) | Use the legacy flag for deserializing enum defaults. |
| [`--snake-case-field`](#snake-case-field) | Convert field names to snake_case format. |
| [`--special-field-name-prefix`](#special-field-name-prefix) | Prefix to add to special field names (like reserved keywords... |
| [`--tag-variants-by-listed-schema`](#tag-variants-by-listed-schema) | Tag a variant of a discriminated union also by the schema th... |
| [`--use-attribute-docstrings`](#use-attribute-docstrings) | Generate field descriptions as attribute docstrings instead ... |
| [`--use-bounds-for-float-const`](#use-bounds-for-float-const) | Type a finite float `const` as a float whose minimum and max... |
| [`--use-enum-values-in-discriminator`](#use-enum-values-in-discriminator) | Use enum values in discriminator mappings for union types. |
| [`--use-field-description`](#use-field-description) | Include schema descriptions as Field docstrings. |
| [`--use-field-description-example`](#use-field-description-example) | Add field examples to docstrings. |
| [`--use-inline-field-description`](#use-inline-field-description) | Add field descriptions as inline comments. |
| [`--use-mapped-variants-beside-subtypes`](#use-mapped-variants-beside-subtypes) | Add the schemas a discriminator mapping names beside the all... |
| [`--use-one-model-per-ref-site`](#use-one-model-per-ref-site) | Give an object `$ref` with sibling keywords one model per pl... |
| [`--use-root-types-for-mixed-union-map-keys`](#use-root-types-for-mixed-union-map-keys) | Type the RootModel members of a union map key with a non-Roo... |
| [`--use-schema-description`](#use-schema-description) | Use schema description as class docstring. |
| [`--use-serialization-alias`](#use-serialization-alias) | Use serialization_alias instead of alias for field aliasing ... |
| [`--use-single-line-docstring`](#use-single-line-docstring) | Emit short docstrings on a single line. |
| [`--use-site-models-for-constrained-refs`](#use-site-models-for-constrained-refs) | Give an allOf of `$ref` members whose other parts add assert... |
| [`--use-tag-as-union-variant-name`](#use-tag-as-union-variant-name) | Name inline oneOf/anyOf branch models after their tag: what ... |
| [`--use-title-as-name`](#use-title-as-name) | Use schema title as the generated class name. |
| [`--use-unmapped-variant-tag-values`](#use-unmapped-variant-tag-values) | Give a mapped variant the unmapped values of its tag propert... |

---

## 🍳 Recipes

### Normalize incoming field names

Convert source names to Python identifiers while preserving explicit alias data for runtime IO.

**Options:** [`--snake-case-field`](#snake-case-field), [`--original-field-name-delimiter`](#original-field-name-delimiter), [`--aliases`](#aliases)

### Carry schema documentation into models

Promote schema and field descriptions into generated docstrings or field metadata.

**Options:** [`--use-schema-description`](#use-schema-description), [`--use-field-description`](#use-field-description), [`--use-field-description-example`](#use-field-description-example)

---

## `--aliases` {#aliases}

Apply custom field and class name aliases via inline JSON or a JSON file path.

The `--aliases` option allows renaming fields and classes via an inline JSON object or JSON mapping file,
providing fine-grained control over generated names independent of schema definitions.

**See also:** [Field Aliases](../aliases.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input api.yaml --aliases openapi/aliases.json --target-python-version 3.10 # (1)!
    ```

    1. :material-arrow-left: `--aliases` - the option documented here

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

        === "msgspec"

            <!-- fmt: off -->

            ```python
            # generated by datamodel-codegen:
            #   filename:  api.yaml
            #   timestamp: 2019-07-26T00:00:00+00:00

            from __future__ import annotations

            from typing import Annotated, TypeAlias

            from msgspec import UNSET, Meta, Struct, UnsetType, field


            class Pet(Struct):
                id_: int = field(name='id')
                name_: str = field(name='name')
                tag: str | UnsetType = UNSET


            Pets: TypeAlias = list[Pet]


            class User(Struct):
                id_: int = field(name='id')
                name_: str = field(name='name')
                tag: str | UnsetType = UNSET


            Users: TypeAlias = list[User]


            Id: TypeAlias = str


            Rules: TypeAlias = list[str]


            class Error(Struct):
                code: int
                message: str


            class Api(Struct):
                apiKey: (
                    Annotated[str, Meta(description='To be used as a dataset parameter value')]
                    | UnsetType
                ) = UNSET
                apiVersionNumber: (
                    Annotated[str, Meta(description='To be used as a version parameter value')]
                    | UnsetType
                ) = UNSET
                apiUrl: (
                    Annotated[str, Meta(description="The URL describing the dataset's fields")]
                    | UnsetType
                ) = UNSET
                apiDocumentationUrl: (
                    Annotated[str, Meta(description='A URL to the API console for each API')]
                    | UnsetType
                ) = UNSET


            Apis: TypeAlias = list[Api]


            class Event(Struct):
                name_: str | UnsetType = field(name='name', default=UNSET)


            class Result(Struct):
                event: Event | UnsetType = UNSET
            ```

            <!-- fmt: on -->

    === "JSON Schema"

        **Input Schema:**

        ```json
        {
          "$schema": "http://json-schema.org/draft-07/schema#",
          "type": "object",
          "title": "Root",
          "properties": {
            "name": {
              "type": "string"
            },
            "user": {
              "type": "object",
              "title": "User",
              "properties": {
                "name": {
                  "type": "string"
                },
                "id": {
                  "type": "integer"
                }
              }
            },
            "address": {
              "type": "object",
              "title": "Address",
              "properties": {
                "name": {
                  "type": "string"
                },
                "city": {
                  "type": "string"
                }
              }
            }
          }
        }
        ```

        **Output:**

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  hierarchical_aliases.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel, Field


        class User(BaseModel):
            user_name: str | None = Field(None, alias='name')
            id: int | None = None


        class Address(BaseModel):
            address_name: str | None = Field(None, alias='name')
            city: str | None = None


        class Root(BaseModel):
            root_name: str | None = Field(None, alias='name')
            user: User | None = Field(None, title='User')
            address: Address | None = Field(None, title='Address')
        ```

        <!-- fmt: on -->

    === "GraphQL"

        **Input Schema:**

        ```graphql
        scalar DateTime
        
        type DateTimePeriod {
            from: DateTime!
            to: DateTime!
        }
        ```

        **Output:**

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  field-aliases.graphql
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from typing import Literal

        from pydantic import BaseModel, Field
        from typing_extensions import TypeAliasType

        Boolean = TypeAliasType("Boolean", bool)
        """
        The `Boolean` scalar type represents `true` or `false`.
        """


        DateTime = TypeAliasType("DateTime", str)


        String = TypeAliasType("String", str)
        """
        The `String` scalar type represents textual data, represented as UTF-8 character sequences. The String type is most often used by GraphQL to represent free-form human-readable text.
        """


        class DateTimePeriod(BaseModel):
            periodFrom: DateTime = Field(..., alias='from')
            periodTo: DateTime = Field(..., alias='to')
            typename__: Literal['DateTimePeriod'] | None = Field(
                'DateTimePeriod', alias='__typename'
            )

            @property
            def __typename(self) -> Literal['DateTimePeriod'] | None:
                return self.typename__
        ```

        <!-- fmt: on -->

---

## `--capitalize-enum-members` {#capitalize-enum-members}

Capitalize enum member names to UPPER_CASE format.

The `--capitalize-enum-members` flag converts enum member names to
UPPER_CASE format (e.g., `active` becomes `ACTIVE`), following Python
naming conventions for constants.

**Aliases:** `--capitalise-enum-members` | **Related:** [`--snake-case-field`](#snake-case-field)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input many_case_enum.json --capitalize-enum-members # (1)!
    ```

    1. :material-arrow-left: `--capitalize-enum-members` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "type": "string",
      "enum": [
        "snake_case",
        "CAP_CASE",
        "CamelCase",
        "UPPERCASE"
      ]
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  many_case_enum.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from enum import Enum


    class Model(Enum):
        SNAKE_CASE = 'snake_case'
        CAP_CASE = 'CAP_CASE'
        CAMEL_CASE = 'CamelCase'
        UPPERCASE = 'UPPERCASE'
    ```

    <!-- fmt: on -->

---

## `--capitalize-numbered-enum-members` {#capitalize-numbered-enum-members}

Capitalize the numbered name an enum member takes when its name is taken.

Under `--capitalize-enum-members` the members `a` and `A` both capitalize to `A`, so the second one is numbered, and
the number goes on the name as written: `a_1`. With `--capitalize-numbered-enum-members` the numbered name is
capitalized too: `A_1`. Without `--capitalize-enum-members` the option changes nothing.

**Aliases:** `--capitalise-numbered-enum-members` | **Related:** [`--capitalize-enum-members`](#capitalize-enum-members)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input capitalise_numbered_enum_members.json --capitalize-enum-members --capitalize-numbered-enum-members # (1)!
    ```

    1. :material-arrow-left: `--capitalize-numbered-enum-members` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "title": "Holder",
      "type": "object",
      "properties": {
        "kind": {"type": "string", "enum": ["a", "A", "a_1", "b"]},
        "mode": {"type": "string", "enum": ["On", "ON", "on"]}
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  capitalise_numbered_enum_members.json

        from __future__ import annotations

        from enum import Enum

        from pydantic import BaseModel


        class Kind(Enum):
            A = 'a'
            A_1 = 'A'
            A_1_1 = 'a_1'
            B = 'b'


        class Mode(Enum):
            ON = 'On'
            ON_1 = 'ON'
            ON_2 = 'on'


        class Holder(BaseModel):
            kind: Kind | None = None
            mode: Mode | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  capitalise_numbered_enum_members.json

        from __future__ import annotations

        from enum import Enum

        from pydantic import BaseModel


        class Kind(Enum):
            A = 'a'
            a_1 = 'A'
            A_1 = 'a_1'
            B = 'b'


        class Mode(Enum):
            ON = 'On'
            on_1 = 'ON'
            on_2 = 'on'


        class Holder(BaseModel):
            kind: Kind | None = None
            mode: Mode | None = None
        ```

        <!-- fmt: on -->

---

## `--default-values` {#default-values}

Override field default values via inline JSON or a JSON file path.

The `--default-values` option allows specifying default values for fields via an inline JSON object or JSON file.
Supports scoped format (ClassName.field) for hierarchical overrides.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input default_values_override.json --default-values default_values/scoped_defaults.json # (1)!
    ```

    1. :material-arrow-left: `--default-values` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "definitions": {
        "User": {
          "type": "object",
          "properties": {
            "name": {
              "type": "string"
            },
            "status": {
              "type": "string"
            },
            "page": {
              "type": "integer"
            }
          },
          "required": ["name"]
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  default_values_override.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from typing import Any

    from pydantic import BaseModel, RootModel


    class Model(RootModel[Any]):
        root: Any


    class User(BaseModel):
        name: str
        status: str | None = 'active'
        page: int | None = 1
    ```

    <!-- fmt: on -->

---

## `--deserialize-default-values` {#deserialize-default-values}

Deserialize selected direct scalar field defaults into their generated Python types.

The `--deserialize-default-values` option accepts an explicit list of generated value types. For example,
`--deserialize-default-values decimal` emits a direct Decimal field's valid string default as a `Decimal` value,
while `--deserialize-default-values enum` emits matching scalar and list defaults as enum members. Defaults that
cannot be deserialized remain serialized so the generated module stays importable.

`--deserialize-default-values model` is for `dataclasses.dataclass` output. A dataclass does not validate its
defaults, so a default holding objects for generated models is written as those models at every depth, in lists,
tuples and maps and in the fields of a model:
`stops: list[Address] = field(default_factory=lambda: [Address(city='Tokyo')])`. Selected beside it, `decimal` and
`enum` deserialize the values of every list, tuple, set and map default at every depth too, also one that holds no
model (a `dict[str, Level]` default `{'a': 2}` gives `{'a': Level.integer_2}`). Without `model` only a default that is
one object for the field's model is built, and the fields of that object keep their JSON values, enum and decimal values
included. A default holding an object that builds no model or more than one, or a model the field's module does not
name, is written as without `model`. Pydantic, msgspec and TypedDict output are not changed.

**Related:** [`--preset`](base-options.md#preset)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input serialized_decimal_defaults.json --deserialize-default-values decimal --target-python-version 3.10 # (1)!
    ```

    1. :material-arrow-left: `--deserialize-default-values` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Invoice",
      "type": "object",
      "properties": {
        "amount": {
          "type": "string",
          "format": "decimal",
          "default": "12.340"
        },
        "invalid_amount": {
          "type": "string",
          "format": "decimal",
          "default": "not-a-decimal"
        },
        "nullable_amount": {
          "type": ["string", "null"],
          "format": "decimal",
          "default": null
        },
        "label": {
          "type": "string",
          "default": "retail"
        }
      }
    }
    ```

    **Output:**

    === "Pydantic v2"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  serialized_decimal_defaults.json

        from __future__ import annotations

        from decimal import Decimal

        from pydantic import BaseModel


        class Invoice(BaseModel):
            amount: Decimal | None = Decimal('12.340')
            invalid_amount: Decimal | None = 'not-a-decimal'
            nullable_amount: Decimal | None = None
            label: str | None = 'retail'
        ```

        <!-- fmt: on -->

    === "Pydantic v2 dataclass"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  serialized_decimal_defaults.json

        from __future__ import annotations

        from decimal import Decimal

        from pydantic.dataclasses import dataclass


        @dataclass
        class Invoice:
            amount: Decimal | None = Decimal('12.340')
            invalid_amount: Decimal | None = 'not-a-decimal'
            nullable_amount: Decimal | None = None
            label: str | None = 'retail'
        ```

        <!-- fmt: on -->

    === "dataclass"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  serialized_decimal_defaults.json

        from __future__ import annotations

        from dataclasses import dataclass
        from decimal import Decimal


        @dataclass
        class Invoice:
            amount: Decimal | None = Decimal('12.340')
            invalid_amount: Decimal | None = 'not-a-decimal'
            nullable_amount: Decimal | None = None
            label: str | None = 'retail'
        ```

        <!-- fmt: on -->

    === "TypedDict"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  serialized_decimal_defaults.json

        from __future__ import annotations

        from decimal import Decimal
        from typing import TypedDict

        from typing_extensions import NotRequired


        class Invoice(TypedDict):
            amount: NotRequired[Decimal]
            invalid_amount: NotRequired[Decimal]
            nullable_amount: NotRequired[Decimal | None]
            label: NotRequired[str]
        ```

        <!-- fmt: on -->

    === "msgspec"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  serialized_decimal_defaults.json

        from __future__ import annotations

        from decimal import Decimal

        from msgspec import UNSET, Struct, UnsetType


        class Invoice(Struct):
            amount: Decimal | UnsetType = Decimal('12.340')
            invalid_amount: Decimal | UnsetType = 'not-a-decimal'
            nullable_amount: Decimal | None | UnsetType = UNSET
            label: str | UnsetType = 'retail'
        ```

        <!-- fmt: on -->

---

## `--empty-enum-field-name` {#empty-enum-field-name}

Name for empty string enum field values.

The `--empty-enum-field-name` flag configures the code generation behavior.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input special_enum.json --empty-enum-field-name empty # (1)!
    ```

    1. :material-arrow-left: `--empty-enum-field-name` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "type": "string",
      "enum": [
        true,
        false,
        "",
        "\n",
        "\r\n",
        "\t",
        "\\x08",
        null,
        "\\"
      ]
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  special_enum.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from enum import Enum

    from pydantic import RootModel


    class ModelEnum(Enum):
        True_ = True
        False_ = False
        empty = ''
        field_ = '\n'
        field__ = '\r\n'
        field__1 = '\t'
        field_x08 = '\\x08'
        field__2 = '\\'


    class Model(RootModel[ModelEnum | None]):
        root: ModelEnum | None = None
    ```

    <!-- fmt: on -->

---

## `--extra-fields` {#extra-fields}

Configure how generated models handle extra fields not defined in schema.

The `--extra-fields` flag sets the generated models to allow, forbid, or
ignore extra fields. With `--extra-fields allow`, models will accept and
store fields not defined in the schema. Options: allow, ignore, forbid.

**See also:** [Options That Replace Post-Processing](../post-processing-options.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input simple-star-wars.graphql --extra-fields allow # (1)!
    ```

    1. :material-arrow-left: `--extra-fields` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```graphql
    type Person {
        id: ID!
        name: String!
        height: Int
        mass: Int
        hair_color: String
        skin_color: String
        eye_color: String
        birth_year: String
        gender: String
    
        # Relationships
        homeworld_id: ID
        homeworld: Planet
        species: [Species!]!
        species_ids: [ID!]!
        films: [Film!]!
        films_ids: [ID!]!
        starships: [Starship!]!
        starships_ids: [ID!]!
        vehicles: [Vehicle!]!
        vehicles_ids: [ID!]!
    }
    
    type Planet {
        id: ID!
        name: String!
        rotation_period: String
        orbital_period: String
        diameter: String
        climate: String
        gravity: String
        terrain: String
        surface_water: String
        population: String
    
        # Relationships
        residents: [Person!]!
        residents_ids: [ID!]!
        films: [Film!]!
        films_ids: [ID!]!
    }
    
    type Species {
        id: ID!
        name: String!
        classification: String
        designation: String
        average_height: String
        skin_colors: String
        hair_colors: String
        eye_colors: String
        average_lifespan: String
        language: String
    
        # Relationships
        people: [Person!]!
        people_ids: [ID!]!
        films: [Film!]!
        films_ids: [ID!]!
    }
    
    type Vehicle {
        id: ID!
        name: String!
        model: String
        manufacturer: String
        cost_in_credits: String
        length: String
        max_atmosphering_speed: String
        crew: String
        passengers: String
        cargo_capacity: String
        consumables: String
        vehicle_class: String
    
        # Relationships
        pilots: [Person!]!
        pilots_ids: [ID!]!
        films: [Film!]!
        films_ids: [ID!]!
    }
    
    type Starship {
        id: ID!
        name: String!
        model: String
        manufacturer: String
        cost_in_credits: String
        length: String
        max_atmosphering_speed: String
        crew: String
        passengers: String
        cargo_capacity: String
        consumables: String
        hyperdrive_rating: String
        MGLT: String
        starship_class: String
    
        # Relationships
        pilots: [Person!]!
        pilots_ids: [ID!]!
        films: [Film!]!
        films_ids: [ID!]!
    }
    
    type Film {
      id: ID!
      title: String!
      episode_id: Int!
      opening_crawl: String!
      director: String!
      producer: String
      release_date: String!
    
      # Relationships
      characters: [Person!]!
      characters_ids: [ID!]!
      planets: [Planet!]!
      planets_ids: [ID!]!
      starships: [Starship!]!
      starships_ids: [ID!]!
      vehicles: [Vehicle!]!
      vehicles_ids: [ID!]!
      species: [Species!]!
      species_ids: [ID!]!
    }
    
    type Query {
      planet(id: ID!): Planet
      listPlanets(page: Int): [Planet!]!
      person(id: ID!): Person
      listPeople(page: Int): [Person!]!
      species(id: ID!): Species
      listSpecies(page: Int): [Species!]!
      film(id: ID!): Film
      listFilms(page: Int): [Film!]!
      starship(id: ID!): Starship
      listStarships(page: Int): [Starship!]!
      vehicle(id: ID!): Vehicle
      listVehicles(page: Int): [Vehicle!]!
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  simple-star-wars.graphql
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from typing import Literal

    from pydantic import BaseModel, ConfigDict, Field
    from typing_extensions import TypeAliasType

    Boolean = TypeAliasType("Boolean", bool)
    """
    The `Boolean` scalar type represents `true` or `false`.
    """


    ID = TypeAliasType("ID", str)
    """
    The `ID` scalar type represents a unique identifier, often used to refetch an object or as key for a cache. The ID type appears in a JSON response as a String; however, it is not intended to be human-readable. When expected as an input type, any string (such as `"4"`) or integer (such as `4`) input value will be accepted as an ID.
    """


    Int = TypeAliasType("Int", int)
    """
    The `Int` scalar type represents non-fractional signed whole numeric values. Int can represent values between -(2^31) and 2^31 - 1.
    """


    String = TypeAliasType("String", str)
    """
    The `String` scalar type represents textual data, represented as UTF-8 character sequences. The String type is most often used by GraphQL to represent free-form human-readable text.
    """


    class Film(BaseModel):
        model_config = ConfigDict(
            extra='allow',
        )
        characters: list[Person]
        characters_ids: list[ID]
        director: String
        episode_id: Int
        id: ID
        opening_crawl: String
        planets: list[Planet]
        planets_ids: list[ID]
        producer: String | None = None
        release_date: String
        species: list[Species]
        species_ids: list[ID]
        starships: list[Starship]
        starships_ids: list[ID]
        title: String
        vehicles: list[Vehicle]
        vehicles_ids: list[ID]
        typename__: Literal['Film'] | None = Field('Film', alias='__typename')

        @property
        def __typename(self) -> Literal['Film'] | None:
            return self.typename__


    class Person(BaseModel):
        model_config = ConfigDict(
            extra='allow',
        )
        birth_year: String | None = None
        eye_color: String | None = None
        films: list[Film]
        films_ids: list[ID]
        gender: String | None = None
        hair_color: String | None = None
        height: Int | None = None
        homeworld: Planet | None = None
        homeworld_id: ID | None = None
        id: ID
        mass: Int | None = None
        name: String
        skin_color: String | None = None
        species: list[Species]
        species_ids: list[ID]
        starships: list[Starship]
        starships_ids: list[ID]
        vehicles: list[Vehicle]
        vehicles_ids: list[ID]
        typename__: Literal['Person'] | None = Field('Person', alias='__typename')

        @property
        def __typename(self) -> Literal['Person'] | None:
            return self.typename__


    class Planet(BaseModel):
        model_config = ConfigDict(
            extra='allow',
        )
        climate: String | None = None
        diameter: String | None = None
        films: list[Film]
        films_ids: list[ID]
        gravity: String | None = None
        id: ID
        name: String
        orbital_period: String | None = None
        population: String | None = None
        residents: list[Person]
        residents_ids: list[ID]
        rotation_period: String | None = None
        surface_water: String | None = None
        terrain: String | None = None
        typename__: Literal['Planet'] | None = Field('Planet', alias='__typename')

        @property
        def __typename(self) -> Literal['Planet'] | None:
            return self.typename__


    class Species(BaseModel):
        model_config = ConfigDict(
            extra='allow',
        )
        average_height: String | None = None
        average_lifespan: String | None = None
        classification: String | None = None
        designation: String | None = None
        eye_colors: String | None = None
        films: list[Film]
        films_ids: list[ID]
        hair_colors: String | None = None
        id: ID
        language: String | None = None
        name: String
        people: list[Person]
        people_ids: list[ID]
        skin_colors: String | None = None
        typename__: Literal['Species'] | None = Field('Species', alias='__typename')

        @property
        def __typename(self) -> Literal['Species'] | None:
            return self.typename__


    class Starship(BaseModel):
        model_config = ConfigDict(
            extra='allow',
        )
        MGLT: String | None = None
        cargo_capacity: String | None = None
        consumables: String | None = None
        cost_in_credits: String | None = None
        crew: String | None = None
        films: list[Film]
        films_ids: list[ID]
        hyperdrive_rating: String | None = None
        id: ID
        length: String | None = None
        manufacturer: String | None = None
        max_atmosphering_speed: String | None = None
        model: String | None = None
        name: String
        passengers: String | None = None
        pilots: list[Person]
        pilots_ids: list[ID]
        starship_class: String | None = None
        typename__: Literal['Starship'] | None = Field('Starship', alias='__typename')

        @property
        def __typename(self) -> Literal['Starship'] | None:
            return self.typename__


    class Vehicle(BaseModel):
        model_config = ConfigDict(
            extra='allow',
        )
        cargo_capacity: String | None = None
        consumables: String | None = None
        cost_in_credits: String | None = None
        crew: String | None = None
        films: list[Film]
        films_ids: list[ID]
        id: ID
        length: String | None = None
        manufacturer: String | None = None
        max_atmosphering_speed: String | None = None
        model: String | None = None
        name: String
        passengers: String | None = None
        pilots: list[Person]
        pilots_ids: list[ID]
        vehicle_class: String | None = None
        typename__: Literal['Vehicle'] | None = Field('Vehicle', alias='__typename')

        @property
        def __typename(self) -> Literal['Vehicle'] | None:
            return self.typename__


    Film.model_rebuild()
    Person.model_rebuild()
    Planet.model_rebuild()
    Species.model_rebuild()
    Starship.model_rebuild()
    ```

    <!-- fmt: on -->

---

## `--field-constraints` {#field-constraints}

Generate Field() with validation constraints from schema.

The `--field-constraints` flag generates Pydantic Field() definitions with
validation constraints (min/max length, pattern, etc.) from the schema.

**Related:** [`--strict-types`](typing-customization.md#strict-types)

**See also:** [Field Constraints](../field-constraints.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input api_constrained.yaml --field-constraints # (1)!
    ```

    1. :material-arrow-left: `--field-constraints` - the option documented here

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

        === "Pydantic v2"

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


            class FaxItem(RootModel[str]):
                root: str = Field(..., min_length=3)


            class User(BaseModel):
                id: int = Field(..., ge=0)
                name: str = Field(..., max_length=256)
                tag: str | None = Field(None, max_length=64)
                uid: UID
                phones: list[Phone] | None = Field(None, max_length=10)
                fax: list[FaxItem] | None = None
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

    === "JSON Schema"

        **Input Schema:**

        ```json
        {
          "$schema": "http://json-schema.org/draft-07/schema#",
          "title": "User",
          "type": "object",
          "properties": {
                "name": {
                  "type": "string",
                  "example": "ken"
                },
                "age": {
                  "type": "integer"
                },
                "salary": {
                  "type": "integer",
                  "minimum": 0
                },
                "debt" : {
                  "type": "integer",
                  "maximum": 0
                },
                "loan" : {
                  "type": "number",
                  "maximum": 0
                },
                "tel": {
                  "type": "string",
                  "pattern": "^(\\([0-9]{3}\\))?[0-9]{3}-[0-9]{4}$"
                },
                "height": {
                  "type": "number",
                  "minimum": 0
                },
                "weight": {
                  "type": "number",
                  "minimum": 0
                },
                "score": {
                  "type": "number",
                  "minimum": 1e-08
                },
                "active": {
                  "type": "boolean"
                },
                "photo": {
                  "type": "string",
                  "format": "binary",
                  "minLength": 100
                }
              }
        }
        ```

        **Output:**

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  strict_types.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import (
            BaseModel,
            Field,
            StrictBool,
            StrictBytes,
            StrictFloat,
            StrictInt,
            StrictStr,
        )


        class User(BaseModel):
            name: StrictStr | None = Field(None, examples=['ken'])
            age: StrictInt | None = None
            salary: StrictInt | None = Field(None, ge=0)
            debt: StrictInt | None = Field(None, le=0)
            loan: StrictFloat | None = Field(None, le=0.0)
            tel: StrictStr | None = Field(None, pattern='^(\\([0-9]{3}\\))?[0-9]{3}-[0-9]{4}$')
            height: StrictFloat | None = Field(None, ge=0.0)
            weight: StrictFloat | None = Field(None, ge=0.0)
            score: StrictFloat | None = Field(None, ge=1e-08)
            active: StrictBool | None = None
            photo: StrictBytes | None = Field(None, min_length=100)
        ```

        <!-- fmt: on -->

---

## `--field-extra-keys` {#field-extra-keys}

Include specific extra keys in Field() definitions.

The `--field-extra-keys` flag configures the code generation behavior.

**See also:** [Kubernetes Schemas](../kubernetes.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input extras.json --field-extra-keys key2 --field-extra-keys-without-x-prefix x-repr # (1)!
    ```

    1. :material-arrow-left: `--field-extra-keys` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Extras",
      "type": "object",
      "properties": {
        "name": {
          "type": "string",
          "description": "normal key",
          "key1": 123,
          "key2": 456,
          "$exclude": 123,
          "invalid-key-1": "abc",
          "-invalid+key_2": "efg",
          "$comment": "comment",
          "$id": "#name",
          "register": "hij",
          "schema": "klm",
          "x-repr": true,
          "x-abc": true,
          "example": "example",
          "readOnly": true
        },
        "age": {
          "type": "integer",
          "example": 12,
          "writeOnly": true,
          "examples": [
            13,
            20
          ]
        },
        "status": {
          "type": "string",
          "examples": [
            "active"
          ]
        }
      }
    }
    ```

    **Output:**

    === "Pydantic v2"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  extras.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel, Field


        class Extras(BaseModel):
            name: str | None = Field(
                None,
                description='normal key',
                examples=['example'],
                json_schema_extra={'key2': 456, 'invalid-key-1': 'abc'},
                repr=True,
            )
            age: int | None = Field(None, examples=[13, 20], json_schema_extra={'example': 12})
            status: str | None = Field(None, examples=['active'])
        ```

        <!-- fmt: on -->

---

## `--field-extra-keys-without-x-prefix` {#field-extra-keys-without-x-prefix}

Include schema extension keys in Field() without requiring 'x-' prefix.

The --field-extra-keys-without-x-prefix option allows you to specify custom
schema extension keys that should be included in Pydantic Field() extras without
the 'x-' prefix requirement. For example, 'x-repr' in the schema becomes 'repr'
in Field(). This is useful for custom schema extensions and vendor-specific metadata.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input extras.json --field-include-all-keys --field-extra-keys-without-x-prefix x-repr # (1)!
    ```

    1. :material-arrow-left: `--field-extra-keys-without-x-prefix` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Extras",
      "type": "object",
      "properties": {
        "name": {
          "type": "string",
          "description": "normal key",
          "key1": 123,
          "key2": 456,
          "$exclude": 123,
          "invalid-key-1": "abc",
          "-invalid+key_2": "efg",
          "$comment": "comment",
          "$id": "#name",
          "register": "hij",
          "schema": "klm",
          "x-repr": true,
          "x-abc": true,
          "example": "example",
          "readOnly": true
        },
        "age": {
          "type": "integer",
          "example": 12,
          "writeOnly": true,
          "examples": [
            13,
            20
          ]
        },
        "status": {
          "type": "string",
          "examples": [
            "active"
          ]
        }
      }
    }
    ```

    **Output:**

    === "Pydantic v2"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  extras.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel, Field


        class Extras(BaseModel):
            name: str | None = Field(
                None,
                description='normal key',
                examples=['example'],
                json_schema_extra={
                    'key1': 123,
                    'key2': 456,
                    '$exclude': 123,
                    'invalid-key-1': 'abc',
                    '-invalid+key_2': 'efg',
                    '$comment': 'comment',
                    'register': 'hij',
                    'schema': 'klm',
                    'x-abc': True,
                    'readOnly': True,
                },
                repr=True,
            )
            age: int | None = Field(
                None, examples=[13, 20], json_schema_extra={'example': 12, 'writeOnly': True}
            )
            status: str | None = Field(None, examples=['active'])
        ```

        <!-- fmt: on -->

---

## `--field-include-all-keys` {#field-include-all-keys}

Include all schema keys in Field() json_schema_extra.

The `--field-include-all-keys` flag configures the code generation behavior.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input person.json --field-include-all-keys # (1)!
    ```

    1. :material-arrow-left: `--field-include-all-keys` - the option documented here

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
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from typing import Any

    from pydantic import BaseModel, Field, conint


    class Person(BaseModel):
        firstName: str | None = Field(None, description="The person's first name.")
        lastName: str | None = Field(None, description="The person's last name.")
        age: conint(ge=0) | None = Field(
            None, description='Age in years which must be equal to or greater than zero.'
        )
        friends: list[Any] | None = None
        comment: None = Field(None)
    ```

    <!-- fmt: on -->

---

## `--field-type-collision-strategy` {#field-type-collision-strategy}

Rename type class instead of field when names collide (Pydantic v2 only).

The `--field-type-collision-strategy` flag controls how field name and type name
collisions are resolved. With `rename-type`, the type class is renamed with a suffix
to preserve the original field name, instead of renaming the field and adding an alias.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input field_has_same_name.json --output-model-type pydantic_v2.BaseModel --field-type-collision-strategy rename-type # (1)!
    ```

    1. :material-arrow-left: `--field-type-collision-strategy` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "title": "Test",
      "type": "object",
      "properties": {
        "TestObject": {
          "title": "TestObject",
          "type": "object",
          "properties": {
            "test_string": {
              "type": "string"
            }
          }
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  field_has_same_name.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from pydantic import BaseModel, Field


    class TestObject_1(BaseModel):
        test_string: str | None = None


    class Test(BaseModel):
        TestObject: TestObject_1 | None = Field(None, title='TestObject')
    ```

    <!-- fmt: on -->

---

## `--infer-union-discriminators` {#infer-union-discriminators}

Write a oneOf or anyOf whose branches each pin a tag as a discriminated union.

Typed languages write an internally tagged enum as a `oneOf` whose every branch requires one property holding one
value, a `const` or a one-value `enum`, without a `discriminator` keyword. With this option such a union is written
as a discriminated union, as a `discriminator` keyword writes it: Pydantic `Field(discriminator=...)`, and msgspec
Structs tagged with `tag_field` and `tag`. It applies where every branch that is not null requires the same property
with one string or integer value, read from the branch, the schema its local `$ref` names and its `allOf` members,
and no two branches share a value; in Pydantic output a union that declares a `discriminator` keeps it. Valid
payloads parse to the same values, and an invalid payload reports the errors of the branch its tag names, or one
error for an unknown or missing tag, instead of an error for every branch. A tag written as a one-value `enum`
without `--use-single-value-enum-as-const` or `--enum-field-as-literal` is typed by its value (`Literal['email']`),
as a `discriminator` keyword types it; under `--use-one-literal-as-default` a payload without the tag is rejected, as
the schema rejects it. Without this option these unions are smart unions in Pydantic output, and msgspec output tags
only those whose tags are written on the branches themselves, as in 0.96.0. The option does not apply to
`dataclasses.dataclass` and `typing.TypedDict` output, which validate nothing.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input serde_tagged_root.json --infer-union-discriminators # (1)!
    ```

    1. :material-arrow-left: `--infer-union-discriminators` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Notification",
      "oneOf": [
        {
          "type": "object",
          "properties": {
            "channel": {
              "type": "string",
              "const": "email"
            },
            "address": {
              "type": "string"
            }
          },
          "required": [
            "channel",
            "address"
          ]
        },
        {
          "type": "object",
          "properties": {
            "channel": {
              "type": "string",
              "const": "sms"
            },
            "number": {
              "type": "string"
            }
          },
          "required": [
            "channel",
            "number"
          ]
        },
        {
          "type": "object",
          "properties": {
            "channel": {
              "type": "string",
              "const": "push"
            }
          },
          "required": [
            "channel"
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
        #   filename:  serde_tagged_root.json

        from __future__ import annotations

        from typing import Literal

        from pydantic import BaseModel, Field, RootModel


        class Notification1(BaseModel):
            channel: Literal['email']
            address: str


        class Notification2(BaseModel):
            channel: Literal['sms']
            number: str


        class Notification3(BaseModel):
            channel: Literal['push']


        class Notification(RootModel[Notification1 | Notification2 | Notification3]):
            root: Notification1 | Notification2 | Notification3 = Field(
                ..., discriminator='channel', title='Notification'
            )
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  serde_tagged_root.json

        from __future__ import annotations

        from typing import Literal

        from pydantic import BaseModel, Field, RootModel


        class Notification1(BaseModel):
            channel: Literal['email']
            address: str


        class Notification2(BaseModel):
            channel: Literal['sms']
            number: str


        class Notification3(BaseModel):
            channel: Literal['push']


        class Notification(RootModel[Notification1 | Notification2 | Notification3]):
            root: Notification1 | Notification2 | Notification3 = Field(
                ..., title='Notification'
            )
        ```

        <!-- fmt: on -->

---

## `--infer-union-variant-names` {#infer-union-variant-names}

Name inline oneOf/anyOf branch models after the value of their tag field (`Pet` + `type: "cat"` -> `PetCat`) instead of `Pet1`, `Pet2`.

The `--infer-union-variant-names` flag uses branch-local `const` values or
single-value enums on a shared discriminator-style property to name generated
inline union models. This is useful when inline union branches would otherwise
receive position-based names such as `Event` and `Event1`.

The literal value can also come from a single-value enum or an internal `$ref`.
At least two branches need distinct values on the field; to also name a union's
only tagged branch and branches tagged by their only key, use
`--use-tag-as-union-variant-name`.
Existing generated output is preserved unless this option is enabled.

**Related:** [`--use-tag-as-union-variant-name`](#use-tag-as-union-variant-name), [`--use-title-as-name`](#use-title-as-name)

**See also:** [Options That Replace Post-Processing](../post-processing-options.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input infer_union_variant_names.json --infer-union-variant-names # (1)!
    ```

    1. :material-arrow-left: `--infer-union-variant-names` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "WebhookEnvelope",
      "type": "object",
      "required": ["event"],
      "properties": {
        "event": {
          "oneOf": [
            {
              "type": "object",
              "required": ["type", "id"],
              "properties": {
                "type": {"const": "message.created"},
                "id": {"type": "string"}
              }
            },
            {
              "type": "object",
              "required": ["type", "reason"],
              "properties": {
                "type": {"const": "message.failed"},
                "reason": {"type": "string"}
              }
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
        #   filename:  infer_union_variant_names.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from typing import Literal

        from pydantic import BaseModel


        class EventMessageCreated(BaseModel):
            type: Literal['message.created']
            id: str


        class EventMessageFailed(BaseModel):
            type: Literal['message.failed']
            reason: str


        class WebhookEnvelope(BaseModel):
            event: EventMessageCreated | EventMessageFailed
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  infer_union_variant_names.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from typing import Literal

        from pydantic import BaseModel


        class Event(BaseModel):
            type: Literal['message.created']
            id: str


        class Event1(BaseModel):
            type: Literal['message.failed']
            reason: str


        class WebhookEnvelope(BaseModel):
            event: Event | Event1
        ```

        <!-- fmt: on -->

---

## `--keep-constraints-of-items-and-map-values` {#keep-constraints-of-items-and-map-values}

Keep the rules of array items and map values that a property of the same schema keeps.

A property writes its rules on its field. An array item, a tuple member, a member of an `anyOf` or `oneOf` and a map
value have no field, so a rule is kept there only where the value gets a type of its own. With this option:

- With `--field-constraints`, an object with `properties` beside a keyword that does not constrain objects, such as
  `minLength` or `maxItems`, is its class there, not a `dict[str, Any]`, and so is the object of a type list or a union.
- With `--field-constraints`, `format: hostname` is checked by the pattern that a property has. The string is then a
  root model, as one with a `pattern` is, unless root models are collapsed. In a union with another string format or an
  enum, a text that the other member admits can be read as that member, such as an `AnyUrl` where it was a `str`.
- A map that is an item or a map value keeps its `minProperties` and `maxProperties` beside `required` and, with
  `--use-single-dict-for-object-maps`, beside `patternProperties` or a null type.

As any other class, it drops the keys that no property names, unless `--extra-fields` or `additionalProperties: true`
keeps them. Such an object keeps its `dict` where the class would check less, refuse a valid value or could not be read:

- If it also has `minProperties`, `maxProperties`, `propertyNames` or `patternProperties`, because no class checks the
  number or the names of its keys. If these are the only keywords beside `properties`, the object is a class with and
  without this option, and they are not checked.
- In a union with a keyword beside it, unless every other member is a string, a number or null without a rule of its
  own, or an object that can be its class too. Pydantic raises `TypeError` where such a keyword meets a class.
- If the `dict` checks the values of the keys that `properties` does not name, as with
  `--use-typed-nullable-map-values`, and the class does not. A msgspec class, a dataclass and a class under
  `--extra-fields ignore` check none. A `TypedDict` checks them if it is closed and they are no objects or arrays.
- If it has the `nullable: true` of OpenAPI 3.0 and `--strict-nullable` is off, because the class would refuse null.
- In a union with another object in msgspec, which cannot decode such a union of classes.

A map that is a member of an `anyOf` or `oneOf` still loses its counts. msgspec checks no rule of a union of several
strings, or of the positions of a `prefixItems` written as a list, that not all of them share. The pattern of a hostname
is such a rule, so the rules of the strings beside it are left out too, with a warning.

The option is on in the presets dated 20261225. Without it the output is unchanged, as in 0.116.0.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input service.json --output-model-type pydantic_v2.BaseModel --field-constraints --use-annotated --use-single-dict-for-object-maps --enum-field-as-literal all --keep-constraints-of-items-and-map-values # (1)!
    ```

    1. :material-arrow-left: `--keep-constraints-of-items-and-map-values` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Service",
      "type": "object",
      "properties": {
        "emails": {
          "type": "array",
          "items": {"type": "object", "properties": {"to": {"type": "string"}}, "maxItems": 3}
        },
        "labels": {
          "type": "array",
          "items": {"type": "object", "patternProperties": {"^[a-z]+$": {"type": "string"}}, "minProperties": 1}
        },
        "hosts": {"type": "object", "additionalProperties": {"type": "string", "format": "hostname"}}
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  service.json

        from __future__ import annotations

        from typing import Annotated

        from pydantic import BaseModel, Field, StringConstraints
        from typing_extensions import TypeAliasType


        class Email(BaseModel):
            to: str | None = None


        Label = TypeAliasType(
            "Label",
            Annotated[
                dict[Annotated[str, StringConstraints(pattern=r'^[a-z]+$')], str],
                Field(min_length=1),
            ],
        )


        HostsAdditionalProperty = TypeAliasType(
            "HostsAdditionalProperty",
            Annotated[
                str,
                Field(
                    pattern='^(([a-zA-Z0-9]|[a-zA-Z0-9][a-zA-Z0-9\\-]{0,61}[a-zA-Z0-9])\\.)*([A-Za-z0-9]|[A-Za-z0-9][A-Za-z0-9\\-]{0,61}[A-Za-z0-9])$'
                ),
            ],
        )


        class Service(BaseModel):
            emails: list[Email] | None = None
            labels: list[Label] | None = None
            hosts: dict[str, HostsAdditionalProperty] | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  service.json

        from __future__ import annotations

        from typing import Annotated, Any

        from pydantic import BaseModel, RootModel, StringConstraints


        class Email(RootModel[dict[str, Any]]):
            root: dict[str, Any]


        class Service(BaseModel):
            emails: list[Email] | None = None
            labels: (
                list[dict[Annotated[str, StringConstraints(pattern=r'^[a-z]+$')], str]] | None
            ) = None
            hosts: dict[str, str] | None = None
        ```

        <!-- fmt: on -->

---

## `--keep-string-keywords-beside-formats` {#keep-string-keywords-beside-formats}

Keep the string keywords beside a format Pydantic writes as a class `constr` cannot constrain.

`format: email` and `byte` are written as `EmailStr` and `Base64Str`, and `format: uri` as
`AnyUrl`, none of which `constr` constrains, so a `maxLength` or `pattern` beside them is left out of the model,
silently or with a warning, as in 0.100.0. With the option an email takes the keywords it takes in
`Annotated[EmailStr, Field(...)]`, a `byte` is written in front of its base64 decoding (`EncodedStr`, Pydantic 2.10
or later), so the keywords check the base64 text in the field forms too, and a `uri` with a keyword is
the plain string the keyword checks, as `AnyUrl` takes no `pattern` and checks a length on the normalised URL. A
`uri` without a keyword stays `AnyUrl`. An output that writes a date or UUID format as `str`, as msgspec does, keeps the
keywords an `allOf` member adds beside a `$ref` to it.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input format_string_keywords.json --keep-string-keywords-beside-formats # (1)!
    ```

    1. :material-arrow-left: `--keep-string-keywords-beside-formats` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Contact",
      "type": "object",
      "properties": {
        "email": {"type": "string", "format": "email", "maxLength": 12, "pattern": "\\.io$"},
        "avatar": {"type": "string", "format": "byte", "maxLength": 8},
        "home": {"type": "string", "format": "uri", "maxLength": 20, "pattern": "^https"},
        "emails": {"type": "array", "items": {"type": "string", "format": "email", "maxLength": 12}},
        "link": {"anyOf": [{"type": "string", "format": "uri", "maxLength": 20}, {"type": "integer"}]},
        "plainLink": {"type": "string", "format": "uri"},
        "plainEmail": {"type": "string", "format": "email"}
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  format_string_keywords.json

        from __future__ import annotations

        from typing import Annotated

        from pydantic import (
            AnyUrl,
            Base64Encoder,
            BaseModel,
            EmailStr,
            EncodedStr,
            Field,
            constr,
        )


        class Contact(BaseModel):
            email: Annotated[EmailStr, Field(pattern=r'\.io$', max_length=12)] | None = None
            avatar: (
                Annotated[str, Field(max_length=8), EncodedStr(encoder=Base64Encoder)] | None
            ) = None
            home: constr(pattern=r'^https', max_length=20) | None = None
            emails: list[Annotated[EmailStr, Field(max_length=12)]] | None = None
            link: constr(max_length=20) | int | None = None
            plainLink: AnyUrl | None = None
            plainEmail: EmailStr | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  format_string_keywords.json

        from __future__ import annotations

        from pydantic import AnyUrl, Base64Str, BaseModel, EmailStr


        class Contact(BaseModel):
            email: EmailStr | None = None
            avatar: Base64Str | None = None
            home: AnyUrl | None = None
            emails: list[EmailStr] | None = None
            link: AnyUrl | int | None = None
            plainLink: AnyUrl | None = None
            plainEmail: EmailStr | None = None
        ```

        <!-- fmt: on -->

---

## `--merge-shared-variant-tags` {#merge-shared-variant-tags}

Give a variant that discriminated unions tag differently every tag they give it.

A variant that several discriminated unions list has one tag field. Without the option it keeps the tags of the first
union that tags it, so a union that tags it otherwise, by a mapping key or by the schema name, rejects the documents
that select the variant by a tag it does not keep, and a warning says so. With `--merge-shared-variant-tags` its tag
field is a `Literal` of every tag the unions give it, so each union decodes the documents it selects the variant by; a
union then also accepts the tags the other unions give the variant. A tag that the pattern of the tag field rejects is
left out, as the schema rejects the documents it selects the variant by. A variant keeps the first union's tags where a
union listing it, or nesting a union that lists it, would then read one of its tags on another variant, as crossing
mappings do, and msgspec Structs, which take one tag, are unchanged.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input discriminator_merged_variant_tags.yaml --merge-shared-variant-tags # (1)!
    ```

    1. :material-arrow-left: `--merge-shared-variant-tags` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```yaml
    openapi: 3.0.3
    info:
      title: Variants Shared by Discriminated Unions
      version: 1.0.0
    paths: {}
    components:
      schemas:
        Holder:
          type: object
          properties:
            byName:
              $ref: '#/components/schemas/ByName'
            byKey:
              $ref: '#/components/schemas/ByKey'
            stock:
              $ref: '#/components/schemas/Stock'
            herd:
              $ref: '#/components/schemas/Herd'
            pet:
              $ref: '#/components/schemas/Pet'
            animal:
              $ref: '#/components/schemas/Animal'
            forward:
              $ref: '#/components/schemas/Forward'
            backward:
              $ref: '#/components/schemas/Backward'
            mixed:
              $ref: '#/components/schemas/Mixed'
        Cat:
          type: object
          required: [kind]
          properties:
            kind: {type: string}
            meow: {type: string}
        Dog:
          type: object
          required: [kind]
          properties:
            kind: {type: string}
            bark: {type: string}
        ByName:
          oneOf:
            - $ref: '#/components/schemas/Cat'
            - $ref: '#/components/schemas/Dog'
          discriminator:
            propertyName: kind
        ByKey:
          oneOf:
            - $ref: '#/components/schemas/Cat'
            - $ref: '#/components/schemas/Dog'
          discriminator:
            propertyName: kind
            mapping:
              cat: '#/components/schemas/Cat'
              dog: '#/components/schemas/Dog'
        Cow:
          type: object
          required: [kind]
          properties:
            kind: {type: string}
            moo: {type: string}
        Pig:
          type: object
          required: [kind]
          properties:
            kind: {type: string}
            oink: {type: string}
        Stock:
          oneOf:
            - $ref: '#/components/schemas/Cow'
            - $ref: '#/components/schemas/Pig'
          discriminator:
            propertyName: kind
            mapping:
              cow: '#/components/schemas/Cow'
              pig: '#/components/schemas/Pig'
        Herd:
          oneOf:
            - $ref: '#/components/schemas/Cow'
            - $ref: '#/components/schemas/Pig'
          discriminator:
            propertyName: kind
        Fox:
          type: object
          required: [kind]
          properties:
            kind: {type: string}
            den: {type: string}
        Owl:
          type: object
          required: [kind]
          properties:
            kind: {type: string}
            nest: {type: string}
        Pet:
          oneOf:
            - $ref: '#/components/schemas/Fox'
            - $ref: '#/components/schemas/Owl'
          discriminator:
            propertyName: kind
            mapping:
              fox: '#/components/schemas/Fox'
              owl: '#/components/schemas/Owl'
        Animal:
          oneOf:
            - $ref: '#/components/schemas/Fox'
            - $ref: '#/components/schemas/Owl'
          discriminator:
            propertyName: kind
            mapping:
              vulpine: '#/components/schemas/Fox'
              avian: '#/components/schemas/Owl'
        Red:
          type: object
          required: [kind]
          properties:
            kind: {type: string}
            hue: {type: integer}
        Blue:
          type: object
          required: [kind]
          properties:
            kind: {type: string}
            depth: {type: integer}
        Forward:
          oneOf:
            - $ref: '#/components/schemas/Red'
            - $ref: '#/components/schemas/Blue'
          discriminator:
            propertyName: kind
            mapping:
              a: '#/components/schemas/Red'
              b: '#/components/schemas/Blue'
        Backward:
          oneOf:
            - $ref: '#/components/schemas/Red'
            - $ref: '#/components/schemas/Blue'
          discriminator:
            propertyName: kind
            mapping:
              b: '#/components/schemas/Red'
              a: '#/components/schemas/Blue'
        Name:
          type: string
        Mixed:
          oneOf:
            - $ref: '#/components/schemas/Cat'
            - $ref: '#/components/schemas/Name'
          discriminator:
            propertyName: kind
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  discriminator_merged_variant_tags.yaml

        from __future__ import annotations

        from typing import Literal

        from pydantic import BaseModel, Field, RootModel


        class Cat(BaseModel):
            kind: Literal['Cat', 'cat']
            meow: str | None = None


        class Dog(BaseModel):
            kind: Literal['Dog', 'dog']
            bark: str | None = None


        class ByName(RootModel[Cat | Dog]):
            root: Cat | Dog = Field(..., discriminator='kind')


        class ByKey(RootModel[Cat | Dog]):
            root: Cat | Dog = Field(..., discriminator='kind')


        class Cow(BaseModel):
            kind: Literal['cow', 'Cow']
            moo: str | None = None


        class Pig(BaseModel):
            kind: Literal['pig', 'Pig']
            oink: str | None = None


        class Stock(RootModel[Cow | Pig]):
            root: Cow | Pig = Field(..., discriminator='kind')


        class Herd(RootModel[Cow | Pig]):
            root: Cow | Pig = Field(..., discriminator='kind')


        class Fox(BaseModel):
            kind: Literal['fox', 'vulpine']
            den: str | None = None


        class Owl(BaseModel):
            kind: Literal['owl', 'avian']
            nest: str | None = None


        class Pet(RootModel[Fox | Owl]):
            root: Fox | Owl = Field(..., discriminator='kind')


        class Animal(RootModel[Fox | Owl]):
            root: Fox | Owl = Field(..., discriminator='kind')


        class Red(BaseModel):
            kind: Literal['a']
            hue: int | None = None


        class Blue(BaseModel):
            kind: Literal['b']
            depth: int | None = None


        class Forward(RootModel[Red | Blue]):
            root: Red | Blue = Field(..., discriminator='kind')


        class Backward(RootModel[Red | Blue]):
            root: Red | Blue = Field(..., discriminator='kind')


        class Name(RootModel[str]):
            root: str


        class Mixed(RootModel[Cat | Name]):
            root: Cat | Name


        class Holder(BaseModel):
            byName: ByName | None = None
            byKey: ByKey | None = None
            stock: Stock | None = None
            herd: Herd | None = None
            pet: Pet | None = None
            animal: Animal | None = None
            forward: Forward | None = None
            backward: Backward | None = None
            mixed: Mixed | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  discriminator_merged_variant_tags.yaml

        from __future__ import annotations

        from typing import Literal

        from pydantic import BaseModel, Field, RootModel


        class Cat(BaseModel):
            kind: Literal['Cat']
            meow: str | None = None


        class Dog(BaseModel):
            kind: Literal['Dog']
            bark: str | None = None


        class ByName(RootModel[Cat | Dog]):
            root: Cat | Dog = Field(..., discriminator='kind')


        class ByKey(RootModel[Cat | Dog]):
            root: Cat | Dog = Field(..., discriminator='kind')


        class Cow(BaseModel):
            kind: Literal['cow']
            moo: str | None = None


        class Pig(BaseModel):
            kind: Literal['pig']
            oink: str | None = None


        class Stock(RootModel[Cow | Pig]):
            root: Cow | Pig = Field(..., discriminator='kind')


        class Herd(RootModel[Cow | Pig]):
            root: Cow | Pig = Field(..., discriminator='kind')


        class Fox(BaseModel):
            kind: Literal['fox']
            den: str | None = None


        class Owl(BaseModel):
            kind: Literal['owl']
            nest: str | None = None


        class Pet(RootModel[Fox | Owl]):
            root: Fox | Owl = Field(..., discriminator='kind')


        class Animal(RootModel[Fox | Owl]):
            root: Fox | Owl = Field(..., discriminator='kind')


        class Red(BaseModel):
            kind: Literal['a']
            hue: int | None = None


        class Blue(BaseModel):
            kind: Literal['b']
            depth: int | None = None


        class Forward(RootModel[Red | Blue]):
            root: Red | Blue = Field(..., discriminator='kind')


        class Backward(RootModel[Red | Blue]):
            root: Red | Blue = Field(..., discriminator='kind')


        class Name(RootModel[str]):
            root: str


        class Mixed(RootModel[Cat | Name]):
            root: Cat | Name


        class Holder(BaseModel):
            byName: ByName | None = None
            byKey: ByKey | None = None
            stock: Stock | None = None
            herd: Herd | None = None
            pet: Pet | None = None
            animal: Animal | None = None
            forward: Forward | None = None
            backward: Backward | None = None
            mixed: Mixed | None = None
        ```

        <!-- fmt: on -->

---

## `--name-allof-union-members-after-branches` {#name-allof-union-members-after-branches}

Name the classes an allOf gives the branches of a oneOf or anyOf it holds after the branches.

An allOf that holds a oneOf or anyOf gives each branch a class that combines it with the other parts of the allOf.
These classes are numbered after the holder, `Event1` to `Event5` for two branches, and `--infer-union-variant-names`
names the branch-only bases after their tags, not the classes of the union. With
`--name-allof-union-members-after-branches` each class of the union takes the holder's name and the branch's tag
(under `--infer-union-variant-names` or `--use-tag-as-union-variant-name`), the class of a `$ref` branch, or its
position (`EventCreated`, `NoticeOpened`, `Event1`), a branch-only base takes the class's name and `Base`
(`EventCreatedBase`), and the part the branches share takes the holder's name and `Base` (`EventBase`).

**Related:** [`--infer-union-variant-names`](#infer-union-variant-names), [`--naming-strategy`](model-customization.md#naming-strategy), [`--use-tag-as-union-variant-name`](#use-tag-as-union-variant-name)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input allof_union_members.yaml --name-allof-union-members-after-branches --infer-union-variant-names # (1)!
    ```

    1. :material-arrow-left: `--name-allof-union-members-after-branches` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```yaml
    openapi: 3.1.0
    info: {title: allOf union members, version: "1"}
    paths: {}
    components:
      schemas:
        Envelope:
          type: object
          required: [id]
          properties:
            id: {type: string}
        Event:
          allOf:
            - $ref: '#/components/schemas/Envelope'
            - oneOf:
                - type: object
                  required: [type]
                  properties:
                    type: {type: string, enum: [created]}
                    name: {type: string}
                - type: object
                  required: [type]
                  properties:
                    type: {type: string, enum: [deleted]}
                    reason: {type: string}
        Opened:
          type: object
          required: [state]
          properties:
            state: {type: string, enum: [opened]}
        Closed:
          type: object
          required: [state]
          properties:
            state: {type: string, enum: [closed]}
        Notice:
          allOf:
            - $ref: '#/components/schemas/Envelope'
            - oneOf:
                - $ref: '#/components/schemas/Opened'
                - $ref: '#/components/schemas/Closed'
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  allof_union_members.yaml

        from __future__ import annotations

        from enum import Enum

        from pydantic import BaseModel, RootModel


        class Envelope(BaseModel):
            id: str


        class Type(Enum):
            created = 'created'


        class EventCreatedBase(BaseModel):
            type: Type
            name: str | None = None


        class Type1(Enum):
            deleted = 'deleted'


        class EventDeletedBase(BaseModel):
            type: Type1
            reason: str | None = None


        class EventBase(Envelope):
            pass


        class EventCreated(EventCreatedBase, EventBase):
            pass


        class EventDeleted(EventDeletedBase, EventBase):
            pass


        class Event(RootModel[EventCreated | EventDeleted]):
            root: EventCreated | EventDeleted


        class State(Enum):
            opened = 'opened'


        class Opened(BaseModel):
            state: State


        class State1(Enum):
            closed = 'closed'


        class Closed(BaseModel):
            state: State1


        class NoticeBase(Envelope):
            pass


        class NoticeOpened(Opened, NoticeBase):
            pass


        class NoticeClosed(Closed, NoticeBase):
            pass


        class Notice(RootModel[NoticeOpened | NoticeClosed]):
            root: NoticeOpened | NoticeClosed
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  allof_union_members.yaml

        from __future__ import annotations

        from enum import Enum

        from pydantic import BaseModel, RootModel


        class Envelope(BaseModel):
            id: str


        class Type(Enum):
            created = 'created'


        class EventCreated(BaseModel):
            type: Type
            name: str | None = None


        class Type1(Enum):
            deleted = 'deleted'


        class EventDeleted(BaseModel):
            type: Type1
            reason: str | None = None


        class Event1(Envelope):
            pass


        class Event2(EventCreated, Event1):
            pass


        class Event3(EventDeleted, Event1):
            pass


        class Event(RootModel[Event2 | Event3]):
            root: Event2 | Event3


        class State(Enum):
            opened = 'opened'


        class Opened(BaseModel):
            state: State


        class State1(Enum):
            closed = 'closed'


        class Closed(BaseModel):
            state: State1


        class Notice1(Envelope):
            pass


        class Notice2(Opened, Notice1):
            pass


        class Notice3(Closed, Notice1):
            pass


        class Notice(RootModel[Notice2 | Notice3]):
            root: Notice2 | Notice3
        ```

        <!-- fmt: on -->

---

## `--no-alias` {#no-alias}

Disable Field alias generation for non-Python-safe property names.

The `--no-alias` flag disables automatic alias generation when JSON property
names contain characters invalid in Python (like hyphens). Without this flag,
fields are renamed to Python-safe names with `Field(alias='original-name')`.
With this flag, only Python-safe names are used without aliases.

**See also:** [Field Aliases](../aliases.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input no_alias.json --no-alias # (1)!
    ```

    1. :material-arrow-left: `--no-alias` - the option documented here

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
        # generated by datamodel-codegen:
        #   filename:  no_alias.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel


        class Person(BaseModel):
            first_name: str
            last_name: str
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

## `--no-deserialize-default-values` {#no-deserialize-default-values}

Keep serialized schema defaults instead of deserializing selected types.

The `--no-deserialize-default-values` flag explicitly disables default-value deserialization, including when a
preset enables it. Compatibility warnings still identify direct scalar defaults whose serialized form does not
match the generated Python type.

**Related:** [`--deserialize-default-values`](#deserialize-default-values), [`--preset`](base-options.md#preset)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input serialized_decimal_defaults.json --preset standard-py310-20260826 --no-deserialize-default-values --disable-timestamp --formatters builtin # (1)!
    ```

    1. :material-arrow-left: `--no-deserialize-default-values` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Invoice",
      "type": "object",
      "properties": {
        "amount": {
          "type": "string",
          "format": "decimal",
          "default": "12.340"
        },
        "invalid_amount": {
          "type": "string",
          "format": "decimal",
          "default": "not-a-decimal"
        },
        "nullable_amount": {
          "type": ["string", "null"],
          "format": "decimal",
          "default": null
        },
        "label": {
          "type": "string",
          "default": "retail"
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  serialized_decimal_defaults.json

    from __future__ import annotations

    from decimal import Decimal

    from pydantic import BaseModel, ConfigDict


    class Invoice(BaseModel):
        model_config = ConfigDict(
            populate_by_name=True,
        )
        amount: Decimal = '12.340'
        invalid_amount: Decimal = 'not-a-decimal'
        nullable_amount: Decimal | None = None
        label: str = 'retail'
    ```

    <!-- fmt: on -->

---

## `--omit-redundant-constraints` {#omit-redundant-constraints}

Do not write a constraint again beside a type that already enforces it.

In the field forms (`--field-constraints`, `--use-annotated`), a zero-bound class from
`--use-non-positive-negative-number-constrained-types`, such as `NonNegativeInt`, enforces its bound, so a nullable
field, a root model or an item writes `NonNegativeInt | None` instead of repeating `Field(ge=0)`; under
`--strict-types` the field writes the bound beside `StrictInt` instead of a strict `conint`. The `Literal` of a const
or an enum enforces the length and number constraints beside it by its values: values that violate them are left
out and the field writes none of them, and a const branch of a oneOf or anyOf whose constraints its value meets stays
a `Literal` instead of a root model. A `pattern` and a `multipleOf` the check cannot decide stay written.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input redundant_constraints.json --use-annotated --use-non-positive-negative-number-constrained-types --use-single-value-enum-as-const --omit-redundant-constraints # (1)!
    ```

    1. :material-arrow-left: `--omit-redundant-constraints` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "RedundantConstraints",
      "type": "object",
      "$defs": {
        "Count": {"type": "integer", "minimum": 0},
        "NullableCount": {"type": ["integer", "null"], "minimum": 0},
        "Bounded": {"type": "integer", "minimum": 0, "maximum": 9},
        "Ratio": {"type": "number", "exclusiveMinimum": 0},
        "ModelIds": {"anyOf": [{"type": "string", "minLength": 1}, {"type": "string", "enum": ["gpt-live-1"]}]},
        "ConstIds": {"anyOf": [{"type": "string", "minLength": 1}, {"type": "string", "const": "gpt-live-1"}]},
        "Code": {"type": "string", "const": "abc", "minLength": 1},
        "Level": {"type": "string", "enum": ["a", "bb", "ccc"], "minLength": 2}
      },
      "properties": {
        "count": {"type": ["integer", "null"], "minimum": 0},
        "plain": {"type": "integer", "minimum": 0},
        "negative": {"type": ["integer", "null"], "exclusiveMaximum": 0},
        "positive": {"type": ["number", "null"], "exclusiveMinimum": 0},
        "both": {"type": ["integer", "null"], "minimum": 0, "maximum": 10},
        "counts": {"type": "array", "items": {"type": ["integer", "null"], "minimum": 0}},
        "root_count": {"$ref": "#/$defs/Count"},
        "nullable_count": {"$ref": "#/$defs/NullableCount"},
        "bounded": {"$ref": "#/$defs/Bounded"},
        "ratio": {"$ref": "#/$defs/Ratio"},
        "model": {"$ref": "#/$defs/ModelIds", "minLength": 1},
        "const_model": {"$ref": "#/$defs/ConstIds", "minLength": 1},
        "direct": {"type": "string", "const": "abc", "minLength": 1},
        "number": {"type": "integer", "const": 5, "minimum": 1},
        "codes": {"type": "array", "items": {"type": "string", "const": "abc", "minLength": 2}},
        "code": {"$ref": "#/$defs/Code"},
        "level": {"$ref": "#/$defs/Level"},
        "unmet": {"type": "string", "const": "abc", "maxLength": 2},
        "ratios": {"type": "array", "items": {"type": "number", "const": 1.5, "minimum": 1}},
        "patterned": {"type": "array", "items": {"type": "string", "const": "abc", "pattern": "^a", "minLength": 1}}
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  redundant_constraints.json

        from __future__ import annotations

        from enum import Enum
        from typing import Annotated, Literal

        from pydantic import (
            BaseModel,
            Field,
            NegativeInt,
            NonNegativeInt,
            PositiveFloat,
            RootModel,
        )


        class Count(RootModel[NonNegativeInt | None]):
            root: NonNegativeInt | None


        class Model(RootModel[str]):
            root: Annotated[str, Field(min_length=1)]


        class ConstModel(RootModel[str]):
            root: Annotated[str, Field(min_length=1)]


        class Ratio1(RootModel[float]):
            root: Annotated[float, Field(ge=1.0)]


        class CountModel(RootModel[NonNegativeInt]):
            root: NonNegativeInt


        class NullableCount(RootModel[NonNegativeInt | None]):
            root: NonNegativeInt | None


        class Bounded(RootModel[NonNegativeInt]):
            root: Annotated[NonNegativeInt, Field(le=9)]


        class Ratio(RootModel[PositiveFloat]):
            root: PositiveFloat


        class ModelIds1(RootModel[str]):
            root: Annotated[str, Field(min_length=1)]


        class ModelIds(RootModel[ModelIds1 | Literal['gpt-live-1']]):
            root: ModelIds1 | Literal['gpt-live-1']


        class ConstIds1(RootModel[str]):
            root: Annotated[str, Field(min_length=1)]


        class ConstIds(RootModel[ConstIds1 | Literal['gpt-live-1']]):
            root: ConstIds1 | Literal['gpt-live-1']


        class Code(RootModel[Literal['abc']]):
            root: Literal['abc']


        class Level(Enum):
            bb = 'bb'
            ccc = 'ccc'


        class RedundantConstraints(BaseModel):
            count: NonNegativeInt | None = None
            plain: NonNegativeInt | None = None
            negative: NegativeInt | None = None
            positive: PositiveFloat | None = None
            both: Annotated[NonNegativeInt | None, Field(le=10)] = None
            counts: list[Count | None] | None = None
            root_count: CountModel | None = None
            nullable_count: NullableCount | None = None
            bounded: Bounded | None = None
            ratio: Ratio | None = None
            model: Model | Literal['gpt-live-1'] | None = None
            const_model: ConstModel | Literal['gpt-live-1'] | None = None
            direct: Literal['abc'] | None = None
            number: Literal[5] | None = None
            codes: list[Literal['abc']] | None = None
            code: Code | None = None
            level: Level | None = None
            unmet: Annotated[Literal['abc'] | None, Field(max_length=2)] = None
            ratios: list[Ratio1] | None = None
            patterned: list[Literal['abc']] | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  redundant_constraints.json

        from __future__ import annotations

        from enum import Enum
        from typing import Annotated, Literal

        from pydantic import (
            BaseModel,
            Field,
            NegativeInt,
            NonNegativeInt,
            PositiveFloat,
            RootModel,
        )


        class Count(RootModel[NonNegativeInt | None]):
            root: Annotated[NonNegativeInt | None, Field(ge=0)]


        class Model(RootModel[str]):
            root: Annotated[str, Field(min_length=1)]


        class Model1(RootModel[Literal['gpt-live-1']]):
            root: Annotated[Literal['gpt-live-1'], Field(min_length=1)]


        class ConstModel(RootModel[str]):
            root: Annotated[str, Field(min_length=1)]


        class ConstModel1(RootModel[Literal['gpt-live-1']]):
            root: Annotated[Literal['gpt-live-1'], Field(min_length=1)]


        class Code(RootModel[Literal['abc']]):
            root: Annotated[Literal['abc'], Field(min_length=2)]


        class Ratio1(RootModel[float]):
            root: Annotated[float, Field(ge=1.0)]


        class PatternedItem(RootModel[Literal['abc']]):
            root: Annotated[Literal['abc'], Field(min_length=1, pattern='^a')]


        class CountModel(RootModel[NonNegativeInt]):
            root: Annotated[NonNegativeInt, Field(ge=0)]


        class NullableCount(RootModel[NonNegativeInt | None]):
            root: Annotated[NonNegativeInt | None, Field(ge=0)]


        class Bounded(RootModel[NonNegativeInt]):
            root: Annotated[NonNegativeInt, Field(ge=0, le=9)]


        class Ratio(RootModel[PositiveFloat]):
            root: Annotated[PositiveFloat, Field(gt=0)]


        class ModelIds1(RootModel[str]):
            root: Annotated[str, Field(min_length=1)]


        class ModelIds(RootModel[ModelIds1 | Literal['gpt-live-1']]):
            root: ModelIds1 | Literal['gpt-live-1']


        class ConstIds1(RootModel[str]):
            root: Annotated[str, Field(min_length=1)]


        class ConstIds(RootModel[ConstIds1 | Literal['gpt-live-1']]):
            root: ConstIds1 | Literal['gpt-live-1']


        class CodeModel(RootModel[Literal['abc']]):
            root: Annotated[Literal['abc'], Field(min_length=1)]


        class Level(Enum):
            bb = 'bb'
            ccc = 'ccc'


        class RedundantConstraints(BaseModel):
            count: Annotated[NonNegativeInt | None, Field(ge=0)] = None
            plain: NonNegativeInt | None = None
            negative: Annotated[NegativeInt | None, Field(lt=0)] = None
            positive: Annotated[PositiveFloat | None, Field(gt=0)] = None
            both: Annotated[NonNegativeInt | None, Field(ge=0, le=10)] = None
            counts: list[Count | None] | None = None
            root_count: CountModel | None = None
            nullable_count: NullableCount | None = None
            bounded: Bounded | None = None
            ratio: Ratio | None = None
            model: Model | Model1 | None = None
            const_model: ConstModel | ConstModel1 | None = None
            direct: Annotated[Literal['abc'] | None, Field(min_length=1)] = None
            number: Annotated[Literal[5] | None, Field(ge=1)] = None
            codes: list[Code] | None = None
            code: CodeModel | None = None
            level: Level | None = None
            unmet: Annotated[Literal['abc'] | None, Field(max_length=2)] = None
            ratios: list[Ratio1] | None = None
            patterned: list[PatternedItem] | None = None
        ```

        <!-- fmt: on -->

---

## `--original-field-name-delimiter` {#original-field-name-delimiter}

Specify delimiter for original field names when using snake-case conversion.

The `--original-field-name-delimiter` option works with `--snake-case-field` to specify
the delimiter used in original field names. This is useful when field names contain
delimiters like spaces or hyphens that should be treated as word boundaries during
snake_case conversion.

**Option relationships:**

- **Requires:** [`--snake-case-field`](field-customization.md#snake-case-field) enabled - `--original-field-name-delimiter` can not be used without `--snake-case-field`.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input space_field_enum.json --snake-case-field --original-field-name-delimiter " " # (1)!
    ```

    1. :material-arrow-left: `--original-field-name-delimiter` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "type": "object",
      "properties": {
        "SpaceIF": {
          "$ref": "#/definitions/SpaceIF"
        }
      },
      "definitions": {
        "SpaceIF": {
          "type": "string",
          "enum": [
            "Space Field"
          ]
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  space_field_enum.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from enum import Enum

    from pydantic import BaseModel, Field


    class SpaceIF(Enum):
        space_field = 'Space Field'


    class Model(BaseModel):
        space_if: SpaceIF | None = Field(None, alias='SpaceIF')
    ```

    <!-- fmt: on -->

---

## `--read-length-keywords-by-type` {#read-length-keywords-by-type}

Read the string and the array keywords for their own kind only, as JSON Schema does.

`minLength`, `maxLength` and `pattern` apply to strings and `minItems`, `maxItems` and `uniqueItems` to arrays. Without
this option a declared array writes `minLength` and `maxLength` as its item counts (`Field(max_length=2)` on a list,
which rejects `["a", "b", "c"]`, valid for the schema) and a declared string `minItems` and `maxItems` as its length
(`constr(max_length=2)`, which rejects `"abc"`). With it such a keyword is left out silently, as `minimum` beside a
string is: at a property, an item, a map value, a root, the branches of a union and a schema with `items` but no
`type`, also where an override writes the field as another type.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input length_keywords_by_type.json --use-annotated --read-length-keywords-by-type # (1)!
    ```

    1. :material-arrow-left: `--read-length-keywords-by-type` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "LengthKeywordsByType",
      "type": "object",
      "properties": {
        "tags": {"type": "array", "items": {"type": "string"}, "minLength": 1, "maxLength": 2},
        "counted": {"type": "array", "items": {"type": "string"}, "maxItems": 3, "maxLength": 2},
        "code": {"type": "string", "minItems": 1, "maxItems": 2},
        "either": {"type": ["string", "array"], "items": {"type": "integer"}, "maxLength": 2},
        "branch": {"maxLength": 3, "anyOf": [{"type": "array", "items": {"type": "integer"}}, {"type": "string"}]},
        "untyped": {"items": {"type": "integer"}, "maxLength": 2},
        "nested": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}, "maxLength": 1}},
        "by_key": {
          "type": "object",
          "additionalProperties": {"type": "array", "items": {"type": "integer"}, "maxLength": 1}
        },
        "letters": {"type": "array", "items": {"enum": ["xx", "yy"]}, "maxLength": 2},
        "letter_seq": {
          "type": "array",
          "items": {"enum": ["xx", "yy"]},
          "maxLength": 2,
          "x-python-type": "Sequence[str]"
        },
        "as_text": {"type": "array", "items": {"type": "integer"}, "maxLength": 2, "x-python-type": "str"},
        "count": {"type": "integer", "format": "int64", "maxLength": 2},
        "short": {"$ref": "#/$defs/Short"},
        "named": {"$ref": "#/$defs/Name", "minItems": 1}
      },
      "$defs": {
        "Short": {"type": "array", "items": {"type": "integer"}, "maxLength": 2},
        "Name": {"type": "string"}
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  length_keywords_by_type.json

        from __future__ import annotations

        from collections.abc import Sequence
        from enum import Enum
        from typing import Annotated

        from pydantic import BaseModel, Field, RootModel
        from typing_extensions import TypeAliasType

        EitherString = TypeAliasType("EitherString", Annotated[str, Field(max_length=2)])


        class Branch(RootModel[list[int]]):
            root: list[int]


        class Branch1(RootModel[str]):
            root: Annotated[str, Field(max_length=3)]


        class NestedItem(RootModel[list[int]]):
            root: list[int]


        class Letter(Enum):
            xx = 'xx'
            yy = 'yy'


        class LetterSeqEnum(Enum):
            xx = 'xx'
            yy = 'yy'


        class Short(RootModel[list[int]]):
            root: list[int]


        class Name(RootModel[str]):
            root: str


        class LengthKeywordsByType(BaseModel):
            tags: list[str] | None = None
            counted: Annotated[list[str] | None, Field(max_length=3)] = None
            code: str | None = None
            either: EitherString | list[int] | None = None
            branch: Branch | Branch1 | None = None
            untyped: list[int] | None = None
            nested: list[NestedItem] | None = None
            by_key: dict[str, list[int]] | None = None
            letters: list[Letter] | None = None
            letter_seq: Sequence[LetterSeqEnum] | None = None
            as_text: str | None = None
            count: int | None = None
            short: Short | None = None
            named: str | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  length_keywords_by_type.json

        from __future__ import annotations

        from collections.abc import Sequence
        from enum import Enum
        from typing import Annotated

        from pydantic import BaseModel, Field, RootModel
        from typing_extensions import TypeAliasType

        EitherString = TypeAliasType("EitherString", Annotated[str, Field(max_length=2)])


        class Branch(RootModel[list[int]]):
            root: Annotated[list[int], Field(max_length=3)]


        class Branch1(RootModel[str]):
            root: Annotated[str, Field(max_length=3)]


        class NestedItem(RootModel[list[int]]):
            root: Annotated[list[int], Field(max_length=1)]


        class Letter(Enum):
            xx = 'xx'
            yy = 'yy'


        class LetterSeqEnum(Enum):
            xx = 'xx'
            yy = 'yy'


        class Short(RootModel[list[int]]):
            root: Annotated[list[int], Field(max_length=2)]


        class Name(RootModel[str]):
            root: str


        class LengthKeywordsByType(BaseModel):
            tags: Annotated[list[str] | None, Field(max_length=2, min_length=1)] = None
            counted: Annotated[list[str] | None, Field(max_length=3)] = None
            code: Annotated[str | None, Field(max_length=2, min_length=1)] = None
            either: EitherString | list[int] | None = None
            branch: Branch | Branch1 | None = None
            untyped: Annotated[list[int] | None, Field(max_length=2)] = None
            nested: list[NestedItem] | None = None
            by_key: dict[str, list[int]] | None = None
            letters: Annotated[list[Letter] | None, Field(max_length=2)] = None
            letter_seq: Annotated[Sequence[LetterSeqEnum] | None, Field(max_length=2)] = None
            as_text: Annotated[str | None, Field(max_length=2)] = None
            count: int | None = None
            short: Short | None = None
            named: Annotated[str | None, Field(min_length=1)] = None
        ```

        <!-- fmt: on -->

---

## `--read-mapping-keys-by-schema-tag-type` {#read-mapping-keys-by-schema-tag-type}

Read discriminator mapping keys as values of the tag type the schema declares.

A mapping key is text, so the key `'2'` of a variant whose tag property is an integer enum names the integer `2`. When
an earlier discriminated union already wrote the tag field of the variant, or of the base it inherits it from, as its
own `Literal`, the key was read against that `Literal` or stayed text, `Literal['2']`, so the union rejected
`{"kind": 2}` and accepted `{"kind": "2"}`, and the output depended on the order of the unions (as in 0.100.0). With
this option the key is read against the type the schema declares, `Literal[2]`, whichever union comes first.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input mapping_key_after_union.yaml --read-mapping-keys-by-schema-tag-type # (1)!
    ```

    1. :material-arrow-left: `--read-mapping-keys-by-schema-tag-type` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```yaml
    openapi: '3.1.0'
    info: {title: A mapping key naming a subclass of a variant an earlier union tagged, version: 1.0.0}
    paths: {}
    components:
      schemas:
        Base:
          type: object
          required: [kind]
          properties:
            kind: {type: integer, enum: [1, 2]}
        Child:
          allOf:
            - $ref: '#/components/schemas/Base'
            - type: object
              properties:
                name: {type: string}
        Other:
          type: object
          required: [kind]
          properties:
            kind: {type: integer, const: 5}
        First:
          oneOf:
            - $ref: '#/components/schemas/Base'
            - $ref: '#/components/schemas/Other'
          discriminator:
            propertyName: kind
            mapping:
              '1': '#/components/schemas/Base'
              '5': '#/components/schemas/Other'
        Second:
          oneOf:
            - $ref: '#/components/schemas/Child'
            - $ref: '#/components/schemas/Other'
          discriminator:
            propertyName: kind
            mapping:
              '2': '#/components/schemas/Child'
              '5': '#/components/schemas/Other'
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  mapping_key_after_union.yaml

        from __future__ import annotations

        from enum import IntEnum
        from typing import Literal

        from pydantic import BaseModel, Field, RootModel


        class Kind(IntEnum):
            integer_1 = 1
            integer_2 = 2


        class Base(BaseModel):
            kind: Literal[1]


        class Child(Base):
            name: str | None = None
            kind: Literal[2]


        class Other(BaseModel):
            kind: Literal[5]


        class First(RootModel[Base | Other]):
            root: Base | Other = Field(..., discriminator='kind')


        class Second(RootModel[Child | Other]):
            root: Child | Other = Field(..., discriminator='kind')
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  mapping_key_after_union.yaml

        from __future__ import annotations

        from enum import IntEnum
        from typing import Literal

        from pydantic import BaseModel, Field, RootModel


        class Kind(IntEnum):
            integer_1 = 1
            integer_2 = 2


        class Base(BaseModel):
            kind: Literal[1]


        class Child(Base):
            name: str | None = None
            kind: Literal['2']


        class Other(BaseModel):
            kind: Literal[5]


        class First(RootModel[Base | Other]):
            root: Base | Other = Field(..., discriminator='kind')


        class Second(RootModel[Child | Other]):
            root: Child | Other = Field(..., discriminator='kind')
        ```

        <!-- fmt: on -->

---

## `--read-msgspec-union-bounds-exactly` {#read-msgspec-union-bounds-exactly}

Decide the bounds of the int member of a msgspec union on the bounds the schema writes.

msgspec decodes every JSON integer as the int member of a union that has a float member too, so the int member goes
without its `Meta` bounds when they would reject an integer the float member accepts. Without this option the float
member's bound is read as the float it is written as, which past `2**53` is another integer: `{"type": "number",
"minimum": 1234567890123456700}` reads as `1234567890123456768`, so `Annotated[int, Meta(ge=1234567890123456750)]`
keeps its bound and rejects `1234567890123456720`, which the number branch accepts. With it the check reads the bounds
the schema writes, exactly (msgspec.Struct output only).

!!! tip "Usage"

    ```bash
    datamodel-codegen --input union_integer_bounds.json --output-model-type msgspec.Struct --read-msgspec-union-bounds-exactly # (1)!
    ```

    1. :material-arrow-left: `--read-msgspec-union-bounds-exactly` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Model",
      "type": "object",
      "properties": {
        "wide": {
          "anyOf": [
            {"type": "integer", "minimum": 1234567890123456750},
            {"type": "number", "minimum": 1234567890123456700}
          ]
        },
        "narrow": {
          "anyOf": [
            {"type": "integer", "minimum": 1234567890123456769},
            {"type": "number", "minimum": 1234567890123456770}
          ]
        },
        "small": {
          "anyOf": [
            {"type": "integer", "minimum": 10},
            {"type": "number", "minimum": 5.5}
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
        #   filename:  union_integer_bounds.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from typing import Annotated, TypeAlias

        from msgspec import UNSET, Meta, Struct, UnsetType

        Wide: TypeAlias = Annotated[int, Meta(ge=1234567890123456750)]


        Wide1: TypeAlias = Annotated[float, Meta(ge=1.2345678901234568e+18)]


        Narrow: TypeAlias = Annotated[int, Meta(ge=1234567890123456769)]


        Narrow1: TypeAlias = Annotated[float, Meta(ge=1.2345678901234568e+18)]


        Small: TypeAlias = Annotated[int, Meta(ge=10)]


        Small1: TypeAlias = Annotated[float, Meta(ge=5.5)]


        class Model(Struct):
            wide: int | Wide1 | UnsetType = UNSET
            narrow: Narrow | Narrow1 | UnsetType = UNSET
            small: int | Small1 | UnsetType = UNSET
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  union_integer_bounds.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from typing import Annotated, TypeAlias

        from msgspec import UNSET, Meta, Struct, UnsetType

        Wide: TypeAlias = Annotated[int, Meta(ge=1234567890123456750)]


        Wide1: TypeAlias = Annotated[float, Meta(ge=1.2345678901234568e+18)]


        Narrow: TypeAlias = Annotated[int, Meta(ge=1234567890123456769)]


        Narrow1: TypeAlias = Annotated[float, Meta(ge=1.2345678901234568e+18)]


        Small: TypeAlias = Annotated[int, Meta(ge=10)]


        Small1: TypeAlias = Annotated[float, Meta(ge=5.5)]


        class Model(Struct):
            wide: Wide | Wide1 | UnsetType = UNSET
            narrow: int | Narrow1 | UnsetType = UNSET
            small: int | Small1 | UnsetType = UNSET
        ```

        <!-- fmt: on -->

---

## `--read-object-keywords-by-type` {#read-object-keywords-by-type}

Read the keywords that constrain objects only beside an `anyOf` or `oneOf` for its objects.

`properties`, `patternProperties`, `additionalProperties`, `propertyNames`, `unevaluatedProperties`, `required`,
`minProperties` and `maxProperties` apply to objects only. Without this option every branch of an `anyOf` or `oneOf`
is read with those beside it, so a `{"type": "string"}` branch beside `patternProperties` becomes a map, which merges
with the object branch and leaves the string out: `"icons/star.png"` is rejected. With it a branch that admits no
object, such as a string `type`, a `const`, an `enum`, an `allOf` of such parts or a `$ref` naming such a schema, is
read without them and keeps its type, while the object branches still take them. Under
`--generate-schema-validators` such a site is the union of its branches instead of one validated object model.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input string_branches_beside_object_keywords.json --read-object-keywords-by-type # (1)!
    ```

    1. :material-arrow-left: `--read-object-keywords-by-type` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Manifest",
      "type": "object",
      "properties": {
        "default_icon": {"$ref": "#/definitions/icon"},
        "page_icon": {
          "anyOf": [{"type": "string"}, {"type": "object"}],
          "patternProperties": {"^[1-9]\\d+$": {"type": "string"}},
          "additionalProperties": false
        },
        "theme": {
          "oneOf": [{"type": ["string", "null"]}, {"type": "object"}],
          "properties": {"light": {"type": "string"}, "dark": {"type": "string"}},
          "required": ["light"]
        },
        "action_icon": {
          "anyOf": [{"$ref": "#/definitions/path"}, {"type": "object"}],
          "patternProperties": {"^[1-9]\\d+$": {"type": "string"}}
        },
        "sidebar_theme": {
          "anyOf": [{"$ref": "#/definitions/path"}, {"type": "object"}],
          "properties": {"light": {"type": "string"}},
          "required": ["light"]
        }
      },
      "definitions": {
        "path": {"type": "string"},
        "icon": {
          "anyOf": [{"type": "string"}, {"type": "object"}],
          "additionalProperties": false,
          "patternProperties": {"^[1-9]\\d+$": {"type": "string", "format": "uri-reference"}},
          "format": "uri-reference"
        }
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  string_branches_beside_object_keywords.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel, RootModel, constr


        class Theme(BaseModel):
            light: str
            dark: str | None = None


        class SidebarTheme(BaseModel):
            light: str


        class Path(RootModel[str]):
            root: str


        class Icon(RootModel[str | dict[constr(pattern=r'^[1-9]\d+$'), str]]):
            root: str | dict[constr(pattern=r'^[1-9]\d+$'), str]


        class Manifest(BaseModel):
            default_icon: Icon | None = None
            page_icon: str | dict[constr(pattern=r'^[1-9]\d+$'), str] | None = None
            theme: str | Theme | None = None
            action_icon: Path | dict[constr(pattern=r'^[1-9]\d+$'), str] | None = None
            sidebar_theme: Path | SidebarTheme | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  string_branches_beside_object_keywords.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel, RootModel, constr


        class Theme(BaseModel):
            light: str
            dark: str | None = None


        class SidebarTheme(BaseModel):
            light: str


        class Path(RootModel[str]):
            root: str


        class Icon(RootModel[dict[constr(pattern=r'^[1-9]\d+$'), str]]):
            root: dict[constr(pattern=r'^[1-9]\d+$'), str]


        class Manifest(BaseModel):
            default_icon: Icon | None = None
            page_icon: dict[constr(pattern=r'^[1-9]\d+$'), str] | None = None
            theme: Theme | None = None
            action_icon: Path | dict[constr(pattern=r'^[1-9]\d+$'), str] | None = None
            sidebar_theme: SidebarTheme | None = None
        ```

        <!-- fmt: on -->

---

## `--remove-special-field-name-prefix` {#remove-special-field-name-prefix}

Remove the special prefix from field names.

The `--remove-special-field-name-prefix` flag configures the code generation behavior.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input special_prefix_model.json --remove-special-field-name-prefix # (1)!
    ```

    1. :material-arrow-left: `--remove-special-field-name-prefix` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
        "$id": "schema_v2.json",
        "$schema": "http://json-schema.org/schema#",
    
        "type": "object",
        "properties": {
            "@id": {
                "type": "string",
                "format": "uri",
                "pattern": "^http.*$",
                "title": "Id must be presesnt and must be a URI"
            },
            "@type": { "type": "string" },
            "@+!type": { "type": "string" },
            "@-!type": { "type": "string" },
            "profile": { "type": "string" }
        },
        "required": ["@id", "@type"]
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  special_prefix_model.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from pydantic import AnyUrl, BaseModel, Field


    class Model(BaseModel):
        id: AnyUrl = Field(..., alias='@id', title='Id must be presesnt and must be a URI')
        type: str = Field(..., alias='@type')
        type_1: str | None = Field(None, alias='@+!type')
        type_2: str | None = Field(None, alias='@-!type')
        profile: str | None = None
    ```

    <!-- fmt: on -->

---

## `--rename-fields-hiding-types-from-type-checkers` {#rename-fields-hiding-types-from-type-checkers}

Tell a field named like its type from that type for type checkers.

A field that the class body assigns (`Address: Address | None = None`, `field(...)`) and that is named like the type
of its annotation is read by type checkers as the field itself, so ty and Pyright reject the annotation, although the
generated class works at run time. With the option `msgspec.Struct` output renames the field and keeps the wire name in
`name=` (`Address_1: Address | UnsetType = field(name='Address', default=UNSET)`), and `dataclasses.dataclass` output,
which has no alias to keep the wire name, renames the type (`class Address_1`), as `--field-type-collision-strategy
rename-type` does for Pydantic. A field that the class body does not assign, and a `TypedDict` key, keep their names.
A subclass that redeclares a renamed field takes its name, as with `--rename-redeclared-fields-hiding-types`. Without
the option the output is as in 0.100.0.

**Option relationships:**

- **Implies:** [`--rename-redeclared-fields-hiding-types`](field-customization.md#rename-redeclared-fields-hiding-types) enabled

!!! tip "Usage"

    ```bash
    datamodel-codegen --input field_named_like_type_assigned.json --rename-fields-hiding-types-from-type-checkers --output-model-type dataclasses.dataclass # (1)!
    ```

    1. :material-arrow-left: `--rename-fields-hiding-types-from-type-checkers` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Model",
      "type": "object",
      "required": ["Address"],
      "properties": {
        "Address": {"$ref": "#/$defs/Address"},
        "Phone": {"$ref": "#/$defs/Phone"},
        "Tag": {"type": "array", "items": {"$ref": "#/$defs/Tag"}},
        "Contact": {"$ref": "#/$defs/Contact"}
      },
      "$defs": {
        "Address": {"type": "object", "properties": {"city": {"type": "string"}}},
        "Phone": {"type": "object", "properties": {"number": {"type": "string"}}},
        "Tag": {"type": "object", "properties": {"label": {"type": "string"}}},
        "Contact": {
          "type": "object",
          "required": ["Contact"],
          "properties": {"Contact": {"$ref": "#/$defs/Phone"}, "Phone": {"$ref": "#/$defs/Phone"}}
        },
        "Business": {
          "allOf": [
            {"$ref": "#/$defs/Contact"},
            {"properties": {"Phone": {"$ref": "#/$defs/Address"}, "Tag": {"$ref": "#/$defs/Tag"}}}
          ]
        },
        "Branch": {"allOf": [{"$ref": "#/$defs/Contact"}, {"properties": {"Phone": {"$ref": "#/$defs/Phone"}}}]}
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  field_named_like_type_assigned.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from dataclasses import dataclass


        @dataclass
        class Address:
            city: str | None = None


        @dataclass
        class Phone_1:
            number: str | None = None


        @dataclass
        class Tag_1:
            label: str | None = None


        @dataclass
        class Contact_1:
            Contact: Phone_1
            Phone: Phone_1 | None = None


        @dataclass
        class Business(Contact_1):
            Phone: Address | None = None
            Tag: Tag_1 | None = None


        @dataclass
        class Branch(Contact_1):
            Phone: Phone_1 | None = None


        @dataclass
        class Model:
            Address: Address
            Phone: Phone_1 | None = None
            Tag: list[Tag_1] | None = None
            Contact: Contact_1 | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  field_named_like_type_assigned.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from dataclasses import dataclass, field


        @dataclass
        class Address:
            city: str | None = None


        @dataclass
        class Phone:
            number: str | None = None


        @dataclass
        class Tag:
            label: str | None = None


        @dataclass
        class Contact:
            Contact: Phone
            Phone: Phone | None = field(default_factory=lambda: None)


        @dataclass
        class Business(Contact):
            Phone: Address | None = None
            Tag: Tag | None = field(default_factory=lambda: None)


        @dataclass
        class Branch(Contact):
            Phone: Phone | None = field(default_factory=lambda: None)


        @dataclass
        class Model:
            Address: Address
            Phone: Phone | None = field(default_factory=lambda: None)
            Tag: list[Tag] | None = field(default_factory=lambda: None)
            Contact: Contact | None = field(default_factory=lambda: None)
        ```

        <!-- fmt: on -->

---

## `--rename-redeclared-fields-hiding-types` {#rename-redeclared-fields-hiding-types}

Give a field that a subclass redeclares the name its base's field was given.

A field named like its type (`Pet: Pet`) is renamed with the wire name as its alias (`Pet_1` with `alias='Pet'`). A
subclass that redeclares the field with another type (`Pet: Dog`) has no type of that name to hide, so it kept its own
name beside the inherited renamed field, and the class held two fields that read the key `Pet`: a payload set both
and a dump by alias wrote the key twice. With the option the redeclared field takes the name of the field of its
family that was renamed, and overrides it; without it the output is as in 0.100.0. The option also applies to what
`--rename-fields-hiding-types-from-type-checkers` renames.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input field_named_like_type_redeclared.json --rename-redeclared-fields-hiding-types --output-model-type pydantic_v2.BaseModel # (1)!
    ```

    1. :material-arrow-left: `--rename-redeclared-fields-hiding-types` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Kennel",
      "type": "object",
      "properties": {
        "owner": {"$ref": "#/$defs/Owner"},
        "leaf": {"$ref": "#/$defs/Leaf"},
        "hiding": {"$ref": "#/$defs/Hiding"},
        "below": {"$ref": "#/$defs/Below"},
        "bottom": {"$ref": "#/$defs/Bottom"}
      },
      "$defs": {
        "Pet": {"type": "object", "properties": {"name": {"type": "string"}}},
        "Dog": {"type": "object", "properties": {"bark": {"type": "boolean"}}},
        "Cat": {"type": "object", "properties": {"purr": {"type": "boolean"}}},
        "Base": {"type": "object", "properties": {"Pet": {"$ref": "#/$defs/Pet"}}},
        "Owner": {"allOf": [{"$ref": "#/$defs/Base"}, {"properties": {"Pet": {"$ref": "#/$defs/Dog"}}}]},
        "Mid": {"allOf": [{"$ref": "#/$defs/Base"}, {"properties": {"Pet": {"$ref": "#/$defs/Dog"}}}]},
        "Leaf": {"allOf": [{"$ref": "#/$defs/Mid"}, {"properties": {"Pet": {"$ref": "#/$defs/Cat"}}}]},
        "Plain": {"type": "object", "properties": {"Pet": {"$ref": "#/$defs/Dog"}}},
        "Hiding": {"allOf": [{"$ref": "#/$defs/Plain"}, {"properties": {"Pet": {"$ref": "#/$defs/Pet"}}}]},
        "Bridge": {"allOf": [{"$ref": "#/$defs/Base"}, {"properties": {"note": {"type": "string"}}}]},
        "Below": {"allOf": [{"$ref": "#/$defs/Bridge"}, {"properties": {"Pet": {"$ref": "#/$defs/Cat"}}}]},
        "Top": {"type": "object", "properties": {"Pet": {"$ref": "#/$defs/Dog"}}},
        "Middle": {"allOf": [{"$ref": "#/$defs/Top"}, {"properties": {"note": {"type": "string"}}}]},
        "Bottom": {"allOf": [{"$ref": "#/$defs/Middle"}, {"properties": {"Pet": {"$ref": "#/$defs/Pet"}}}]}
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  field_named_like_type_redeclared.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel, Field


        class Pet(BaseModel):
            name: str | None = None


        class Dog(BaseModel):
            bark: bool | None = None


        class Cat(BaseModel):
            purr: bool | None = None


        class Base(BaseModel):
            Pet_1: Pet | None = Field(None, alias='Pet')


        class Owner(Base):
            Pet_1: Dog | None = Field(None, alias='Pet')


        class Mid(Base):
            Pet_1: Dog | None = Field(None, alias='Pet')


        class Leaf(Mid):
            Pet_1: Cat | None = Field(None, alias='Pet')


        class Plain(BaseModel):
            Pet_1: Dog | None = Field(None, alias='Pet')


        class Hiding(Plain):
            Pet_1: Pet | None = Field(None, alias='Pet')


        class Bridge(Base):
            note: str | None = None


        class Below(Bridge):
            Pet_1: Cat | None = Field(None, alias='Pet')


        class Top(BaseModel):
            Pet_1: Dog | None = Field(None, alias='Pet')


        class Middle(Top):
            note: str | None = None


        class Bottom(Middle):
            Pet_1: Pet | None = Field(None, alias='Pet')


        class Kennel(BaseModel):
            owner: Owner | None = None
            leaf: Leaf | None = None
            hiding: Hiding | None = None
            below: Below | None = None
            bottom: Bottom | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  field_named_like_type_redeclared.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel, Field


        class Pet(BaseModel):
            name: str | None = None


        class Dog(BaseModel):
            bark: bool | None = None


        class Cat(BaseModel):
            purr: bool | None = None


        class Base(BaseModel):
            Pet_1: Pet | None = Field(None, alias='Pet')


        class Owner(Base):
            Pet: Dog | None = None


        class Mid(Base):
            Pet: Dog | None = None


        class Leaf(Mid):
            Pet: Cat | None = None


        class Plain(BaseModel):
            Pet: Dog | None = None


        class Hiding(Plain):
            Pet_1: Pet | None = Field(None, alias='Pet')


        class Bridge(Base):
            note: str | None = None


        class Below(Bridge):
            Pet: Cat | None = None


        class Top(BaseModel):
            Pet: Dog | None = None


        class Middle(Top):
            note: str | None = None


        class Bottom(Middle):
            Pet_1: Pet | None = Field(None, alias='Pet')


        class Kennel(BaseModel):
            owner: Owner | None = None
            leaf: Leaf | None = None
            hiding: Hiding | None = None
            below: Below | None = None
            bottom: Bottom | None = None
        ```

        <!-- fmt: on -->

---

## `--serialization-aliases` {#serialization-aliases}

Apply custom Pydantic v2 serialization aliases via inline JSON or a JSON file path.

The `--serialization-aliases` option lets Pydantic v2 models keep input aliases
or validation aliases while using separate output-only names for serialization.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input serialization_aliases.json --aliases aliases/serialization_aliases.json --serialization-aliases aliases/serialization_aliases_output.json --output-model-type pydantic_v2.BaseModel # (1)!
    ```

    1. :material-arrow-left: `--serialization-aliases` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Messaging",
      "type": "object",
      "definitions": {
        "SendMessageV2": {
          "type": "object",
          "properties": {
            "textMessage": {
              "type": "string"
            }
          },
          "required": ["textMessage"]
        },
        "OtherMessage": {
          "type": "object",
          "properties": {
            "other-name": {
              "type": "string"
            }
          },
          "required": ["other-name"]
        },
        "SameNameMessage": {
          "type": "object",
          "properties": {
            "same-name": {
              "type": "string"
            }
          },
          "required": ["same-name"]
        },
        "RequiredOnlyMessage": {
          "type": "object",
          "allOf": [
            {
              "type": "object",
              "properties": {
                "known-name": {
                  "type": "string"
                }
              },
              "required": [
                "known-name",
                "missing-required",
                "plain-missing",
                "allof-unmapped"
              ]
            }
          ],
          "required": [
            "known-name",
            "missing-required",
            "plain-missing",
            "allof-unmapped"
          ]
        },
        "RequiredOnlyGrandBase": {
          "type": "object",
          "properties": {
            "grand-name": {
              "type": "integer"
            },
            "bare-name": {}
          },
          "required": ["grand-name", "bare-name"]
        },
        "RequiredOnlyBase": {
          "type": "object",
          "properties": {
            "base-name": {
              "type": "string"
            }
          },
          "allOf": [
            {
              "$ref": "#/definitions/RequiredOnlyGrandBase"
            }
          ],
          "required": ["base-name"]
        },
        "RequiredOnlyRefMessage": {
          "type": "object",
          "properties": {
            "own-name": {
              "type": "string"
            }
          },
          "allOf": [
            {
              "$ref": "#/definitions/RequiredOnlyBase"
            }
          ],
          "required": [
            "own-name",
            "grand-name",
            "bare-name",
            "ignored-missing",
            "ref-missing-required",
            "ref-plain-missing"
          ]
        },
        "RequiredOnlyEmptyAllOfBase": {
          "type": "object",
          "allOf": [
            {
              "type": "object"
            }
          ]
        },
        "RequiredOnlyEmptyAllOfMessage": {
          "type": "object",
          "allOf": [
            {
              "$ref": "#/definitions/RequiredOnlyEmptyAllOfBase"
            }
          ],
          "required": ["empty-missing"]
        },
        "RequiredOnlyRecursiveEmptyGrandBase": {
          "type": "object",
          "properties": {
            "unrelated-name": {
              "type": "string"
            }
          }
        },
        "RequiredOnlyRecursiveEmptyBase": {
          "type": "object",
          "allOf": [
            {
              "$ref": "#/definitions/RequiredOnlyRecursiveEmptyGrandBase"
            }
          ]
        },
        "RequiredOnlyRecursiveEmptyMessage": {
          "type": "object",
          "allOf": [
            {
              "$ref": "#/definitions/RequiredOnlyRecursiveEmptyBase"
            }
          ],
          "required": ["recursive-missing"]
        }
      },
      "properties": {
        "send": {
          "$ref": "#/definitions/SendMessageV2"
        },
        "other": {
          "$ref": "#/definitions/OtherMessage"
        },
        "same": {
          "$ref": "#/definitions/SameNameMessage"
        },
        "requiredOnly": {
          "$ref": "#/definitions/RequiredOnlyMessage"
        },
        "requiredOnlyRef": {
          "$ref": "#/definitions/RequiredOnlyRefMessage"
        },
        "requiredOnlyEmptyAllOf": {
          "$ref": "#/definitions/RequiredOnlyEmptyAllOfMessage"
        },
        "requiredOnlyRecursiveEmpty": {
          "$ref": "#/definitions/RequiredOnlyRecursiveEmptyMessage"
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  serialization_aliases.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from typing import Any

    from pydantic import AliasChoices, BaseModel, Field


    class SendMessageV2(BaseModel):
        message: str = Field(
            ...,
            serialization_alias='messageText',
            validation_alias=AliasChoices('textMessage', 'message', 'text'),
        )


    class OtherMessage(BaseModel):
        other_name: str = Field(..., alias='other-name', serialization_alias='otherName')


    class SameNameMessage(BaseModel):
        same_name: str = Field(..., alias='same-name', serialization_alias='same_name')


    class RequiredOnlyMessage(BaseModel):
        known_name: str = Field(..., alias='known-name')
        missingRequiredInput: Any = Field(
            ...,
            serialization_alias='missingRequired',
            validation_alias=AliasChoices('missing-required', 'missingRequiredInput'),
        )
        plainMissingInput: Any = Field(
            ..., alias='plain-missing', serialization_alias='plainMissing'
        )
        allof_unmapped: Any = Field(..., alias='allof-unmapped')


    class RequiredOnlyGrandBase(BaseModel):
        grand_name: int = Field(..., alias='grand-name')
        bare_name: Any = Field(..., alias='bare-name')


    class RequiredOnlyBase(RequiredOnlyGrandBase):
        base_name: str = Field(..., alias='base-name')


    class RequiredOnlyRefMessage(RequiredOnlyBase):
        own_name: str = Field(..., alias='own-name')
        grand_name: int = Field(
            ...,
            serialization_alias='grandName',
            validation_alias=AliasChoices('grand-name', 'grandInput'),
        )
        bare_name: Any = Field(..., alias='bare-name', serialization_alias='bareName')
        ignored_missing: Any = Field(..., alias='ignored-missing')
        refMissingInput: Any = Field(
            ...,
            serialization_alias='refMissingRequired',
            validation_alias=AliasChoices('ref-missing-required', 'refMissingInput'),
        )
        refPlainMissingInput: Any = Field(
            ..., alias='ref-plain-missing', serialization_alias='refPlainMissing'
        )


    class RequiredOnlyEmptyAllOfBase(BaseModel):
        pass


    class RequiredOnlyEmptyAllOfMessage(RequiredOnlyEmptyAllOfBase):
        emptyMissingInput: Any = Field(
            ...,
            serialization_alias='emptyMissing',
            validation_alias=AliasChoices('empty-missing', 'emptyMissingInput'),
        )


    class RequiredOnlyRecursiveEmptyGrandBase(BaseModel):
        unrelated_name: str | None = Field(None, alias='unrelated-name')


    class RequiredOnlyRecursiveEmptyBase(RequiredOnlyRecursiveEmptyGrandBase):
        pass


    class RequiredOnlyRecursiveEmptyMessage(RequiredOnlyRecursiveEmptyBase):
        recursiveMissingInput: Any = Field(
            ..., alias='recursive-missing', serialization_alias='recursiveMissing'
        )


    class Messaging(BaseModel):
        send: SendMessageV2 | None = None
        other: OtherMessage | None = None
        same: SameNameMessage | None = None
        requiredOnly: RequiredOnlyMessage | None = None
        requiredOnlyRef: RequiredOnlyRefMessage | None = None
        requiredOnlyEmptyAllOf: RequiredOnlyEmptyAllOfMessage | None = None
        requiredOnlyRecursiveEmpty: RequiredOnlyRecursiveEmptyMessage | None = None
    ```

    <!-- fmt: on -->

---

## `--set-default-enum-member` {#set-default-enum-member}

Use the legacy flag for deserializing enum defaults.

The `--set-default-enum-member` flag is deprecated. Use `--deserialize-default-values enum` instead.

**Deprecated:** --set-default-enum-member is deprecated. Use --deserialize-default-values enum instead.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input duplicate_enum.json --reuse-model --set-default-enum-member # (1)!
    ```

    1. :material-arrow-left: `--set-default-enum-member` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema",
      "title": "User",
      "type": "object",
      "properties": {
        "name": {
          "type": "string"
        },
        "animal": {
          "type": "string",
          "enum": [
            "dog",
            "cat",
            "snake"
          ],
          "default": "dog"
        },
        "pet": {
          "type": "string",
          "enum": [
            "dog",
            "cat",
            "snake"
          ],
          "default": "cat"
        },
        "redistribute": {
          "type": "array",
          "items": {
            "type": "string",
            "enum": [
              "static",
              "connected"
            ]
          }
        }
      },
      "definitions": {
        "redistribute": {
          "type": "array",
          "items": {
            "type": "string",
            "enum": [
              "static",
              "connected"
            ]
          },
          "description": "Redistribute type for routes."
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  duplicate_enum.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from enum import Enum

    from pydantic import BaseModel, Field, RootModel


    class Animal(Enum):
        dog = 'dog'
        cat = 'cat'
        snake = 'snake'


    class RedistributeEnum(Enum):
        static = 'static'
        connected = 'connected'


    class User(BaseModel):
        name: str | None = None
        animal: Animal | None = Animal.dog
        pet: Animal | None = Animal.cat
        redistribute: list[RedistributeEnum] | None = None


    class Redistribute(RootModel[list[RedistributeEnum]]):
        root: list[RedistributeEnum] = Field(
            ..., description='Redistribute type for routes.'
        )
    ```

    <!-- fmt: on -->

---

## `--snake-case-field` {#snake-case-field}

Convert field names to snake_case format.

The `--snake-case-field` flag converts camelCase or PascalCase field names
to snake_case format in the generated Python code, following Python naming
conventions (PEP 8).

**Related:** [`--capitalize-enum-members`](#capitalize-enum-members)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input invalid_enum_name.json --snake-case-field # (1)!
    ```

    1. :material-arrow-left: `--snake-case-field` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "InvalidEnum",
      "type": "string",
      "enum": [
        "1 value",
        " space",
        "*- special",
        "schema",
        "MRO",
        "mro"
      ]
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  invalid_enum_name.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from enum import Enum


    class InvalidEnum(Enum):
        field_1_value = '1 value'
        field_space = ' space'
        field___special = '*- special'
        schema = 'schema'
        mro_1 = 'MRO'
        mro_ = 'mro'
    ```

    <!-- fmt: on -->

---

## `--special-field-name-prefix` {#special-field-name-prefix}

Prefix to add to special field names (like reserved keywords).

The `--special-field-name-prefix` flag configures the code generation behavior.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input special_enum.json --special-field-name-prefix special # (1)!
    ```

    1. :material-arrow-left: `--special-field-name-prefix` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "type": "string",
      "enum": [
        true,
        false,
        "",
        "\n",
        "\r\n",
        "\t",
        "\\x08",
        null,
        "\\"
      ]
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  special_enum.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from enum import Enum

    from pydantic import RootModel


    class ModelEnum(Enum):
        True_ = True
        False_ = False
        special_ = ''
        special__1 = '\n'
        special__ = '\r\n'
        special__2 = '\t'
        special_x08 = '\\x08'
        special__3 = '\\'


    class Model(RootModel[ModelEnum | None]):
        root: ModelEnum | None = None
    ```

    <!-- fmt: on -->

---

## `--tag-variants-by-listed-schema` {#tag-variants-by-listed-schema}

Tag a variant of a discriminated union also by the schema the union lists for it.

With the option no class loses a name it is tagged by, except a msgspec Struct, which has one tag. All other models
still read every document they read without it.

A discriminated union can list a schema that is not the one its class is generated for: a nullable schema or an alias
of it, an inline variant, or a duplicate that `--reuse-model` replaced. The mapping keys then name the listed schema,
and the class does not get them. It is tagged by its own name, or by an internal path of the generator that no document
carries, so the union refuses the documents that its mapping selects the class by. With this option:

- The keys that name a nullable schema or an alias join the tags of the class. They come first and the class name last,
  as in `Literal['cat', 'tom', 'Cat']`, if every union lists the class through such a schema and names it by a key, and
  the class name is no key or tag in these unions. Otherwise the tags the class has come first.
- An internal path gives way to the mapping keys that name the listed schema, or else to the name of that schema, or
  else to the class name. All unions that list the class count.
- A key that another variant of one of these unions has too is not taken, nor one that a `Literal` cannot hold, such as
  `1.5` of a `number`, or in a msgspec Struct `true` and an integer beyond 64 bits.
- A default that `--use-one-literal-as-default` writes is the first tag, so an object built without a tag is written
  with the key. A default of the schema stays if it is a tag.
- A msgspec Struct takes the first tag. Where that is a key, the class name is refused: `{"kind": "Cat"}`, where the
  mapping says `cat`. A property with `default: {"kind": "Cat"}` is not read by it either: a document that leaves the
  property out is refused, or the property holds the plain `dict`. A warning names each such Struct with the tags it
  does not read. Where another Struct tagged by the same property keeps a text tag, the Struct takes no integer key, as
  msgspec refuses a union that mixes the two.

A class tagged by an internal path refused every document that carries a tag. In a union without a discriminator, such
as `anyOf` of a model and any object, a document can therefore be read as the model where it was read as a `dict` or as
another model.

The option is on in the presets dated 20261229. Without it the output is unchanged, as in 0.118.0.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input zoo.json --output-model-type pydantic_v2.BaseModel --collapse-root-models --tag-variants-by-listed-schema # (1)!
    ```

    1. :material-arrow-left: `--tag-variants-by-listed-schema` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Zoo",
      "type": "object",
      "properties": {
        "animals": {
          "type": "array",
          "items": {
            "oneOf": [
              {
                "$ref": "#/$defs/Cat"
              }
            ],
            "discriminator": {
              "propertyName": "kind",
              "mapping": {
                "cat": "#/$defs/Cat"
              }
            }
          }
        }
      },
      "$defs": {
        "Pet": {
          "type": "object",
          "required": [
            "kind"
          ],
          "properties": {
            "kind": {
              "type": "string"
            }
          }
        },
        "Cat": {
          "anyOf": [
            {
              "allOf": [
                {
                  "$ref": "#/$defs/Pet"
                },
                {
                  "type": "object",
                  "properties": {
                    "lives": {
                      "type": "integer"
                    }
                  }
                }
              ]
            },
            {
              "type": "null"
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
        #   filename:  zoo.json

        from __future__ import annotations

        from typing import Annotated, Literal

        from pydantic import BaseModel, Field


        class Pet(BaseModel):
            kind: str


        class Cat1(Pet):
            lives: int | None = None
            kind: Literal['cat']


        class Zoo(BaseModel):
            animals: list[Annotated[Cat1, Field(discriminator='kind')] | None] | None = None
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  zoo.json

        from __future__ import annotations

        from typing import Annotated, Literal

        from pydantic import BaseModel, Field


        class Pet(BaseModel):
            kind: str


        class Cat1(Pet):
            lives: int | None = None
            kind: Literal['0#-datamodel-code-generator-#-allOf-#-special-#']


        class Zoo(BaseModel):
            animals: list[Annotated[Cat1, Field(discriminator='kind')] | None] | None = None
        ```

        <!-- fmt: on -->

---

## `--use-attribute-docstrings` {#use-attribute-docstrings}

Generate field descriptions as attribute docstrings instead of Field descriptions.

The `--use-attribute-docstrings` flag places field descriptions in Python docstring
format (PEP 224 attribute docstrings) rather than in Field(..., description=...).
This provides better IDE support for hovering over attributes. Requires
`--use-field-description` to be enabled.

**Related:** [`--use-field-description`](#use-field-description)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input use_attribute_docstrings_test.json --output-model-type pydantic_v2.BaseModel --use-field-description --use-attribute-docstrings # (1)!
    ```

    1. :material-arrow-left: `--use-attribute-docstrings` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "type": "object",
      "title": "Person",
      "properties": {
        "name": {
          "type": "string",
          "description": "The person's full name"
        },
        "age": {
          "type": "integer",
          "description": "The person's age in years"
        }
      },
      "required": ["name"]
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  use_attribute_docstrings_test.json
    #   timestamp: 1985-10-26T08:21:00+00:00

    from __future__ import annotations

    from pydantic import BaseModel, ConfigDict


    class Person(BaseModel):
        model_config = ConfigDict(
            use_attribute_docstrings=True,
        )
        name: str
        """
        The person's full name
        """
        age: int | None = None
        """
        The person's age in years
        """
    ```

    <!-- fmt: on -->

---

## `--use-bounds-for-float-const` {#use-bounds-for-float-const}

Type a finite float `const` as a float whose minimum and maximum both equal it.

No `Literal` holds a float, so without this option a float `const`, such as `{"type": "number", "const": 1.5}`, is typed
`float`, which accepts any other number, with a warning. With it the const takes an equal `minimum` and `maximum`,
written as the output writes number bounds: `confloat(ge=1.5, le=1.5)` for Pydantic, `Field(ge=1.5, le=1.5)` under
`--field-constraints` and inside `Annotated` under `--use-annotated`, and `Meta(ge=1.5, le=1.5)` for msgspec, so other
numbers are rejected and the members of a `oneOf` that differ by such consts accept only their own. Of a `minimum` or
`maximum` beside the const the tighter bound is kept, and the other number keywords stay, so a const the schema rejects
stays rejected. Output that checks no bounds, such as dataclasses and TypedDict, keeps `float` with the warning, and so
do the items, map values and union members where the bounds are written on the field (`--field-constraints`, msgspec), a
field of a Pydantic dataclass with `--field-constraints` and without `--use-annotated`, where `Field()` could move it in
the constructor, and a const beside an `enum`.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input float_const_bounds.json --use-bounds-for-float-const # (1)!
    ```

    1. :material-arrow-left: `--use-bounds-for-float-const` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Model",
      "type": "object",
      "properties": {
        "exact": {"const": 1.5},
        "typed": {"type": "number", "const": 2.5},
        "bounded": {"type": "number", "const": 3.5, "minimum": 0},
        "stepped": {"type": "number", "const": 1.5, "multipleOf": 0.5, "maximum": 10},
        "items": {"type": "array", "items": {"const": 1.5}},
        "values": {"type": "object", "additionalProperties": {"const": 1.5}},
        "either": {"anyOf": [{"const": 4.5}, {"type": "string"}]},
        "ratio": {"$ref": "#/$defs/Ratio"},
        "variant": {"oneOf": [{"$ref": "#/$defs/A"}, {"$ref": "#/$defs/B"}]}
      },
      "required": ["exact", "variant"],
      "$defs": {
        "Ratio": {"type": "number", "const": 0.5},
        "A": {"type": "object", "properties": {"k": {"const": 1.5}}, "required": ["k"]},
        "B": {"type": "object", "properties": {"k": {"const": 2.5}}, "required": ["k"]}
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  float_const_bounds.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel, RootModel, confloat


        class Ratio(RootModel[confloat(ge=0.5, le=0.5)]):
            root: confloat(ge=0.5, le=0.5)


        class A(BaseModel):
            k: confloat(ge=1.5, le=1.5)


        class B(BaseModel):
            k: confloat(ge=2.5, le=2.5)


        class Model(BaseModel):
            exact: confloat(ge=1.5, le=1.5)
            typed: confloat(ge=2.5, le=2.5) = None
            bounded: confloat(ge=3.5, le=3.5) = None
            stepped: confloat(ge=1.5, le=1.5, multiple_of=0.5) = None
            items: list[confloat(ge=1.5, le=1.5)] | None = None
            values: dict[str, confloat(ge=1.5, le=1.5)] | None = None
            either: confloat(ge=4.5, le=4.5) | str | None = None
            ratio: Ratio | None = None
            variant: A | B
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  float_const_bounds.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel, RootModel


        class Ratio(RootModel[float]):
            root: float


        class A(BaseModel):
            k: float


        class B(BaseModel):
            k: float


        class Model(BaseModel):
            exact: float
            typed: float = None
            bounded: float = None
            stepped: float = None
            items: list[float] | None = None
            values: dict[str, float] | None = None
            either: float | str | None = None
            ratio: Ratio | None = None
            variant: A | B
        ```

        <!-- fmt: on -->

---

## `--use-enum-values-in-discriminator` {#use-enum-values-in-discriminator}

Use enum values in discriminator mappings for union types.

The `--use-enum-values-in-discriminator` flag configures the code generation behavior.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input discriminator_enum.yaml --use-enum-values-in-discriminator --output-model-type pydantic_v2.BaseModel # (1)!
    ```

    1. :material-arrow-left: `--use-enum-values-in-discriminator` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```yaml
    openapi: "3.0.0"
    components:
      schemas:
        Request:
          oneOf:
            - $ref: '#/components/schemas/RequestV1'
            - $ref: '#/components/schemas/RequestV2'
          discriminator:
            propertyName: version
            mapping:
              v1: '#/components/schemas/RequestV1'
              v2: '#/components/schemas/RequestV2'
    
        RequestVersionEnum:
          type: string
          description: this is not included!
          title: no title!
          enum:
            - v1
            - v2
        RequestBase:
          properties:
            version:
              $ref: '#/components/schemas/RequestVersionEnum'
          required:
            - version
    
        RequestV1:
          allOf:
            - $ref: '#/components/schemas/RequestBase'
          properties:
            request_id:
              type: string
              title: test title
              description: there is description
          required:
            - request_id
        RequestV2:
          allOf:
            - $ref: '#/components/schemas/RequestBase'
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  discriminator_enum.yaml
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from enum import Enum
    from typing import Literal

    from pydantic import BaseModel, Field, RootModel


    class RequestVersionEnum(Enum):
        v1 = 'v1'
        v2 = 'v2'


    class RequestBase(BaseModel):
        version: RequestVersionEnum


    class RequestV1(RequestBase):
        request_id: str = Field(..., description='there is description', title='test title')
        version: Literal[RequestVersionEnum.v1, 'v1']


    class RequestV2(RequestBase):
        version: Literal[RequestVersionEnum.v2, 'v2']


    class Request(RootModel[RequestV1 | RequestV2]):
        root: RequestV1 | RequestV2 = Field(..., discriminator='version')
    ```

    <!-- fmt: on -->

---

## `--use-field-description` {#use-field-description}

Include schema descriptions as Field docstrings.

The `--use-field-description` flag extracts the `description` property from
schema fields and includes them as docstrings or Field descriptions in the
generated models, preserving documentation from the original schema.

**Related:** [`--use-inline-field-description`](#use-inline-field-description), [`--use-schema-description`](#use-schema-description)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input type_alias.json --use-type-alias --use-field-description # (1)!
    ```

    1. :material-arrow-left: `--use-field-description` - the option documented here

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
              description: "error result.\nNow with multi-line docstrings."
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
                    description: "To be used as a dataset parameter value.\nNow also with multi-line docstrings."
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
        #   filename:  api_multiline_docstrings.yaml
        #   timestamp: 2022-11-11T00:00:00+00:00

        from __future__ import annotations

        from pydantic import AnyUrl, BaseModel, RootModel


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
            apiKey: str | None = None
            """
            To be used as a dataset parameter value.
            Now also with multi-line docstrings.
            """
            apiVersionNumber: str | None = None
            """
            To be used as a version parameter value
            """
            apiUrl: AnyUrl | None = None
            """
            The URL describing the dataset's fields
            """
            apiDocumentationUrl: AnyUrl | None = None
            """
            A URL to the API console for each API
            """


        class Apis(RootModel[list[Api]]):
            root: list[Api]


        class Event(BaseModel):
            name: str | None = None


        class Result(BaseModel):
            event: Event | None = None
        ```

        <!-- fmt: on -->

    === "JSON Schema"

        **Input Schema:**

        ```json
        {
          "$schema": "http://json-schema.org/draft-07/schema#",
          "definitions": {
            "SimpleString": {
              "type": "string"
            },
            "UnionType": {
              "anyOf": [
                {"type": "string"},
                {"type": "integer"}
              ]
            },
            "ArrayType": {
              "type": "array",
              "items": {"type": "string"}
            },
            "AnnotatedType": {
              "title": "MyAnnotatedType",
              "description": "An annotated union type",
              "anyOf": [
                {"type": "string"},
                {"type": "boolean"}
              ]
            },
            "ModelWithTypeAliasField": {
              "type": "object",
              "properties": {
                "simple_field": {"$ref": "#/definitions/SimpleString"},
                "union_field": {"$ref": "#/definitions/UnionType"},
                "array_field": {"$ref": "#/definitions/ArrayType"},
                "annotated_field": {"$ref": "#/definitions/AnnotatedType"}
              }
            }
          }
        }
        ```

        **Output:**

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  type_alias.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from typing import Annotated, Any

        from pydantic import BaseModel, Field
        from typing_extensions import TypeAliasType

        Model = TypeAliasType("Model", Any)


        SimpleString = TypeAliasType("SimpleString", str)


        UnionType = TypeAliasType("UnionType", str | int)


        ArrayType = TypeAliasType("ArrayType", list[str])


        AnnotatedType = TypeAliasType(
            "AnnotatedType", Annotated[str | bool, Field(..., title='MyAnnotatedType')]
        )
        """
        An annotated union type
        """


        class ModelWithTypeAliasField(BaseModel):
            simple_field: SimpleString | None = None
            union_field: UnionType | None = None
            array_field: ArrayType | None = None
            annotated_field: AnnotatedType | None = None
        ```

        <!-- fmt: on -->

---

## `--use-field-description-example` {#use-field-description-example}

Add field examples to docstrings.

The `--use-field-description-example` flag adds the `example` or `examples`
property from schema fields as docstrings. This provides documentation that
is visible in IDE intellisense.

**Related:** [`--use-field-description`](#use-field-description), [`--use-inline-field-description`](#use-inline-field-description)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input extras.json --use-field-description-example # (1)!
    ```

    1. :material-arrow-left: `--use-field-description-example` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Extras",
      "type": "object",
      "properties": {
        "name": {
          "type": "string",
          "description": "normal key",
          "key1": 123,
          "key2": 456,
          "$exclude": 123,
          "invalid-key-1": "abc",
          "-invalid+key_2": "efg",
          "$comment": "comment",
          "$id": "#name",
          "register": "hij",
          "schema": "klm",
          "x-repr": true,
          "x-abc": true,
          "example": "example",
          "readOnly": true
        },
        "age": {
          "type": "integer",
          "example": 12,
          "writeOnly": true,
          "examples": [
            13,
            20
          ]
        },
        "status": {
          "type": "string",
          "examples": [
            "active"
          ]
        }
      }
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  extras.json
    #   timestamp: 2022-11-11T00:00:00+00:00

    from __future__ import annotations

    from pydantic import BaseModel, Field


    class Extras(BaseModel):
        name: str | None = Field(None, description='normal key', examples=['example'])
        """
        Example: 'example'
        """
        age: int | None = Field(None, examples=[13, 20], json_schema_extra={'example': 12})
        """
        Examples:
        - 13
        - 20
        """
        status: str | None = Field(None, examples=['active'])
        """
        Example: 'active'
        """
    ```

    <!-- fmt: on -->

---

## `--use-inline-field-description` {#use-inline-field-description}

Add field descriptions as inline comments.

The `--use-inline-field-description` flag adds the `description` property from
schema fields as inline comments after each field definition. This provides
documentation without using Field() wrappers.

**Related:** [`--use-field-description`](#use-field-description), [`--use-schema-description`](#use-schema-description)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input api_multiline_docstrings.yaml --use-inline-field-description # (1)!
    ```

    1. :material-arrow-left: `--use-inline-field-description` - the option documented here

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
              description: "error result.\nNow with multi-line docstrings."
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
                    description: "To be used as a dataset parameter value.\nNow also with multi-line docstrings."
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
        #   filename:  api_multiline_docstrings.yaml
        #   timestamp: 2022-11-11T00:00:00+00:00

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
                None,
                description='To be used as a dataset parameter value.\nNow also with multi-line docstrings.',
            )
            """
            To be used as a dataset parameter value.
            Now also with multi-line docstrings.
            """

            apiVersionNumber: str | None = Field(
                None, description='To be used as a version parameter value'
            )
            """To be used as a version parameter value"""

            apiUrl: AnyUrl | None = Field(
                None, description="The URL describing the dataset's fields"
            )
            """The URL describing the dataset's fields"""

            apiDocumentationUrl: AnyUrl | None = Field(
                None, description='A URL to the API console for each API'
            )
            """A URL to the API console for each API"""


        class Apis(RootModel[list[Api]]):
            root: list[Api]


        class Event(BaseModel):
            name: str | None = None


        class Result(BaseModel):
            event: Event | None = None
        ```

        <!-- fmt: on -->

    === "JSON Schema"

        **Input Schema:**

        ```json
        {
          "$schema": "http://json-schema.org/draft-07/schema#",
          "title": "MultilineDescriptionWithExample",
          "type": "object",
          "properties": {
            "name": {
              "type": "string",
              "description": "User name.\nThis is a multi-line description.",
              "example": "John Doe"
            }
          }
        }
        ```

        **Output:**

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  multiline_description_with_example.json
        #   timestamp: 2022-11-11T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel, Field


        class MultilineDescriptionWithExample(BaseModel):
            name: str | None = Field(
                None,
                description='User name.\nThis is a multi-line description.',
                examples=['John Doe'],
            )
            """
            User name.
            This is a multi-line description.

            Example: 'John Doe'
            """
        ```

        <!-- fmt: on -->

---

## `--use-mapped-variants-beside-subtypes` {#use-mapped-variants-beside-subtypes}

Add the schemas a discriminator mapping names beside the allOf subtypes of its base.

A property that `$ref`s an OpenAPI discriminator base is written as the union of the schemas that `allOf` the base;
its `mapping` is read only when no schema does. A schema the mapping names that does not `allOf` the base (a
stand-alone schema, or one in another file) is then missing from the union, and a document tagged by its mapping key
is refused. With this option those schemas follow the subtypes in mapping order and take their mapping key as their
tag. A subtype the mapping does not name keeps its place and its schema-name tag, as the OpenAPI Discriminator Object
describes.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input beside_subtypes.yaml --use-mapped-variants-beside-subtypes # (1)!
    ```

    1. :material-arrow-left: `--use-mapped-variants-beside-subtypes` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```yaml
    openapi: 3.0.3
    info:
      title: Pets
      version: "1"
    paths:
      /owners/{id}:
        get:
          parameters:
            - name: id
              in: path
              required: true
              schema:
                type: string
          responses:
            "200":
              description: The owner and their pet
              content:
                application/json:
                  schema:
                    $ref: "#/components/schemas/Owner"
    components:
      schemas:
        Owner:
          type: object
          properties:
            pet:
              $ref: "#/components/schemas/Animal"
        Animal:
          type: object
          required:
            - kind
          properties:
            kind:
              type: string
          discriminator:
            propertyName: kind
            mapping:
              dog: "#/components/schemas/Dog"
              cat: Cat
        Dog:
          allOf:
            - $ref: "#/components/schemas/Animal"
            - type: object
              properties:
                bark:
                  type: boolean
        Cat:
          type: object
          required:
            - kind
          properties:
            kind:
              type: string
            color:
              type: string
              enum:
                - black
                - white
        Bird:
          allOf:
            - $ref: "#/components/schemas/Animal"
            - type: object
              properties:
                fly:
                  type: boolean
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  beside_subtypes.yaml

        from __future__ import annotations

        from enum import Enum
        from typing import Literal

        from pydantic import BaseModel, Field


        class Animal(BaseModel):
            kind: str


        class Dog(Animal):
            bark: bool | None = None
            kind: Literal['dog']


        class Color(Enum):
            black = 'black'
            white = 'white'


        class Cat(BaseModel):
            kind: Literal['cat']
            color: Color | None = None


        class Bird(Animal):
            fly: bool | None = None
            kind: Literal['Bird']


        class Owner(BaseModel):
            pet: Dog | Bird | Cat | None = Field(None, discriminator='kind')
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  beside_subtypes.yaml

        from __future__ import annotations

        from enum import Enum
        from typing import Literal

        from pydantic import BaseModel, Field


        class Animal(BaseModel):
            kind: str


        class Dog(Animal):
            bark: bool | None = None
            kind: Literal['dog']


        class Color(Enum):
            black = 'black'
            white = 'white'


        class Cat(BaseModel):
            kind: str
            color: Color | None = None


        class Bird(Animal):
            fly: bool | None = None
            kind: Literal['Bird']


        class Owner(BaseModel):
            pet: Dog | Bird | None = Field(None, discriminator='kind')
        ```

        <!-- fmt: on -->

---

## `--use-one-model-per-ref-site` {#use-one-model-per-ref-site}

Give an object `$ref` with sibling keywords one model per place it is written.

A `$ref` beside other keywords is parsed as its target merged with them. Without this option the merged object is
parsed at the path that reaches it, and the copy of each such `$ref` its target holds is parsed again below it, so a
chain of N definitions whose `next` is a `$ref` to the next one beside `required` gives N(N-1)/2 site models (`Next`,
`Next1`, ..., where the copies of one place, such as `Next1` and `Next4`, validate the same documents), one nested
parse per hop, which stops with "Schema nesting is too deep" for a long chain. With it each place such a `$ref` is
written, with the `$dynamicAnchor` bindings of its dynamic scope, gets one model, which every unchanged copy of the
place shares, parsed from a worklist without nesting: N-1 site models beside the N definitions. The field that holds
the `$ref` keeps its own required, default and alias. Where `--read-only-write-only-model-type request-response`
splits the models, the model of a place is parsed where it is first met, so a chain still nests one parse per hop.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input ref_site_chain.json --use-one-model-per-ref-site # (1)!
    ```

    1. :material-arrow-left: `--use-one-model-per-ref-site` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Chain",
      "$ref": "#/$defs/Link0",
      "$defs": {
        "Link0": {
          "type": "object",
          "properties": {
            "v": {
              "type": "integer"
            },
            "next": {
              "$ref": "#/$defs/Link1",
              "required": [
                "v"
              ],
              "description": "link 0"
            }
          }
        },
        "Link1": {
          "type": "object",
          "properties": {
            "v": {
              "type": "integer"
            },
            "next": {
              "$ref": "#/$defs/Link2",
              "required": [
                "v"
              ],
              "description": "link 1"
            }
          }
        },
        "Link2": {
          "type": "object",
          "properties": {
            "v": {
              "type": "integer"
            },
            "next": {
              "$ref": "#/$defs/Link3",
              "required": [
                "v"
              ],
              "description": "link 2"
            }
          }
        },
        "Link3": {
          "type": "object",
          "properties": {
            "v": {
              "type": "integer"
            },
            "next": {
              "$ref": "#/$defs/Link4",
              "required": [
                "v"
              ],
              "description": "link 3"
            }
          }
        },
        "Link4": {
          "type": "object",
          "properties": {
            "v": {
              "type": "integer"
            }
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
        #   filename:  ref_site_chain.json

        from __future__ import annotations

        from pydantic import BaseModel, Field, RootModel


        class Next3(BaseModel):
            v: int


        class Link3(BaseModel):
            v: int | None = None
            next: Next3 | None = Field(None, description='link 3')


        class Link4(BaseModel):
            v: int | None = None


        class Next2(BaseModel):
            v: int
            next: Next3 | None = Field(None, description='link 3')


        class Link2(BaseModel):
            v: int | None = None
            next: Next2 | None = Field(None, description='link 2')


        class Next1(BaseModel):
            v: int
            next: Next2 | None = Field(None, description='link 2')


        class Link1(BaseModel):
            v: int | None = None
            next: Next1 | None = Field(None, description='link 1')


        class Next(BaseModel):
            v: int
            next: Next1 | None = Field(None, description='link 1')


        class Link0(BaseModel):
            v: int | None = None
            next: Next | None = Field(None, description='link 0')


        class Chain(RootModel[Link0]):
            root: Link0 = Field(..., title='Chain')
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  ref_site_chain.json

        from __future__ import annotations

        from pydantic import BaseModel, Field, RootModel


        class Next3(BaseModel):
            v: int


        class Next2(BaseModel):
            v: int
            next: Next3 | None = Field(None, description='link 3')


        class Next1(BaseModel):
            v: int
            next: Next2 | None = Field(None, description='link 2')


        class Next(BaseModel):
            v: int
            next: Next1 | None = Field(None, description='link 1')


        class Link0(BaseModel):
            v: int | None = None
            next: Next | None = Field(None, description='link 0')


        class Next6(BaseModel):
            v: int


        class Next5(BaseModel):
            v: int
            next: Next6 | None = Field(None, description='link 3')


        class Next4(BaseModel):
            v: int
            next: Next5 | None = Field(None, description='link 2')


        class Link1(BaseModel):
            v: int | None = None
            next: Next4 | None = Field(None, description='link 1')


        class Next8(BaseModel):
            v: int


        class Next7(BaseModel):
            v: int
            next: Next8 | None = Field(None, description='link 3')


        class Link2(BaseModel):
            v: int | None = None
            next: Next7 | None = Field(None, description='link 2')


        class Next9(BaseModel):
            v: int


        class Link3(BaseModel):
            v: int | None = None
            next: Next9 | None = Field(None, description='link 3')


        class Link4(BaseModel):
            v: int | None = None


        class Chain(RootModel[Link0]):
            root: Link0 = Field(..., title='Chain')
        ```

        <!-- fmt: on -->

---

## `--use-root-types-for-mixed-union-map-keys` {#use-root-types-for-mixed-union-map-keys}

Type the RootModel members of a union map key with a non-RootModel member by their root types.

A `propertyNames` `anyOf` of an enum, or of a `str` with a `maxLength`, and a RootModel is written with the RootModel
class, which Pydantic cannot hash, so a key that only the RootModel matches raises `TypeError`, and a key that both
match is read by the other member, as in 0.100.0. With the option the member is written as its root type
(`dict[constr(max_length=64) | UUID, int]`), as the key of a RootModel alone is. For JSON input, a key that both the
`str` and a uuid-format RootModel match parses as the `UUID`; for a Python dict input it stays a `str`. A key whose
members are all RootModels is typed by the root types with or without the option.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input property_names_root_model_mixed_union_keys.json --use-root-types-for-mixed-union-map-keys # (1)!
    ```

    1. :material-arrow-left: `--use-root-types-for-mixed-union-map-keys` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "title": "Model",
      "type": "object",
      "properties": {
        "open": {"type": "object", "propertyNames": {"anyOf": [{"type": "string"}, {"$ref": "#/$defs/Ext"}]}, "additionalProperties": {"type": "integer"}},
        "mixed": {"type": "object", "propertyNames": {"anyOf": [{"$ref": "#/$defs/Unit"}, {"type": "string", "pattern": "^y-"}, {"$ref": "#/$defs/Ext"}]}, "additionalProperties": {"type": "integer"}},
        "ids": {"type": "object", "propertyNames": {"anyOf": [{"type": "string", "maxLength": 64}, {"$ref": "#/$defs/Id"}]}, "additionalProperties": {"type": "integer"}},
        "units": {"type": "object", "propertyNames": {"anyOf": [{"$ref": "#/$defs/Unit"}, {"$ref": "#/$defs/Ext"}]}, "additionalProperties": {"type": "integer"}},
        "anything": {"type": "object", "propertyNames": {"anyOf": [{}, {"$ref": "#/$defs/Ext"}]}, "additionalProperties": {"type": "integer"}}
      },
      "$defs": {
        "Unit": {"type": "string", "enum": ["kg", "lb"]},
        "Ext": {"type": "string", "pattern": "^x-"},
        "Id": {"type": "string", "format": "uuid"}
      }
    }
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  property_names_root_model_mixed_union_keys.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from enum import Enum
        from typing import Any
        from uuid import UUID

        from pydantic import BaseModel, RootModel, constr


        class Model(BaseModel):
            open: dict[str | constr(pattern=r'^x-'), int] | None = None
            mixed: dict[Unit | constr(pattern=r'^y-') | constr(pattern=r'^x-'), int] | None = (
                None
            )
            ids: dict[constr(max_length=64) | UUID, int] | None = None
            units: dict[Unit | constr(pattern=r'^x-'), int] | None = None
            anything: dict[Any | constr(pattern=r'^x-'), int] | None = None


        class Unit(Enum):
            kg = 'kg'
            lb = 'lb'


        class Ext(RootModel[constr(pattern=r'^x-')]):
            root: constr(pattern=r'^x-')


        class Id(RootModel[UUID]):
            root: UUID


        Model.model_rebuild()
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  property_names_root_model_mixed_union_keys.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from enum import Enum
        from typing import Any
        from uuid import UUID

        from pydantic import BaseModel, RootModel, constr


        class Model(BaseModel):
            open: dict[str | Ext, int] | None = None
            mixed: dict[Unit | constr(pattern=r'^y-') | Ext, int] | None = None
            ids: dict[constr(max_length=64) | Id, int] | None = None
            units: dict[Unit | Ext, int] | None = None
            anything: dict[Any | Ext, int] | None = None


        class Unit(Enum):
            kg = 'kg'
            lb = 'lb'


        class Ext(RootModel[constr(pattern=r'^x-')]):
            root: constr(pattern=r'^x-')


        class Id(RootModel[UUID]):
            root: UUID


        Model.model_rebuild()
        ```

        <!-- fmt: on -->

---

## `--use-schema-description` {#use-schema-description}

Use schema description as class docstring.

The `--use-schema-description` flag extracts the `description` property from
schema definitions and adds it as a docstring to the generated class. This is
useful for preserving documentation from your schema in the generated code.

With `--generate-client` (experimental), an operation method's docstring takes the operation's summary and
description, then an `Args:` section with the description of each parameter (its own, else its schema's), of the
request body and of each body field the method takes, and a `Returns:` section with the description of each success
response, `default` only when no other success response is declared. With `--client-tools`, the JSON schema of each
tool argument takes its parameter's description too, which `--untrusted-input` leaves out.

**Related:** [`--use-field-description`](#use-field-description), [`--use-inline-field-description`](#use-inline-field-description)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input api_multiline_docstrings.yaml --use-schema-description # (1)!
    ```

    1. :material-arrow-left: `--use-schema-description` - the option documented here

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
          description: "error result.\nNow with multi-line docstrings."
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
                description: "To be used as a dataset parameter value.\nNow also with multi-line docstrings."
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
    #   filename:  api_multiline_docstrings.yaml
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
        """
        error result.
        Now with multi-line docstrings.
        """

        code: int
        message: str


    class Api(BaseModel):
        apiKey: str | None = Field(
            None,
            description='To be used as a dataset parameter value.\nNow also with multi-line docstrings.',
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
        """
        Event object
        """

        name: str | None = None


    class Result(BaseModel):
        event: Event | None = None
    ```

    <!-- fmt: on -->

---

## `--use-serialization-alias` {#use-serialization-alias}

Use serialization_alias instead of alias for field aliasing (Pydantic v2 only).

The `--use-serialization-alias` flag changes field aliasing to use `serialization_alias`
instead of `alias`. This allows setting values using the Pythonic field name while
serializing to the original JSON property name.

**Option relationships:**

- **Conflicts:** [`--schema-validator-check-instances`](template-customization.md#schema-validator-check-instances) - `--use-serialization-alias` can not be used with `--schema-validator-check-instances`.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input no_alias.json --use-serialization-alias --output-model-type pydantic_v2.BaseModel # (1)!
    ```

    1. :material-arrow-left: `--use-serialization-alias` - the option documented here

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
        # generated by datamodel-codegen:
        #   filename:  no_alias.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from pydantic import BaseModel, Field


        class Person(BaseModel):
            first_name: str = Field(..., serialization_alias='first-name')
            last_name: str = Field(..., serialization_alias='last-name')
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

## `--use-single-line-docstring` {#use-single-line-docstring}

Emit short docstrings on a single line.

The `--use-single-line-docstring` flag formats docstrings that fit on one line
as compact single-line docstrings while keeping the historical multi-line
format as the default.

**Related:** [`--use-field-description`](#use-field-description), [`--use-schema-description`](#use-schema-description)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input person.json --use-field-description --use-single-line-docstring # (1)!
    ```

    1. :material-arrow-left: `--use-single-line-docstring` - the option documented here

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
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from typing import Any

    from pydantic import BaseModel, Field, conint


    class Person(BaseModel):
        firstName: str | None = None
        """The person's first name."""
        lastName: str | None = None
        """The person's last name."""
        age: conint(ge=0) | None = None
        """Age in years which must be equal to or greater than zero."""
        friends: list[Any] | None = None
        comment: None = Field(None)
    ```

    <!-- fmt: on -->

---

## `--use-site-models-for-constrained-refs` {#use-site-models-for-constrained-refs}

Give an allOf of `$ref` members whose other parts add assertions its own model.

Without the option such an allOf is written as the referenced type, which leaves out the constraints, the enum values
or the type its other parts add: `allOf: [{$ref: Quantity}], maximum: 10` accepts 11. With the option the site gets
its own model of the values all parts admit (`conint(ge=1, le=10)`), named after the site, and an allOf of enum
references gets an enum of the members they share. The referenced type stays where it enforces what the parts enforce
together in the output (dataclasses and TypedDict check no constraints, so only types and literals count there), and
msgspec writes the added constraints beside the reference where its `Meta` takes them. A model-level
`--type-overrides` entry of the referenced model applies to its site models too.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input site_models_for_constrained_refs.json --use-site-models-for-constrained-refs # (1)!
    ```

    1. :material-arrow-left: `--use-site-models-for-constrained-refs` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "Order",
      "type": "object",
      "properties": {
        "quantity": {
          "allOf": [
            {
              "$ref": "#/$defs/Quantity"
            }
          ],
          "maximum": 10
        },
        "sizes": {
          "type": "array",
          "items": {
            "allOf": [
              {
                "$ref": "#/$defs/Size"
              },
              {
                "enum": [
                  "m",
                  "l"
                ]
              }
            ]
          }
        }
      },
      "$defs": {
        "Quantity": {
          "type": "integer",
          "minimum": 1
        },
        "Size": {
          "type": "string",
          "enum": [
            "s",
            "m",
            "l"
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
        #   filename:  site_models_for_constrained_refs.json

        from __future__ import annotations

        from enum import Enum

        from pydantic import BaseModel, RootModel, conint


        class Quantity1(RootModel[conint(ge=1, le=10)]):
            root: conint(ge=1, le=10)


        class Size2(Enum):
            m = 'm'
            l = 'l'


        class Order(BaseModel):
            quantity: Quantity1 | None = None
            sizes: list[Size2] | None = None


        class Quantity(RootModel[conint(ge=1)]):
            root: conint(ge=1)


        class Size(Enum):
            s = 's'
            m = 'm'
            l = 'l'
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  site_models_for_constrained_refs.json

        from __future__ import annotations

        from enum import Enum

        from pydantic import BaseModel, RootModel, conint


        class Quantity(RootModel[conint(ge=1)]):
            root: conint(ge=1)


        class Size(Enum):
            s = 's'
            m = 'm'
            l = 'l'


        class Order(BaseModel):
            quantity: Quantity | None = None
            sizes: list[Size] | None = None
        ```

        <!-- fmt: on -->

---

## `--use-tag-as-union-variant-name` {#use-tag-as-union-variant-name}

Name inline oneOf/anyOf branch models after their tag: what `--infer-union-variant-names` does, skipping tags whose class names collide, plus single-branch unions (`type: "exec"` -> `LocalShellActionExec`) and single-key branches (`{"granular": ...}` -> `AskForApprovalGranular`).

`--infer-union-variant-names` needs at least two branches with distinct literals
on one field, so a union with one tagged branch keeps a position-based name that
changes once a second branch is added, and a branch tagged by its only key, as in
externally tagged enums, is never named. `--use-tag-as-union-variant-name` gives
the names `--infer-union-variant-names` gives wherever that option names a union
with distinct class names, and in the other unions also names:

- the branches after a literal field that only one branch carries or that the key
  branches below lack, picked like `--infer-union-variant-names` picks it (the
  `discriminator` property first, then property order) except that a field the
  union schema itself fixes to a single literal is skipped; a branch that is a
  union itself is not named this way;
- a key branch after its key: its only own property (one the union schema does
  not declare), required and not a single literal, when the branch has no
  `oneOf`/`anyOf` and no `allOf` of its own that adds properties (the union
  schema's `allOf` is shared by every branch), and fixes no field the union
  declares without a literal to a single literal, unless the union is one branch
  beside `null`.

String enum branches and branches with several untagged properties keep
position-based names. Names are compared as the class names they become, so
`foo-bar` and `fooBar` (both `FooBar`) collide: a literal field whose names
collide is skipped for the next one, and literal names win over key names, so a
key name that collides with a literal name or another key name is dropped and
its branch keeps a position-based name.

Under `--naming-strategy parent-prefixed` or `full-path`, a model in the value
of a branch named after its key is named as if the branch were not in its path,
so the key is not repeated: the branch `ItemEditedChangesFieldValue` holds
`ItemEditedFieldValue`, not `ItemEditedChangesFieldValueFieldValue`, numbered
like any other name when another model has it.

| Branches | default | `--infer-union-variant-names` | `--use-tag-as-union-variant-name` |
|----------|---------|-------------------------------|-----------------------------------|
| Several branches, distinct `type` literals | `Pet1`, `Pet2` | `PetCat`, `PetDog` | `PetCat`, `PetDog` |
| Single branch (`type: "exec"`) | `LocalShellAction1` | `LocalShellAction1` | `LocalShellActionExec` |
| Single-key branch (`{"granular": ...}`) | `AskForApproval2` | `AskForApproval2` | `AskForApprovalGranular` |

**Related:** [`--infer-union-variant-names`](#infer-union-variant-names), [`--use-title-as-name`](#use-title-as-name)

**See also:** [Options That Replace Post-Processing](../post-processing-options.md)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input use_tag_as_union_variant_name.json --use-tag-as-union-variant-name # (1)!
    ```

    1. :material-arrow-left: `--use-tag-as-union-variant-name` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "title": "Session",
      "type": "object",
      "required": ["pet", "action", "approval"],
      "properties": {
        "pet": {"$ref": "#/definitions/Pet"},
        "action": {"$ref": "#/definitions/LocalShellAction"},
        "approval": {"$ref": "#/definitions/AskForApproval"}
      },
      "definitions": {
        "Pet": {
          "oneOf": [
            {
              "type": "object",
              "required": ["type", "meows"],
              "properties": {
                "type": {"const": "cat"},
                "meows": {"type": "boolean"}
              }
            },
            {
              "type": "object",
              "required": ["type", "barks"],
              "properties": {
                "type": {"const": "dog"},
                "barks": {"type": "boolean"}
              }
            }
          ]
        },
        "LocalShellAction": {
          "oneOf": [
            {
              "type": "object",
              "required": ["command", "type"],
              "properties": {
                "command": {"type": "array", "items": {"type": "string"}},
                "type": {"type": "string", "enum": ["exec"]}
              }
            }
          ]
        },
        "AskForApproval": {
          "oneOf": [
            {"type": "string", "enum": ["untrusted", "never"]},
            {
              "type": "object",
              "additionalProperties": false,
              "required": ["granular"],
              "properties": {
                "granular": {
                  "type": "object",
                  "required": ["sandbox"],
                  "properties": {
                    "sandbox": {"type": "boolean"}
                  }
                }
              }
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
        #   filename:  use_tag_as_union_variant_name.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from enum import Enum
        from typing import Literal

        from pydantic import BaseModel, ConfigDict, RootModel


        class PetCat(BaseModel):
            type: Literal['cat']
            meows: bool


        class PetDog(BaseModel):
            type: Literal['dog']
            barks: bool


        class Pet(RootModel[PetCat | PetDog]):
            root: PetCat | PetDog


        class Type(Enum):
            exec = 'exec'


        class LocalShellActionExec(BaseModel):
            command: list[str]
            type: Type


        class LocalShellAction(RootModel[LocalShellActionExec]):
            root: LocalShellActionExec


        class AskForApproval1(Enum):
            untrusted = 'untrusted'
            never = 'never'


        class Granular(BaseModel):
            sandbox: bool


        class AskForApprovalGranular(BaseModel):
            model_config = ConfigDict(
                extra='forbid',
            )
            granular: Granular


        class AskForApproval(RootModel[AskForApproval1 | AskForApprovalGranular]):
            root: AskForApproval1 | AskForApprovalGranular


        class Session(BaseModel):
            pet: Pet
            action: LocalShellAction
            approval: AskForApproval
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  use_tag_as_union_variant_name.json
        #   timestamp: 2019-07-26T00:00:00+00:00

        from __future__ import annotations

        from enum import Enum
        from typing import Literal

        from pydantic import BaseModel, ConfigDict, RootModel


        class Pet1(BaseModel):
            type: Literal['cat']
            meows: bool


        class Pet2(BaseModel):
            type: Literal['dog']
            barks: bool


        class Pet(RootModel[Pet1 | Pet2]):
            root: Pet1 | Pet2


        class Type(Enum):
            exec = 'exec'


        class LocalShellAction1(BaseModel):
            command: list[str]
            type: Type


        class LocalShellAction(RootModel[LocalShellAction1]):
            root: LocalShellAction1


        class AskForApproval1(Enum):
            untrusted = 'untrusted'
            never = 'never'


        class Granular(BaseModel):
            sandbox: bool


        class AskForApproval2(BaseModel):
            model_config = ConfigDict(
                extra='forbid',
            )
            granular: Granular


        class AskForApproval(RootModel[AskForApproval1 | AskForApproval2]):
            root: AskForApproval1 | AskForApproval2


        class Session(BaseModel):
            pet: Pet
            action: LocalShellAction
            approval: AskForApproval
        ```

        <!-- fmt: on -->

---

## `--use-title-as-name` {#use-title-as-name}

Use schema title as the generated class name.

The `--use-title-as-name` flag uses the `title` property from the schema
as the class name instead of deriving it from the property name or path.
This is useful when schemas have descriptive titles that should be preserved.

**Related:** [`--class-name`](model-customization.md#class-name)

!!! tip "Usage"

    ```bash
    datamodel-codegen --input titles.json --use-title-as-name # (1)!
    ```

    1. :material-arrow-left: `--use-title-as-name` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```json
    {
      "$schema": "http://json-schema.org/draft-07/schema#",
      "definitions": {
        "ProcessingStatus": {
          "title": "Processing Status Title",
          "enum": [
            "COMPLETED",
            "PENDING",
            "FAILED"
          ],
          "type": "string",
          "description": "The processing status"
        },
        "kind": {
          "type": "string"
        },
        "ExtendedProcessingTask": {
          "title": "Extended Processing Task Title",
          "oneOf": [
            {
              "$ref": "#"
            },
            {
              "type": "object",
              "title": "NestedCommentTitle",
              "properties": {
                "comment": {
                  "type": "string"
                }
              }
            }
          ]
        },
        "ExtendedProcessingTasks": {
          "title": "Extended Processing Tasks Title",
          "type": "array",
          "items": [
            {
              "$ref": "#/definitions/ExtendedProcessingTask"
            }
          ]
        },
        "ProcessingTask": {
          "title": "Processing Task Title",
          "type": "object",
          "properties": {
            "processing_status_union": {
              "title": "Processing Status Union Title",
              "oneOf": [
                {
                  "title": "Processing Status Detail",
                  "type": "object",
                  "properties": {
                    "id": {
                      "type": "integer"
                    },
                    "description": {
                      "type": "string"
                    }
                  }
                },
                {
                  "$ref": "#/definitions/ExtendedProcessingTask"
                },
                {
                  "$ref": "#/definitions/ProcessingStatus"
                }
              ],
              "default": "COMPLETED"
            },
            "processing_status": {
              "$ref": "#/definitions/ProcessingStatus",
              "default": "COMPLETED"
            },
            "name": {
              "type": "string"
            },
            "kind": {
              "$ref": "#/definitions/kind"
            }
          }
        }
      },
      "title": "Processing Tasks Title",
      "type": "array",
          "items": [
            {
              "$ref": "#/definitions/ProcessingTask"
            }
          ]
    }
    ```

    **Output:**

    <!-- fmt: off -->

    ```python
    # generated by datamodel-codegen:
    #   filename:  titles.json
    #   timestamp: 2019-07-26T00:00:00+00:00

    from __future__ import annotations

    from enum import Enum

    from pydantic import BaseModel, Field, RootModel


    class ProcessingStatusTitle(Enum):
        COMPLETED = 'COMPLETED'
        PENDING = 'PENDING'
        FAILED = 'FAILED'


    class Kind(RootModel[str]):
        root: str


    class NestedCommentTitle(BaseModel):
        comment: str | None = None


    class ProcessingStatusDetail(BaseModel):
        id: int | None = None
        description: str | None = None


    class ProcessingTaskTitle(BaseModel):
        processing_status_union: ProcessingStatusUnionTitle | None = Field(
            'COMPLETED', title='Processing Status Union Title', validate_default=True
        )
        processing_status: ProcessingStatusTitle | None = 'COMPLETED'
        name: str | None = None
        kind: Kind | None = None


    class ProcessingTasksTitle(RootModel[list[ProcessingTaskTitle]]):
        root: list[ProcessingTaskTitle] = Field(..., title='Processing Tasks Title')


    class ExtendedProcessingTask(RootModel[ProcessingTasksTitle | NestedCommentTitle]):
        root: ProcessingTasksTitle | NestedCommentTitle = Field(
            ..., title='Extended Processing Task Title'
        )


    class ExtendedProcessingTasksTitle(RootModel[list[ExtendedProcessingTask]]):
        root: list[ExtendedProcessingTask] = Field(
            ..., title='Extended Processing Tasks Title'
        )


    class ProcessingStatusUnionTitle(
        RootModel[ProcessingStatusDetail | ExtendedProcessingTask | ProcessingStatusTitle]
    ):
        root: ProcessingStatusDetail | ExtendedProcessingTask | ProcessingStatusTitle = (
            Field('COMPLETED', title='Processing Status Union Title', validate_default=True)
        )


    ProcessingTaskTitle.model_rebuild()
    ProcessingTasksTitle.model_rebuild()
    ExtendedProcessingTask.model_rebuild()
    ExtendedProcessingTasksTitle.model_rebuild()
    ```

    <!-- fmt: on -->

---

## `--use-unmapped-variant-tag-values` {#use-unmapped-variant-tag-values}

Give a mapped variant the unmapped values of its tag property.

A discriminated variant whose tag property admits several values, `Cat.kind: enum [cat, kitty]`, is selected by every
one of them in the schema's `oneOf`. Without this option a variant that a mapping key names takes only its mapping
keys, `Literal['cat']`, as in 0.97.0, so `{"kind": "kitty"}`, which the schema accepts, is rejected. With it the
variant keeps its mapping keys and also takes the values of its tag property that no mapping key and no other variant
claim, `Literal['cat', 'kitty']`, so the union accepts the documents of the variant that carry them. A value that
another variant also admits stays rejected, as a tag selects one variant. A variant that no mapping key names takes
those values without the option. A msgspec Struct keeps its one tag.

!!! tip "Usage"

    ```bash
    datamodel-codegen --input several_values_mapped.yaml --use-unmapped-variant-tag-values # (1)!
    ```

    1. :material-arrow-left: `--use-unmapped-variant-tag-values` - the option documented here

??? example "Examples"

    **Input Schema:**

    ```yaml
    openapi: '3.1.0'
    info: {title: A mapped variant whose tag property admits several values, version: 1.0.0}
    paths: {}
    components:
      schemas:
        Cat:
          type: object
          required: [kind]
          properties:
            kind: {type: string, enum: [cat, kitty]}
            name: {type: string}
        Dog:
          type: object
          required: [kind]
          properties:
            kind: {type: string, enum: [dog]}
            bark: {type: boolean}
        Pet:
          oneOf:
            - $ref: '#/components/schemas/Cat'
            - $ref: '#/components/schemas/Dog'
          discriminator:
            propertyName: kind
            mapping:
              cat: '#/components/schemas/Cat'
              dog: '#/components/schemas/Dog'
    ```

    **Output:**

    === "With Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  several_values_mapped.yaml

        from __future__ import annotations

        from enum import Enum
        from typing import Literal

        from pydantic import BaseModel, Field, RootModel


        class Kind(Enum):
            cat = 'cat'
            kitty = 'kitty'


        class Cat(BaseModel):
            kind: Literal['cat', 'kitty']
            name: str | None = None


        class Kind1(Enum):
            dog = 'dog'


        class Dog(BaseModel):
            kind: Literal['dog']
            bark: bool | None = None


        class Pet(RootModel[Cat | Dog]):
            root: Cat | Dog = Field(..., discriminator='kind')
        ```

        <!-- fmt: on -->

    === "Without Option"

        <!-- fmt: off -->

        ```python
        # generated by datamodel-codegen:
        #   filename:  several_values_mapped.yaml

        from __future__ import annotations

        from enum import Enum
        from typing import Literal

        from pydantic import BaseModel, Field, RootModel


        class Kind(Enum):
            cat = 'cat'
            kitty = 'kitty'


        class Cat(BaseModel):
            kind: Literal['cat']
            name: str | None = None


        class Kind1(Enum):
            dog = 'dog'


        class Dog(BaseModel):
            kind: Literal['dog']
            bark: bool | None = None


        class Pet(RootModel[Cat | Dog]):
            root: Cat | Dog = Field(..., discriminator='kind')
        ```

        <!-- fmt: on -->

---
