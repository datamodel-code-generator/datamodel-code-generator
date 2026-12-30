# 🖥️ CLI Reference

This documentation is auto-generated from test cases.

🔍 **[Quick Reference](quick-reference.md)** - All options on one page for Ctrl+F search

## 📂 Categories

| Category | Options | Description |
|----------|---------|-------------|
| 📁 [Base Options](base-options.md) | 27 | Input/output configuration |
| 🔧 [Typing Customization](typing-customization.md) | 74 | Type annotation and import behavior |
| 🏷️ [Field Customization](field-customization.md) | 50 | Field naming and docstring behavior |
| 🏗️ [Model Customization](model-customization.md) | 86 | Model generation behavior |
| 🎨 [Template Customization](template-customization.md) | 31 | Output formatting and custom rendering |
| 📘 [OpenAPI-only Options](openapi-only-options.md) | 16 | OpenAPI-specific features |
| 📋 [GraphQL-only Options](graphql-only-options.md) | 1 |  |
| ⚙️ [General Options](general-options.md) | 28 | Utilities and meta options |
| 🚀 [Target Generation Options](target-generation-options.md) | 29 | Server and client generation with the models (experimental) |
| 📝 [Utility Options](utility-options.md) | 16 | Help, version, debug options |

## 🎯 Focused Topics

Use these pages when you know the workflow area but not the exact option name.

| Topic | Options | Groups |
|-------|---------|--------|
| [Model Customization](topics/model-customization.md) | 43 | Model Naming, Model Reuse, Model Shape, Root Model |
| [Template Customization](topics/template-customization.md) | 23 | Custom Templates, Generated Output, Imports, Output Formatting |
| [Typing Customization](topics/typing-customization.md) | 46 | Imports, Collection Types, Type Alias, Type Mapping, Type Syntax |
| [OpenAPI](topics/openapi.md) | 15 | OpenAPI Naming, OpenAPI Paths, OpenAPI Scopes, Read Only Write Only |

## 🔗 Option Relationships

These links are generated from CLI option metadata and summarize options that imply, require, or conflict with other options.

