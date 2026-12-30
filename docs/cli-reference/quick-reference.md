# 🔍 Quick Reference

All CLI options in one page for easy **Ctrl+F** searching.

👆 Click any option to see detailed documentation with examples.

---

```text
datamodel-codegen [OPTIONS]
```

## 📂 All Options by Category

### 📁 Base Options

| Option | Description |
|--------|-------------|
| [`--emit-model-metadata`](base-options.md#emit-model-metadata) | Write a separate JSON map from the final generated models, modules, fields, and ... |
| [`--encoding`](base-options.md#encoding) | Specify character encoding for input and output files. |
| [`--external-ref-mapping`](base-options.md#external-ref-mapping) | Map external `$ref` files to Python packages. |
| [`--http-backend`](base-options.md#http-backend) | Select the HTTP client backend for remote schemas. |
| [`--ignore-ref-siblings-by-schema-version`](base-options.md#ignore-ref-siblings-by-schema-version) | Read a `$ref` as its target alone where the schema version ignores the keywords ... |
| [`--input`](base-options.md#input) | Specify the input schema file path. |
| [`--input-file-type`](base-options.md#input-file-type) | Specify the input file type for code generation. |
| [`--input-model`](base-options.md#input-model) | Import a Python type or dict schema from a module or Python file. |
| [`--input-model-ref-strategy`](base-options.md#input-model-ref-strategy) | Strategy for referenced types when using --input-model. |
| [`--keep-typed-input-model-root-python-types`](base-options.md#keep-typed-input-model-root-python-types) | Write a dataclass or TypedDict root with the Python types of a Pydantic model ro... |
| [`--output`](base-options.md#output) | Specify the destination path for generated Python code. |
| [`--preset`](base-options.md#preset) | Apply an immutable built-in option preset. |
| [`--read-dynamic-anchors-in-document-order`](base-options.md#read-dynamic-anchors-in-document-order) | Resolve a `$dynamicRef` to the first `$dynamicAnchor` of its name in document or... |
| [`--read-escaped-ref-pointers`](base-options.md#read-escaped-ref-pointers) | Read the escapes of a `$ref` JSON pointer as the characters they encode. |
| [`--read-ids-with-empty-fragment`](base-options.md#read-ids-with-empty-fragment) | Read an `$id` that ends with an empty fragment as the document that declares it. |
| [`--read-input-model-dataclass-fields-by-alias`](base-options.md#read-input-model-dataclass-fields-by-alias) | Read the fields of a Pydantic dataclass by their aliases with --input-model. |
| [`--read-input-models-by-identity`](base-options.md#read-input-models-by-identity) | Tell the classes --input-model reaches apart by the class, not by its name. |
| [`--read-one-member-combinators-as-their-member`](base-options.md#read-one-member-combinators-as-their-member) | Read an allOf, anyOf or oneOf of one schema as that schema with the keywords bes... |
| [`--read-ref-siblings-in-closed-allof-members`](base-options.md#read-ref-siblings-in-closed-allof-members) | Read every keyword beside a `$ref` that a closed allOf member evaluates. |
| [`--read-refs-in-their-resources`](base-options.md#read-refs-in-their-resources) | Read each `$ref` in the schema resource that encloses it, and every `$id`, `$anc... |
| [`--read-schema-version-per-document`](base-options.md#read-schema-version-per-document) | Read each document by the schema version it declares. |
| [`--read-single-allof-refs-in-their-documents`](base-options.md#read-single-allof-refs-in-their-documents) | Read the target of an allOf of one `$ref` in the document that holds the schema. |
| [`--read-yaml-1-1-numbers-as-text`](base-options.md#read-yaml-1-1-numbers-as-text) | Read the unquoted YAML values that only YAML 1.1 reads as numbers as their text. |
| [`--reuse-every-reached-input-model-type`](base-options.md#reuse-every-reached-input-model-type) | Reach the types to reuse through every model kind and write no copy of an import... |
| [`--schema-version`](base-options.md#schema-version) | Schema version to use for parsing. |
| [`--schema-version-mode`](base-options.md#schema-version-mode) | Schema version validation mode. |
| [`--url`](base-options.md#url) | Fetch a schema from a URL with custom HTTP headers. |

### 🔧 Typing Customization

| Option | Description |
|--------|-------------|
| [`--allof-class-hierarchy`](typing-customization.md#allof-class-hierarchy) | Controls how allOf schemas are represented in the generated class hierarchy. `--... |
| [`--allof-merge-mode`](typing-customization.md#allof-merge-mode) | Merge constraints from root model references in allOf schemas. |
| [`--disable-future-imports`](typing-customization.md#disable-future-imports) | Prevent automatic addition of __future__ imports in generated code. |
| [`--distribute-allof-over-object-branches`](typing-customization.md#distribute-allof-over-object-branches) | Give an allOf over a union a complete variant per object branch. |
| [`--distribute-allof-over-unions`](typing-customization.md#distribute-allof-over-unions) | Read an `allOf` with the `anyOf` and `oneOf` it holds or sits beside, as JSON Sc... |
| [`--enum-field-as-literal`](typing-customization.md#enum-field-as-literal) | Convert all enum fields to Literal types instead of Enum classes. |
| [`--enum-field-as-literal-map`](typing-customization.md#enum-field-as-literal-map) | Override enum/literal generation per-field via JSON mapping. |
| [`--filter-literal-values`](typing-customization.md#filter-literal-values) | Keep only the values of a `const` or an `enum` that meet the constraints beside ... |
| [`--ignore-enum-constraints`](typing-customization.md#ignore-enum-constraints) | Ignore enum constraints and use base string type instead of Enum classes. |
| [`--import-overrides`](typing-customization.md#import-overrides) | Override modules for generated imports by symbol name. |
| [`--intersect-allof-keywords`](typing-customization.md#intersect-allof-keywords) | Combine the keywords of every part of an `allOf`, a `$ref` with siblings or an o... |
| [`--intersect-combined-schema-keywords`](typing-customization.md#intersect-combined-schema-keywords) | Combine the keywords beside an `anyOf` or `oneOf` with each branch, as JSON Sche... |
| [`--intersect-merged-allof-members`](typing-customization.md#intersect-merged-allof-members) | Read the allOf members that are merged into one schema keyword by keyword. |
| [`--keep-allof-member-annotations`](typing-customization.md#keep-allof-member-annotations) | Keep what an allOf member that writes only annotations says about the allOf. |
| [`--keep-constrained-map-roots-as-classes`](typing-customization.md#keep-constrained-map-roots-as-classes) | Keep the root model of a constrained object map a class under `--use-root-model-... |
| [`--keep-enum-member-values`](typing-customization.md#keep-enum-member-values) | Give an enum class a value base only when it keeps every member value. |
| [`--no-use-closed-typed-dict`](typing-customization.md#no-use-closed-typed-dict) | Disable PEP 728 TypedDict closed/extra_items generation. |
| [`--no-use-specialized-enum`](typing-customization.md#no-use-specialized-enum) | Disable specialized Enum classes for Python 3.11+ code generation. |
| [`--no-use-standard-collections`](typing-customization.md#no-use-standard-collections) | Use typing.Dict/List instead of built-in dict/list for container types. |
| [`--no-use-union-operator`](typing-customization.md#no-use-union-operator) | Use Union[X, Y] / Optional[X] instead of X | Y union operator. |
| [`--open-enums`](typing-customization.md#open-enums) | Accept the values an enum does not list. |
| [`--output-date-class`](typing-customization.md#output-date-class) | Specify date class type for date schema fields. |
| [`--output-datetime-class`](typing-customization.md#output-datetime-class) | Specify datetime class type for date-time schema fields. |
| [`--read-allof-parents-as-their-models`](typing-customization.md#read-allof-parents-as-their-models) | Read each allOf parent as its model holds it. |
| [`--read-allof-parents-in-mro-order`](typing-customization.md#read-allof-parents-in-mro-order) | Read the allOf parents of every inherited schema in the order of the class bases... |
| [`--read-allof-sites-by-their-schema`](typing-customization.md#read-allof-sites-by-their-schema) | Read an allOf by its schema, not by its position (experimental). |
| [`--read-const-at-roots`](typing-customization.md#read-const-at-roots) | Read the `const` of a schema that has no `type` and sits where a model is built. |
| [`--read-const-beside-enum`](typing-customization.md#read-const-beside-enum) | Read a `const` beside an `enum` as JSON Schema does. |
| [`--read-format-as-annotation`](typing-customization.md#read-format-as-annotation) | Read the format of a schema as an annotation, as JSON Schema does. |
| [`--read-inherited-property-schemas-in-mro-order`](typing-customization.md#read-inherited-property-schemas-in-mro-order) | Give a required inherited property the schema its allOf parents declare. |
| [`--read-kubernetes-extensions`](typing-customization.md#read-kubernetes-extensions) | Read the Kubernetes schema extensions as the keywords they stand for. |
| [`--read-set-item-fields-in-class-order`](typing-customization.md#read-set-item-fields-in-class-order) | Read the fields a set item inherits in its class's order, so an unhashable one k... |
| [`--read-unevaluated-properties`](typing-customization.md#read-unevaluated-properties) | Read a schema-valued `unevaluatedProperties` as `additionalProperties`. |
| [`--read-uuid6-uuid7-uuid8-formats`](typing-customization.md#read-uuid6-uuid7-uuid8-formats) | Read the string formats uuid6, uuid7 and uuid8 as the UUID versions they name. |
| [`--strict-types`](typing-customization.md#strict-types) | Enable strict type validation for str, bytes, int, float, bool, datetime, date a... |
| [`--type-mappings`](typing-customization.md#type-mappings) | Override default type mappings for schema formats. |
| [`--type-overrides`](typing-customization.md#type-overrides) | Replace schema model types with custom Python types via JSON mapping. |
| [`--type-overrides-replace-whole-type`](typing-customization.md#type-overrides-replace-whole-type) | Make every `--type-overrides` value of a field replace the field's whole type. |
| [`--untyped-value-type`](typing-customization.md#untyped-value-type) | Write each value the schema leaves untyped as one type instead of `Any`. |
| [`--use-annotated`](typing-customization.md#use-annotated) | Use typing.Annotated for Field() with constraints. |
| [`--use-bytes-for-content-media-type`](typing-customization.md#use-bytes-for-content-media-type) | Type an OpenAPI string with a `contentMediaType` and no `contentEncoding` as `by... |
| [`--use-closed-typed-dict`](typing-customization.md#use-closed-typed-dict) | Generate TypedDict with PEP 728 closed/extra_items (default: enabled). |
| [`--use-decimal-for-multiple-of`](typing-customization.md#use-decimal-for-multiple-of) | Generate Decimal types for fields with multipleOf constraint. |
| [`--use-decimal-in-field-forms`](typing-customization.md#use-decimal-in-field-forms) | Write `Decimal` for a number with `multipleOf` in the field forms too. |
| [`--use-encoded-str-for-constrained-base64`](typing-customization.md#use-encoded-str-for-constrained-base64) | Check the constraints of a `format: byte` string on its base64 text in the field... |
| [`--use-generic-container-types`](typing-customization.md#use-generic-container-types) | Use generic container types (Sequence, Mapping) for type hinting. |
| [`--use-non-positive-negative-number-constrained-types`](typing-customization.md#use-non-positive-negative-number-constrained-types) | Use NonPositive/NonNegative types for number constraints. |
| [`--use-object-type`](typing-customization.md#use-object-type) | Use object instead of Any for unspecified object and array values. |
| [`--use-pendulum`](typing-customization.md#use-pendulum) | Use pendulum types for date, time, and duration fields. |
| [`--use-plain-alias-for-recursive-models`](typing-customization.md#use-plain-alias-for-recursive-models) | Write the type alias of a model that names itself as a plain alias in Pydantic o... |
| [`--use-root-model-type-alias`](typing-customization.md#use-root-model-type-alias) | Generate RootModel as type alias format for better mypy support. |
| [`--use-single-dict-for-object-maps`](typing-customization.md#use-single-dict-for-object-maps) | Type an object map as one dict instead of a union of dicts. |
| [`--use-single-value-enum-as-const`](typing-customization.md#use-single-value-enum-as-const) | Treat `enum` with a single value as `const` with that value. |
| [`--use-specialized-enum`](typing-customization.md#use-specialized-enum) | Generate StrEnum/IntEnum for string/integer enums (Python 3.11+). |
| [`--use-standard-collections`](typing-customization.md#use-standard-collections) | Use built-in dict/list instead of typing.Dict/List. |
| [`--use-standard-primitive-types`](typing-customization.md#use-standard-primitive-types) | Use Python standard library types for string formats instead of str. |
| [`--use-str-for-formats-msgspec-cannot-decode`](typing-customization.md#use-str-for-formats-msgspec-cannot-decode) | Write str for the formats msgspec cannot decode under `--use-standard-primitive-... |
| [`--use-strict-str-for-base64`](typing-customization.md#use-strict-str-for-base64) | Make a `format: byte` string strict under `--strict-types str`. |
| [`--use-total-false-for-typed-dict`](typing-customization.md#use-total-false-for-typed-dict) | Generate TypedDict declarations with `total=False`. |
| [`--use-tuple-for-closed-arrays`](typing-customization.md#use-tuple-for-closed-arrays) | Generate tuple types for positional arrays that no other item can follow. |
| [`--use-tuple-for-fixed-items`](typing-customization.md#use-tuple-for-fixed-items) | Generate tuple types for arrays with items array syntax. |
| [`--use-tuple-for-fixed-length-arrays`](typing-customization.md#use-tuple-for-fixed-length-arrays) | Generate tuple types for homogeneous fixed-length arrays. |
| [`--use-type-alias`](typing-customization.md#use-type-alias) | Use TypeAlias instead of root models for type definitions (experimental). |
| [`--use-type-alias-type`](typing-customization.md#use-type-alias-type) | Use runtime TypeAliasType objects for aliases before Python 3.12 (experimental). |
| [`--use-typed-map-values-beside-other-types`](typing-customization.md#use-typed-map-values-beside-other-types) | Type the map values of type arrays that list object beside other types. |
| [`--use-typed-nullable-map-values`](typing-customization.md#use-typed-nullable-map-values) | Type the values of nullable maps as their schemas say instead of Any. |
| [`--use-union-operator`](typing-customization.md#use-union-operator) | Use | operator for Union types (PEP 604). |
| [`--use-unique-items-as-set`](typing-customization.md#use-unique-items-as-set) | Generate set types for arrays with uniqueItems constraint. |
| [`--use-unique-items-as-set-by-value`](typing-customization.md#use-unique-items-as-set-by-value) | Write a uniqueItems set only where its final items hash by value. |
| [`--use-validate-default-for-root-model-type-aliases`](typing-customization.md#use-validate-default-for-root-model-type-aliases) | Validate the default of a field that names a root model written as an alias. |
| [`--use-written-types-in-extra-items`](typing-customization.md#use-written-types-in-extra-items) | Write the type itself where the `extra_items` of a TypedDict names a class that ... |
| [`--use-x-python-import-for-every-ref`](typing-customization.md#use-x-python-import-for-every-ref) | Type every reference to a schema with `x-python-import` by the class it imports. |
| [`--use-x-python-type-as-written`](typing-customization.md#use-x-python-type-as-written) | Write a field's `x-python-type` as given: unions of every spelling and container... |
| [`--use-x-python-type-for-every-object`](typing-customization.md#use-x-python-type-for-every-object) | Type an object by its x-python-type wherever the object is built. |

### 🏷️ Field Customization

| Option | Description |
|--------|-------------|
| [`--aliases`](field-customization.md#aliases) | Apply custom field and class name aliases via inline JSON or a JSON file path. |
| [`--capitalize-enum-members`](field-customization.md#capitalize-enum-members) | Capitalize enum member names to UPPER_CASE format. |
| [`--capitalize-numbered-enum-members`](field-customization.md#capitalize-numbered-enum-members) | Capitalize the numbered name an enum member takes when its name is taken. |
| [`--default-values`](field-customization.md#default-values) | Override field default values via inline JSON or a JSON file path. |
| [`--deserialize-default-values`](field-customization.md#deserialize-default-values) | Deserialize selected direct scalar field defaults into their generated Python ty... |
| [`--empty-enum-field-name`](field-customization.md#empty-enum-field-name) | Name for empty string enum field values. |
| [`--extra-fields`](field-customization.md#extra-fields) | Configure how generated models handle extra fields not defined in schema. |
| [`--field-constraints`](field-customization.md#field-constraints) | Generate Field() with validation constraints from schema. |
| [`--field-extra-keys`](field-customization.md#field-extra-keys) | Include specific extra keys in Field() definitions. |
| [`--field-extra-keys-without-x-prefix`](field-customization.md#field-extra-keys-without-x-prefix) | Include schema extension keys in Field() without requiring 'x-' prefix. |
| [`--field-include-all-keys`](field-customization.md#field-include-all-keys) | Include all schema keys in Field() json_schema_extra. |
| [`--field-type-collision-strategy`](field-customization.md#field-type-collision-strategy) | Rename type class instead of field when names collide (Pydantic v2 only). |
| [`--infer-union-discriminators`](field-customization.md#infer-union-discriminators) | Write a oneOf or anyOf whose branches each pin a tag as a discriminated union. |
| [`--infer-union-variant-names`](field-customization.md#infer-union-variant-names) | Name inline oneOf/anyOf branch models after the value of their tag field (`Pet` ... |
| [`--keep-constraints-of-items-and-map-values`](field-customization.md#keep-constraints-of-items-and-map-values) | Keep the rules of array items and map values that a property of the same schema ... |
| [`--keep-string-keywords-beside-formats`](field-customization.md#keep-string-keywords-beside-formats) | Keep the string keywords beside a format Pydantic writes as a class `constr` can... |
| [`--merge-shared-variant-tags`](field-customization.md#merge-shared-variant-tags) | Give a variant that discriminated unions tag differently every tag they give it. |
| [`--name-allof-union-members-after-branches`](field-customization.md#name-allof-union-members-after-branches) | Name the classes an allOf gives the branches of a oneOf or anyOf it holds after ... |
| [`--no-alias`](field-customization.md#no-alias) | Disable Field alias generation for non-Python-safe property names. |
| [`--no-deserialize-default-values`](field-customization.md#no-deserialize-default-values) | Keep serialized schema defaults instead of deserializing selected types. |
| [`--omit-redundant-constraints`](field-customization.md#omit-redundant-constraints) | Do not write a constraint again beside a type that already enforces it. |
| [`--original-field-name-delimiter`](field-customization.md#original-field-name-delimiter) | Specify delimiter for original field names when using snake-case conversion. |
| [`--read-length-keywords-by-type`](field-customization.md#read-length-keywords-by-type) | Read the string and the array keywords for their own kind only, as JSON Schema d... |
| [`--read-mapping-keys-by-schema-tag-type`](field-customization.md#read-mapping-keys-by-schema-tag-type) | Read discriminator mapping keys as values of the tag type the schema declares. |
| [`--read-msgspec-union-bounds-exactly`](field-customization.md#read-msgspec-union-bounds-exactly) | Decide the bounds of the int member of a msgspec union on the bounds the schema ... |
| [`--read-object-keywords-by-type`](field-customization.md#read-object-keywords-by-type) | Read the keywords that constrain objects only beside an `anyOf` or `oneOf` for i... |
| [`--remove-special-field-name-prefix`](field-customization.md#remove-special-field-name-prefix) | Remove the special prefix from field names. |
| [`--rename-fields-hiding-types-from-type-checkers`](field-customization.md#rename-fields-hiding-types-from-type-checkers) | Tell a field named like its type from that type for type checkers. |
| [`--rename-redeclared-fields-hiding-types`](field-customization.md#rename-redeclared-fields-hiding-types) | Give a field that a subclass redeclares the name its base's field was given. |
| [`--serialization-aliases`](field-customization.md#serialization-aliases) | Apply custom Pydantic v2 serialization aliases via inline JSON or a JSON file pa... |
| [`--set-default-enum-member`](field-customization.md#set-default-enum-member) | Use the legacy flag for deserializing enum defaults. |
| [`--snake-case-field`](field-customization.md#snake-case-field) | Convert field names to snake_case format. |
| [`--special-field-name-prefix`](field-customization.md#special-field-name-prefix) | Prefix to add to special field names (like reserved keywords). |
| [`--tag-variants-by-listed-schema`](field-customization.md#tag-variants-by-listed-schema) | Tag a variant of a discriminated union also by the schema the union lists for it... |
| [`--use-attribute-docstrings`](field-customization.md#use-attribute-docstrings) | Generate field descriptions as attribute docstrings instead of Field description... |
| [`--use-bounds-for-float-const`](field-customization.md#use-bounds-for-float-const) | Type a finite float `const` as a float whose minimum and maximum both equal it. |
| [`--use-enum-values-in-discriminator`](field-customization.md#use-enum-values-in-discriminator) | Use enum values in discriminator mappings for union types. |
| [`--use-field-description`](field-customization.md#use-field-description) | Include schema descriptions as Field docstrings. |
| [`--use-field-description-example`](field-customization.md#use-field-description-example) | Add field examples to docstrings. |
| [`--use-inline-field-description`](field-customization.md#use-inline-field-description) | Add field descriptions as inline comments. |
| [`--use-mapped-variants-beside-subtypes`](field-customization.md#use-mapped-variants-beside-subtypes) | Add the schemas a discriminator mapping names beside the allOf subtypes of its b... |
| [`--use-one-model-per-ref-site`](field-customization.md#use-one-model-per-ref-site) | Give an object `$ref` with sibling keywords one model per place it is written. |
| [`--use-root-types-for-mixed-union-map-keys`](field-customization.md#use-root-types-for-mixed-union-map-keys) | Type the RootModel members of a union map key with a non-RootModel member by the... |
| [`--use-schema-description`](field-customization.md#use-schema-description) | Use schema description as class docstring. |
| [`--use-serialization-alias`](field-customization.md#use-serialization-alias) | Use serialization_alias instead of alias for field aliasing (Pydantic v2 only). |
| [`--use-single-line-docstring`](field-customization.md#use-single-line-docstring) | Emit short docstrings on a single line. |
| [`--use-site-models-for-constrained-refs`](field-customization.md#use-site-models-for-constrained-refs) | Give an allOf of `$ref` members whose other parts add assertions its own model. |
| [`--use-tag-as-union-variant-name`](field-customization.md#use-tag-as-union-variant-name) | Name inline oneOf/anyOf branch models after their tag: what `--infer-union-varia... |
| [`--use-title-as-name`](field-customization.md#use-title-as-name) | Use schema title as the generated class name. |
| [`--use-unmapped-variant-tag-values`](field-customization.md#use-unmapped-variant-tag-values) | Give a mapped variant the unmapped values of its tag property. |

### 🏗️ Model Customization

| Option | Description |
|--------|-------------|
| [`--alias-classes-named-like-builtins`](model-customization.md#alias-classes-named-like-builtins) | Name a class that has the name of a Python builtin by an alias where it can give... |
| [`--alias-generator`](model-customization.md#alias-generator) | Use a Pydantic v2 alias generator in model_config. |
| [`--allow-extra-fields`](model-customization.md#allow-extra-fields) | Allow extra fields in generated Pydantic models (extra='allow'). |
| [`--allow-leading-underscore-class-name`](model-customization.md#allow-leading-underscore-class-name) | Allow an explicitly specified root class name to start with an underscore. |
| [`--allow-population-by-field-name`](model-customization.md#allow-population-by-field-name) | Allow Pydantic model population by field name (not just alias). |
| [`--apply-default-values-to-true-properties`](model-customization.md#apply-default-values-to-true-properties) | Give the default of `--default-values` to a property whose schema is `true`. |
| [`--apply-field-options-to-every-field`](model-customization.md#apply-field-options-to-every-field) | Give the fields that leave out some field options the ones others take. |
| [`--base-class`](model-customization.md#base-class) | Specify a custom base class for generated models. |
| [`--base-class-map`](model-customization.md#base-class-map) | Specify different base classes for specific models via JSON mapping. |
| [`--class-name`](model-customization.md#class-name) | Override the auto-generated class name with a custom name. |
| [`--class-name-affix-scope`](model-customization.md#class-name-affix-scope) | Control which classes receive the prefix/suffix. |
| [`--class-name-prefix`](model-customization.md#class-name-prefix) | Add a prefix to all generated class names. |
| [`--class-name-suffix`](model-customization.md#class-name-suffix) | Add a suffix to all generated class names. |
| [`--collapse-constrained-root-models-as-annotated`](model-customization.md#collapse-constrained-root-models-as-annotated) | Inline a constrained string root model into a union or a container as `Annotated... |
| [`--collapse-reuse-models`](model-customization.md#collapse-reuse-models) | Collapse duplicate models by replacing references instead of inheritance. |
| [`--collapse-root-models`](model-customization.md#collapse-root-models) | Inline root model definitions instead of creating separate wrapper classes. |
| [`--collapse-root-models-name-strategy`](model-customization.md#collapse-root-models-name-strategy) | Select which name to keep when collapsing root models with object references. |
| [`--collapse-shared-parent-wrappers`](model-customization.md#collapse-shared-parent-wrappers) | Collapse a parent-strategy wrapper in every model that references it. |
| [`--dataclass-arguments`](model-customization.md#dataclass-arguments) | Customize dataclass decorator arguments via JSON dictionary. |
| [`--duplicate-name-suffix`](model-customization.md#duplicate-name-suffix) | Customize suffix for duplicate model names. |
| [`--enable-faux-immutability`](model-customization.md#enable-faux-immutability) | Enable faux immutability in Pydantic models (frozen=True). |
| [`--force-optional`](model-customization.md#force-optional) | Force all fields to be Optional regardless of required status. |
| [`--frozen-dataclasses`](model-customization.md#frozen-dataclasses) | Generate frozen dataclasses with optional keyword-only fields. |
| [`--keep-bases-beside-generic-base-class`](model-customization.md#keep-bases-beside-generic-base-class) | Keep configured base classes beside the generated base class. |
| [`--keep-bases-of-typed-dicts-listed-before-their-parents`](model-customization.md#keep-bases-of-typed-dicts-listed-before-their-parents) | Keep the generated bases of a TypedDict listed before its parent. |
| [`--keep-constrained-root-models-in-every-container`](model-customization.md#keep-constrained-root-models-in-every-container) | Keep constrained root models named in every container of a holder. |
| [`--keep-defaults-of-inherited-required-fields`](model-customization.md#keep-defaults-of-inherited-required-fields) | Keep under `--use-default` the default of a property only an inherited schema ma... |
| [`--keep-discriminators-on-collapsed-root-models`](model-customization.md#keep-discriminators-on-collapsed-root-models) | Keep the discriminator of a discriminated union root model wherever collapse inl... |
| [`--keep-enum-literal-aliases`](model-customization.md#keep-enum-literal-aliases) | Keep a named enum written as a Literal type alias named under collapse. |
| [`--keep-false-dataclass-arguments`](model-customization.md#keep-false-dataclass-arguments) | Write every dataclass decorator argument set to false. |
| [`--keep-field-defaults-off-branch-roots`](model-customization.md#keep-field-defaults-off-branch-roots) | Leave a property's default off the root models extracted from its `anyOf` or `on... |
| [`--keep-inherited-dataclass-config`](model-customization.md#keep-inherited-dataclass-config) | Keep the config items of the first base in a Pydantic dataclass with a config of... |
| [`--keep-model-order`](model-customization.md#keep-model-order) | Keep generated model order deterministic while respecting dependency constraints... |
| [`--keep-null-of-nullable-items`](model-customization.md#keep-null-of-nullable-items) | Write the null that `nullable: true` declares on an array item, a tuple item or ... |
| [`--keep-reference-null-on-collapsed-root-models`](model-customization.md#keep-reference-null-on-collapsed-root-models) | Keep the null of a root model that admits null where `--collapse-root-models` in... |
| [`--keep-reference-null-on-merged-models`](model-customization.md#keep-reference-null-on-merged-models) | Keep the null a reference's schema admits when its model is merged. |
| [`--keep-root-model-bases-of-fieldless-children`](model-customization.md#keep-root-model-bases-of-fieldless-children) | Keep the root model of a model that inherits it and adds no field or other base. |
| [`--keep-self-referencing-array-items`](model-customization.md#keep-self-referencing-array-items) | Keep the items of an array whose items name the array itself. |
| [`--keep-shared-members-on-collapsed-root-models`](model-customization.md#keep-shared-members-on-collapsed-root-models) | Keep each member of a root type that collapse inlined at several sites at every ... |
| [`--keep-singular-words-in-item-names`](model-customization.md#keep-singular-words-in-item-names) | Keep the name of an item model whose name ends in a word with no plural form. |
| [`--keyword-only`](model-customization.md#keyword-only) | Generate dataclasses with keyword-only fields (Python 3.10+). |
| [`--merge-config-of-generated-bases`](model-customization.md#merge-config-of-generated-bases) | Merge the config of the generated bases of a Pydantic class. |
| [`--merge-message-trait-headers`](model-customization.md#merge-message-trait-headers) | Give an AsyncAPI message the headers of all its traits, merged in order, and the... |
| [`--merge-msgspec-str-like-union-members`](model-customization.md#merge-msgspec-str-like-union-members) | Write one str in place of the str-like members of a msgspec union that holds mor... |
| [`--model-extra-keys`](model-customization.md#model-extra-keys) | Add model-level schema extensions to ConfigDict json_schema_extra. |
| [`--model-extra-keys-without-x-prefix`](model-customization.md#model-extra-keys-without-x-prefix) | Strip x- prefix from model-level schema extensions and add to ConfigDict json_sc... |
| [`--model-name-map`](model-customization.md#model-name-map) | Rename generated model classes from a JSON mapping. |
| [`--name-converted-payloads-by-message`](model-customization.md#name-converted-payloads-by-message) | Name a converted payload that names no type of its own after its message. |
| [`--naming-strategy`](model-customization.md#naming-strategy) | Choose how models are named and how duplicate model names are told apart. |
| [`--omit-incomplete-model-defaults`](model-customization.md#omit-incomplete-model-defaults) | Write a property whose object default lacks required fields of its model without... |
| [`--omit-redundant-reference-null`](model-customization.md#omit-redundant-reference-null) | Do not write None again at a reference to a model that holds null itself. |
| [`--open-enum-base-class-map`](model-customization.md#open-enum-base-class-map) | Open the Enum classes of open enums on your own base classes. |
| [`--order-bool-before-float-union-members`](model-customization.md#order-bool-before-float-union-members) | Write the bool members of a union before its first float member. |
| [`--order-constructor-fields-by`](model-customization.md#order-constructor-fields-by) | Order constructor fields by final names or by written defaults. |
| [`--output-model-type`](model-customization.md#output-model-type) | Select the output model type (Pydantic v2, Pydantic v2 dataclass, dataclasses, T... |
| [`--parent-scoped-naming`](model-customization.md#parent-scoped-naming) | Namespace models by their parent scope to avoid naming conflicts. |
| [`--pin-aliases-with-alias-generator`](model-customization.md#pin-aliases-with-alias-generator) | Decide a field's alias by the alias generator its model applies. |
| [`--read-nullable-beside-type-list`](model-customization.md#read-nullable-beside-type-list) | Write the null that `nullable: true` declares beside a `type` list into the root... |
| [`--remove-unused-models-beside-type-overrides`](model-customization.md#remove-unused-models-beside-type-overrides) | Remove the unused models from a module that a model-level `--type-overrides` key... |
| [`--reuse-model`](model-customization.md#reuse-model) | Reuse identical model definitions instead of generating duplicates. |
| [`--reuse-scope`](model-customization.md#reuse-scope) | Scope for model reuse detection (root or tree). |
| [`--singularize-last-word-of-item-names`](model-customization.md#singularize-last-word-of-item-names) | Name the item model of an array by singularizing only the last word of its name. |
| [`--skip-root-model`](model-customization.md#skip-root-model) | Skip generation of root model when schema contains nested definitions. |
| [`--strict-nullable`](model-customization.md#strict-nullable) | Treat default field as a non-nullable field. |
| [`--strip-default-none`](model-customization.md#strip-default-none) | Remove fields with None as default value from generated models. |
| [`--tag-msgspec-by-payload-name`](model-customization.md#tag-msgspec-by-payload-name) | Tag the structs of a msgspec discriminated union with the property name of the d... |
| [`--target-pydantic-version`](model-customization.md#target-pydantic-version) | Target Pydantic version for generated code compatibility. |
| [`--target-python-version`](model-customization.md#target-python-version) | Target Python version for generated code syntax and imports. |
| [`--union-mode`](model-customization.md#union-mode) | Union mode for combining anyOf/oneOf schemas (smart or left_to_right). |
| [`--use-default`](model-customization.md#use-default) | Use default values from schema in generated models. |
| [`--use-default-factory-for-optional-nested-models`](model-customization.md#use-default-factory-for-optional-nested-models) | Generate default_factory for optional nested model fields. |
| [`--use-default-kwarg`](model-customization.md#use-default-kwarg) | Use default= keyword argument instead of positional argument for fields with def... |
| [`--use-duplicate-name-suffix-for-every-collision`](model-customization.md#use-duplicate-name-suffix-for-every-collision) | Give the `--duplicate-name-suffix` suffix to every model renamed in its module. |
| [`--use-frozen-field`](model-customization.md#use-frozen-field) | Generate frozen (immutable) field definitions for readOnly properties. |
| [`--use-generic-base-class`](model-customization.md#use-generic-base-class) | Generate a shared base class with model configuration to avoid repetition (DRY). |
| [`--use-missing-sentinel`](model-customization.md#use-missing-sentinel) | Use Pydantic's MISSING sentinel for unset optional BaseModel or dataclass fields... |
| [`--use-msgspec-forbid-unknown-fields`](model-customization.md#use-msgspec-forbid-unknown-fields) | Reject the unknown fields of a msgspec Struct whose schema admits no property bu... |
| [`--use-msgspec-meta-for-map-keys`](model-customization.md#use-msgspec-meta-for-map-keys) | Check the keys of a msgspec map whose keys propertyNames or patternProperties co... |
| [`--use-msgspec-nullable-enum-alias`](model-customization.md#use-msgspec-nullable-enum-alias) | Write a msgspec.Struct enum that lists null as an Enum and a nullable alias. |
| [`--use-msgspec-tagged-unions`](model-customization.md#use-msgspec-tagged-unions) | Write a msgspec.Struct discriminated union as tagged structs as a whole. |
| [`--use-one-literal-as-default`](model-customization.md#use-one-literal-as-default) | Use single literal value as default when enum has only one option. |
| [`--use-root-model-any-for-custom-type-path`](model-customization.md#use-root-model-any-for-custom-type-path) | Write a customTypePath or x-python-import root as RootModel[Any] with the class ... |
| [`--use-root-model-sequence-interface`](model-customization.md#use-root-model-sequence-interface) | Make non-null sequence-like Pydantic v2 RootModel classes implement collections.... |
| [`--use-serialize-as-any`](model-customization.md#use-serialize-as-any) | Wrap fields with subtypes in Pydantic's SerializeAsAny. |
| [`--use-serialize-as-any-for-every-subclass`](model-customization.md#use-serialize-as-any-for-every-subclass) | Wrap a field in SerializeAsAny when any subclass of its model adds fields. |
| [`--use-subclass-enum`](model-customization.md#use-subclass-enum) | Generate typed Enum subclasses for enums with specific field types. |

### 🎨 Template Customization

| Option | Description |
|--------|-------------|
| [`--additional-imports`](template-customization.md#additional-imports) | Add custom imports to generated output files. |
| [`--check-pattern-maps-strictly`](template-customization.md#check-pattern-maps-strictly) | Check every key of the pattern maps that `--generate-schema-validators` validate... |
| [`--class-decorators`](template-customization.md#class-decorators) | Add custom decorators to generated model classes. |
| [`--custom-file-header`](template-customization.md#custom-file-header) | Add custom header text to the generated file. |
| [`--custom-file-header-mode`](template-customization.md#custom-file-header-mode) | Choose how a custom file header combines with generated provenance. |
| [`--custom-file-header-path`](template-customization.md#custom-file-header-path) | Add custom header content from file to generated code. |
| [`--custom-formatters`](template-customization.md#custom-formatters) | Apply custom Python code formatters to generated output. |
| [`--custom-formatters-kwargs`](template-customization.md#custom-formatters-kwargs) | Pass custom arguments to custom formatters via inline JSON or a JSON file path. |
| [`--custom-template-dir`](template-customization.md#custom-template-dir) | Use custom Jinja2 templates for model generation. |
| [`--disable-appending-item-suffix`](template-customization.md#disable-appending-item-suffix) | Disable appending 'Item' suffix to array item types. |
| [`--disable-timestamp`](template-customization.md#disable-timestamp) | Disable timestamp in generated file header for reproducible output. |
| [`--enable-command-header`](template-customization.md#enable-command-header) | Include command-line options in file header for reproducibility. |
| [`--enable-generated-header-marker`](template-customization.md#enable-generated-header-marker) | Include the @generated marker in file header for generated-code tooling. |
| [`--enable-version-header`](template-customization.md#enable-version-header) | Include tool version information in file header. |
| [`--extra-template-data`](template-customization.md#extra-template-data) | Pass custom template variables via inline JSON or a JSON file path. |
| [`--formatters`](template-customization.md#formatters) | Specify code formatters to apply to generated output. |
| [`--generate-schema-validators`](template-customization.md#generate-schema-validators) | Generate experimental Pydantic v2 model validators for JSON Schema runtime rules... |
| [`--no-formatters`](template-customization.md#no-formatters) | Select no formatter for the generated output. |
| [`--no-treat-dot-as-module`](template-customization.md#no-treat-dot-as-module) | Keep dots in schema names as underscores for flat output. |
| [`--no-use-type-checking-imports`](template-customization.md#no-use-type-checking-imports) | Keep generated model imports available at runtime when using Ruff fixes. |
| [`--rename-submodules-hidden-by-classes`](template-customization.md#rename-submodules-hidden-by-classes) | Rename a submodule named like a class of its package. |
| [`--schema-validator-base-class-name`](template-customization.md#schema-validator-base-class-name) | Set the generated shared Pydantic v2 schema runtime validator base class name. |
| [`--schema-validator-check-instances`](template-customization.md#schema-validator-check-instances) | Check a model instance by the schema rules of the model that holds it. |
| [`--schema-validator-type`](template-customization.md#schema-validator-type) | Select the schema-derived runtime validator backend. |
| [`--strict-dotted-module-names`](template-customization.md#strict-dotted-module-names) | Require canonical Python identifiers when inferring dotted module paths. |
| [`--treat-dot-as-module`](template-customization.md#treat-dot-as-module) | Treat dots in schema names as module separators. |
| [`--use-double-quotes`](template-customization.md#use-double-quotes) | Use double quotes for string literals in generated code. |
| [`--use-exact-imports`](template-customization.md#use-exact-imports) | Import exact types instead of modules. |
| [`--use-type-checking-imports`](template-customization.md#use-type-checking-imports) | Allow Ruff to move typing-only imports into TYPE_CHECKING blocks. |
| [`--validators`](template-customization.md#validators) | Add custom field validators to generated Pydantic v2 models. |
| [`--wrap-string-literal`](template-customization.md#wrap-string-literal) | Wrap long string literals across multiple lines. |

### 📘 OpenAPI-only Options

| Option | Description |
|--------|-------------|
| [`--dedupe-numbered-request-response-variants`](openapi-only-options.md#dedupe-numbered-request-response-variants) | Deduplicate a Request or Response variant of a numbered model like the model. |
| [`--dedupe-request-response-variants`](openapi-only-options.md#dedupe-request-response-variants) | Decide Request/Response variants from the schema graph and build each inline mod... |
| [`--include-path-parameters`](openapi-only-options.md#include-path-parameters) | Include OpenAPI path parameters in generated parameter models. |
| [`--keep-content-parameter-refs`](openapi-only-options.md#keep-content-parameter-refs) | Type a parameter whose content media schema is a `$ref` by the model the `$ref` ... |
| [`--keep-first-character-of-path-keys`](openapi-only-options.md#keep-first-character-of-path-keys) | Strip only a leading slash from a paths key when naming its operation models. |
| [`--openapi-as-definitions`](openapi-only-options.md#openapi-as-definitions) | Give OpenAPI paths bodies or ref components the models their definitions get. |
| [`--openapi-include-info-version`](openapi-only-options.md#openapi-include-info-version) | Emit OpenAPI info.version as a generated constant. |
| [`--openapi-include-paths`](openapi-only-options.md#openapi-include-paths) | Filter OpenAPI paths to include in model generation. |
| [`--openapi-include-schemas`](openapi-only-options.md#openapi-include-schemas) | Filter OpenAPI component schemas to include in model generation. |
| [`--openapi-scopes`](openapi-only-options.md#openapi-scopes) | Specify OpenAPI scopes to generate (schemas, paths, parameters). |
| [`--read-only-write-only-model-type`](openapi-only-options.md#read-only-write-only-model-type) | Generate separate request and response models for readOnly/writeOnly fields. |
| [`--skip-path-extension-keys`](openapi-only-options.md#skip-path-extension-keys) | Skip the `x-` keys of `paths` in the `paths` scope, as the `api` scope does. |
| [`--use-enum-field-as-literal-in-operations`](openapi-only-options.md#use-enum-field-as-literal-in-operations) | Write an operation body or response enum as a Literal root model as a definition... |
| [`--use-operation-id-as-name`](openapi-only-options.md#use-operation-id-as-name) | Use OpenAPI operationId as the generated function/class name. |
| [`--use-status-code-in-response-name`](openapi-only-options.md#use-status-code-in-response-name) | Include HTTP status code in response model names. |
| [`--validation`](openapi-only-options.md#validation) | Enable validation constraints (deprecated, use --field-constraints). |

### 📋 GraphQL-only Options

| Option | Description |
|--------|-------------|
| [`--graphql-no-typename`](graphql-only-options.md#graphql-no-typename) | Exclude __typename field from generated GraphQL models. |

### ⚙️ General Options

| Option | Description |
|--------|-------------|
| [`--all-exports-collision-strategy`](general-options.md#all-exports-collision-strategy) | Handle name collisions when exporting recursive module hierarchies. |
| [`--all-exports-scope`](general-options.md#all-exports-scope) | Generate __all__ exports for child modules in __init__.py files. |
| [`--allow-private-network`](general-options.md#allow-private-network) | Allow HTTP requests to private network schema endpoints. |
| [`--allow-remote-refs`](general-options.md#allow-remote-refs) | Enable fetching of `$ref` targets over HTTP/HTTPS. |
| [`--check`](general-options.md#check) | Verify generated code matches existing output without modifying files. |
| [`--diff-against`](general-options.md#diff-against) | Compare generated code from a baseline input with the current schema without wri... |
| [`--disable-warnings`](general-options.md#disable-warnings) | Suppress warning messages during code generation. |
| [`--fail-on-multi-module-stdout`](general-options.md#fail-on-multi-module-stdout) | Fail instead of concatenating multiple modules in text stdout. |
| [`--generate-cli-command`](general-options.md#generate-cli-command) | Generate CLI command from pyproject.toml configuration. |
| [`--generate-pyproject-config`](general-options.md#generate-pyproject-config) | Generate pyproject.toml configuration from CLI arguments. |
| [`--http-headers`](general-options.md#http-headers) | Fetch a schema from a URL with custom HTTP headers. |
| [`--http-ignore-tls`](general-options.md#http-ignore-tls) | Disable TLS certificate verification for HTTPS requests. |
| [`--http-local-ref-path`](general-options.md#http-local-ref-path) | Resolve HTTP references from local schema files. |
| [`--http-query-parameters`](general-options.md#http-query-parameters) | Add query parameters to HTTP requests for remote schemas. |
| [`--http-timeout`](general-options.md#http-timeout) | Set timeout for HTTP requests to remote hosts. |
| [`--ignore-pyproject`](general-options.md#ignore-pyproject) | Ignore pyproject.toml configuration file. |
| [`--locked`](general-options.md#locked) | Require an existing remote lock and validate each fetched resource against it (e... |
| [`--lockfile`](general-options.md#lockfile) | Select the remote reference integrity lock file (experimental). |
| [`--module-split-mode`](general-options.md#module-split-mode) | Split generated models into separate files, one per model class. |
| [`--read-implied-options-from-merged-values`](general-options.md#read-implied-options-from-merged-values) | Read the options that another option turns on from the arguments and pyproject.t... |
| [`--recommend-options`](general-options.md#recommend-options) | Recommend options for the input schema on top of the latest dated preset (experi... |
| [`--shared-module-name`](general-options.md#shared-module-name) | Customize the name of the shared module for deduplicated models. |
| [`--strict-refs`](general-options.md#strict-refs) | Treat unresolved local `$ref` JSON pointers as errors. |
| [`--untrusted-input`](general-options.md#untrusted-input) | Treat the input as a schema from an untrusted source. |
| [`--update-lock`](general-options.md#update-lock) | Create or atomically update the selected remote lock after generation (experimen... |
| [`--watch`](general-options.md#watch) | Watch input file(s) for changes and regenerate output automatically. |
| [`--watch-delay`](general-options.md#watch-delay) | Set debounce delay in seconds for watch mode. |
| [`--write-pyproject-config`](general-options.md#write-pyproject-config) | Write the recommended or generated table into pyproject.toml (experimental). |

### 🚀 Target Generation Options

| Option | Description |
|--------|-------------|
| [`--client-asyncapi-perspective`](target-generation-options.md#client-asyncapi-perspective) | Read an AsyncAPI document as its server's or its client's (experimental). |
| [`--client-body-arguments`](target-generation-options.md#client-body-arguments) | Choose how operation methods take request bodies (experimental). |
| [`--client-deep-object-brackets`](target-generation-options.md#client-deep-object-brackets) | Write deepObject values in brackets: a[]=v, a=v, a[k][k]=v (experimental). |
| [`--client-default-base-url`](target-generation-options.md#client-default-base-url) | Set the server URL of operations that declare no servers (experimental). |
| [`--client-model-package`](target-generation-options.md#client-model-package) | Name the import path of the models the client package imports (experimental). |
| [`--client-operations`](target-generation-options.md#client-operations) | Set the client settings of single operations (experimental). |
| [`--client-output`](target-generation-options.md#client-output) | Write the client package to this directory (experimental). |
| [`--client-package`](target-generation-options.md#client-package) | Name the import path of the client package (experimental). |
| [`--client-protocols`](target-generation-options.md#client-protocols) | Declare the protocol helpers of the client package (experimental). |
| [`--client-resource-names`](target-generation-options.md#client-resource-names) | Name the resources of tags (experimental). |
| [`--client-server-base-url`](target-generation-options.md#client-server-base-url) | Resolve relative server URLs against this base URL (experimental). |
| [`--client-signature-style`](target-generation-options.md#client-signature-style) | Declare the arguments of the operation methods (experimental). |
| [`--client-tools`](target-generation-options.md#client-tools) | Add a tool table over the client's operations for agents (experimental). |
| [`--generate-client`](target-generation-options.md#generate-client) | Generate an HTTPX2 client package for the models (experimental). |
| [`--generate-server`](target-generation-options.md#generate-server) | Generate a FastAPI server package for the models (experimental). |
| [`--server-body-mode`](target-generation-options.md#server-body-mode) | Choose how service methods receive request bodies (experimental). |
| [`--server-body-modes`](target-generation-options.md#server-body-modes) | Set the body mode of single operations (experimental). |
| [`--server-dependency-arguments`](target-generation-options.md#server-dependency-arguments) | Pass resolved FastAPI dependencies to service methods (experimental). |
| [`--server-handler-mode`](target-generation-options.md#server-handler-mode) | Declare the service methods as plain or coroutine functions (experimental). |
| [`--server-handler-modes`](target-generation-options.md#server-handler-modes) | Set the handler mode of single operations (experimental). |
| [`--server-include-request`](target-generation-options.md#server-include-request) | Pass the Starlette Request to every service method (experimental). |
| [`--server-layout`](target-generation-options.md#server-layout) | Choose how the server package lays out its routes (experimental). |
| [`--server-model-package`](target-generation-options.md#server-model-package) | Name the import path of the models the server package imports (experimental). |
| [`--server-operation-names`](target-generation-options.md#server-operation-names) | Name the service methods of single operations (experimental). |
| [`--server-output`](target-generation-options.md#server-output) | Write the server package to this directory (experimental). |
| [`--server-package`](target-generation-options.md#server-package) | Name the import path of the server package (experimental). |
| [`--server-parameter-names`](target-generation-options.md#server-parameter-names) | Name the method arguments of single operations (experimental). |
| [`--server-primary-responses`](target-generation-options.md#server-primary-responses) | Choose the response a bare return value of an operation takes (experimental). |
| [`--server-router-names`](target-generation-options.md#server-router-names) | Name router groups (experimental). |

### 📝 Utility Options

| Option | Description |
|--------|-------------|
| [`--all-jobs`](utility-options.md#all-jobs) | Run every named generation job from pyproject.toml (experimental) |
| [`--debug`](utility-options.md#debug) | Show debug messages during code generation |
| [`--generate-prompt`](utility-options.md#generate-prompt) | Generate a prompt for consulting LLMs about CLI options |
| [`--help`](utility-options.md#help) | Show help message and exit |
| [`--install-skill`](utility-options.md#install-skill) | Install the bundled Agent Skill (experimental) |
| [`--job`](utility-options.md#job) | Run a named generation job from pyproject.toml (experimental) |
| [`--list-deprecations`](utility-options.md#list-deprecations) | List registered deprecations and scheduled breaking changes |
| [`--list-experimental`](utility-options.md#list-experimental) | List registered experimental features |
| [`--no-color`](utility-options.md#no-color) | Disable colorized output |
| [`--output-format`](utility-options.md#output-format) | Choose the command output format |
| [`--output-format-json-schema`](utility-options.md#output-format-json-schema) | Output JSON Schema for structured command output or JSON configuration |
| [`--overwrite-skill`](utility-options.md#overwrite-skill) | Replace an existing Agent Skill installation |
| [`--profile`](utility-options.md#profile) | Use a named profile from pyproject.toml |
| [`--search-options`](utility-options.md#search-options) | Look up options by flag, config field or words (experimental) |
| [`--skill-scope`](utility-options.md#skill-scope) | Choose an Agent Skill installation scope |
| [`--version`](utility-options.md#version) | Show program version and exit |

---

## 🔤 Alphabetical Index

All options sorted alphabetically:

- [`--additional-imports`](template-customization.md#additional-imports) - Add custom imports to generated output files.
- [`--alias-classes-named-like-builtins`](model-customization.md#alias-classes-named-like-builtins) - Name a class that has the name of a Python builtin by an ali...
- [`--alias-generator`](model-customization.md#alias-generator) - Use a Pydantic v2 alias generator in model_config.
- [`--aliases`](field-customization.md#aliases) - Apply custom field and class name aliases via inline JSON or...
- [`--all-exports-collision-strategy`](general-options.md#all-exports-collision-strategy) - Handle name collisions when exporting recursive module hiera...
- [`--all-exports-scope`](general-options.md#all-exports-scope) - Generate __all__ exports for child modules in __init__.py fi...
- [`--all-jobs`](utility-options.md#all-jobs) - Run every named generation job from pyproject.toml (experimental)
- [`--allof-class-hierarchy`](typing-customization.md#allof-class-hierarchy) - Controls how allOf schemas are represented in the generated ...
- [`--allof-merge-mode`](typing-customization.md#allof-merge-mode) - Merge constraints from root model references in allOf schema...
- [`--allow-extra-fields`](model-customization.md#allow-extra-fields) - Allow extra fields in generated Pydantic models (extra='allo...
- [`--allow-leading-underscore-class-name`](model-customization.md#allow-leading-underscore-class-name) - Allow an explicitly specified root class name to start with ...
- [`--allow-population-by-field-name`](model-customization.md#allow-population-by-field-name) - Allow Pydantic model population by field name (not just alia...
- [`--allow-private-network`](general-options.md#allow-private-network) - Allow HTTP requests to private network schema endpoints.
- [`--allow-remote-refs`](general-options.md#allow-remote-refs) - Enable fetching of `$ref` targets over HTTP/HTTPS.
- [`--apply-default-values-to-true-properties`](model-customization.md#apply-default-values-to-true-properties) - Give the default of `--default-values` to a property whose s...
- [`--apply-field-options-to-every-field`](model-customization.md#apply-field-options-to-every-field) - Give the fields that leave out some field options the ones o...
- [`--base-class`](model-customization.md#base-class) - Specify a custom base class for generated models.
- [`--base-class-map`](model-customization.md#base-class-map) - Specify different base classes for specific models via JSON ...
- [`--capitalize-enum-members`](field-customization.md#capitalize-enum-members) - Capitalize enum member names to UPPER_CASE format.
- [`--capitalize-numbered-enum-members`](field-customization.md#capitalize-numbered-enum-members) - Capitalize the numbered name an enum member takes when its n...
- [`--check`](general-options.md#check) - Verify generated code matches existing output without modify...
- [`--check-pattern-maps-strictly`](template-customization.md#check-pattern-maps-strictly) - Check every key of the pattern maps that `--generate-schema-...
- [`--class-decorators`](template-customization.md#class-decorators) - Add custom decorators to generated model classes.
- [`--class-name`](model-customization.md#class-name) - Override the auto-generated class name with a custom name.
- [`--class-name-affix-scope`](model-customization.md#class-name-affix-scope) - Control which classes receive the prefix/suffix.
- [`--class-name-prefix`](model-customization.md#class-name-prefix) - Add a prefix to all generated class names.
- [`--class-name-suffix`](model-customization.md#class-name-suffix) - Add a suffix to all generated class names.
- [`--client-asyncapi-perspective`](target-generation-options.md#client-asyncapi-perspective) - Read an AsyncAPI document as its server's or its client's (e...
- [`--client-body-arguments`](target-generation-options.md#client-body-arguments) - Choose how operation methods take request bodies (experiment...
- [`--client-deep-object-brackets`](target-generation-options.md#client-deep-object-brackets) - Write deepObject values in brackets: a[]=v, a=v, a[k][k]=v (...
- [`--client-default-base-url`](target-generation-options.md#client-default-base-url) - Set the server URL of operations that declare no servers (ex...
- [`--client-model-package`](target-generation-options.md#client-model-package) - Name the import path of the models the client package import...
- [`--client-operations`](target-generation-options.md#client-operations) - Set the client settings of single operations (experimental).
- [`--client-output`](target-generation-options.md#client-output) - Write the client package to this directory (experimental).
- [`--client-package`](target-generation-options.md#client-package) - Name the import path of the client package (experimental).
- [`--client-protocols`](target-generation-options.md#client-protocols) - Declare the protocol helpers of the client package (experime...
- [`--client-resource-names`](target-generation-options.md#client-resource-names) - Name the resources of tags (experimental).
- [`--client-server-base-url`](target-generation-options.md#client-server-base-url) - Resolve relative server URLs against this base URL (experime...
- [`--client-signature-style`](target-generation-options.md#client-signature-style) - Declare the arguments of the operation methods (experimental...
- [`--client-tools`](target-generation-options.md#client-tools) - Add a tool table over the client's operations for agents (ex...
- [`--collapse-constrained-root-models-as-annotated`](model-customization.md#collapse-constrained-root-models-as-annotated) - Inline a constrained string root model into a union or a con...
- [`--collapse-reuse-models`](model-customization.md#collapse-reuse-models) - Collapse duplicate models by replacing references instead of...
- [`--collapse-root-models`](model-customization.md#collapse-root-models) - Inline root model definitions instead of creating separate w...
- [`--collapse-root-models-name-strategy`](model-customization.md#collapse-root-models-name-strategy) - Select which name to keep when collapsing root models with o...
- [`--collapse-shared-parent-wrappers`](model-customization.md#collapse-shared-parent-wrappers) - Collapse a parent-strategy wrapper in every model that refer...
- [`--custom-file-header`](template-customization.md#custom-file-header) - Add custom header text to the generated file.
- [`--custom-file-header-mode`](template-customization.md#custom-file-header-mode) - Choose how a custom file header combines with generated prov...
- [`--custom-file-header-path`](template-customization.md#custom-file-header-path) - Add custom header content from file to generated code.
- [`--custom-formatters`](template-customization.md#custom-formatters) - Apply custom Python code formatters to generated output.
- [`--custom-formatters-kwargs`](template-customization.md#custom-formatters-kwargs) - Pass custom arguments to custom formatters via inline JSON o...
- [`--custom-template-dir`](template-customization.md#custom-template-dir) - Use custom Jinja2 templates for model generation.
- [`--dataclass-arguments`](model-customization.md#dataclass-arguments) - Customize dataclass decorator arguments via JSON dictionary.
- [`--debug`](utility-options.md#debug) - Show debug messages during code generation
- [`--dedupe-numbered-request-response-variants`](openapi-only-options.md#dedupe-numbered-request-response-variants) - Deduplicate a Request or Response variant of a numbered mode...
- [`--dedupe-request-response-variants`](openapi-only-options.md#dedupe-request-response-variants) - Decide Request/Response variants from the schema graph and b...
- [`--default-values`](field-customization.md#default-values) - Override field default values via inline JSON or a JSON file...
- [`--deserialize-default-values`](field-customization.md#deserialize-default-values) - Deserialize selected direct scalar field defaults into their...
- [`--diff-against`](general-options.md#diff-against) - Compare generated code from a baseline input with the curren...
- [`--disable-appending-item-suffix`](template-customization.md#disable-appending-item-suffix) - Disable appending 'Item' suffix to array item types.
- [`--disable-future-imports`](typing-customization.md#disable-future-imports) - Prevent automatic addition of __future__ imports in generate...
- [`--disable-timestamp`](template-customization.md#disable-timestamp) - Disable timestamp in generated file header for reproducible ...
- [`--disable-warnings`](general-options.md#disable-warnings) - Suppress warning messages during code generation.
- [`--distribute-allof-over-object-branches`](typing-customization.md#distribute-allof-over-object-branches) - Give an allOf over a union a complete variant per object bra...
- [`--distribute-allof-over-unions`](typing-customization.md#distribute-allof-over-unions) - Read an `allOf` with the `anyOf` and `oneOf` it holds or sit...
- [`--duplicate-name-suffix`](model-customization.md#duplicate-name-suffix) - Customize suffix for duplicate model names.
- [`--emit-model-metadata`](base-options.md#emit-model-metadata) - Write a separate JSON map from the final generated models, m...
- [`--empty-enum-field-name`](field-customization.md#empty-enum-field-name) - Name for empty string enum field values.
- [`--enable-command-header`](template-customization.md#enable-command-header) - Include command-line options in file header for reproducibil...
- [`--enable-faux-immutability`](model-customization.md#enable-faux-immutability) - Enable faux immutability in Pydantic models (frozen=True).
- [`--enable-generated-header-marker`](template-customization.md#enable-generated-header-marker) - Include the @generated marker in file header for generated-c...
- [`--enable-version-header`](template-customization.md#enable-version-header) - Include tool version information in file header.
- [`--encoding`](base-options.md#encoding) - Specify character encoding for input and output files.
- [`--enum-field-as-literal`](typing-customization.md#enum-field-as-literal) - Convert all enum fields to Literal types instead of Enum cla...
- [`--enum-field-as-literal-map`](typing-customization.md#enum-field-as-literal-map) - Override enum/literal generation per-field via JSON mapping.
- [`--external-ref-mapping`](base-options.md#external-ref-mapping) - Map external `$ref` files to Python packages.
- [`--extra-fields`](field-customization.md#extra-fields) - Configure how generated models handle extra fields not defin...
- [`--extra-template-data`](template-customization.md#extra-template-data) - Pass custom template variables via inline JSON or a JSON fil...
- [`--fail-on-multi-module-stdout`](general-options.md#fail-on-multi-module-stdout) - Fail instead of concatenating multiple modules in text stdou...
- [`--field-constraints`](field-customization.md#field-constraints) - Generate Field() with validation constraints from schema.
- [`--field-extra-keys`](field-customization.md#field-extra-keys) - Include specific extra keys in Field() definitions.
- [`--field-extra-keys-without-x-prefix`](field-customization.md#field-extra-keys-without-x-prefix) - Include schema extension keys in Field() without requiring '...
- [`--field-include-all-keys`](field-customization.md#field-include-all-keys) - Include all schema keys in Field() json_schema_extra.
- [`--field-type-collision-strategy`](field-customization.md#field-type-collision-strategy) - Rename type class instead of field when names collide (Pydan...
- [`--filter-literal-values`](typing-customization.md#filter-literal-values) - Keep only the values of a `const` or an `enum` that meet the...
- [`--force-optional`](model-customization.md#force-optional) - Force all fields to be Optional regardless of required statu...
- [`--formatters`](template-customization.md#formatters) - Specify code formatters to apply to generated output.
- [`--frozen-dataclasses`](model-customization.md#frozen-dataclasses) - Generate frozen dataclasses with optional keyword-only field...
- [`--generate-cli-command`](general-options.md#generate-cli-command) - Generate CLI command from pyproject.toml configuration.
- [`--generate-client`](target-generation-options.md#generate-client) - Generate an HTTPX2 client package for the models (experiment...
- [`--generate-prompt`](utility-options.md#generate-prompt) - Generate a prompt for consulting LLMs about CLI options
- [`--generate-pyproject-config`](general-options.md#generate-pyproject-config) - Generate pyproject.toml configuration from CLI arguments.
- [`--generate-schema-validators`](template-customization.md#generate-schema-validators) - Generate experimental Pydantic v2 model validators for JSON ...
- [`--generate-server`](target-generation-options.md#generate-server) - Generate a FastAPI server package for the models (experiment...
- [`--graphql-no-typename`](graphql-only-options.md#graphql-no-typename) - Exclude __typename field from generated GraphQL models.
- [`--help`](utility-options.md#help) - Show help message and exit
- [`--http-backend`](base-options.md#http-backend) - Select the HTTP client backend for remote schemas.
- [`--http-headers`](general-options.md#http-headers) - Fetch a schema from a URL with custom HTTP headers.
- [`--http-ignore-tls`](general-options.md#http-ignore-tls) - Disable TLS certificate verification for HTTPS requests.
- [`--http-local-ref-path`](general-options.md#http-local-ref-path) - Resolve HTTP references from local schema files.
- [`--http-query-parameters`](general-options.md#http-query-parameters) - Add query parameters to HTTP requests for remote schemas.
- [`--http-timeout`](general-options.md#http-timeout) - Set timeout for HTTP requests to remote hosts.
- [`--ignore-enum-constraints`](typing-customization.md#ignore-enum-constraints) - Ignore enum constraints and use base string type instead of ...
- [`--ignore-pyproject`](general-options.md#ignore-pyproject) - Ignore pyproject.toml configuration file.
- [`--ignore-ref-siblings-by-schema-version`](base-options.md#ignore-ref-siblings-by-schema-version) - Read a `$ref` as its target alone where the schema version i...
- [`--import-overrides`](typing-customization.md#import-overrides) - Override modules for generated imports by symbol name.
- [`--include-path-parameters`](openapi-only-options.md#include-path-parameters) - Include OpenAPI path parameters in generated parameter model...
- [`--infer-union-discriminators`](field-customization.md#infer-union-discriminators) - Write a oneOf or anyOf whose branches each pin a tag as a di...
- [`--infer-union-variant-names`](field-customization.md#infer-union-variant-names) - Name inline oneOf/anyOf branch models after the value of the...
- [`--input`](base-options.md#input) - Specify the input schema file path.
- [`--input-file-type`](base-options.md#input-file-type) - Specify the input file type for code generation.
- [`--input-model`](base-options.md#input-model) - Import a Python type or dict schema from a module or Python ...
- [`--input-model-ref-strategy`](base-options.md#input-model-ref-strategy) - Strategy for referenced types when using --input-model.
- [`--install-skill`](utility-options.md#install-skill) - Install the bundled Agent Skill (experimental)
- [`--intersect-allof-keywords`](typing-customization.md#intersect-allof-keywords) - Combine the keywords of every part of an `allOf`, a `$ref` w...
- [`--intersect-combined-schema-keywords`](typing-customization.md#intersect-combined-schema-keywords) - Combine the keywords beside an `anyOf` or `oneOf` with each ...
- [`--intersect-merged-allof-members`](typing-customization.md#intersect-merged-allof-members) - Read the allOf members that are merged into one schema keywo...
- [`--job`](utility-options.md#job) - Run a named generation job from pyproject.toml (experimental)
- [`--keep-allof-member-annotations`](typing-customization.md#keep-allof-member-annotations) - Keep what an allOf member that writes only annotations says ...
- [`--keep-bases-beside-generic-base-class`](model-customization.md#keep-bases-beside-generic-base-class) - Keep configured base classes beside the generated base class...
- [`--keep-bases-of-typed-dicts-listed-before-their-parents`](model-customization.md#keep-bases-of-typed-dicts-listed-before-their-parents) - Keep the generated bases of a TypedDict listed before its pa...
- [`--keep-constrained-map-roots-as-classes`](typing-customization.md#keep-constrained-map-roots-as-classes) - Keep the root model of a constrained object map a class unde...
- [`--keep-constrained-root-models-in-every-container`](model-customization.md#keep-constrained-root-models-in-every-container) - Keep constrained root models named in every container of a h...
- [`--keep-constraints-of-items-and-map-values`](field-customization.md#keep-constraints-of-items-and-map-values) - Keep the rules of array items and map values that a property...
- [`--keep-content-parameter-refs`](openapi-only-options.md#keep-content-parameter-refs) - Type a parameter whose content media schema is a `$ref` by t...
- [`--keep-defaults-of-inherited-required-fields`](model-customization.md#keep-defaults-of-inherited-required-fields) - Keep under `--use-default` the default of a property only an...
- [`--keep-discriminators-on-collapsed-root-models`](model-customization.md#keep-discriminators-on-collapsed-root-models) - Keep the discriminator of a discriminated union root model w...
- [`--keep-enum-literal-aliases`](model-customization.md#keep-enum-literal-aliases) - Keep a named enum written as a Literal type alias named unde...
- [`--keep-enum-member-values`](typing-customization.md#keep-enum-member-values) - Give an enum class a value base only when it keeps every mem...
- [`--keep-false-dataclass-arguments`](model-customization.md#keep-false-dataclass-arguments) - Write every dataclass decorator argument set to false.
- [`--keep-field-defaults-off-branch-roots`](model-customization.md#keep-field-defaults-off-branch-roots) - Leave a property's default off the root models extracted fro...
- [`--keep-first-character-of-path-keys`](openapi-only-options.md#keep-first-character-of-path-keys) - Strip only a leading slash from a paths key when naming its ...
- [`--keep-inherited-dataclass-config`](model-customization.md#keep-inherited-dataclass-config) - Keep the config items of the first base in a Pydantic datacl...
- [`--keep-model-order`](model-customization.md#keep-model-order) - Keep generated model order deterministic while respecting de...
- [`--keep-null-of-nullable-items`](model-customization.md#keep-null-of-nullable-items) - Write the null that `nullable: true` declares on an array it...
- [`--keep-reference-null-on-collapsed-root-models`](model-customization.md#keep-reference-null-on-collapsed-root-models) - Keep the null of a root model that admits null where `--coll...
- [`--keep-reference-null-on-merged-models`](model-customization.md#keep-reference-null-on-merged-models) - Keep the null a reference's schema admits when its model is ...
- [`--keep-root-model-bases-of-fieldless-children`](model-customization.md#keep-root-model-bases-of-fieldless-children) - Keep the root model of a model that inherits it and adds no ...
- [`--keep-self-referencing-array-items`](model-customization.md#keep-self-referencing-array-items) - Keep the items of an array whose items name the array itself...
- [`--keep-shared-members-on-collapsed-root-models`](model-customization.md#keep-shared-members-on-collapsed-root-models) - Keep each member of a root type that collapse inlined at sev...
- [`--keep-singular-words-in-item-names`](model-customization.md#keep-singular-words-in-item-names) - Keep the name of an item model whose name ends in a word wit...
- [`--keep-string-keywords-beside-formats`](field-customization.md#keep-string-keywords-beside-formats) - Keep the string keywords beside a format Pydantic writes as ...
- [`--keep-typed-input-model-root-python-types`](base-options.md#keep-typed-input-model-root-python-types) - Write a dataclass or TypedDict root with the Python types of...
- [`--keyword-only`](model-customization.md#keyword-only) - Generate dataclasses with keyword-only fields (Python 3.10+)...
- [`--list-deprecations`](utility-options.md#list-deprecations) - List registered deprecations and scheduled breaking changes
- [`--list-experimental`](utility-options.md#list-experimental) - List registered experimental features
- [`--locked`](general-options.md#locked) - Require an existing remote lock and validate each fetched re...
- [`--lockfile`](general-options.md#lockfile) - Select the remote reference integrity lock file (experimenta...
- [`--merge-config-of-generated-bases`](model-customization.md#merge-config-of-generated-bases) - Merge the config of the generated bases of a Pydantic class.
- [`--merge-message-trait-headers`](model-customization.md#merge-message-trait-headers) - Give an AsyncAPI message the headers of all its traits, merg...
- [`--merge-msgspec-str-like-union-members`](model-customization.md#merge-msgspec-str-like-union-members) - Write one str in place of the str-like members of a msgspec ...
- [`--merge-shared-variant-tags`](field-customization.md#merge-shared-variant-tags) - Give a variant that discriminated unions tag differently eve...
- [`--model-extra-keys`](model-customization.md#model-extra-keys) - Add model-level schema extensions to ConfigDict json_schema_...
- [`--model-extra-keys-without-x-prefix`](model-customization.md#model-extra-keys-without-x-prefix) - Strip x- prefix from model-level schema extensions and add t...
- [`--model-name-map`](model-customization.md#model-name-map) - Rename generated model classes from a JSON mapping.
- [`--module-split-mode`](general-options.md#module-split-mode) - Split generated models into separate files, one per model cl...
- [`--name-allof-union-members-after-branches`](field-customization.md#name-allof-union-members-after-branches) - Name the classes an allOf gives the branches of a oneOf or a...
- [`--name-converted-payloads-by-message`](model-customization.md#name-converted-payloads-by-message) - Name a converted payload that names no type of its own after...
- [`--naming-strategy`](model-customization.md#naming-strategy) - Choose how models are named and how duplicate model names ar...
- [`--no-alias`](field-customization.md#no-alias) - Disable Field alias generation for non-Python-safe property ...
- [`--no-color`](utility-options.md#no-color) - Disable colorized output
- [`--no-deserialize-default-values`](field-customization.md#no-deserialize-default-values) - Keep serialized schema defaults instead of deserializing sel...
- [`--no-formatters`](template-customization.md#no-formatters) - Select no formatter for the generated output.
- [`--no-treat-dot-as-module`](template-customization.md#no-treat-dot-as-module) - Keep dots in schema names as underscores for flat output.
- [`--no-use-closed-typed-dict`](typing-customization.md#no-use-closed-typed-dict) - Disable PEP 728 TypedDict closed/extra_items generation.
- [`--no-use-specialized-enum`](typing-customization.md#no-use-specialized-enum) - Disable specialized Enum classes for Python 3.11+ code gener...
- [`--no-use-standard-collections`](typing-customization.md#no-use-standard-collections) - Use typing.Dict/List instead of built-in dict/list for conta...
- [`--no-use-type-checking-imports`](template-customization.md#no-use-type-checking-imports) - Keep generated model imports available at runtime when using...
- [`--no-use-union-operator`](typing-customization.md#no-use-union-operator) - Use Union[X, Y] / Optional[X] instead of X | Y union operato...
- [`--omit-incomplete-model-defaults`](model-customization.md#omit-incomplete-model-defaults) - Write a property whose object default lacks required fields ...
- [`--omit-redundant-constraints`](field-customization.md#omit-redundant-constraints) - Do not write a constraint again beside a type that already e...
- [`--omit-redundant-reference-null`](model-customization.md#omit-redundant-reference-null) - Do not write None again at a reference to a model that holds...
- [`--open-enum-base-class-map`](model-customization.md#open-enum-base-class-map) - Open the Enum classes of open enums on your own base classes...
- [`--open-enums`](typing-customization.md#open-enums) - Accept the values an enum does not list.
- [`--openapi-as-definitions`](openapi-only-options.md#openapi-as-definitions) - Give OpenAPI paths bodies or ref components the models their...
- [`--openapi-include-info-version`](openapi-only-options.md#openapi-include-info-version) - Emit OpenAPI info.version as a generated constant.
- [`--openapi-include-paths`](openapi-only-options.md#openapi-include-paths) - Filter OpenAPI paths to include in model generation.
- [`--openapi-include-schemas`](openapi-only-options.md#openapi-include-schemas) - Filter OpenAPI component schemas to include in model generat...
- [`--openapi-scopes`](openapi-only-options.md#openapi-scopes) - Specify OpenAPI scopes to generate (schemas, paths, paramete...
- [`--order-bool-before-float-union-members`](model-customization.md#order-bool-before-float-union-members) - Write the bool members of a union before its first float mem...
- [`--order-constructor-fields-by`](model-customization.md#order-constructor-fields-by) - Order constructor fields by final names or by written defaul...
- [`--original-field-name-delimiter`](field-customization.md#original-field-name-delimiter) - Specify delimiter for original field names when using snake-...
- [`--output`](base-options.md#output) - Specify the destination path for generated Python code.
- [`--output-date-class`](typing-customization.md#output-date-class) - Specify date class type for date schema fields.
- [`--output-datetime-class`](typing-customization.md#output-datetime-class) - Specify datetime class type for date-time schema fields.
- [`--output-format`](utility-options.md#output-format) - Choose the command output format
- [`--output-format-json-schema`](utility-options.md#output-format-json-schema) - Output JSON Schema for structured command output or JSON configuration
- [`--output-model-type`](model-customization.md#output-model-type) - Select the output model type (Pydantic v2, Pydantic v2 datac...
- [`--overwrite-skill`](utility-options.md#overwrite-skill) - Replace an existing Agent Skill installation
- [`--parent-scoped-naming`](model-customization.md#parent-scoped-naming) - Namespace models by their parent scope to avoid naming confl...
- [`--pin-aliases-with-alias-generator`](model-customization.md#pin-aliases-with-alias-generator) - Decide a field's alias by the alias generator its model appl...
- [`--preset`](base-options.md#preset) - Apply an immutable built-in option preset.
- [`--profile`](utility-options.md#profile) - Use a named profile from pyproject.toml
- [`--read-allof-parents-as-their-models`](typing-customization.md#read-allof-parents-as-their-models) - Read each allOf parent as its model holds it.
- [`--read-allof-parents-in-mro-order`](typing-customization.md#read-allof-parents-in-mro-order) - Read the allOf parents of every inherited schema in the orde...
- [`--read-allof-sites-by-their-schema`](typing-customization.md#read-allof-sites-by-their-schema) - Read an allOf by its schema, not by its position (experiment...
- [`--read-const-at-roots`](typing-customization.md#read-const-at-roots) - Read the `const` of a schema that has no `type` and sits whe...
- [`--read-const-beside-enum`](typing-customization.md#read-const-beside-enum) - Read a `const` beside an `enum` as JSON Schema does.
- [`--read-dynamic-anchors-in-document-order`](base-options.md#read-dynamic-anchors-in-document-order) - Resolve a `$dynamicRef` to the first `$dynamicAnchor` of its...
- [`--read-escaped-ref-pointers`](base-options.md#read-escaped-ref-pointers) - Read the escapes of a `$ref` JSON pointer as the characters ...
- [`--read-format-as-annotation`](typing-customization.md#read-format-as-annotation) - Read the format of a schema as an annotation, as JSON Schema...
- [`--read-ids-with-empty-fragment`](base-options.md#read-ids-with-empty-fragment) - Read an `$id` that ends with an empty fragment as the docume...
- [`--read-implied-options-from-merged-values`](general-options.md#read-implied-options-from-merged-values) - Read the options that another option turns on from the argum...
- [`--read-inherited-property-schemas-in-mro-order`](typing-customization.md#read-inherited-property-schemas-in-mro-order) - Give a required inherited property the schema its allOf pare...
- [`--read-input-model-dataclass-fields-by-alias`](base-options.md#read-input-model-dataclass-fields-by-alias) - Read the fields of a Pydantic dataclass by their aliases wit...
- [`--read-input-models-by-identity`](base-options.md#read-input-models-by-identity) - Tell the classes --input-model reaches apart by the class, n...
- [`--read-kubernetes-extensions`](typing-customization.md#read-kubernetes-extensions) - Read the Kubernetes schema extensions as the keywords they s...
- [`--read-length-keywords-by-type`](field-customization.md#read-length-keywords-by-type) - Read the string and the array keywords for their own kind on...
- [`--read-mapping-keys-by-schema-tag-type`](field-customization.md#read-mapping-keys-by-schema-tag-type) - Read discriminator mapping keys as values of the tag type th...
- [`--read-msgspec-union-bounds-exactly`](field-customization.md#read-msgspec-union-bounds-exactly) - Decide the bounds of the int member of a msgspec union on th...
- [`--read-nullable-beside-type-list`](model-customization.md#read-nullable-beside-type-list) - Write the null that `nullable: true` declares beside a `type...
- [`--read-object-keywords-by-type`](field-customization.md#read-object-keywords-by-type) - Read the keywords that constrain objects only beside an `any...
- [`--read-one-member-combinators-as-their-member`](base-options.md#read-one-member-combinators-as-their-member) - Read an allOf, anyOf or oneOf of one schema as that schema w...
- [`--read-only-write-only-model-type`](openapi-only-options.md#read-only-write-only-model-type) - Generate separate request and response models for readOnly/w...
- [`--read-ref-siblings-in-closed-allof-members`](base-options.md#read-ref-siblings-in-closed-allof-members) - Read every keyword beside a `$ref` that a closed allOf membe...
- [`--read-refs-in-their-resources`](base-options.md#read-refs-in-their-resources) - Read each `$ref` in the schema resource that encloses it, an...
- [`--read-schema-version-per-document`](base-options.md#read-schema-version-per-document) - Read each document by the schema version it declares.
- [`--read-set-item-fields-in-class-order`](typing-customization.md#read-set-item-fields-in-class-order) - Read the fields a set item inherits in its class's order, so...
- [`--read-single-allof-refs-in-their-documents`](base-options.md#read-single-allof-refs-in-their-documents) - Read the target of an allOf of one `$ref` in the document th...
- [`--read-unevaluated-properties`](typing-customization.md#read-unevaluated-properties) - Read a schema-valued `unevaluatedProperties` as `additionalP...
- [`--read-uuid6-uuid7-uuid8-formats`](typing-customization.md#read-uuid6-uuid7-uuid8-formats) - Read the string formats uuid6, uuid7 and uuid8 as the UUID v...
- [`--read-yaml-1-1-numbers-as-text`](base-options.md#read-yaml-1-1-numbers-as-text) - Read the unquoted YAML values that only YAML 1.1 reads as nu...
- [`--recommend-options`](general-options.md#recommend-options) - Recommend options for the input schema on top of the latest ...
- [`--remove-special-field-name-prefix`](field-customization.md#remove-special-field-name-prefix) - Remove the special prefix from field names.
- [`--remove-unused-models-beside-type-overrides`](model-customization.md#remove-unused-models-beside-type-overrides) - Remove the unused models from a module that a model-level `-...
- [`--rename-fields-hiding-types-from-type-checkers`](field-customization.md#rename-fields-hiding-types-from-type-checkers) - Tell a field named like its type from that type for type che...
- [`--rename-redeclared-fields-hiding-types`](field-customization.md#rename-redeclared-fields-hiding-types) - Give a field that a subclass redeclares the name its base's ...
- [`--rename-submodules-hidden-by-classes`](template-customization.md#rename-submodules-hidden-by-classes) - Rename a submodule named like a class of its package.
- [`--reuse-every-reached-input-model-type`](base-options.md#reuse-every-reached-input-model-type) - Reach the types to reuse through every model kind and write ...
- [`--reuse-model`](model-customization.md#reuse-model) - Reuse identical model definitions instead of generating dupl...
- [`--reuse-scope`](model-customization.md#reuse-scope) - Scope for model reuse detection (root or tree).
- [`--schema-validator-base-class-name`](template-customization.md#schema-validator-base-class-name) - Set the generated shared Pydantic v2 schema runtime validato...
- [`--schema-validator-check-instances`](template-customization.md#schema-validator-check-instances) - Check a model instance by the schema rules of the model that...
- [`--schema-validator-type`](template-customization.md#schema-validator-type) - Select the schema-derived runtime validator backend.
- [`--schema-version`](base-options.md#schema-version) - Schema version to use for parsing.
- [`--schema-version-mode`](base-options.md#schema-version-mode) - Schema version validation mode.
- [`--search-options`](utility-options.md#search-options) - Look up options by flag, config field or words (experimental)
- [`--serialization-aliases`](field-customization.md#serialization-aliases) - Apply custom Pydantic v2 serialization aliases via inline JS...
- [`--server-body-mode`](target-generation-options.md#server-body-mode) - Choose how service methods receive request bodies (experimen...
- [`--server-body-modes`](target-generation-options.md#server-body-modes) - Set the body mode of single operations (experimental).
- [`--server-dependency-arguments`](target-generation-options.md#server-dependency-arguments) - Pass resolved FastAPI dependencies to service methods (exper...
- [`--server-handler-mode`](target-generation-options.md#server-handler-mode) - Declare the service methods as plain or coroutine functions ...
- [`--server-handler-modes`](target-generation-options.md#server-handler-modes) - Set the handler mode of single operations (experimental).
- [`--server-include-request`](target-generation-options.md#server-include-request) - Pass the Starlette Request to every service method (experime...
- [`--server-layout`](target-generation-options.md#server-layout) - Choose how the server package lays out its routes (experimen...
- [`--server-model-package`](target-generation-options.md#server-model-package) - Name the import path of the models the server package import...
- [`--server-operation-names`](target-generation-options.md#server-operation-names) - Name the service methods of single operations (experimental)...
- [`--server-output`](target-generation-options.md#server-output) - Write the server package to this directory (experimental).
- [`--server-package`](target-generation-options.md#server-package) - Name the import path of the server package (experimental).
- [`--server-parameter-names`](target-generation-options.md#server-parameter-names) - Name the method arguments of single operations (experimental...
- [`--server-primary-responses`](target-generation-options.md#server-primary-responses) - Choose the response a bare return value of an operation take...
- [`--server-router-names`](target-generation-options.md#server-router-names) - Name router groups (experimental).
- [`--set-default-enum-member`](field-customization.md#set-default-enum-member) - Use the legacy flag for deserializing enum defaults.
- [`--shared-module-name`](general-options.md#shared-module-name) - Customize the name of the shared module for deduplicated mod...
- [`--singularize-last-word-of-item-names`](model-customization.md#singularize-last-word-of-item-names) - Name the item model of an array by singularizing only the la...
- [`--skill-scope`](utility-options.md#skill-scope) - Choose an Agent Skill installation scope
- [`--skip-path-extension-keys`](openapi-only-options.md#skip-path-extension-keys) - Skip the `x-` keys of `paths` in the `paths` scope, as the `...
- [`--skip-root-model`](model-customization.md#skip-root-model) - Skip generation of root model when schema contains nested de...
- [`--snake-case-field`](field-customization.md#snake-case-field) - Convert field names to snake_case format.
- [`--special-field-name-prefix`](field-customization.md#special-field-name-prefix) - Prefix to add to special field names (like reserved keywords...
- [`--strict-dotted-module-names`](template-customization.md#strict-dotted-module-names) - Require canonical Python identifiers when inferring dotted m...
- [`--strict-nullable`](model-customization.md#strict-nullable) - Treat default field as a non-nullable field.
- [`--strict-refs`](general-options.md#strict-refs) - Treat unresolved local `$ref` JSON pointers as errors.
- [`--strict-types`](typing-customization.md#strict-types) - Enable strict type validation for str, bytes, int, float, bo...
- [`--strip-default-none`](model-customization.md#strip-default-none) - Remove fields with None as default value from generated mode...
- [`--tag-msgspec-by-payload-name`](model-customization.md#tag-msgspec-by-payload-name) - Tag the structs of a msgspec discriminated union with the pr...
- [`--tag-variants-by-listed-schema`](field-customization.md#tag-variants-by-listed-schema) - Tag a variant of a discriminated union also by the schema th...
- [`--target-pydantic-version`](model-customization.md#target-pydantic-version) - Target Pydantic version for generated code compatibility.
- [`--target-python-version`](model-customization.md#target-python-version) - Target Python version for generated code syntax and imports.
- [`--treat-dot-as-module`](template-customization.md#treat-dot-as-module) - Treat dots in schema names as module separators.
- [`--type-mappings`](typing-customization.md#type-mappings) - Override default type mappings for schema formats.
- [`--type-overrides`](typing-customization.md#type-overrides) - Replace schema model types with custom Python types via JSON...
- [`--type-overrides-replace-whole-type`](typing-customization.md#type-overrides-replace-whole-type) - Make every `--type-overrides` value of a field replace the f...
- [`--union-mode`](model-customization.md#union-mode) - Union mode for combining anyOf/oneOf schemas (smart or left_...
- [`--untrusted-input`](general-options.md#untrusted-input) - Treat the input as a schema from an untrusted source.
- [`--untyped-value-type`](typing-customization.md#untyped-value-type) - Write each value the schema leaves untyped as one type inste...
- [`--update-lock`](general-options.md#update-lock) - Create or atomically update the selected remote lock after g...
- [`--url`](base-options.md#url) - Fetch a schema from a URL with custom HTTP headers.
- [`--use-annotated`](typing-customization.md#use-annotated) - Use typing.Annotated for Field() with constraints.
- [`--use-attribute-docstrings`](field-customization.md#use-attribute-docstrings) - Generate field descriptions as attribute docstrings instead ...
- [`--use-bounds-for-float-const`](field-customization.md#use-bounds-for-float-const) - Type a finite float `const` as a float whose minimum and max...
- [`--use-bytes-for-content-media-type`](typing-customization.md#use-bytes-for-content-media-type) - Type an OpenAPI string with a `contentMediaType` and no `con...
- [`--use-closed-typed-dict`](typing-customization.md#use-closed-typed-dict) - Generate TypedDict with PEP 728 closed/extra_items (default:...
- [`--use-decimal-for-multiple-of`](typing-customization.md#use-decimal-for-multiple-of) - Generate Decimal types for fields with multipleOf constraint...
- [`--use-decimal-in-field-forms`](typing-customization.md#use-decimal-in-field-forms) - Write `Decimal` for a number with `multipleOf` in the field ...
- [`--use-default`](model-customization.md#use-default) - Use default values from schema in generated models.
- [`--use-default-factory-for-optional-nested-models`](model-customization.md#use-default-factory-for-optional-nested-models) - Generate default_factory for optional nested model fields.
- [`--use-default-kwarg`](model-customization.md#use-default-kwarg) - Use default= keyword argument instead of positional argument...
- [`--use-double-quotes`](template-customization.md#use-double-quotes) - Use double quotes for string literals in generated code.
- [`--use-duplicate-name-suffix-for-every-collision`](model-customization.md#use-duplicate-name-suffix-for-every-collision) - Give the `--duplicate-name-suffix` suffix to every model ren...
- [`--use-encoded-str-for-constrained-base64`](typing-customization.md#use-encoded-str-for-constrained-base64) - Check the constraints of a `format: byte` string on its base...
- [`--use-enum-field-as-literal-in-operations`](openapi-only-options.md#use-enum-field-as-literal-in-operations) - Write an operation body or response enum as a Literal root m...
- [`--use-enum-values-in-discriminator`](field-customization.md#use-enum-values-in-discriminator) - Use enum values in discriminator mappings for union types.
- [`--use-exact-imports`](template-customization.md#use-exact-imports) - Import exact types instead of modules.
- [`--use-field-description`](field-customization.md#use-field-description) - Include schema descriptions as Field docstrings.
- [`--use-field-description-example`](field-customization.md#use-field-description-example) - Add field examples to docstrings.
- [`--use-frozen-field`](model-customization.md#use-frozen-field) - Generate frozen (immutable) field definitions for readOnly p...
- [`--use-generic-base-class`](model-customization.md#use-generic-base-class) - Generate a shared base class with model configuration to avo...
- [`--use-generic-container-types`](typing-customization.md#use-generic-container-types) - Use generic container types (Sequence, Mapping) for type hin...
- [`--use-inline-field-description`](field-customization.md#use-inline-field-description) - Add field descriptions as inline comments.
- [`--use-mapped-variants-beside-subtypes`](field-customization.md#use-mapped-variants-beside-subtypes) - Add the schemas a discriminator mapping names beside the all...
- [`--use-missing-sentinel`](model-customization.md#use-missing-sentinel) - Use Pydantic's MISSING sentinel for unset optional BaseModel...
- [`--use-msgspec-forbid-unknown-fields`](model-customization.md#use-msgspec-forbid-unknown-fields) - Reject the unknown fields of a msgspec Struct whose schema a...
- [`--use-msgspec-meta-for-map-keys`](model-customization.md#use-msgspec-meta-for-map-keys) - Check the keys of a msgspec map whose keys propertyNames or ...
- [`--use-msgspec-nullable-enum-alias`](model-customization.md#use-msgspec-nullable-enum-alias) - Write a msgspec.Struct enum that lists null as an Enum and a...
- [`--use-msgspec-tagged-unions`](model-customization.md#use-msgspec-tagged-unions) - Write a msgspec.Struct discriminated union as tagged structs...
- [`--use-non-positive-negative-number-constrained-types`](typing-customization.md#use-non-positive-negative-number-constrained-types) - Use NonPositive/NonNegative types for number constraints.
- [`--use-object-type`](typing-customization.md#use-object-type) - Use object instead of Any for unspecified object and array v...
- [`--use-one-literal-as-default`](model-customization.md#use-one-literal-as-default) - Use single literal value as default when enum has only one o...
- [`--use-one-model-per-ref-site`](field-customization.md#use-one-model-per-ref-site) - Give an object `$ref` with sibling keywords one model per pl...
- [`--use-operation-id-as-name`](openapi-only-options.md#use-operation-id-as-name) - Use OpenAPI operationId as the generated function/class name...
- [`--use-pendulum`](typing-customization.md#use-pendulum) - Use pendulum types for date, time, and duration fields.
- [`--use-plain-alias-for-recursive-models`](typing-customization.md#use-plain-alias-for-recursive-models) - Write the type alias of a model that names itself as a plain...
- [`--use-root-model-any-for-custom-type-path`](model-customization.md#use-root-model-any-for-custom-type-path) - Write a customTypePath or x-python-import root as RootModel[...
- [`--use-root-model-sequence-interface`](model-customization.md#use-root-model-sequence-interface) - Make non-null sequence-like Pydantic v2 RootModel classes im...
- [`--use-root-model-type-alias`](typing-customization.md#use-root-model-type-alias) - Generate RootModel as type alias format for better mypy supp...
- [`--use-root-types-for-mixed-union-map-keys`](field-customization.md#use-root-types-for-mixed-union-map-keys) - Type the RootModel members of a union map key with a non-Roo...
- [`--use-schema-description`](field-customization.md#use-schema-description) - Use schema description as class docstring.
- [`--use-serialization-alias`](field-customization.md#use-serialization-alias) - Use serialization_alias instead of alias for field aliasing ...
- [`--use-serialize-as-any`](model-customization.md#use-serialize-as-any) - Wrap fields with subtypes in Pydantic's SerializeAsAny.
- [`--use-serialize-as-any-for-every-subclass`](model-customization.md#use-serialize-as-any-for-every-subclass) - Wrap a field in SerializeAsAny when any subclass of its mode...
- [`--use-single-dict-for-object-maps`](typing-customization.md#use-single-dict-for-object-maps) - Type an object map as one dict instead of a union of dicts.
- [`--use-single-line-docstring`](field-customization.md#use-single-line-docstring) - Emit short docstrings on a single line.
- [`--use-single-value-enum-as-const`](typing-customization.md#use-single-value-enum-as-const) - Treat `enum` with a single value as `const` with that value.
- [`--use-site-models-for-constrained-refs`](field-customization.md#use-site-models-for-constrained-refs) - Give an allOf of `$ref` members whose other parts add assert...
- [`--use-specialized-enum`](typing-customization.md#use-specialized-enum) - Generate StrEnum/IntEnum for string/integer enums (Python 3....
- [`--use-standard-collections`](typing-customization.md#use-standard-collections) - Use built-in dict/list instead of typing.Dict/List.
- [`--use-standard-primitive-types`](typing-customization.md#use-standard-primitive-types) - Use Python standard library types for string formats instead...
- [`--use-status-code-in-response-name`](openapi-only-options.md#use-status-code-in-response-name) - Include HTTP status code in response model names.
- [`--use-str-for-formats-msgspec-cannot-decode`](typing-customization.md#use-str-for-formats-msgspec-cannot-decode) - Write str for the formats msgspec cannot decode under `--use...
- [`--use-strict-str-for-base64`](typing-customization.md#use-strict-str-for-base64) - Make a `format: byte` string strict under `--strict-types st...
- [`--use-subclass-enum`](model-customization.md#use-subclass-enum) - Generate typed Enum subclasses for enums with specific field...
- [`--use-tag-as-union-variant-name`](field-customization.md#use-tag-as-union-variant-name) - Name inline oneOf/anyOf branch models after their tag: what ...
- [`--use-title-as-name`](field-customization.md#use-title-as-name) - Use schema title as the generated class name.
- [`--use-total-false-for-typed-dict`](typing-customization.md#use-total-false-for-typed-dict) - Generate TypedDict declarations with `total=False`.
- [`--use-tuple-for-closed-arrays`](typing-customization.md#use-tuple-for-closed-arrays) - Generate tuple types for positional arrays that no other ite...
- [`--use-tuple-for-fixed-items`](typing-customization.md#use-tuple-for-fixed-items) - Generate tuple types for arrays with items array syntax.
- [`--use-tuple-for-fixed-length-arrays`](typing-customization.md#use-tuple-for-fixed-length-arrays) - Generate tuple types for homogeneous fixed-length arrays.
- [`--use-type-alias`](typing-customization.md#use-type-alias) - Use TypeAlias instead of root models for type definitions (e...
- [`--use-type-alias-type`](typing-customization.md#use-type-alias-type) - Use runtime TypeAliasType objects for aliases before Python ...
- [`--use-type-checking-imports`](template-customization.md#use-type-checking-imports) - Allow Ruff to move typing-only imports into TYPE_CHECKING bl...
- [`--use-typed-map-values-beside-other-types`](typing-customization.md#use-typed-map-values-beside-other-types) - Type the map values of type arrays that list object beside o...
- [`--use-typed-nullable-map-values`](typing-customization.md#use-typed-nullable-map-values) - Type the values of nullable maps as their schemas say instea...
- [`--use-union-operator`](typing-customization.md#use-union-operator) - Use | operator for Union types (PEP 604).
- [`--use-unique-items-as-set`](typing-customization.md#use-unique-items-as-set) - Generate set types for arrays with uniqueItems constraint.
- [`--use-unique-items-as-set-by-value`](typing-customization.md#use-unique-items-as-set-by-value) - Write a uniqueItems set only where its final items hash by v...
- [`--use-unmapped-variant-tag-values`](field-customization.md#use-unmapped-variant-tag-values) - Give a mapped variant the unmapped values of its tag propert...
- [`--use-validate-default-for-root-model-type-aliases`](typing-customization.md#use-validate-default-for-root-model-type-aliases) - Validate the default of a field that names a root model writ...
- [`--use-written-types-in-extra-items`](typing-customization.md#use-written-types-in-extra-items) - Write the type itself where the `extra_items` of a TypedDict...
- [`--use-x-python-import-for-every-ref`](typing-customization.md#use-x-python-import-for-every-ref) - Type every reference to a schema with `x-python-import` by t...
- [`--use-x-python-type-as-written`](typing-customization.md#use-x-python-type-as-written) - Write a field's `x-python-type` as given: unions of every sp...
- [`--use-x-python-type-for-every-object`](typing-customization.md#use-x-python-type-for-every-object) - Type an object by its x-python-type wherever the object is b...
- [`--validation`](openapi-only-options.md#validation) - Enable validation constraints (deprecated, use --field-const...
- [`--validators`](template-customization.md#validators) - Add custom field validators to generated Pydantic v2 models.
- [`--version`](utility-options.md#version) - Show program version and exit
- [`--watch`](general-options.md#watch) - Watch input file(s) for changes and regenerate output automa...
- [`--watch-delay`](general-options.md#watch-delay) - Set debounce delay in seconds for watch mode.
- [`--wrap-string-literal`](template-customization.md#wrap-string-literal) - Wrap long string literals across multiple lines.
- [`--write-pyproject-config`](general-options.md#write-pyproject-config) - Write the recommended or generated table into pyproject.toml...
