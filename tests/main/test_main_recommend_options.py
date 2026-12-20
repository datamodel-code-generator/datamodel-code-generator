"""Tests for --recommend-options: schema analysis, rule-based option recommendations, and trial naming."""

from __future__ import annotations

import difflib
import io
import json
import re
import shutil
import warnings
from contextlib import redirect_stdout
from importlib.resources import files
from pathlib import Path
from string import Formatter
from typing import TYPE_CHECKING, Any

import jsonschema
import pytest
from packaging.version import Version

from datamodel_code_generator import NamingHintWarning, chdir, generate
from datamodel_code_generator.__main__ import Config, Exit
from datamodel_code_generator.arguments import arg_parser
from datamodel_code_generator.config import GenerateConfig
from datamodel_code_generator.experimental import EXPERIMENTAL_FEATURES
from datamodel_code_generator.preset import get_preset_infos
from tests.conftest import MockHttpxResponse, assert_httpx_get_kwargs, assert_output, stored_expected
from tests.main.conftest import (
    DATA_PATH,
    EXPECTED_MAIN_PATH,
    run_main_and_assert,
    run_main_with_args,
    run_main_with_system_exit,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from tests.conftest import HttpxGetMockFactory

INPUT_PATH = DATA_PATH / "recommend_options"
CHANGELOG = Path(__file__).parents[2] / "CHANGELOG.md"
RECOMMEND_DOCS = Path(__file__).parents[2] / "docs" / "recommend-options.md"
GRAPHQL_INPUT = DATA_PATH / "graphql" / "simple-star-wars.graphql"
RULES_FILE = "src/datamodel_code_generator/resources/recommender_rules.json"
ISSUE_NUMBER = re.compile(r"#\d+|\b(?:issues?|PRs?|pull requests?)\s+\d+|/(?:issues|pull|pulls)/\d+\b", re.IGNORECASE)
REGISTRY_GUIDE = (
    f'Every option needs an entry in "options" of {RULES_FILE}: {{"rules": ["<rule id>"]}} when a rule sets it, '
    'or {"not_recommended": "<category>", "reason": "<why the schema does not decide it>"} with category io, '
    "target, preset, style, runtime-behaviour, formatting, compat, debug, platform, command, or pending (pending "
    "also needs follow_up and release). See Adding a New CLI Option in docs/development-contributing.md."
)


def _rules_data() -> dict[str, Any]:
    return json.loads(files("datamodel_code_generator.resources").joinpath("recommender_rules.json").read_text())


def _inputs(*paths: Path) -> dict[str, Path]:
    return {path.name: path for path in paths}


def _recommend(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    args: Sequence[str],
    *,
    inputs: Mapping[str, Path] | None = None,
    mode: Sequence[str] = ("quick",),
    expected_stderr: str | None = None,
) -> None:
    """Run the CLI from a project directory holding copies of the inputs, so paths in the output are relative.

    ``mode`` follows --recommend-options; an empty one runs the command without a mode. Without ``expected_stderr``,
    nothing may be printed to stderr.
    """
    for name, source in (inputs or {}).items():
        shutil.copy(source, tmp_path / name)
    with chdir(tmp_path):
        run_main_with_args(
            [*args, "--recommend-options", *mode],
            capsys=capsys,
            expected_stderr=expected_stderr,
            assert_no_stderr=expected_stderr is None,
            derived_stdout=True,
            use_builtin_default_formatter=False,
        )


@pytest.mark.cli_doc(
    options=["--recommend-options"],
    option_description="""Recommend options for the input schema on top of the latest dated preset (experimental).

`--recommend-options` reads the input schema, measures how it is written (shared property names, inline
enums and objects, repeated shapes, titles, tagged unions, dotted keys, constraint keywords and formats), and
applies the recommender's rule data. For a schema of up to 3000 estimated models, it then generates the
candidate configurations in memory (the preset, the recommendation, and the recommendation without or with
each option), compares their class names and the fields generated without their constraints, and recommends
the best candidate, with class names before and after each option. It prints the latest dated preset to
start from, the options to add with the reason for each, optional validation and policy options that stay out
of the command, options it advises against, the compared candidates, and the resulting command and
pyproject.toml block. Nothing is written. Options set on the command line or in pyproject.toml are kept and
reported when the rules suggest another value. Add `--output-format json` for a structured payload, or
`--generate-prompt` to include the recommendation in an LLM prompt instead.""",
    input_schema="recommend_options/api.yaml",
    cli_args=["--input", "api.yaml", "--input-file-type", "openapi", "--recommend-options"],
    expected_stdout="main/main_recommend_options/recommend_options.stdout.txt",
    related_options=[
        "--preset",
        "--output-format",
        "--generate-prompt",
        "--naming-strategy",
        "--enum-field-as-literal",
    ],
)
def test_recommend_options(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Recommend options for the input schema on top of the latest dated preset (experimental).

    `--recommend-options` reads the input schema, measures how it is written (shared property names, inline
    enums and objects, repeated shapes, titles, tagged unions, dotted keys, constraint keywords and formats), and
    applies the recommender's rule data. For a schema of up to 3000 estimated models, it then generates the
    candidate configurations in memory (the preset, the recommendation, and the recommendation without or with
    each option), compares their class names and the fields generated without their constraints, and recommends
    the best candidate, with class names before and after each option. It prints the latest dated preset to
    start from, the options to add with the reason for each, optional validation and policy options that stay out
    of the command, options it advises against, the compared candidates, and the resulting command and
    pyproject.toml block. Nothing is written. Options set on the command line or in pyproject.toml are kept and
    reported when the rules suggest another value. Add `--output-format json` for a structured payload, or
    `--generate-prompt` to include the recommendation in an LLM prompt instead.
    """
    _recommend(
        tmp_path,
        capsys,
        ["--input", "api.yaml", "--input-file-type", "openapi"],
        inputs=_inputs(INPUT_PATH / "api.yaml"),
        mode=(),
    )


@pytest.mark.parametrize(
    ("source", "args"),
    [
        pytest.param("api.yaml", ["--output-format", "json"], id="json"),
        pytest.param("union_edges.yaml", [], id="union-edges"),
        pytest.param("service-config.json", [], id="jsonschema"),
        pytest.param(
            "service-config.json",
            ["--naming-strategy", "full-path"],
            id="jsonschema-naming-strategy-set",
        ),
        pytest.param("order.json", [], id="root-name-taken"),
        pytest.param("events.yaml", [], id="asyncapi"),
        pytest.param("events_v3.yaml", [], id="asyncapi-v3"),
        pytest.param("swagger.yaml", ["--input-file-type", "openapi"], id="swagger"),
        pytest.param(
            "swagger.yaml",
            ["--input-file-type", "openapi", "--output-format", "json"],
            id="swagger-json",
        ),
        pytest.param("swagger.yaml", ["--input-file-type", "jsonschema"], id="swagger-definitions"),
        pytest.param("operations.yaml", ["--openapi-scopes", "schemas", "paths"], id="paths-scope"),
        pytest.param("operations.yaml", ["--openapi-include-schemas", "Adoption"], id="included-schemas"),
        pytest.param(
            "operations.yaml",
            ["--openapi-scopes", "api", "--openapi-include-schemas", "Unused"],
            id="included-schemas-api-scope",
        ),
        pytest.param(
            "include_schemas_components.yaml",
            ["--openapi-scopes", "api", "--openapi-include-schemas", "Selected"],
            id="included-schemas-api-components",
        ),
        pytest.param(
            "operations.yaml",
            [
                "--openapi-scopes",
                "paths",
                "parameters",
                "webhooks",
                "requestbodies",
                "--openapi-include-paths",
                "/pets*",
            ],
            id="openapi-scopes",
        ),
        pytest.param(
            "api.yaml",
            ["--use-title-as-name", "--enum-field-as-literal", "one"],
            id="explicit-options",
        ),
        pytest.param("api.yaml", ["--preset", "practical-py314-20261017"], id="preset-value"),
        pytest.param("api.yaml", ["--preset", "standard-py314-20261015"], id="older-preset"),
        pytest.param("api.yaml", ["--output-model-type", "typing.TypedDict"], id="typed-dict"),
        pytest.param("validation.yaml", [], id="validation-keywords"),
        pytest.param("validation.yaml", ["--output-format", "json"], id="validation-keywords-json"),
        pytest.param(
            "validation.yaml",
            ["--strict-types", "int", "--generate-schema-validators"],
            id="validation-options-set",
        ),
        pytest.param("deployment.json", [], id="pattern-properties"),
        pytest.param("settings.json", [], id="draft-07-pattern-map"),
        pytest.param("enum_const.yaml", [], id="enums-read-as-their-const"),
        pytest.param("shared_variant_tags.yaml", [], id="unions-merge-shared-variant-tags"),
        pytest.param(
            "shared_variant_tags_remote_mapping.yaml",
            [],
            id="unions-merge-shared-variant-tags-remote-mapping-value",
        ),
        pytest.param(
            "shared_variant_tags.yaml",
            ["--preset", "standard-py314-20261027"],
            id="unions-merge-shared-variant-tags-older-preset",
        ),
        pytest.param(
            "shared_variant_tags.yaml",
            ["--output-model-type", "msgspec.Struct"],
            id="unions-shared-variant-tags-msgspec",
        ),
        pytest.param("ref_siblings_oas31.yaml", ["--output-format", "json"], id="ref-siblings-read-as-draft-07"),
        pytest.param("tool_formats.json", [], id="formats-needing-extras"),
        pytest.param(
            "tool_formats.json", ["--output-model-type", "msgspec.Struct"], id="formats-needing-extras-msgspec"
        ),
        pytest.param("property_counts_draft07.json", [], id="property-counts-beside-ignored-ref"),
        pytest.param(
            "one_member_sites.json",
            ["--preset", "standard-py314-20261017"],
            id="one-member-combinators-as-their-member",
        ),
        pytest.param(
            "redundant_constraints.json",
            ["--preset", "standard-py314-20261017"],
            id="redundant-constraints",
        ),
        pytest.param(
            "redundant_root_constraint.json",
            ["--preset", "standard-py314-20261017"],
            id="redundant-constraint-on-root",
        ),
        pytest.param(
            "paths_bodies.yaml",
            ["--openapi-scopes", "paths", "webhooks", "--preset", "standard-py314-20261017"],
            id="paths-bodies-as-definitions",
        ),
        pytest.param(
            "paths_bodies.yaml",
            ["--openapi-scopes", "paths", "--openapi-include-paths", "/owners", "--preset", "standard-py314-20261017"],
            id="paths-bodies-included-paths",
        ),
        pytest.param(
            "paths_bodies.yaml",
            ["--openapi-scopes", "api", "webhooks", "--preset", "standard-py314-20261017"],
            id="paths-bodies-api-scope",
        ),
        pytest.param(
            "paths_bodies_path_item_ref.yaml",
            ["--openapi-scopes", "paths", "--preset", "standard-py314-20261017"],
            id="paths-bodies-referenced-path-item",
        ),
        pytest.param(
            "paths_bodies_object_map.yaml",
            ["--openapi-scopes", "paths", "--preset", "standard-py314-20261017"],
            id="paths-bodies-object-map",
        ),
        pytest.param(
            "referenced_holders.yaml",
            ["--openapi-scopes", "paths", "webhooks"],
            id="referenced-holders",
        ),
        pytest.param(
            "referenced_holders.yaml",
            ["--openapi-scopes", "api"],
            id="referenced-holders-api-scope",
        ),
        pytest.param("api_operations.yaml", ["--openapi-scopes", "api"], id="api-scope-32-operations"),
        pytest.param("api_operations_31.yaml", ["--openapi-scopes", "api"], id="api-scope-31-operations"),
        pytest.param("api_operations.yaml", ["--openapi-scopes", "paths"], id="paths-scope-32-operations"),
        pytest.param(
            "api_excluded_path_invalid_operations.yaml",
            ["--openapi-scopes", "api", "--openapi-include-paths", "/included"],
            id="api-scope-excluded-path-operations",
        ),
        pytest.param("integer_definition_keys.yaml", [], id="integer-definition-keys"),
        pytest.param(
            "paths_integer_schema_key.yaml",
            ["--openapi-scopes", "paths"],
            id="paths-scope-integer-schema-key",
        ),
        pytest.param("blank_union_titles.json", [], id="blank-union-titles"),
        pytest.param("number_or_boolean.json", ["--target-pydantic-version", "2"], id="number-or-boolean-pydantic-2-8"),
        pytest.param("number_or_boolean.json", [], id="number-or-boolean"),
        pytest.param("multi_format_extension.yaml", [], id="asyncapi-multi-format-extension"),
        pytest.param("avro_payload.yaml", [], id="asyncapi-avro-payload"),
        pytest.param("avro_messages.yaml", [], id="asyncapi-avro-messages"),
        pytest.param("avro_shared_names.yaml", [], id="asyncapi-avro-shared-names"),
        pytest.param("avro_merged_names.yaml", [], id="asyncapi-avro-merged-names"),
        pytest.param("events_bindings_and_traits.yaml", [], id="asyncapi-bindings-and-traits"),
        pytest.param("events_replies_v3.yaml", [], id="asyncapi-replies-v3"),
        pytest.param("events_converted_payloads.yaml", [], id="asyncapi-converted-payloads"),
        pytest.param("events_shared_payload.yaml", [], id="asyncapi-shared-payload"),
        pytest.param("events_avro_component_v3.yaml", [], id="asyncapi-avro-component-v3"),
        pytest.param(
            "events_shared_payload.yaml", ["--merge-message-trait-headers"], id="asyncapi-merged-trait-headers"
        ),
        pytest.param("enums_outside_components.yaml", [], id="openapi-enums-outside-components"),
        pytest.param("property_of_shared_schema.yaml", [], id="openapi-property-of-shared-schema"),
        pytest.param(
            "enums_outside_components.yaml", ["--openapi-scopes", "api"], id="openapi-enums-outside-components-api"
        ),
        pytest.param("schema_key_component.yaml", [], id="openapi-schema-key-component"),
        pytest.param("schema_key_reference.yaml", [], id="openapi-schema-key-reference"),
        pytest.param(
            "parameters_ignored_headers.yaml", ["--openapi-scopes", "api"], id="parameters-ignored-headers-api"
        ),
        pytest.param(
            "parameters_ignored_headers.yaml", ["--openapi-scopes", "paths"], id="parameters-ignored-headers-paths"
        ),
        pytest.param("parameters_shared.yaml", ["--openapi-scopes", "paths"], id="parameters-shared-paths"),
        pytest.param("parameters_shared.yaml", ["--openapi-scopes", "api"], id="parameters-shared-api"),
        pytest.param("parameters_locations.yaml", ["--openapi-scopes", "paths"], id="parameters-locations-paths"),
        pytest.param(
            "parameters_locations.yaml",
            ["--openapi-scopes", "paths", "--include-path-parameters"],
            id="parameters-locations-include-path-parameters",
        ),
        pytest.param("parameters_locations.yaml", ["--openapi-scopes", "api"], id="parameters-locations-api"),
        pytest.param("parameters_content.yaml", ["--openapi-scopes", "paths"], id="parameters-content-paths"),
        pytest.param("parameters_content.yaml", ["--openapi-scopes", "api"], id="parameters-content-api"),
        pytest.param("same_name_two_locations.yaml", ["--openapi-scopes", "api"], id="same-name-two-locations-api"),
        pytest.param("chain_pathlevel.yaml", ["--openapi-scopes", "paths"], id="chain-pathlevel-paths"),
        pytest.param("headers_response.yaml", ["--openapi-scopes", "api"], id="headers-response-api"),
        pytest.param("headers_response.yaml", ["--openapi-scopes", "paths"], id="headers-response-paths"),
        pytest.param("headers_components.yaml", ["--openapi-scopes", "api"], id="headers-components-api"),
        pytest.param(
            "headers_request_body_encoding.yaml",
            ["--openapi-scopes", "requestbodies"],
            id="headers-components-requestbodies",
        ),
        pytest.param("headers_encoding.yaml", ["--openapi-scopes", "api"], id="headers-encoding-api"),
        pytest.param("headers_encoding_response.yaml", ["--openapi-scopes", "api"], id="headers-encoding-response-api"),
        pytest.param(
            "paths_bodies_boolean_schema.yaml",
            ["--openapi-scopes", "schemas", "paths"],
            id="paths-bodies-boolean-schema",
        ),
        pytest.param(
            "model_name_map_class_key.yaml",
            ["--openapi-scopes", "api", "--model-name-map", '{"Pet": "Animal"}'],
            id="model-name-map-class-key-api",
        ),
        pytest.param("components_boolean_schema.yaml", ["--openapi-scopes", "schemas"], id="components-boolean-schema"),
        pytest.param(
            "parameters_content_item_schema.yaml",
            ["--openapi-scopes", "paths"],
            id="parameters-content-item-schema-paths",
        ),
        pytest.param(
            "parameters_content_ref.yaml",
            ["--openapi-scopes", "paths", "parameters"],
            id="parameters-content-ref",
        ),
        pytest.param(
            "parameters_content_ref.yaml",
            ["--openapi-scopes", "paths", "parameters", "--keep-content-parameter-refs"],
            id="parameters-content-ref-kept",
        ),
        pytest.param(
            "schema_outside_components.yaml",
            ["--openapi-scopes", "schemas", "paths"],
            id="schema-outside-components",
        ),
        pytest.param("callbacks.yaml", ["--openapi-scopes", "api"], id="callbacks-api"),
        pytest.param("item_schema_media.yaml", ["--openapi-scopes", "api"], id="item-schema-media-api"),
        pytest.param("item_schema_media.yaml", ["--openapi-scopes", "paths"], id="item-schema-media-paths"),
        pytest.param(
            "item_schema_media.yaml", ["--openapi-scopes", "requestbodies"], id="item-schema-media-requestbodies"
        ),
        pytest.param("item_schema_media_31.yaml", ["--openapi-scopes", "api"], id="item-schema-media-31-api"),
        pytest.param("webhooks_shared_path_item.yaml", ["--openapi-scopes", "api"], id="webhooks-shared-path-item-api"),
        pytest.param(
            "webhooks_shared_path_item.yaml",
            ["--openapi-scopes", "schemas", "webhooks"],
            id="webhooks-shared-path-item-webhooks",
        ),
        pytest.param(
            "const_object_root_closed.json", ["--preset", "standard-py314-20261216"], id="const-object-root-closed"
        ),
        pytest.param(
            "const_object_roots_open.json", ["--preset", "standard-py314-20261216"], id="const-object-roots-open"
        ),
        pytest.param(
            "const_payload_roots.yaml", ["--preset", "standard-py314-20261216"], id="asyncapi-const-payload-roots"
        ),
        pytest.param(
            "const_object_roots_open.json",
            ["--preset", "standard-py314-20261217", "--target-python-version", "3.14"],
            id="const-object-roots-read",
        ),
    ],
)
def test_recommend_options_for_schemas(
    source: str, args: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Recommend options for each supported schema format, keeping the options the command sets.

    Of OpenAPI and AsyncAPI, what counts is what a generation of the configuration parses, by the parser's record.
    Optional validation and policy options are listed apart from the command, unless the command sets them.
    Keywords beside a ``$ref`` count where the document's version applies them (not in draft-07), and a
    patternProperties map with one pattern and no other keys needs no validators. A path item, a request body and a
    response that a local ``$ref`` names, and a component that one names percent-encoded, count as the object they name,
    once. A definition under an integer key is named by its text, a schema under one that no selected scope reads is not
    an error, and a blank title is no title of a union variant. An AsyncAPI multi-format schema object counts as its
    schema whatever ``x-`` extensions it has, and an OpenAPI component with a ``schema`` key counts as the schema it is.
    An AsyncAPI schema in Avro, by its own ``schemaFormat`` or its message's, counts as the JSON Schema generation
    converts it to: its root as the schema, and the named types it reaches as components, apart from those of another
    document and from a component of the same name, unless generation merges them into one class: a named type that
    another converted document defines alike and whose referenced types are alike too counts once. The types of an XML
    Schema or Protocol Buffers payload count as components too. Of AsyncAPI, the schemas of bindings, traits, channel
    parameters and replies count as a payload does, each once however many messages or operations name them, and the
    headers --merge-message-trait-headers merges as merged; a payload two messages share by a YAML alias counts for
    each, as each gets a class. Where one of them, or an OpenAPI body, is an enum itself, it is an inline enum.
    A constraint a const decides counts as redundant on the root schema as it does on any other. The api scope reads the
    operations of a path item as its walk does: the ``query`` operation and ``additionalOperations`` from OpenAPI 3.2,
    and no ``x-`` key of ``paths``; the paths scope reads the methods before OpenAPI 3.2 and an ``x-`` key that holds
    an object. The api scope counts only the operations of the paths ``--openapi-include-paths`` selects, so an excluded
    path whose operations generation never reads is no error. A discriminator mapping value that names a schema by a
    document reference, not a local pointer, tags no variant, and the values after it still tag theirs. Formats whose
    Pydantic types need an extra package or dump a mask suggest reading formats as annotations for Pydantic output
    only. A union of a number and a boolean, by a type list or by anyOf members, suggests writing bool before float
    only for ``--target-pydantic-version 2``, which reaches the Pydantic releases whose union serializer dumps such a
    bool as a float. An allOf, anyOf or oneOf of one schema, beside no property, reference or discriminator, is a
    one-member site, which suggests reading it as its member for a preset that does not set that. The component schemas
    ``--openapi-include-schemas`` selects count, with those they and the declarations of the api scope (operations and
    the parameters, request bodies, responses, headers, path items and callbacks of the components) reference, and no
    other. The parameters of an operation count as its scope's walk reads them: with those of its path item it does not
    override, a local reference resolved, the schema of their content, each schema once; the api scope reads all but a
    header OpenAPI ignores, the paths scope query parameters and path parameters with ``--include-path-parameters``. The
    api scope also counts headers as its walk reads them: those of responses and of header components, and those of the
    encodings of a multipart request body, or response from OpenAPI 3.2, but Content-Type. The paths and request bodies
    scopes read no header. Under api a parameter or a header is named by its path whatever ``--naming-strategy`` says,
    so its name is no property name. The api scope reads the operations of the callbacks of each operation it reads,
    depth first, and of the path items and callbacks of the components, each path item once (two webhooks naming one
    path item hold one operation; under the webhooks scope they hold two) and no ``x-`` key of a callback; the paths
    scope reads no callback. A media type object's ``itemSchema`` counts from OpenAPI 3.2, without a ``schema``, as the
    array of its items that generation reads, once for a node several bodies name, and is no inline object body. A
    generation that parses the input twice, because ``--model-name-map`` holds a class name, counts each operation once,
    and a boolean component counts like ``{}``. A content parameter with an ``itemSchema`` counts its schema. A
    content parameter whose schema is a ``$ref`` counts the target generation copies, or with
    ``--keep-content-parameter-refs`` the component the ``$ref`` names, once. A schema generation parses as a model
    outside the components, the target of a reference such as ``#/x-value`` from a component or a body, or of a
    pointer into a component, counts as a component, unless it is an inline object or enum of one that counts already,
    since generation writes one class for both. A root counts as one whose const decides its type where the
    parser's row for it says so, in every input kind and whether the configuration reads the const or leaves the root
    any value (a preset that sets ``--read-const-at-roots`` already sets it): a const object closed by
    ``additionalProperties: false``, or open by ``true`` or a schema, counts; a map of typed values does not. Where
    that generation fails, as for one_member_sites.json, the counts that read its record are not measured and the rules
    that read them do not apply.
    """
    extra = [] if "--preset" in args else ["--target-python-version", "3.14"]
    _recommend(tmp_path, capsys, ["--input", source, *extra, *args], inputs=_inputs(INPUT_PATH / source))


@pytest.mark.parametrize(
    ("source", "args"),
    [
        pytest.param("cycle_outside_components.yaml", [], id="cycle"),
        pytest.param("cycle_outside_components_two_hops.yaml", [], id="cycle-two-hops"),
        pytest.param("cycle_component_property.yaml", [], id="cycle-component-property"),
        pytest.param("cycle_inside_namespace.yaml", [], id="cycle-inside-namespace"),
        pytest.param("cycle_array_body.yaml", ["--openapi-scopes", "schemas", "paths"], id="cycle-body"),
        pytest.param(
            "reference_body_outside_components.yaml", ["--openapi-scopes", "schemas", "paths"], id="reference-body"
        ),
        pytest.param("shared_variant_tags_outside_components.yaml", [], id="variant"),
        pytest.param("anchors_outside_components.yaml", [], id="anchors"),
        pytest.param("anchor_parameters.yaml", ["--openapi-scopes", "api"], id="anchor-parameters-api"),
        pytest.param("cycle_outside_definitions.json", [], id="json-schema-cycle"),
        pytest.param("cycle_outside_definitions_two_hops.json", [], id="json-schema-cycle-two-hops"),
        pytest.param("cycle_definition_property.json", [], id="json-schema-cycle-definition-property"),
        pytest.param("cycle_inside_definition_namespace.json", [], id="json-schema-cycle-inside-namespace"),
        pytest.param("cycle_root.json", [], id="json-schema-cycle-root"),
        pytest.param("cycle_components_in_json_schema.json", [], id="json-schema-cycle-components"),
        pytest.param("root_property_targets.json", [], id="json-schema-root-properties"),
        pytest.param("anchor_outside_definitions.yaml", [], id="json-schema-anchor"),
        pytest.param("query_parameter_filter.yaml", ["--openapi-scopes", "schemas", "paths"], id="parameter"),
        pytest.param(
            "query_parameter_filter.yaml",
            ["--openapi-scopes", "schemas", "paths", "parameters"],
            id="parameter-parameters",
        ),
        pytest.param(
            "query_parameter_inline_object.yaml", ["--openapi-scopes", "schemas", "paths"], id="parameter-object"
        ),
        pytest.param("query_parameter_all_of.yaml", ["--openapi-scopes", "schemas", "paths"], id="parameter-all-of"),
        pytest.param(
            "query_parameter_all_of_one_of.yaml", ["--openapi-scopes", "schemas", "paths"], id="parameter-all-of-one-of"
        ),
    ],
)
def test_recommend_options_follows_references_outside_components(
    source: str, args: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Follow a reference to any schema generation parses, and count each of its places (#8310).

    A cycle of dotted namespaces through a schema outside ``components/schemas``, or through a property of a component,
    moves classes to ``_internal.py`` as one between components does, so ``--no-treat-dot-as-module`` is recommended;
    one inside a single namespace moves none. A body is in the root module, as a schema outside the components is, but
    one that is only a reference gets no class and closes no cycle, and one that is an enum counts as an inline enum.
    A variant outside the components that two unions tag differently counts like a component. A schema that a YAML
    anchor puts in two places counts for each, as each gets a class: two extensions, a component and an extension, a
    property and an extension, and the parameters of two operations.

    Of a JSON Schema, the same holds for a schema outside the definitions, the root included (#8312). A property of the
    root that a definition refers to is counted once: an inline object or enum as that, any other as a component.
    Generation writes no class for the query parameters without the ``parameters`` scope, so a parameter that is a
    reference closes no cycle there (#8313); one that is an inline object, or an allOf of two models, gets a class whose
    references do.
    """
    _recommend(
        tmp_path,
        capsys,
        ["--input", source, *args, "--target-python-version", "3.14"],
        inputs=_inputs(INPUT_PATH / source),
    )


@pytest.mark.parametrize(
    ("inputs", "args", "mode"),
    [
        pytest.param([INPUT_PATH / "events_inline_trait_headers.yaml"], [], ("quick",), id="asyncapi"),
        pytest.param(
            [INPUT_PATH / "events_inline_trait_headers.yaml"], ["--output-format", "json"], ("quick",), id="json"
        ),
        pytest.param([INPUT_PATH / "events_inline_trait_headers.yaml"], [], (), id="default-mode"),
        pytest.param(
            [INPUT_PATH / "events.yaml", INPUT_PATH / "events_inline_trait_headers.yaml"],
            ["--diff-against", "events_inline_trait_headers.yaml", "--output", "models.py"],
            (),
            id="diff-against",
        ),
        pytest.param([DATA_PATH / "openapi" / "ref_sibling_cycle_description.yaml"], [], ("quick",), id="openapi"),
        pytest.param(
            [INPUT_PATH / "events_message_headers.yaml", INPUT_PATH / "events_message_headers_previous.yaml"],
            ["--diff-against", "events_message_headers_previous.yaml", "--output", "models.py"],
            ("full",),
            id="diff-against-changes",
        ),
        pytest.param(
            [INPUT_PATH / "events_message_headers_previous.yaml", INPUT_PATH / "events_message_headers.yaml"],
            ["--diff-against", "events_message_headers.yaml", "--output", "models.py"],
            ("full",),
            id="input-without-changes",
        ),
    ],
)
def test_recommend_options_measures_with_the_preset(
    inputs: list[Path], args: list[str], mode: tuple[str, ...], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Measure a schema the configuration cannot generate on a generation with the preset, and say so (#8308).

    The counts and the options that follow from them are those of that generation, also in the default mode, which
    needs the size of the input, and for a --diff-against document. Where only that document stops the current
    configuration, it stays rejected and the report ends with the changes from its names of the input (#8318); where the
    input does, there are no names and no such section.
    """
    _recommend(
        tmp_path,
        capsys,
        ["--input", inputs[0].name, "--target-python-version", "3.14", *args],
        inputs=_inputs(*inputs),
        mode=mode,
    )


def test_recommend_options_reads_consts_at_roots(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Suggest --read-const-at-roots for the definitions that hold a const and no type (#7714).

    The count has no `type`, `$ref`, `enum`, array, combinator or map keyword beside the const: the string const of a
    definition counts too, since a msgspec model writes it as any value without the option.
    """
    _recommend(
        tmp_path,
        capsys,
        ["--input", "const_roots.json", "--preset", "standard-py314-20261216"],
        inputs={"const_roots.json": DATA_PATH / "jsonschema" / "const_roots.json"},
    )


def test_recommend_options_quotes_arguments(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _recommend(
        tmp_path,
        capsys,
        ["--input", "schema's.yaml", "--output-format", "json"],
        inputs={"schema's.yaml": INPUT_PATH / "titled_variants.yaml"},
    )


def test_recommend_options_reads_each_container_once(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = DATA_PATH / "generation_platform" / "targets" / "spec" / "input-cycle-list.yaml"
    _recommend(
        tmp_path,
        capsys,
        ["--input", source.name, "--input-file-type", "openapi", "--target-python-version", "3.14"],
        inputs=_inputs(source),
        mode=(),
    )


@pytest.mark.parametrize(
    ("source", "args"),
    [
        pytest.param("integer_component_schema.yaml", [], id="component"),
        pytest.param("integer_path.yaml", ["--openapi-scopes", "paths"], id="path"),
        pytest.param("integer_webhook.yaml", ["--openapi-scopes", "webhooks"], id="webhook"),
        pytest.param("integer_asyncapi_channel.yaml", [], id="asyncapi-channel"),
    ],
)
def test_recommend_options_reports_keys_that_are_no_strings_as_not_measured(
    source: str, args: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _recommend(tmp_path, capsys, ["--input", source, *args], inputs={source: DATA_PATH / "malformed" / source})


def test_recommend_options_rejects_asyncapi_component_keys_that_are_no_strings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = "integer_asyncapi_component.yaml"
    shutil.copy(DATA_PATH / "malformed" / source, tmp_path / source)
    with chdir(tmp_path):
        run_main_with_args(
            ["--input", source, "--recommend-options"],
            expected_exit=Exit.ERROR,
            capsys=capsys,
            expected_stderr="Error at schema path '#/components/schemas/1': name 1 is not a string\n",
            use_builtin_default_formatter=False,
        )


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(DATA_PATH / "malformed" / "additional_operations_list.yaml", id="not-a-mapping"),
        pytest.param(
            DATA_PATH / "generation_platform" / "api_scope" / "reserved-additional-method.json", id="fixed-method"
        ),
    ],
)
def test_recommend_options_reports_invalid_additional_operations_as_not_measured(
    source: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _recommend(tmp_path, capsys, ["--input", source.name, "--openapi-scopes", "api"], inputs={source.name: source})


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("schema_alias_cycle_property.yaml", id="property"),
        pytest.param("schema_alias_cycle_items.yaml", id="items"),
        pytest.param("schema_alias_cycle_all_of.yaml", id="all-of"),
    ],
)
def test_recommend_options_reports_schemas_that_hold_themselves_as_not_measured(
    source: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _recommend(tmp_path, capsys, ["--input", source], inputs={source: DATA_PATH / "malformed" / source})


def test_recommend_options_rejects_unknown_modes(capsys: pytest.CaptureFixture[str]) -> None:
    run_main_with_system_exit(
        ["--input", "api.yaml", "--recommend-options", "fast"],
        expected_code=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains=(
            "argument --recommend-options: unknown mode 'fast'; use --recommend-options without a value"
        ),
    )


@pytest.mark.parametrize(
    ("inputs", "args"),
    [
        pytest.param(
            _inputs(DATA_PATH / "graphql" / "simple-star-wars.graphql"),
            ["--input", "simple-star-wars.graphql", "--input-file-type", "graphql"],
            id="graphql",
        ),
        pytest.param({}, ["--input", "."], id="directory"),
        pytest.param(
            {},
            ["--input-model", "models.py:Pet", "--target-python-version", "3.12"],
            id="input-model",
        ),
    ],
)
def test_recommend_options_without_schema_rules(
    inputs: dict[str, Path], args: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _recommend(tmp_path, capsys, args, inputs=inputs)


def test_recommend_options_from_stdin(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Analyse a schema read from stdin; without a file name, the root class name is left to the user.

    It runs outside any project, so no requires-python sets the target.
    """
    monkeypatch.chdir(tmp_path)
    run_main_and_assert(
        stdin_path=INPUT_PATH / "stdin.json",
        monkeypatch=monkeypatch,
        input_file_type="jsonschema",
        extra_args=["--formatters", "builtin", "--recommend-options", "quick"],
        capsys=capsys,
    )


def test_recommend_options_needs_an_input(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    run_main_with_args(
        ["--recommend-options"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Not Found Input: require `stdin` or arguments `--input`, `--url`, or `--input-model`",
        use_builtin_default_formatter=False,
    )


@pytest.mark.parametrize(
    "args",
    [
        pytest.param([], id="no-lock"),
        pytest.param(["--update-lock"], id="update-lock"),
    ],
)
def test_recommend_options_from_url(
    args: list[str],
    mock_httpx_get: HttpxGetMockFactory,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    url = "https://api.example.com/specs/api.yaml?token=secret"
    mock_httpx_get(MockHttpxResponse(url, INPUT_PATH / "api.yaml"))
    _recommend(
        tmp_path,
        capsys,
        ["--url", url, "--http-headers", "Authorization: Bearer secret", "--target-python-version", "3.14", *args],
    )


def test_recommend_options_requires_the_remote_lock(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with chdir(tmp_path):
        run_main_with_args(
            ["--url", "https://api.example.com/specs/api.yaml", "--locked", "--recommend-options"],
            expected_exit=Exit.ERROR,
            capsys=capsys,
            expected_stderr_contains="Remote lock file not found: ",
            use_builtin_default_formatter=False,
        )


@pytest.mark.parametrize(
    ("project", "args"),
    [
        pytest.param("project_changes", [], id="changes"),
        pytest.param("project_current", [], id="current"),
        pytest.param(
            "project_changes",
            ["--preset", "standard-py314-20261015"],
            id="preset-argument",
        ),
        pytest.param("project_profile", ["--profile", "api"], id="profile"),
        pytest.param("project_changes", ["--profile", ""], id="empty-profile"),
        pytest.param("project_profile_unicode", ["--profile", "ëu"], id="unicode-profile"),
        pytest.param("project_job", ["--job", "api"], id="job"),
        pytest.param(
            "project_changes",
            ["--preset", "standard-py314-20261015", "--output-format", "json"],
            id="preset-argument-json",
        ),
        pytest.param(
            "project_inexpressible",
            ["--preset", "practical-py314-20261104"],
            id="inexpressible-under-preset-argument",
        ),
    ],
)
def test_recommend_options_for_projects(
    project: str, args: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Recommend changes to the pyproject.toml table the command reads, keeping what it already sets.

    An empty profile name selects no profile, so its command and table are those of a run without one. A value of the
    table that a preset on the command line leaves alone, the rules change and no option can set, such as
    infer-union-variant-names = true, is reported with the rule instead of recommended.
    """
    _recommend(
        tmp_path,
        capsys,
        args,
        inputs=_inputs(INPUT_PATH / "api.yaml", INPUT_PATH / project / "pyproject.toml"),
    )


@pytest.mark.parametrize(
    ("pyproject", "args"),
    [
        pytest.param('requires-python = ">=3.12, <4"', [], id="lower-bound"),
        pytest.param(
            'requires-python = "~=3.13.1"\n[tool.datamodel-codegen]\ninput = "api.yaml"', [], id="table-changes"
        ),
        pytest.param('requires-python = ">=3.9"', [], id="older-than-supported"),
        pytest.param('requires-python = "==3.16.*"', [], id="newer-than-supported"),
        pytest.param('requires-python = ">3.11"', [], id="other-form"),
        pytest.param('requires-python = ">=3.12"', ["--target-python-version", "3.13"], id="option-sets-it"),
    ],
)
def test_recommend_options_reads_requires_python(
    pyproject: str, args: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Take the target Python version from requires-python when nothing sets it, and add it to the command and table.

    One lower bound is read, with upper bounds beside it, and clamped to the supported targets; another form, or a
    target an option sets, keeps the note or the option.
    """
    (tmp_path / "pyproject.toml").write_text(f'[project]\nname = "app"\n{pyproject}\n', encoding="utf-8")
    _recommend(
        tmp_path,
        capsys,
        ["--input", "api.yaml", "--input-file-type", "openapi", *args],
        inputs=_inputs(INPUT_PATH / "api.yaml"),
    )


@pytest.mark.parametrize(
    ("args", "expected_stderr"),
    [
        pytest.param(["--check", "--output", "model.py"], "--check", id="check"),
        pytest.param(["--watch"], "--watch", id="watch"),
        pytest.param(
            ["--diff-against", "old.yaml", "--output", "model.py"], "--diff-against in quick mode", id="diff-against"
        ),
        pytest.param(["--all-jobs"], "--all-jobs", id="all-jobs"),
        pytest.param(["--job", "a", "--job", "b"], "more than one --job", id="jobs"),
        pytest.param(["--generate-pyproject-config"], "--generate-pyproject-config", id="pyproject-config"),
        pytest.param(["--generate-cli-command"], "--generate-cli-command", id="cli-command"),
        pytest.param(["--install-skill", "codex"], "--install-skill", id="install-skill"),
        pytest.param(["--list-deprecations"], "--list-deprecations", id="list-deprecations"),
        pytest.param(["--list-experimental"], "--list-experimental", id="list-experimental"),
        pytest.param(["--search-options", "x"], "--search-options", id="search-options"),
    ],
)
def test_recommend_options_rejects_other_commands(
    args: list[str], expected_stderr: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reject options that check, watch, list, install, or generate something else; a recommendation prints only.

    Quick mode generates nothing, so it has no use for a previous version of the input either.
    """
    run_main_with_args(
        ["--input", "api.yaml", *args, "--recommend-options", "quick"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr=f"Error: --recommend-options cannot be used with {expected_stderr}\n",
        use_builtin_default_formatter=False,
    )


@pytest.mark.parametrize(
    ("args", "expected_stderr"),
    [
        pytest.param(
            ["--input", "missing.yaml"],
            "Unable to read the input missing.yaml: No such file or directory\n",
            id="missing",
        ),
        pytest.param(
            ["--input", str(INPUT_PATH / "list.yaml"), "--input-file-type", "openapi"],
            "Unable to read the input as an OpenAPI document: Expected dict, got list\n",
            id="not-a-mapping",
        ),
    ],
)
def test_recommend_options_reports_unreadable_inputs(
    args: list[str], expected_stderr: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with chdir(tmp_path):
        run_main_with_args(
            [*args, "--recommend-options"],
            expected_exit=Exit.ERROR,
            capsys=capsys,
            expected_stderr=expected_stderr,
            use_builtin_default_formatter=False,
        )


def test_recommend_options_reports_invalid_yaml(capsys: pytest.CaptureFixture[str]) -> None:
    run_main_with_args(
        ["--input", str(INPUT_PATH / "invalid.yaml"), "--input-file-type", "openapi", "--recommend-options"],
        expected_exit=Exit.ERROR,
        capsys=capsys,
        expected_stderr_contains="Unable to read the input as an OpenAPI document: ",
        use_builtin_default_formatter=False,
    )


def _printed(args: Sequence[str], capsys: pytest.CaptureFixture[str]) -> str:
    """Run the CLI and return what it printed to stdout; nothing may be printed to stderr."""
    with redirect_stdout(io.StringIO()) as stdout:
        run_main_with_args(args, capsys=capsys, assert_no_stderr=True, use_builtin_default_formatter=False)
    return stdout.getvalue()


@pytest.mark.parametrize(
    ("args", "inputs"),
    [
        pytest.param(["--input", "api.yaml", "--input-file-type", "openapi"], ("api.yaml",), id="text"),
        pytest.param(
            ["--input", "api.yaml", "--input-file-type", "openapi", "--output-format", "json"], ("api.yaml",), id="json"
        ),
        pytest.param(["--job", "api"], ("api.yaml", "project_job/pyproject.toml"), id="job"),
        pytest.param(["--input", "backtick_titles.json"], ("backtick_titles.json",), id="backtick-titles"),
    ],
)
def test_recommend_options_in_prompt(
    args: list[str], inputs: tuple[str, ...], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With --generate-prompt, embed the recommendation in the prompt; the rest of the prompt stays the same.

    The text prompt shows the report before the options, fenced by more backticks than the schema's titles hold, and
    asks to start from its command; the JSON prompt adds the --recommend-options payload as ``recommendation``, valid
    against the prompt, structured-output and recommend-options schemas. The stored output is the difference from the
    prompt without --recommend-options, without line numbers, so that options added to the prompt do not move it.
    """
    for name in inputs:
        shutil.copy(INPUT_PATH / name, tmp_path / Path(name).name)
    prompt = [*args, "--generate-prompt", "Which options keep the class names stable?"]
    with chdir(tmp_path):
        plain = _printed(prompt, capsys)
        combined = _printed([*prompt, "--recommend-options", "quick"], capsys)
    if "json" in args:
        payload = json.loads(combined)
        for kind in ("generate-prompt", "structured-output"):
            jsonschema.validate(payload, json.loads(_printed(["--output-format-json-schema", kind], capsys)))
        schema = json.loads(_printed(["--output-format-json-schema", "recommend-options"], capsys))
        jsonschema.validate(payload["recommendation"], schema)
    diff = difflib.unified_diff(
        plain.splitlines(), combined.splitlines(), "--generate-prompt", "--recommend-options", lineterm=""
    )
    assert_output("".join("@@\n" if line.startswith("@@") else f"{line}\n" for line in diff))


def test_recommend_options_json_schema(capsys: pytest.CaptureFixture[str]) -> None:
    run_main_with_args(
        ["--output-format-json-schema", "recommend-options"],
        capsys=capsys,
        derived_stdout=True,
        use_builtin_default_formatter=False,
    )


def _option_fields() -> set[str]:
    """Return every configuration field and CLI option destination the recommender registry must cover."""
    cli_fields = {name for name, field in Config.model_fields.items() if not field.exclude}
    destinations = {action.dest for action in arg_parser._actions if action.option_strings}
    return cli_fields | set(GenerateConfig.model_fields) | destinations


def _set_by_the_presets() -> set[str]:
    """Return the configuration fields a dated standard preset sets in every context; they need no registry entry."""
    return {
        item.field_name
        for info in get_preset_infos()
        if info.name.value.startswith("standard-")
        for group in info.option_groups
        if not (group.input_file_types or group.output_model_types or group.requires_python_strenum)
        for item in group.config.items()
    }


def _listing(title: str, items: Iterable[str]) -> str:
    return f"{title}: {', '.join(sorted(items)) or 'none'}"


def test_every_option_is_registered_with_the_recommender() -> None:
    registered = set(_rules_data()["options"]) | _set_by_the_presets()
    fields = _option_fields()
    assert_output(
        "\n".join((
            _listing("Options missing from the recommender registry", fields - registered),
            _listing("Registry entries without an option", registered - fields),
            "",
            REGISTRY_GUIDE,
            "",
        )),
    )


def _newest_release() -> str:
    """Return the newest release CHANGELOG.md lists."""
    return re.findall(r"^## \[([^\]]+)\]", CHANGELOG.read_text(encoding="utf-8"), re.MULTILINE)[0]


def _stored_report_texts() -> str:
    """Return the stored reports of the schema fixtures, read through the stored-output index."""
    marks = [mark for mark in test_recommend_options_for_schemas.pytestmark if mark.name == "parametrize"]
    return "\n".join(
        stored_expected(
            EXPECTED_MAIN_PATH / "main_recommend_options" / f"recommend_options_for_schemas[{param.id}].stdout.txt"
        ).read_text(encoding="utf-8")
        for param in marks[0].args[1]
    )


def _rule_problems(data: dict[str, Any], placeholders: set[str], newest_release: str, stored_reports: str) -> list[str]:
    """Return the inconsistencies between the rules, the option registry, the CLI options, and the stored reports."""
    options = data["options"]
    rules = data["rules"]
    rule_fields = {rule["id"]: sorted({*rule.get("set", {}), *rule.get("value_from", {})}) for rule in rules}
    decisions = {
        field: sorted({rule["decision"] for rule in rules if field in rule_fields[rule["id"]]})
        for fields in rule_fields.values()
        for field in fields
    }
    option_strings = {action.dest: action.option_strings for action in arg_parser._actions}
    pending = {field: entry for field, entry in sorted(options.items()) if entry.get("not_recommended") == "pending"}
    return [
        *(
            f"rule {rule['id']} cites an issue or pull request number in {key}; users read the text, so remove it"
            for rule in rules
            for key in ("reason", "caveats", "evidence")
            if ISSUE_NUMBER.search(json.dumps(rule.get(key, ())))
        ),
        *(
            f"rule {rule['id']} has no fixture: no stored report names [{rule['id']}]; add a "
            "test_recommend_options_for_schemas case that fires it"
            for rule in rules
            if f"[{rule['id']}]" not in stored_reports
        ),
        *(
            f"rule {rule['id']} sets {field}; list the rule in options.{field}.rules"
            for rule in rules
            for field in rule_fields[rule["id"]]
            if rule["id"] not in options.get(field, {}).get("rules", ())
        ),
        *(
            f"rule {rule['id']} sets {field}, which has no --{field.replace('_', '-')} option"
            for rule in rules
            for field in rule_fields[rule["id"]]
            if f"--{field.replace('_', '-')}" not in option_strings.get(field, ())
        ),
        *(
            f"{field} is decided by {', '.join(names)}; keep it to one decision"
            for field, names in sorted(decisions.items())
            if len(names) > 1
        ),
        *(
            f"rule {rule['id']} uses the unknown placeholder {{{name}}}"
            for rule in rules
            for text in (rule["reason"], *rule.get("caveats", ()))
            for _, name, _, _ in Formatter().parse(text)
            if name and name not in placeholders
        ),
        *(
            f"options.{field} lists rule {rule_id}, which does not set it"
            for field, entry in sorted(options.items())
            for rule_id in entry.get("rules", ())
            if field not in rule_fields.get(rule_id, ())
        ),
        *(
            f"options.{field} is pending without follow_up and release"
            for field, entry in pending.items()
            if not (entry.get("follow_up") and entry.get("release"))
        ),
        *(
            f"options.{field} is still pending although {entry['release']} is released; give it a rule or a category"
            for field, entry in pending.items()
            if entry.get("release") and Version(newest_release) >= Version(entry["release"])
        ),
    ]


def _mirror_problems(limit: int) -> list[str]:
    """Return the texts that state the full-trial limit without the rule data's value."""
    help_text = next(action.help for action in arg_parser._actions if "--recommend-options" in action.option_strings)
    texts = {
        "the --recommend-options help in arguments.py": str(help_text),
        "the cli-option.recommend-options note in experimental.py": EXPERIMENTAL_FEATURES[
            "cli-option.recommend-options"
        ].note,
        "docs/recommend-options.md": RECOMMEND_DOCS.read_text(encoding="utf-8"),
    }
    return [
        f"{place} does not state full_trial_max_models ({limit}); update it"
        for place, text in texts.items()
        if str(limit) not in text
    ]


def test_recommender_rules_match_the_option_registry(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    shutil.copy(INPUT_PATH / "api.yaml", tmp_path / "api.yaml")
    with chdir(tmp_path):
        run_main_with_args(
            ["--input", "api.yaml", "--output-format", "json", "--recommend-options", "quick"],
            use_builtin_default_formatter=False,
        )
    payload = json.loads(capsys.readouterr().out)
    data = _rules_data()
    problems = [
        *_rule_problems(data, {*payload["signals"], *payload["facts"]}, _newest_release(), _stored_report_texts()),
        *_mirror_problems(data["full_trial_max_models"]),
    ]
    assert_output(
        "\n".join([
            "Rule data problems:",
            *(f"  - {problem}" for problem in problems or ["none"]),
            "",
            REGISTRY_GUIDE,
            "",
        ]),
    )


def test_recommend_options_small_schema_default(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    shutil.copy(INPUT_PATH / "titled_variants.yaml", tmp_path / "titled_variants.yaml")
    with chdir(tmp_path):
        run_main_with_args(
            ["--input", "titled_variants.yaml", "--target-python-version", "3.14", "--recommend-options"],
            capsys=capsys,
            derived_stdout=True,
            assert_no_stderr=True,
            use_builtin_default_formatter=False,
        )


@pytest.mark.parametrize(
    ("inputs", "args", "mode"),
    [
        pytest.param(
            [INPUT_PATH / "store.yaml", INPUT_PATH / "store_previous.yaml"],
            [
                "--input",
                "store.yaml",
                "--diff-against",
                "store_previous.yaml",
                "--output",
                "models.py",
                "--openapi-scopes",
                "schemas",
                "paths",
                "--target-python-version",
                "3.14",
            ],
            (),
            id="diff-against",
        ),
        pytest.param(
            [INPUT_PATH / "api.yaml"],
            ["--input", "api.yaml", "--output-format", "json", "--target-python-version", "3.14"],
            ("full",),
            id="json",
        ),
        pytest.param(
            [INPUT_PATH / "store.yaml"],
            [
                "--input",
                "store.yaml",
                "--input-file-type",
                "openapi",
                "--generate-server",
                "fastapi",
                "--output",
                "app/models.py",
                "--server-output",
                "app/server",
                "--server-package",
                "app.server",
                "--server-model-package",
                "app.models",
            ],
            ("full",),
            id="server-target",
        ),
        pytest.param(
            [INPUT_PATH / "api.yaml"],
            ["--input", "api.yaml", "--output", "models", "--target-python-version", "3.14"],
            ("full",),
            id="package-output",
        ),
        pytest.param(
            [INPUT_PATH / "api.yaml"],
            ["--input", "api.yaml", "--preset", "standard-py314-20261027"],
            ("full",),
            id="preset-argument",
        ),
        pytest.param(
            [INPUT_PATH / "service-config.json"],
            ["--input", "service-config.json", "--target-python-version", "3.14"],
            ("full",),
            id="left-out-option",
        ),
        pytest.param(
            [INPUT_PATH / "many_options.json"],
            ["--input", "many_options.json", "--target-python-version", "3.14"],
            ("full",),
            id="candidate-limit",
        ),
        pytest.param(
            [INPUT_PATH / "numeric_title.json"],
            ["--input", "numeric_title.json", "--target-python-version", "3.14"],
            ("full",),
            id="rejected-candidates",
        ),
        pytest.param(
            [GRAPHQL_INPUT],
            ["--input", "simple-star-wars.graphql", "--input-file-type", "graphql"],
            ("full",),
            id="graphql",
        ),
        pytest.param(
            [],
            ["--input-model", "tests.data.python.input_model.pydantic_models:User", "--target-python-version", "3.12"],
            ("full",),
            id="input-model",
        ),
        pytest.param(
            [INPUT_PATH / "data.json"],
            ["--input", "data.json", "--input-file-type", "json", "--no-use-annotated"],
            ("full",),
            id="json-data",
        ),
        pytest.param(
            [INPUT_PATH / "definitions_and_defs.json"],
            ["--input", "definitions_and_defs.json", "--target-python-version", "3.14"],
            ("full",),
            id="definitions-and-defs",
        ),
        pytest.param(
            [INPUT_PATH / "validation.yaml"],
            ["--input", "validation.yaml", "--target-python-version", "3.14"],
            ("full",),
            id="unconstrained-fields",
        ),
        pytest.param(
            [INPUT_PATH / "schedules.yaml"],
            ["--input", "schedules.yaml", "--output", "models", "--target-python-version", "3.14"],
            ("full",),
            id="unconstrained-fields-per-module",
        ),
        pytest.param(
            [INPUT_PATH / "schedules.yaml"],
            ["--input", "schedules.yaml", "--target-python-version", "3.14"],
            ("full",),
            id="unconstrained-fields-of-the-kept-parse",
        ),
    ],
)
def test_recommend_options_compares_candidates(
    inputs: list[Path],
    args: list[str],
    mode: tuple[str, ...],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Generate the candidate configurations in memory and recommend the one whose class names score best.

    Without a mode, a schema of up to 3000 estimated models is compared. Each option shows the candidates without and
    with it and the class names it changes; the report ends with the changes from the current configuration. Each
    candidate also counts the fields dcg warns it generates without some of their constraints: per module, so
    same-named classes of different modules count apart, and only in the parse whose models the generation keeps,
    such as the repaired single module of dotted keys written to stdout. A schema that holds components under both
    ``definitions`` and ``$defs`` measures the names of both, so a class named after a long ``$defs`` key is a
    component and no problem name.
    """
    _recommend(tmp_path, capsys, args, inputs=_inputs(*inputs), mode=mode)


def test_recommend_options_compares_candidates_for_directories(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Compare the candidates of a directory input, which generation types itself; print nothing on stderr.

    The type the trial read is a note.
    """
    _recommend(
        tmp_path,
        capsys,
        ["--input", "."],
        inputs=_inputs(INPUT_PATH / "catalog.json"),
        mode=("full",),
    )


def test_recommend_options_rejects_candidates_that_fail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Reject each candidate that cannot decode the directory's schema with a one-line reason, not a traceback.

    The schema is written as exact bytes, so the reported byte position is the same on every platform.
    """
    (tmp_path / "schema.json").write_bytes(b'{"title": "Caf\xc3\xa9", "type": "object"}')
    _recommend(
        tmp_path,
        capsys,
        ["--input", ".", "--encoding", "ascii"],
        mode=("full",),
    )


def test_recommend_options_counts_long_numbered_names(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Count a numbered class name over 40 characters as numbered, not only as long.

    Without the short root class name, the long root title makes the numbered names long; that candidate no longer
    beats the recommendation.
    """
    shutil.copy(INPUT_PATH / "build-settings.json", tmp_path / "build-settings.json")
    with chdir(tmp_path):
        run_main_and_assert(
            input_path=Path("build-settings.json"),
            input_file_type="jsonschema",
            extra_args=["--formatters", "builtin", "--target-python-version", "3.14", "--recommend-options", "full"],
            capsys=capsys,
            assert_no_stderr=True,
        )


@pytest.mark.parametrize(
    ("inputs", "args"),
    [
        pytest.param(
            [INPUT_PATH / "large.yaml"],
            ["--input", "large.yaml", "--target-python-version", "3.14"],
            id="large-schema",
        ),
        pytest.param(
            [INPUT_PATH / "large.yaml"],
            [
                "--input",
                "large.yaml",
                "--diff-against",
                "large.yaml",
                "--output",
                "models.py",
                "--target-python-version",
                "3.14",
            ],
            id="large-schema-and-previous",
        ),
        pytest.param(
            [GRAPHQL_INPUT],
            ["--input", "simple-star-wars.graphql", "--input-file-type", "graphql"],
            id="size-unknown",
        ),
    ],
)
def test_recommend_options_default_skips_large_comparisons(
    inputs: list[Path], args: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _recommend(tmp_path, capsys, args, inputs=_inputs(*inputs), mode=())


@pytest.mark.parametrize(
    "stdin",
    [
        pytest.param(INPUT_PATH / "catalog.json", id="schema"),
        pytest.param(INPUT_PATH / "numeric_title.json", id="all-rejected"),
    ],
)
def test_recommend_options_compares_candidates_from_stdin(
    stdin: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Generate the candidates from the schema read once from stdin.

    Without a file name for the root class, a root titled with a number fails every candidate, and the rules'
    recommendation stands.
    """
    run_main_and_assert(
        stdin_path=stdin,
        monkeypatch=monkeypatch,
        input_file_type="jsonschema",
        extra_args=["--formatters", "builtin", "--target-python-version", "3.14", "--recommend-options", "full"],
        capsys=capsys,
        assert_no_stderr=True,
    )


def test_recommend_options_compares_candidates_from_url(
    mock_httpx_get: HttpxGetMockFactory, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    url = "https://api.example.com/specs/catalog.json"
    mock_get = mock_httpx_get(MockHttpxResponse(url, INPUT_PATH / "catalog.json"))
    _recommend(tmp_path, capsys, ["--url", url, "--target-python-version", "3.14"], mode=("full",))
    assert_httpx_get_kwargs(mock_get, call_count=1, expected_url=url)


def test_recommend_options_compares_candidates_while_updating_the_lock(
    mock_httpx_get: HttpxGetMockFactory, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    url = "https://api.example.com/specs/catalog.json"
    mock_get = mock_httpx_get(
        MockHttpxResponse(url, INPUT_PATH / "remote_catalog.json"),
        MockHttpxResponse("https://api.example.com/specs/common.json", INPUT_PATH / "remote_common.json"),
    )
    lock = tmp_path / "datamodel-codegen.lock"
    lock.write_text('{"version": 1, "resources": []}\n', encoding="utf-8")
    _recommend(
        tmp_path,
        capsys,
        ["--url", url, "--update-lock", "--target-python-version", "3.14"],
        mode=("full",),
    )
    assert_httpx_get_kwargs(mock_get, call_count=2, expected_urls=[url, "https://api.example.com/specs/common.json"])
    assert_output(lock.read_text(encoding="utf-8"), name="lock")


def test_recommend_options_compares_candidates_for_projects(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _recommend(
        tmp_path,
        capsys,
        [],
        inputs=_inputs(INPUT_PATH / "api.yaml", INPUT_PATH / "project_changes" / "pyproject.toml"),
        mode=("full",),
    )


@pytest.mark.parametrize(
    ("args", "expected_stderr"),
    [
        pytest.param(
            ["--input", "catalog.json", "--diff-against", "old.yaml"],
            "Error: --diff-against requires --output as a virtual output path to select file or directory layout\n",
            id="diff-against-without-output",
        ),
        pytest.param(
            ["--input", "catalog.json", "--locked", "--lockfile", "missing.lock"],
            "Remote lock file not found: ",
            id="locked",
        ),
        pytest.param(["--input-model", "missing_models:Pet"], "Cannot find module 'missing_models'", id="input-model"),
        pytest.param(
            ["--input", "catalog.json", "--diff-against", "missing.json", "--output", "models.py"],
            "Unable to read --diff-against missing.json: No such file or directory\n",
            id="diff-against-missing",
        ),
        pytest.param(
            ["--input", "catalog.json", "--input-file-type", "openapi", "--generate-server", "fastapi"],
            "Error: --generate-server requires --server-output, --server-package and --server-model-package\n",
            id="server-target-options",
        ),
    ],
)
def test_recommend_options_full_reports_generation_errors(
    args: list[str], expected_stderr: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shutil.copy(INPUT_PATH / "catalog.json", tmp_path / "catalog.json")
    with chdir(tmp_path):
        run_main_with_args(
            [*args, "--recommend-options", "full"],
            expected_exit=Exit.ERROR,
            capsys=capsys,
            expected_stderr_contains=expected_stderr,
            use_builtin_default_formatter=False,
        )


@pytest.mark.parametrize(
    ("documents", "args", "error"),
    [
        pytest.param(
            (INPUT_PATH / "store.yaml", INPUT_PATH / "store_previous_missing_ref.yaml"),
            ["--openapi-scopes", "schemas", "paths"],
            "$ref file not found: ",
            id="openapi",
        ),
        pytest.param(
            (INPUT_PATH / "catalog.json", INPUT_PATH / "numeric_title.json"),
            [],
            "title='2024' is invalid class name.",
            id="jsonschema",
        ),
        pytest.param(
            (INPUT_PATH / "events.yaml", DATA_PATH / "asyncapi" / "external-message-ref.yaml"),
            [],
            "$ref file not found: ",
            id="asyncapi",
        ),
    ],
)
def test_recommend_options_names_the_diff_against_document_generation_refuses(
    documents: tuple[Path, Path], args: list[str], error: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Measure --diff-against by a generation of it, and say it is that document whose generation failed.

    Every input kind ends so when no mode is given; full mode reports the failure on each candidate instead.
    """
    current, previous = documents
    for path in documents:
        shutil.copy(path, tmp_path / path.name)
    with chdir(tmp_path):
        run_main_with_args(
            [
                "--input",
                current.name,
                "--diff-against",
                previous.name,
                "--output",
                "models.py",
                *args,
                "--recommend-options",
            ],
            expected_exit=Exit.ERROR,
            capsys=capsys,
            expected_stderr_contains=f"Generation of --diff-against {previous.name} failed: {error}",
            use_builtin_default_formatter=False,
        )


NAMING_HINT_INPUTS = (
    "naming_hint.yaml",
    "naming_hint_collapsed.yaml",
    "naming_hint_few.yaml",
    "naming_hint_minority.yaml",
    "order.json",
)


def _naming_hints(recorded: Iterable[warnings.WarningMessage]) -> str:
    """Return the naming hints among recorded warnings, one a line, with their category as the command line shows."""
    return "".join(
        f"{item.category.__name__}: {item.message}\n" for item in recorded if item.category is NamingHintWarning
    )


@pytest.mark.parametrize(
    ("input_name", "options", "pyproject", "expected_exit"),
    [
        pytest.param("naming_hint.yaml", [], "", Exit.OK, id="numbered"),
        pytest.param("naming_hint_few.yaml", [], "", Exit.OK, id="below-count"),
        pytest.param("naming_hint_minority.yaml", [], "", Exit.OK, id="below-share"),
        pytest.param("naming_hint_collapsed.yaml", ["--collapse-root-models"], "", Exit.OK, id="collapsed-root"),
        pytest.param("naming_hint.yaml", ["--naming-strategy", "numbered"], "", Exit.OK, id="naming-strategy"),
        pytest.param("naming_hint.yaml", [], 'naming-strategy = "numbered"', Exit.OK, id="pyproject-naming"),
        pytest.param(
            "naming_hint.yaml",
            ["--model-name-map", '{"Order": "Purchase"}'],
            "",
            Exit.OK,
            id="model-name-map",
        ),
        pytest.param("naming_hint.yaml", [], 'model-name-map = {Order = "Purchase"}', Exit.OK, id="pyproject-map"),
        pytest.param("naming_hint.yaml", ["--check"], "", Exit.DIFF, id="check"),
        pytest.param("naming_hint.yaml", ["--diff-against", "naming_hint_few.yaml"], "", Exit.DIFF, id="diff"),
        pytest.param("naming_hint.yaml", ["--output-format", "json"], "", Exit.OK, id="json"),
        pytest.param("naming_hint.yaml", ["--disable-warnings"], "", Exit.OK, id="disable-warnings"),
        pytest.param("naming_hint.yaml", ["--recommend-options"], "", Exit.OK, id="recommend-options"),
    ],
)
def test_naming_hint(
    input_name: str,
    options: list[str],
    pyproject: str,
    expected_exit: Exit,
    tmp_path: Path,
) -> None:
    """Point to --recommend-options after a generation whose class names are mostly numbered collisions.

    The hint needs at least 10 numbered collisions that make one in five classes or more; a collapsed root model keeps
    its name, so the classes named after it are numbered. An explicit naming strategy or model name map, on the
    command line or in pyproject.toml, a check, an input diff, JSON output, disabled warnings, and the candidate runs
    of --recommend-options leave it out; exit codes stay the same.
    """
    for name in NAMING_HINT_INPUTS:
        shutil.copy(INPUT_PATH / name, tmp_path / name)
    if pyproject:
        (tmp_path / "pyproject.toml").write_text(f"[tool.datamodel-codegen]\n{pyproject}\n", encoding="utf-8")
    with chdir(tmp_path), warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", NamingHintWarning)
        run_main_with_args(
            ["--input", input_name, "--input-file-type", "openapi", "--output", "models.py", *options],
            expected_exit=expected_exit,
        )
    assert_output(_naming_hints(recorded))


@pytest.mark.parametrize(
    "selection",
    [
        pytest.param(["--job", "big shop"], id="one-job"),
        pytest.param(["--job", "plain", "--job", "big shop"], id="jobs"),
        pytest.param(["--all-jobs"], id="all-jobs"),
    ],
)
def test_naming_hint_batch_jobs(selection: list[str], tmp_path: Path) -> None:
    for name in NAMING_HINT_INPUTS:
        shutil.copy(INPUT_PATH / name, tmp_path / name)
    (tmp_path / "pyproject.toml").write_text(
        "[tool.datamodel-codegen]\n"
        'input-file-type = "openapi"\n'
        'jobs.plain = {input = "order.json", input-file-type = "jsonschema", output = "plain.py"}\n'
        'jobs."big shop" = {input = "naming_hint.yaml", output = "big_shop.py"}\n'
        'jobs.shop = {input = "naming_hint.yaml", output = "shop.py"}\n',
        encoding="utf-8",
    )
    with chdir(tmp_path), warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", NamingHintWarning)
        run_main_with_args(selection)
    assert_output(_naming_hints(recorded))


@pytest.mark.parametrize(
    ("arguments", "output"),
    [
        pytest.param(["--input", "naming_hint.yaml", "--output", "models.py"], "models.py", id="command"),
        pytest.param(["--job", "shop"], "shop.py", id="one-job"),
    ],
)
def test_naming_hint_as_error(arguments: list[str], output: str, tmp_path: Path) -> None:
    for name in NAMING_HINT_INPUTS:
        shutil.copy(INPUT_PATH / name, tmp_path / name)
    (tmp_path / "pyproject.toml").write_text(
        "[tool.datamodel-codegen]\n"
        'input-file-type = "openapi"\n'
        "disable-timestamp = true\n"
        'jobs.shop = {input = "naming_hint.yaml", output = "shop.py"}\n',
        encoding="utf-8",
    )
    with chdir(tmp_path), warnings.catch_warnings():
        warnings.simplefilter("error", NamingHintWarning)
        run_main_with_args(arguments)
    assert_output((tmp_path / output).read_text(encoding="utf-8"))


def test_naming_hint_not_shown_by_generate(tmp_path: Path) -> None:
    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", NamingHintWarning)
        generate(
            INPUT_PATH / "naming_hint.yaml",
            config=GenerateConfig(input_file_type="openapi", output=tmp_path / "models.py", formatters=["builtin"]),
        )
    assert_output(_naming_hints(recorded))