| Source | Kind | Condition | Target | Note |
|--------|------|-----------|--------|------|
| [`--intersect-combined-schema-keywords`](typing-customization.md#intersect-combined-schema-keywords) | Implies | Always | [`--intersect-allof-keywords`](typing-customization.md#intersect-allof-keywords) enabled | - |
| [`--keep-constrained-map-roots-as-classes`](typing-customization.md#keep-constrained-map-roots-as-classes) | Requires | Always | [`--use-root-model-type-alias`](typing-customization.md#use-root-model-type-alias) enabled | `--keep-constrained-map-roots-as-classes` acts only with `--use-root-model-type-alias`. |
| [`--open-enums`](typing-customization.md#open-enums) | Requires | `--open-enums` = `responses` | [`--input-file-type`](base-options.md#input-file-type) = `openapi` | `--open-enums responses` reads the operations of an OpenAPI document, so it requires an OpenAPI input, given by `--input-file-type openapi` or detected. |
| [`--read-allof-sites-by-their-schema`](typing-customization.md#read-allof-sites-by-their-schema) | Implies | Always | [`--keep-allof-member-annotations`](typing-customization.md#keep-allof-member-annotations) enabled | - |
| [`--read-allof-sites-by-their-schema`](typing-customization.md#read-allof-sites-by-their-schema) | Implies | Always | [`--intersect-allof-keywords`](typing-customization.md#intersect-allof-keywords) enabled | - |
| [`--read-allof-sites-by-their-schema`](typing-customization.md#read-allof-sites-by-their-schema) | Implies | Always | [`--use-site-models-for-constrained-refs`](field-customization.md#use-site-models-for-constrained-refs) enabled | - |
| [`--read-allof-sites-by-their-schema`](typing-customization.md#read-allof-sites-by-their-schema) | Implies | Always | [`--distribute-allof-over-unions`](typing-customization.md#distribute-allof-over-unions) enabled | - |
| [`--read-allof-sites-by-their-schema`](typing-customization.md#read-allof-sites-by-their-schema) | Implies | Always | [`--intersect-merged-allof-members`](typing-customization.md#intersect-merged-allof-members) enabled | - |
| [`--read-allof-sites-by-their-schema`](typing-customization.md#read-allof-sites-by-their-schema) | Implies | Always | [`--read-allof-parents-as-their-models`](typing-customization.md#read-allof-parents-as-their-models) enabled | - |
| [`--read-allof-sites-by-their-schema`](typing-customization.md#read-allof-sites-by-their-schema) | Implies | Always | [`--read-one-member-combinators-as-their-member`](base-options.md#read-one-member-combinators-as-their-member) enabled | - |
| [`--use-annotated`](typing-customization.md#use-annotated) | Implies | Always | [`--field-constraints`](field-customization.md#field-constraints) enabled | - |
| [`--use-specialized-enum`](typing-customization.md#use-specialized-enum) | Requires | Always | [`--target-python-version`](model-customization.md#target-python-version) = `3.11+` | `--use-specialized-enum` requires `--target-python-version` 3.11 or higher. |
| [`--use-type-alias-type`](typing-customization.md#use-type-alias-type) | Implies | Always | [`--use-type-alias`](typing-customization.md#use-type-alias) enabled | - |
| [`--use-validate-default-for-root-model-type-aliases`](typing-customization.md#use-validate-default-for-root-model-type-aliases) | Requires | Always | [`--use-root-model-type-alias`](typing-customization.md#use-root-model-type-alias) enabled | `--use-validate-default-for-root-model-type-aliases` acts only with `--use-root-model-type-alias`. |
| [`--original-field-name-delimiter`](field-customization.md#original-field-name-delimiter) | Requires | Always | [`--snake-case-field`](field-customization.md#snake-case-field) enabled | `--original-field-name-delimiter` can not be used without `--snake-case-field`. |
| [`--rename-fields-hiding-types-from-type-checkers`](field-customization.md#rename-fields-hiding-types-from-type-checkers) | Implies | Always | [`--rename-redeclared-fields-hiding-types`](field-customization.md#rename-redeclared-fields-hiding-types) enabled | - |
| [`--use-serialization-alias`](field-customization.md#use-serialization-alias) | Conflicts | Always | [`--schema-validator-check-instances`](template-customization.md#schema-validator-check-instances) | `--use-serialization-alias` can not be used with `--schema-validator-check-instances`. |
| [`--allow-extra-fields`](model-customization.md#allow-extra-fields) | Implies | Always | [`--extra-fields`](field-customization.md#extra-fields) = `allow` | - |
| [`--collapse-root-models-name-strategy`](model-customization.md#collapse-root-models-name-strategy) | Requires | Always | [`--collapse-root-models`](model-customization.md#collapse-root-models) enabled | `--collapse-root-models-name-strategy` requires `--collapse-root-models`. |
| [`--keyword-only`](model-customization.md#keyword-only) | Requires | Always | [`--target-python-version`](model-customization.md#target-python-version) = `3.10+` | `--keyword-only` requires `--target-python-version` 3.10 or higher for dataclasses. |
| [`--open-enum-base-class-map`](model-customization.md#open-enum-base-class-map) | Requires | Always | [`--open-enums`](typing-customization.md#open-enums) | `--open-enum-base-class-map` requires `--open-enums extensible`, `--open-enums responses` or `--open-enums all`. |
| [`--output-model-type`](model-customization.md#output-model-type) | Implies | `--output-model-type` = `msgspec.Struct` | [`--use-annotated`](typing-customization.md#use-annotated) enabled | - |
| [`--parent-scoped-naming`](model-customization.md#parent-scoped-naming) | Implies | Always | [`--naming-strategy`](model-customization.md#naming-strategy) = `parent-prefixed` | - |
| [`--reuse-scope`](model-customization.md#reuse-scope) | Requires | `--reuse-scope` = `tree` | [`--reuse-model`](model-customization.md#reuse-model) enabled | `--reuse-scope=tree` has no effect without `--reuse-model`. |
| [`--union-mode`](model-customization.md#union-mode) | Requires | Always | [`--output-model-type`](model-customization.md#output-model-type) = `pydantic_v2.BaseModel` | `--union-mode` is only supported for `--output-model-type pydantic_v2.BaseModel`. |
| [`--use-generic-base-class`](model-customization.md#use-generic-base-class) | Requires | Always | [`--output-model-type`](model-customization.md#output-model-type) = `pydantic_v2.BaseModel or msgspec.Struct` | `--use-generic-base-class` writes the run's model configuration (`--extra-fields`, `--allow-population-by-field-name`, ...) on a shared base class only for `pydantic_v2.BaseModel` and `msgspec.Struct`; `pydantic_v2.dataclass` leaves it out of every class and warns. |
| [`--use-missing-sentinel`](model-customization.md#use-missing-sentinel) | Implies | Always | [`--target-pydantic-version`](model-customization.md#target-pydantic-version) = `2.12` | - |
| [`--use-missing-sentinel`](model-customization.md#use-missing-sentinel) | Requires | Always | [`--output-model-type`](model-customization.md#output-model-type) | `--use-missing-sentinel` is only supported for `--output-model-type pydantic_v2.BaseModel` or `pydantic_v2.dataclass`. |
| [`--custom-file-header`](template-customization.md#custom-file-header) | Conflicts | Always | [`--custom-file-header-path`](template-customization.md#custom-file-header-path) | `--custom-file-header` can not be used with `--custom-file-header-path`. |
| [`--custom-file-header-path`](template-customization.md#custom-file-header-path) | Conflicts | Always | [`--custom-file-header`](template-customization.md#custom-file-header) | `--custom-file-header-path` can not be used with `--custom-file-header`. |
| [`--schema-validator-check-instances`](template-customization.md#schema-validator-check-instances) | Requires | Always | [`--generate-schema-validators`](template-customization.md#generate-schema-validators) enabled | `--schema-validator-check-instances` has no effect without `--generate-schema-validators` or `--schema-validator-type`. |
| [`--schema-validator-check-instances`](template-customization.md#schema-validator-check-instances) | Conflicts | Always | [`--use-serialization-alias`](field-customization.md#use-serialization-alias) | `--schema-validator-check-instances` can not be used with `--use-serialization-alias`: the rules then name the Python fields, not the members of the JSON. |
| [`--all-exports-collision-strategy`](general-options.md#all-exports-collision-strategy) | Requires | Always | [`--all-exports-scope`](general-options.md#all-exports-scope) = `recursive` | `--all-exports-collision-strategy` can only be used with `--all-exports-scope=recursive`. |
| [`--diff-against`](general-options.md#diff-against) | Requires | Always | [`--input`](base-options.md#input) | `--diff-against` requires --input with the current local schema path. |
| [`--diff-against`](general-options.md#diff-against) | Requires | Always | [`--output`](base-options.md#output) | `--diff-against` requires --output to select file or directory output layout. |
| [`--diff-against`](general-options.md#diff-against) | Conflicts | Always | [`--check`](general-options.md#check) | - |
| [`--diff-against`](general-options.md#diff-against) | Conflicts | Always | [`--watch`](general-options.md#watch) | - |
| [`--diff-against`](general-options.md#diff-against) | Conflicts | Always | [`--url`](base-options.md#url) | - |
| [`--diff-against`](general-options.md#diff-against) | Conflicts | Always | [`--input-model`](base-options.md#input-model) | - |
| [`--diff-against`](general-options.md#diff-against) | Conflicts | Always | [`--emit-model-metadata`](base-options.md#emit-model-metadata) | - |
| [`--diff-against`](general-options.md#diff-against) | Conflicts | Always | [`--fail-on-multi-module-stdout`](general-options.md#fail-on-multi-module-stdout) | - |
| [`--diff-against`](general-options.md#diff-against) | Conflicts | Always | `--job` | `--diff-against` compares one profile or input and cannot run named jobs. |
| [`--diff-against`](general-options.md#diff-against) | Conflicts | Always | `--all-jobs` | `--diff-against` compares one profile or input and cannot run named jobs. |
| [`--locked`](general-options.md#locked) | Conflicts | Always | [`--update-lock`](general-options.md#update-lock) | - |
| [`--untrusted-input`](general-options.md#untrusted-input) | Implies | Always | [`--allow-remote-refs`](general-options.md#allow-remote-refs) disabled | - |
| [`--update-lock`](general-options.md#update-lock) | Conflicts | Always | [`--locked`](general-options.md#locked) | - |
| [`--write-pyproject-config`](general-options.md#write-pyproject-config) | Conflicts | Always | [`--ignore-pyproject`](general-options.md#ignore-pyproject) | - |
| [`--client-asyncapi-perspective`](target-generation-options.md#client-asyncapi-perspective) | Requires | Always | [`--generate-client`](target-generation-options.md#generate-client) | `--client-asyncapi-perspective` requires `--generate-client httpx2`. |
| [`--client-body-arguments`](target-generation-options.md#client-body-arguments) | Requires | Always | [`--generate-client`](target-generation-options.md#generate-client) | `--client-body-arguments` requires `--generate-client httpx2`. |
| [`--client-deep-object-brackets`](target-generation-options.md#client-deep-object-brackets) | Requires | Always | [`--generate-client`](target-generation-options.md#generate-client) | `--client-deep-object-brackets` requires `--generate-client httpx2`. |
| [`--client-default-base-url`](target-generation-options.md#client-default-base-url) | Requires | Always | [`--generate-client`](target-generation-options.md#generate-client) | `--client-default-base-url` requires `--generate-client httpx2`. |
| [`--client-model-package`](target-generation-options.md#client-model-package) | Requires | Always | [`--generate-client`](target-generation-options.md#generate-client) | `--client-model-package` requires `--generate-client httpx2`. |
| [`--client-operations`](target-generation-options.md#client-operations) | Requires | Always | [`--generate-client`](target-generation-options.md#generate-client) | `--client-operations` requires `--generate-client httpx2`. |
| [`--client-output`](target-generation-options.md#client-output) | Requires | Always | [`--generate-client`](target-generation-options.md#generate-client) | `--client-output` requires `--generate-client httpx2`. |
| [`--client-package`](target-generation-options.md#client-package) | Requires | Always | [`--generate-client`](target-generation-options.md#generate-client) | `--client-package` requires `--generate-client httpx2`. |
| [`--client-protocols`](target-generation-options.md#client-protocols) | Requires | Always | [`--generate-client`](target-generation-options.md#generate-client) | `--client-protocols` requires `--generate-client httpx2`. |
| [`--client-resource-names`](target-generation-options.md#client-resource-names) | Requires | Always | [`--generate-client`](target-generation-options.md#generate-client) | `--client-resource-names` requires `--generate-client httpx2`. |
| [`--client-server-base-url`](target-generation-options.md#client-server-base-url) | Requires | Always | [`--generate-client`](target-generation-options.md#generate-client) | `--client-server-base-url` requires `--generate-client httpx2`. |
| [`--client-signature-style`](target-generation-options.md#client-signature-style) | Requires | Always | [`--generate-client`](target-generation-options.md#generate-client) | `--client-signature-style` requires `--generate-client httpx2`. |
| [`--client-tools`](target-generation-options.md#client-tools) | Requires | Always | [`--generate-client`](target-generation-options.md#generate-client) | `--client-tools` requires `--generate-client httpx2`. |
| [`--generate-client`](target-generation-options.md#generate-client) | Requires | Always | [`--client-output`](target-generation-options.md#client-output) | `--generate-client` requires `--client-output`. |
| [`--generate-client`](target-generation-options.md#generate-client) | Requires | Always | [`--client-package`](target-generation-options.md#client-package) | `--generate-client` requires `--client-package`. |
| [`--generate-client`](target-generation-options.md#generate-client) | Requires | Always | [`--client-model-package`](target-generation-options.md#client-model-package) | `--generate-client` requires `--client-model-package`. |
| [`--generate-client`](target-generation-options.md#generate-client) | Requires | Always | [`--input-file-type`](base-options.md#input-file-type) | `--generate-client` requires `--input-file-type openapi` or `--input-file-type asyncapi`. |
| [`--generate-client`](target-generation-options.md#generate-client) | Conflicts | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--generate-client` can not be used with `--generate-server`. |
| [`--generate-server`](target-generation-options.md#generate-server) | Requires | Always | [`--server-output`](target-generation-options.md#server-output) | `--generate-server` requires `--server-output`. |
| [`--generate-server`](target-generation-options.md#generate-server) | Requires | Always | [`--server-package`](target-generation-options.md#server-package) | `--generate-server` requires `--server-package`. |
| [`--generate-server`](target-generation-options.md#generate-server) | Requires | Always | [`--server-model-package`](target-generation-options.md#server-model-package) | `--generate-server` requires `--server-model-package`. |
| [`--generate-server`](target-generation-options.md#generate-server) | Requires | Always | [`--input-file-type`](base-options.md#input-file-type) = `openapi` | `--generate-server` requires `--input-file-type openapi`. |
| [`--generate-server`](target-generation-options.md#generate-server) | Conflicts | Always | [`--generate-client`](target-generation-options.md#generate-client) | `--generate-server` can not be used with `--generate-client`. |
| [`--server-body-mode`](target-generation-options.md#server-body-mode) | Requires | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--server-body-mode` requires `--generate-server fastapi`. |
| [`--server-body-modes`](target-generation-options.md#server-body-modes) | Requires | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--server-body-modes` requires `--generate-server fastapi`. |
| [`--server-dependency-arguments`](target-generation-options.md#server-dependency-arguments) | Requires | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--server-dependency-arguments` requires `--generate-server fastapi`. |
| [`--server-handler-mode`](target-generation-options.md#server-handler-mode) | Requires | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--server-handler-mode` requires `--generate-server fastapi`. |
| [`--server-handler-modes`](target-generation-options.md#server-handler-modes) | Requires | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--server-handler-modes` requires `--generate-server fastapi`. |
| [`--server-include-request`](target-generation-options.md#server-include-request) | Requires | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--server-include-request` requires `--generate-server fastapi`. |
| [`--server-layout`](target-generation-options.md#server-layout) | Requires | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--server-layout` requires `--generate-server fastapi`. |
| [`--server-model-package`](target-generation-options.md#server-model-package) | Requires | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--server-model-package` requires `--generate-server fastapi`. |
| [`--server-operation-names`](target-generation-options.md#server-operation-names) | Requires | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--server-operation-names` requires `--generate-server fastapi`. |
| [`--server-output`](target-generation-options.md#server-output) | Requires | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--server-output` requires `--generate-server fastapi`. |
| [`--server-package`](target-generation-options.md#server-package) | Requires | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--server-package` requires `--generate-server fastapi`. |
| [`--server-parameter-names`](target-generation-options.md#server-parameter-names) | Requires | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--server-parameter-names` requires `--generate-server fastapi`. |
| [`--server-primary-responses`](target-generation-options.md#server-primary-responses) | Requires | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--server-primary-responses` requires `--generate-server fastapi`. |
| [`--server-router-names`](target-generation-options.md#server-router-names) | Requires | Always | [`--generate-server`](target-generation-options.md#generate-server) | `--server-router-names` requires `--generate-server fastapi`. |

## All Options

**Jump to:** [A](#a) · [B](#b) · [C](#c) · [D](#d) · [E](#e) · [F](#f) · [G](#g) · [H](#h) · [I](#i) · [J](#j) · [K](#k) · [L](#l) · [M](#m) · [N](#n) · [O](#o) · [P](#p) · [R](#r) · [S](#s) · [T](#t) · [U](#u) · [V](#v) · [W](#w)


### A {#a}

- [`--additional-imports`](template-customization.md#additional-imports)
- [`--alias-classes-named-like-builtins`](model-customization.md#alias-classes-named-like-builtins)
- [`--alias-generator`](model-customization.md#alias-generator)
- [`--aliases`](field-customization.md#aliases)
- [`--all-exports-collision-strategy`](general-options.md#all-exports-collision-strategy)
- [`--all-exports-scope`](general-options.md#all-exports-scope)
- [`--all-jobs`](utility-options.md#all-jobs)
- [`--allof-class-hierarchy`](typing-customization.md#allof-class-hierarchy)
- [`--allof-merge-mode`](typing-customization.md#allof-merge-mode)
- [`--allow-extra-fields`](model-customization.md#allow-extra-fields)
- [`--allow-leading-underscore-class-name`](model-customization.md#allow-leading-underscore-class-name)
- [`--allow-population-by-field-name`](model-customization.md#allow-population-by-field-name)
- [`--allow-private-network`](general-options.md#allow-private-network)
- [`--allow-remote-refs`](general-options.md#allow-remote-refs)
- [`--apply-default-values-to-true-properties`](model-customization.md#apply-default-values-to-true-properties)
- [`--apply-field-options-to-every-field`](model-customization.md#apply-field-options-to-every-field)

### B {#b}

- [`--base-class`](model-customization.md#base-class)
- [`--base-class-map`](model-customization.md#base-class-map)

### C {#c}

- [`--capitalize-enum-members`](field-customization.md#capitalize-enum-members)
- [`--capitalize-numbered-enum-members`](field-customization.md#capitalize-numbered-enum-members)
- [`--check`](general-options.md#check)
- [`--check-pattern-maps-strictly`](template-customization.md#check-pattern-maps-strictly)
- [`--class-decorators`](template-customization.md#class-decorators)
- [`--class-name`](model-customization.md#class-name)
- [`--class-name-affix-scope`](model-customization.md#class-name-affix-scope)
- [`--class-name-prefix`](model-customization.md#class-name-prefix)
- [`--class-name-suffix`](model-customization.md#class-name-suffix)
- [`--client-asyncapi-perspective`](target-generation-options.md#client-asyncapi-perspective)
- [`--client-body-arguments`](target-generation-options.md#client-body-arguments)
- [`--client-deep-object-brackets`](target-generation-options.md#client-deep-object-brackets)
- [`--client-default-base-url`](target-generation-options.md#client-default-base-url)
- [`--client-model-package`](target-generation-options.md#client-model-package)
- [`--client-operations`](target-generation-options.md#client-operations)
- [`--client-output`](target-generation-options.md#client-output)
- [`--client-package`](target-generation-options.md#client-package)
- [`--client-protocols`](target-generation-options.md#client-protocols)
- [`--client-resource-names`](target-generation-options.md#client-resource-names)
- [`--client-server-base-url`](target-generation-options.md#client-server-base-url)
- [`--client-signature-style`](target-generation-options.md#client-signature-style)
- [`--client-tools`](target-generation-options.md#client-tools)
- [`--collapse-constrained-root-models-as-annotated`](model-customization.md#collapse-constrained-root-models-as-annotated)
- [`--collapse-reuse-models`](model-customization.md#collapse-reuse-models)
- [`--collapse-root-models`](model-customization.md#collapse-root-models)
- [`--collapse-root-models-name-strategy`](model-customization.md#collapse-root-models-name-strategy)
- [`--collapse-shared-parent-wrappers`](model-customization.md#collapse-shared-parent-wrappers)
- [`--custom-file-header`](template-customization.md#custom-file-header)
- [`--custom-file-header-mode`](template-customization.md#custom-file-header-mode)
- [`--custom-file-header-path`](template-customization.md#custom-file-header-path)
- [`--custom-formatters`](template-customization.md#custom-formatters)
- [`--custom-formatters-kwargs`](template-customization.md#custom-formatters-kwargs)
- [`--custom-template-dir`](template-customization.md#custom-template-dir)

### D {#d}

- [`--dataclass-arguments`](model-customization.md#dataclass-arguments)
- [`--debug`](utility-options.md#debug)
- [`--dedupe-numbered-request-response-variants`](openapi-only-options.md#dedupe-numbered-request-response-variants)
- [`--dedupe-request-response-variants`](openapi-only-options.md#dedupe-request-response-variants)
- [`--default-values`](field-customization.md#default-values)
- [`--deserialize-default-values`](field-customization.md#deserialize-default-values)
- [`--diff-against`](general-options.md#diff-against)
- [`--disable-appending-item-suffix`](template-customization.md#disable-appending-item-suffix)
- [`--disable-future-imports`](typing-customization.md#disable-future-imports)
- [`--disable-timestamp`](template-customization.md#disable-timestamp)
- [`--disable-warnings`](general-options.md#disable-warnings)
- [`--distribute-allof-over-object-branches`](typing-customization.md#distribute-allof-over-object-branches)
- [`--distribute-allof-over-unions`](typing-customization.md#distribute-allof-over-unions)
- [`--duplicate-name-suffix`](model-customization.md#duplicate-name-suffix)

### E {#e}

- [`--emit-model-metadata`](base-options.md#emit-model-metadata)
- [`--empty-enum-field-name`](field-customization.md#empty-enum-field-name)
- [`--enable-command-header`](template-customization.md#enable-command-header)
- [`--enable-faux-immutability`](model-customization.md#enable-faux-immutability)
- [`--enable-generated-header-marker`](template-customization.md#enable-generated-header-marker)
- [`--enable-version-header`](template-customization.md#enable-version-header)
- [`--encoding`](base-options.md#encoding)
- [`--enum-field-as-literal`](typing-customization.md#enum-field-as-literal)
- [`--enum-field-as-literal-map`](typing-customization.md#enum-field-as-literal-map)
- [`--external-ref-mapping`](base-options.md#external-ref-mapping)
- [`--extra-fields`](field-customization.md#extra-fields)
- [`--extra-template-data`](template-customization.md#extra-template-data)

### F {#f}

- [`--fail-on-multi-module-stdout`](general-options.md#fail-on-multi-module-stdout)
- [`--field-constraints`](field-customization.md#field-constraints)
- [`--field-extra-keys`](field-customization.md#field-extra-keys)
- [`--field-extra-keys-without-x-prefix`](field-customization.md#field-extra-keys-without-x-prefix)
- [`--field-include-all-keys`](field-customization.md#field-include-all-keys)
- [`--field-type-collision-strategy`](field-customization.md#field-type-collision-strategy)
- [`--filter-literal-values`](typing-customization.md#filter-literal-values)
- [`--force-optional`](model-customization.md#force-optional)
- [`--formatters`](template-customization.md#formatters)
- [`--frozen-dataclasses`](model-customization.md#frozen-dataclasses)

### G {#g}

- [`--generate-cli-command`](general-options.md#generate-cli-command)
- [`--generate-client`](target-generation-options.md#generate-client)
- [`--generate-prompt`](utility-options.md#generate-prompt)
- [`--generate-pyproject-config`](general-options.md#generate-pyproject-config)
- [`--generate-schema-validators`](template-customization.md#generate-schema-validators)
- [`--generate-server`](target-generation-options.md#generate-server)
- [`--graphql-no-typename`](graphql-only-options.md#graphql-no-typename)

### H {#h}

- [`--help`](utility-options.md#help)
- [`--http-backend`](base-options.md#http-backend)
- [`--http-headers`](general-options.md#http-headers)
- [`--http-ignore-tls`](general-options.md#http-ignore-tls)
- [`--http-local-ref-path`](general-options.md#http-local-ref-path)
- [`--http-query-parameters`](general-options.md#http-query-parameters)
- [`--http-timeout`](general-options.md#http-timeout)

### I {#i}

- [`--ignore-enum-constraints`](typing-customization.md#ignore-enum-constraints)
- [`--ignore-pyproject`](general-options.md#ignore-pyproject)
- [`--ignore-ref-siblings-by-schema-version`](base-options.md#ignore-ref-siblings-by-schema-version)
- [`--import-overrides`](typing-customization.md#import-overrides)
- [`--include-path-parameters`](openapi-only-options.md#include-path-parameters)
- [`--infer-union-discriminators`](field-customization.md#infer-union-discriminators)
- [`--infer-union-variant-names`](field-customization.md#infer-union-variant-names)
- [`--input`](base-options.md#input)
- [`--input-file-type`](base-options.md#input-file-type)
- [`--input-model`](base-options.md#input-model)
- [`--input-model-ref-strategy`](base-options.md#input-model-ref-strategy)
- [`--install-skill`](utility-options.md#install-skill)
- [`--intersect-allof-keywords`](typing-customization.md#intersect-allof-keywords)
- [`--intersect-combined-schema-keywords`](typing-customization.md#intersect-combined-schema-keywords)
- [`--intersect-merged-allof-members`](typing-customization.md#intersect-merged-allof-members)

### J {#j}

- [`--job`](utility-options.md#job)

### K {#k}

- [`--keep-allof-member-annotations`](typing-customization.md#keep-allof-member-annotations)
- [`--keep-bases-beside-generic-base-class`](model-customization.md#keep-bases-beside-generic-base-class)
- [`--keep-bases-of-typed-dicts-listed-before-their-parents`](model-customization.md#keep-bases-of-typed-dicts-listed-before-their-parents)
- [`--keep-constrained-map-roots-as-classes`](typing-customization.md#keep-constrained-map-roots-as-classes)
- [`--keep-constrained-root-models-in-every-container`](model-customization.md#keep-constrained-root-models-in-every-container)
- [`--keep-constraints-of-items-and-map-values`](field-customization.md#keep-constraints-of-items-and-map-values)
- [`--keep-content-parameter-refs`](openapi-only-options.md#keep-content-parameter-refs)
- [`--keep-defaults-of-inherited-required-fields`](model-customization.md#keep-defaults-of-inherited-required-fields)
- [`--keep-discriminators-on-collapsed-root-models`](model-customization.md#keep-discriminators-on-collapsed-root-models)
- [`--keep-enum-literal-aliases`](model-customization.md#keep-enum-literal-aliases)
- [`--keep-enum-member-values`](typing-customization.md#keep-enum-member-values)
- [`--keep-false-dataclass-arguments`](model-customization.md#keep-false-dataclass-arguments)
- [`--keep-field-defaults-off-branch-roots`](model-customization.md#keep-field-defaults-off-branch-roots)
- [`--keep-first-character-of-path-keys`](openapi-only-options.md#keep-first-character-of-path-keys)
- [`--keep-inherited-dataclass-config`](model-customization.md#keep-inherited-dataclass-config)
- [`--keep-model-order`](model-customization.md#keep-model-order)
- [`--keep-null-of-nullable-items`](model-customization.md#keep-null-of-nullable-items)
- [`--keep-reference-null-on-collapsed-root-models`](model-customization.md#keep-reference-null-on-collapsed-root-models)
- [`--keep-reference-null-on-merged-models`](model-customization.md#keep-reference-null-on-merged-models)
- [`--keep-root-model-bases-of-fieldless-children`](model-customization.md#keep-root-model-bases-of-fieldless-children)
- [`--keep-self-referencing-array-items`](model-customization.md#keep-self-referencing-array-items)
- [`--keep-shared-members-on-collapsed-root-models`](model-customization.md#keep-shared-members-on-collapsed-root-models)
- [`--keep-singular-words-in-item-names`](model-customization.md#keep-singular-words-in-item-names)
- [`--keep-string-keywords-beside-formats`](field-customization.md#keep-string-keywords-beside-formats)
- [`--keep-typed-input-model-root-python-types`](base-options.md#keep-typed-input-model-root-python-types)
- [`--keyword-only`](model-customization.md#keyword-only)

### L {#l}

- [`--list-deprecations`](utility-options.md#list-deprecations)
- [`--list-experimental`](utility-options.md#list-experimental)
- [`--locked`](general-options.md#locked)
- [`--lockfile`](general-options.md#lockfile)

### M {#m}

- [`--merge-config-of-generated-bases`](model-customization.md#merge-config-of-generated-bases)
- [`--merge-message-trait-headers`](model-customization.md#merge-message-trait-headers)
- [`--merge-msgspec-str-like-union-members`](model-customization.md#merge-msgspec-str-like-union-members)
- [`--merge-shared-variant-tags`](field-customization.md#merge-shared-variant-tags)
- [`--model-extra-keys`](model-customization.md#model-extra-keys)
- [`--model-extra-keys-without-x-prefix`](model-customization.md#model-extra-keys-without-x-prefix)
- [`--model-name-map`](model-customization.md#model-name-map)
- [`--module-split-mode`](general-options.md#module-split-mode)

### N {#n}

- [`--name-allof-union-members-after-branches`](field-customization.md#name-allof-union-members-after-branches)
- [`--name-converted-payloads-by-message`](model-customization.md#name-converted-payloads-by-message)
- [`--naming-strategy`](model-customization.md#naming-strategy)
- [`--no-alias`](field-customization.md#no-alias)
- [`--no-color`](utility-options.md#no-color)
- [`--no-deserialize-default-values`](field-customization.md#no-deserialize-default-values)
- [`--no-formatters`](template-customization.md#no-formatters)
- [`--no-treat-dot-as-module`](template-customization.md#no-treat-dot-as-module)
- [`--no-use-closed-typed-dict`](typing-customization.md#no-use-closed-typed-dict)
- [`--no-use-specialized-enum`](typing-customization.md#no-use-specialized-enum)
- [`--no-use-standard-collections`](typing-customization.md#no-use-standard-collections)
- [`--no-use-type-checking-imports`](template-customization.md#no-use-type-checking-imports)
- [`--no-use-union-operator`](typing-customization.md#no-use-union-operator)

### O {#o}

- [`--omit-incomplete-model-defaults`](model-customization.md#omit-incomplete-model-defaults)
- [`--omit-redundant-constraints`](field-customization.md#omit-redundant-constraints)
- [`--omit-redundant-reference-null`](model-customization.md#omit-redundant-reference-null)
- [`--open-enum-base-class-map`](model-customization.md#open-enum-base-class-map)
- [`--open-enums`](typing-customization.md#open-enums)
- [`--openapi-as-definitions`](openapi-only-options.md#openapi-as-definitions)
- [`--openapi-include-info-version`](openapi-only-options.md#openapi-include-info-version)
- [`--openapi-include-paths`](openapi-only-options.md#openapi-include-paths)
- [`--openapi-include-schemas`](openapi-only-options.md#openapi-include-schemas)
- [`--openapi-scopes`](openapi-only-options.md#openapi-scopes)
- [`--order-bool-before-float-union-members`](model-customization.md#order-bool-before-float-union-members)
- [`--order-constructor-fields-by`](model-customization.md#order-constructor-fields-by)
- [`--original-field-name-delimiter`](field-customization.md#original-field-name-delimiter)
- [`--output`](base-options.md#output)
- [`--output-date-class`](typing-customization.md#output-date-class)
- [`--output-datetime-class`](typing-customization.md#output-datetime-class)
- [`--output-format`](utility-options.md#output-format)
- [`--output-format-json-schema`](utility-options.md#output-format-json-schema)
- [`--output-model-type`](model-customization.md#output-model-type)
- [`--overwrite-skill`](utility-options.md#overwrite-skill)

### P {#p}

- [`--parent-scoped-naming`](model-customization.md#parent-scoped-naming)
- [`--pin-aliases-with-alias-generator`](model-customization.md#pin-aliases-with-alias-generator)
- [`--preset`](base-options.md#preset)
- [`--profile`](utility-options.md#profile)

### R {#r}

- [`--read-allof-parents-as-their-models`](typing-customization.md#read-allof-parents-as-their-models)
- [`--read-allof-parents-in-mro-order`](typing-customization.md#read-allof-parents-in-mro-order)
- [`--read-allof-sites-by-their-schema`](typing-customization.md#read-allof-sites-by-their-schema)
- [`--read-const-at-roots`](typing-customization.md#read-const-at-roots)
- [`--read-const-beside-enum`](typing-customization.md#read-const-beside-enum)
- [`--read-dynamic-anchors-in-document-order`](base-options.md#read-dynamic-anchors-in-document-order)
- [`--read-escaped-ref-pointers`](base-options.md#read-escaped-ref-pointers)
- [`--read-format-as-annotation`](typing-customization.md#read-format-as-annotation)
- [`--read-ids-with-empty-fragment`](base-options.md#read-ids-with-empty-fragment)
- [`--read-implied-options-from-merged-values`](general-options.md#read-implied-options-from-merged-values)
- [`--read-inherited-property-schemas-in-mro-order`](typing-customization.md#read-inherited-property-schemas-in-mro-order)
- [`--read-input-model-dataclass-fields-by-alias`](base-options.md#read-input-model-dataclass-fields-by-alias)
- [`--read-input-models-by-identity`](base-options.md#read-input-models-by-identity)
- [`--read-kubernetes-extensions`](typing-customization.md#read-kubernetes-extensions)
- [`--read-length-keywords-by-type`](field-customization.md#read-length-keywords-by-type)
- [`--read-mapping-keys-by-schema-tag-type`](field-customization.md#read-mapping-keys-by-schema-tag-type)
- [`--read-msgspec-union-bounds-exactly`](field-customization.md#read-msgspec-union-bounds-exactly)
- [`--read-nullable-beside-type-list`](model-customization.md#read-nullable-beside-type-list)
- [`--read-object-keywords-by-type`](field-customization.md#read-object-keywords-by-type)
- [`--read-one-member-combinators-as-their-member`](base-options.md#read-one-member-combinators-as-their-member)
- [`--read-only-write-only-model-type`](openapi-only-options.md#read-only-write-only-model-type)
- [`--read-ref-siblings-in-closed-allof-members`](base-options.md#read-ref-siblings-in-closed-allof-members)
- [`--read-refs-in-their-resources`](base-options.md#read-refs-in-their-resources)
- [`--read-schema-version-per-document`](base-options.md#read-schema-version-per-document)
- [`--read-set-item-fields-in-class-order`](typing-customization.md#read-set-item-fields-in-class-order)
- [`--read-single-allof-refs-in-their-documents`](base-options.md#read-single-allof-refs-in-their-documents)
- [`--read-unevaluated-properties`](typing-customization.md#read-unevaluated-properties)
- [`--read-uuid6-uuid7-uuid8-formats`](typing-customization.md#read-uuid6-uuid7-uuid8-formats)
- [`--read-yaml-1-1-numbers-as-text`](base-options.md#read-yaml-1-1-numbers-as-text)
- [`--recommend-options`](general-options.md#recommend-options)
- [`--remove-special-field-name-prefix`](field-customization.md#remove-special-field-name-prefix)
- [`--remove-unused-models-beside-type-overrides`](model-customization.md#remove-unused-models-beside-type-overrides)
- [`--rename-fields-hiding-types-from-type-checkers`](field-customization.md#rename-fields-hiding-types-from-type-checkers)
- [`--rename-redeclared-fields-hiding-types`](field-customization.md#rename-redeclared-fields-hiding-types)
- [`--rename-submodules-hidden-by-classes`](template-customization.md#rename-submodules-hidden-by-classes)
- [`--reuse-every-reached-input-model-type`](base-options.md#reuse-every-reached-input-model-type)
- [`--reuse-model`](model-customization.md#reuse-model)
- [`--reuse-scope`](model-customization.md#reuse-scope)

### S {#s}

- [`--schema-validator-base-class-name`](template-customization.md#schema-validator-base-class-name)
- [`--schema-validator-check-instances`](template-customization.md#schema-validator-check-instances)
- [`--schema-validator-type`](template-customization.md#schema-validator-type)
- [`--schema-version`](base-options.md#schema-version)
- [`--schema-version-mode`](base-options.md#schema-version-mode)
- [`--search-options`](utility-options.md#search-options)
- [`--serialization-aliases`](field-customization.md#serialization-aliases)
- [`--server-body-mode`](target-generation-options.md#server-body-mode)
- [`--server-body-modes`](target-generation-options.md#server-body-modes)
- [`--server-dependency-arguments`](target-generation-options.md#server-dependency-arguments)
- [`--server-handler-mode`](target-generation-options.md#server-handler-mode)
- [`--server-handler-modes`](target-generation-options.md#server-handler-modes)
- [`--server-include-request`](target-generation-options.md#server-include-request)
- [`--server-layout`](target-generation-options.md#server-layout)
- [`--server-model-package`](target-generation-options.md#server-model-package)
- [`--server-operation-names`](target-generation-options.md#server-operation-names)
- [`--server-output`](target-generation-options.md#server-output)
- [`--server-package`](target-generation-options.md#server-package)
- [`--server-parameter-names`](target-generation-options.md#server-parameter-names)
- [`--server-primary-responses`](target-generation-options.md#server-primary-responses)
- [`--server-router-names`](target-generation-options.md#server-router-names)
- [`--set-default-enum-member`](field-customization.md#set-default-enum-member)
- [`--shared-module-name`](general-options.md#shared-module-name)
- [`--singularize-last-word-of-item-names`](model-customization.md#singularize-last-word-of-item-names)
- [`--skill-scope`](utility-options.md#skill-scope)
- [`--skip-path-extension-keys`](openapi-only-options.md#skip-path-extension-keys)
- [`--skip-root-model`](model-customization.md#skip-root-model)
- [`--snake-case-field`](field-customization.md#snake-case-field)
- [`--special-field-name-prefix`](field-customization.md#special-field-name-prefix)
- [`--strict-dotted-module-names`](template-customization.md#strict-dotted-module-names)
- [`--strict-nullable`](model-customization.md#strict-nullable)
- [`--strict-refs`](general-options.md#strict-refs)
- [`--strict-types`](typing-customization.md#strict-types)
- [`--strip-default-none`](model-customization.md#strip-default-none)

### T {#t}

- [`--tag-msgspec-by-payload-name`](model-customization.md#tag-msgspec-by-payload-name)
- [`--tag-variants-by-listed-schema`](field-customization.md#tag-variants-by-listed-schema)
- [`--target-pydantic-version`](model-customization.md#target-pydantic-version)
- [`--target-python-version`](model-customization.md#target-python-version)
- [`--treat-dot-as-module`](template-customization.md#treat-dot-as-module)
- [`--type-mappings`](typing-customization.md#type-mappings)
- [`--type-overrides`](typing-customization.md#type-overrides)
- [`--type-overrides-replace-whole-type`](typing-customization.md#type-overrides-replace-whole-type)

### U {#u}

- [`--union-mode`](model-customization.md#union-mode)
- [`--untrusted-input`](general-options.md#untrusted-input)
- [`--untyped-value-type`](typing-customization.md#untyped-value-type)
- [`--update-lock`](general-options.md#update-lock)
- [`--url`](base-options.md#url)
- [`--use-annotated`](typing-customization.md#use-annotated)
- [`--use-attribute-docstrings`](field-customization.md#use-attribute-docstrings)
- [`--use-bounds-for-float-const`](field-customization.md#use-bounds-for-float-const)
- [`--use-bytes-for-content-media-type`](typing-customization.md#use-bytes-for-content-media-type)
- [`--use-closed-typed-dict`](typing-customization.md#use-closed-typed-dict)
- [`--use-decimal-for-multiple-of`](typing-customization.md#use-decimal-for-multiple-of)
- [`--use-decimal-in-field-forms`](typing-customization.md#use-decimal-in-field-forms)
- [`--use-default`](model-customization.md#use-default)
- [`--use-default-factory-for-optional-nested-models`](model-customization.md#use-default-factory-for-optional-nested-models)
- [`--use-default-kwarg`](model-customization.md#use-default-kwarg)
- [`--use-double-quotes`](template-customization.md#use-double-quotes)
- [`--use-duplicate-name-suffix-for-every-collision`](model-customization.md#use-duplicate-name-suffix-for-every-collision)
- [`--use-encoded-str-for-constrained-base64`](typing-customization.md#use-encoded-str-for-constrained-base64)
- [`--use-enum-field-as-literal-in-operations`](openapi-only-options.md#use-enum-field-as-literal-in-operations)
- [`--use-enum-values-in-discriminator`](field-customization.md#use-enum-values-in-discriminator)
- [`--use-exact-imports`](template-customization.md#use-exact-imports)
- [`--use-field-description`](field-customization.md#use-field-description)
- [`--use-field-description-example`](field-customization.md#use-field-description-example)
- [`--use-frozen-field`](model-customization.md#use-frozen-field)
- [`--use-generic-base-class`](model-customization.md#use-generic-base-class)
- [`--use-generic-container-types`](typing-customization.md#use-generic-container-types)
- [`--use-inline-field-description`](field-customization.md#use-inline-field-description)
- [`--use-mapped-variants-beside-subtypes`](field-customization.md#use-mapped-variants-beside-subtypes)
- [`--use-missing-sentinel`](model-customization.md#use-missing-sentinel)
- [`--use-msgspec-forbid-unknown-fields`](model-customization.md#use-msgspec-forbid-unknown-fields)
- [`--use-msgspec-meta-for-map-keys`](model-customization.md#use-msgspec-meta-for-map-keys)
- [`--use-msgspec-nullable-enum-alias`](model-customization.md#use-msgspec-nullable-enum-alias)
- [`--use-msgspec-tagged-unions`](model-customization.md#use-msgspec-tagged-unions)
- [`--use-non-positive-negative-number-constrained-types`](typing-customization.md#use-non-positive-negative-number-constrained-types)
- [`--use-object-type`](typing-customization.md#use-object-type)
- [`--use-one-literal-as-default`](model-customization.md#use-one-literal-as-default)
- [`--use-one-model-per-ref-site`](field-customization.md#use-one-model-per-ref-site)
- [`--use-operation-id-as-name`](openapi-only-options.md#use-operation-id-as-name)
- [`--use-pendulum`](typing-customization.md#use-pendulum)
- [`--use-plain-alias-for-recursive-models`](typing-customization.md#use-plain-alias-for-recursive-models)
- [`--use-root-model-any-for-custom-type-path`](model-customization.md#use-root-model-any-for-custom-type-path)
- [`--use-root-model-sequence-interface`](model-customization.md#use-root-model-sequence-interface)
- [`--use-root-model-type-alias`](typing-customization.md#use-root-model-type-alias)
- [`--use-root-types-for-mixed-union-map-keys`](field-customization.md#use-root-types-for-mixed-union-map-keys)
- [`--use-schema-description`](field-customization.md#use-schema-description)
- [`--use-serialization-alias`](field-customization.md#use-serialization-alias)
- [`--use-serialize-as-any`](model-customization.md#use-serialize-as-any)
- [`--use-serialize-as-any-for-every-subclass`](model-customization.md#use-serialize-as-any-for-every-subclass)
- [`--use-single-dict-for-object-maps`](typing-customization.md#use-single-dict-for-object-maps)
- [`--use-single-line-docstring`](field-customization.md#use-single-line-docstring)
- [`--use-single-value-enum-as-const`](typing-customization.md#use-single-value-enum-as-const)
- [`--use-site-models-for-constrained-refs`](field-customization.md#use-site-models-for-constrained-refs)
- [`--use-specialized-enum`](typing-customization.md#use-specialized-enum)
- [`--use-standard-collections`](typing-customization.md#use-standard-collections)
- [`--use-standard-primitive-types`](typing-customization.md#use-standard-primitive-types)
- [`--use-status-code-in-response-name`](openapi-only-options.md#use-status-code-in-response-name)
- [`--use-str-for-formats-msgspec-cannot-decode`](typing-customization.md#use-str-for-formats-msgspec-cannot-decode)
- [`--use-strict-str-for-base64`](typing-customization.md#use-strict-str-for-base64)
- [`--use-subclass-enum`](model-customization.md#use-subclass-enum)
- [`--use-tag-as-union-variant-name`](field-customization.md#use-tag-as-union-variant-name)
- [`--use-title-as-name`](field-customization.md#use-title-as-name)
- [`--use-total-false-for-typed-dict`](typing-customization.md#use-total-false-for-typed-dict)
- [`--use-tuple-for-closed-arrays`](typing-customization.md#use-tuple-for-closed-arrays)
- [`--use-tuple-for-fixed-items`](typing-customization.md#use-tuple-for-fixed-items)
- [`--use-tuple-for-fixed-length-arrays`](typing-customization.md#use-tuple-for-fixed-length-arrays)
- [`--use-type-alias`](typing-customization.md#use-type-alias)
- [`--use-type-alias-type`](typing-customization.md#use-type-alias-type)
- [`--use-type-checking-imports`](template-customization.md#use-type-checking-imports)
- [`--use-typed-map-values-beside-other-types`](typing-customization.md#use-typed-map-values-beside-other-types)
- [`--use-typed-nullable-map-values`](typing-customization.md#use-typed-nullable-map-values)
- [`--use-union-operator`](typing-customization.md#use-union-operator)
- [`--use-unique-items-as-set`](typing-customization.md#use-unique-items-as-set)
- [`--use-unique-items-as-set-by-value`](typing-customization.md#use-unique-items-as-set-by-value)
- [`--use-unmapped-variant-tag-values`](field-customization.md#use-unmapped-variant-tag-values)
- [`--use-validate-default-for-root-model-type-aliases`](typing-customization.md#use-validate-default-for-root-model-type-aliases)
- [`--use-written-types-in-extra-items`](typing-customization.md#use-written-types-in-extra-items)
- [`--use-x-python-import-for-every-ref`](typing-customization.md#use-x-python-import-for-every-ref)
- [`--use-x-python-type-as-written`](typing-customization.md#use-x-python-type-as-written)
- [`--use-x-python-type-for-every-object`](typing-customization.md#use-x-python-type-for-every-object)

### V {#v}

- [`--validation`](openapi-only-options.md#validation)
- [`--validators`](template-customization.md#validators)
- [`--version`](utility-options.md#version)

### W {#w}

- [`--watch`](general-options.md#watch)
- [`--watch-delay`](general-options.md#watch-delay)
- [`--wrap-string-literal`](template-customization.md#wrap-string-literal)
- [`--write-pyproject-config`](general-options.md#write-pyproject-config)
