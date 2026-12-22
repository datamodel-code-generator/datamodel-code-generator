"""Generated-model conformance policy for invalid payload checks."""

from __future__ import annotations

from fractions import Fraction
from typing import TYPE_CHECKING, Final

from datamodel_code_generator.format import PythonVersion

from .constants import PAYLOAD_TARGET_PYTHON_VERSION, REJECTION_EXCLUDED_CASES
from .models import PayloadBackend, SchemaCase

if TYPE_CHECKING:
    from collections.abc import Iterable

_PAYLOAD_TARGET_PYTHON_VERSION = PythonVersion(PAYLOAD_TARGET_PYTHON_VERSION)

PYDANTIC_V2_REJECTED_MUTATION_CONSTRAINTS: Final[dict[str, str]] = {
    "additionalProperties": "generated pydantic v2 models forbid extra object properties for closed schemas",
    "required": "generated pydantic v2 models require schema-required object properties",
}
PYDANTIC_V2_UNASSERTED_MUTATION_CONSTRAINTS: Final[dict[str, str]] = {
    "additionalItems": "tuple additionalItems semantics are not represented by generated models",
    "allOf": "combined schema applicator semantics need a dedicated generated-model compatibility policy",
    "anyOf": "combined schema applicator semantics need a dedicated generated-model compatibility policy",
    "contains": "contains/minContains/maxContains membership semantics are not represented by generated models",
    "const": "JSON Schema equality semantics can differ from generated Python literal validation",
    "dependentRequired": "object dependency semantics are not represented by generated models",
    "dependentSchemas": "dependent schema applicator semantics are not represented by generated models",
    "dependencies": "draft7 dependencies object dependency semantics are not represented by generated models",
    "else": "if/then/else conditional semantics are not represented by generated models",
    "enum": "JSON Schema equality semantics can differ from generated Python enum and literal validation",
    "exclusiveMaximum": "numeric exclusive upper bounds are not enforced by generated models by default",
    "exclusiveMinimum": "numeric exclusive lower bounds are not enforced by generated models by default",
    "if": "if/then/else conditional semantics are not represented by generated models",
    "maximum": "numeric upper bounds are not enforced by generated models by default",
    "maxItems": "array length upper bounds are not enforced by generated models by default",
    "maxLength": "string length upper bounds are not enforced by generated models by default",
    "maxProperties": "object property-count upper bounds are not enforced by generated models by default",
    "minimum": "numeric lower bounds are not enforced by generated models by default",
    "minItems": "array length lower bounds are not enforced by generated models by default",
    "minLength": "string length lower bounds are not enforced by generated models by default",
    "minProperties": "object property-count lower bounds are not enforced by generated models by default",
    "multipleOf": "numeric multipleOf constraints are not enforced by generated models by default",
    "not": "not applicator semantics are not represented by generated models",
    "oneOf": "combined schema applicator semantics need a dedicated generated-model compatibility policy",
    "pattern": "string pattern constraints are not enforced by generated models by default",
    "patternProperties": "dynamic-key semantics are not represented by generated models",
    "prefixItems": "tuple prefix item semantics are not represented by generated models",
    "propertyNames": "object key-validation semantics are not represented by generated models",
    "then": "if/then/else conditional semantics are not represented by generated models",
    "type": "primitive type strictness differs because generated pydantic v2 models use non-strict types by default",
    "unevaluatedItems": "annotation-dependent array semantics are not represented by generated models",
    "unevaluatedProperties": "annotation-dependent object semantics are not represented by generated models",
    "uniqueItems": "array uniqueness semantics are not represented by generated models",
}

PYDANTIC_V2_DATACLASS_REJECTED_MUTATION_CONSTRAINTS: Final[dict[str, str]] = {
    "additionalProperties": "generated pydantic v2 dataclasses forbid extra object properties for closed schemas",
    "required": "generated pydantic v2 dataclasses require schema-required object properties",
}
PYDANTIC_V2_DATACLASS_UNASSERTED_MUTATION_CONSTRAINTS: Final[dict[str, str]] = {
    **PYDANTIC_V2_UNASSERTED_MUTATION_CONSTRAINTS,
}

MSGSPEC_REJECTED_MUTATION_CONSTRAINTS: Final[dict[str, str]] = {
    "required": "generated msgspec.Struct classes require schema-required object properties",
}
MSGSPEC_UNASSERTED_MUTATION_CONSTRAINTS: Final[dict[str, str]] = {
    **PYDANTIC_V2_UNASSERTED_MUTATION_CONSTRAINTS,
    "additionalProperties": "generated msgspec.Struct classes ignore unknown object properties by default",
}

BACKEND_REJECTED_MUTATION_CONSTRAINTS: Final[dict[PayloadBackend, dict[str, str]]] = {
    PayloadBackend.PYDANTIC_V2: PYDANTIC_V2_REJECTED_MUTATION_CONSTRAINTS,
    PayloadBackend.PYDANTIC_V2_DATACLASS: PYDANTIC_V2_DATACLASS_REJECTED_MUTATION_CONSTRAINTS,
    PayloadBackend.MSGSPEC: MSGSPEC_REJECTED_MUTATION_CONSTRAINTS,
}
BACKEND_UNASSERTED_MUTATION_CONSTRAINTS: Final[dict[PayloadBackend, dict[str, str]]] = {
    PayloadBackend.PYDANTIC_V2: PYDANTIC_V2_UNASSERTED_MUTATION_CONSTRAINTS,
    PayloadBackend.PYDANTIC_V2_DATACLASS: PYDANTIC_V2_DATACLASS_UNASSERTED_MUTATION_CONSTRAINTS,
    PayloadBackend.MSGSPEC: MSGSPEC_UNASSERTED_MUTATION_CONSTRAINTS,
}
PYDANTIC_V2_DATACLASS_BUILTIN_NAME_EXCLUDED_CASES: Final[dict[str, str]] = {
    "jsonschema/builtin_field_names.json": (
        "pydantic dataclass forward-reference evaluation is confused by fields named like builtins"
    ),
    "jsonschema/field_type_collision_rename_type_double.json": (
        "pydantic dataclass forward-reference evaluation is confused by generated field/type name collisions"
    ),
    "jsonschema/has_default_value.json": (
        "pydantic dataclass forward-reference evaluation is confused by fields named like builtins"
    ),
    "jsonschema/space_field_enum.json": (
        "pydantic dataclass forward-reference evaluation is confused by generated enum field aliases"
    ),
    "openapi/builtin_type_field_names.yaml::components.schemas.BuiltinTypeFieldNames": (
        "pydantic dataclass forward-reference evaluation is confused by fields named like builtins"
    ),
}
PYDANTIC_V2_DATACLASS_REGEX_EXCLUDED_CASES: Final[dict[str, str]] = {
    "openapi/pattern_lookaround.yaml::components.schemas.info": (
        "pydantic dataclass schema construction rejects lookaround regex constraints"
    ),
}
PYDANTIC_V2_DATACLASS_MUTABLE_DEFAULT_EXCLUDED_CASES: Final[dict[str, str]] = {
    "jsonschema/has_classvar_extra_set.json": (
        "dataclass output needs default_factory handling for generated mutable defaults"
    ),
    "jsonschema/msgspec_reserved_field_name.json": (
        "dataclass output needs default_factory handling for generated mutable defaults"
    ),
    "jsonschema/pydantic_v2_dataclass_field.json": (
        "dataclass output needs default_factory handling for generated mutable defaults"
    ),
    "jsonschema/root_model_default_value_branches.json": (
        "dataclass output needs default_factory handling for generated mutable defaults"
    ),
    "jsonschema/unique_items_unhashable_default.json": (
        "dataclass output needs default_factory handling for generated mutable defaults"
    ),
    "openapi/allof_partial_override_deeply_nested_array.yaml::components.schemas.Thing": (
        "dataclass output needs default_factory handling for generated mutable defaults"
    ),
    "openapi/allof_partial_override_nested_array_items.yaml::components.schemas.Thing": (
        "dataclass output needs default_factory handling for generated mutable defaults"
    ),
    "openapi/unique_items_default_set.yaml::components.schemas.TestModel": (
        "dataclass output needs default_factory handling for generated mutable defaults"
    ),
}
PYDANTIC_V2_DATACLASS_DEFINITION_RESOLUTION_EXCLUDED_CASES: Final[dict[str, str]] = {
    "jsonschema/collapse_root_models_name_strategy_child.json": (
        "pydantic 2.7 dataclass schema construction cannot resolve generated collapsed-root definitions"
    ),
    "jsonschema/collapse_root_models_name_strategy_complex.json": (
        "pydantic 2.7 dataclass schema construction cannot resolve generated collapsed-root definitions"
    ),
    "jsonschema/collapse_root_models_name_strategy_direct_refs.json": (
        "pydantic 2.7 dataclass schema construction cannot resolve generated collapsed-root definitions"
    ),
    "jsonschema/collapse_root_models_name_strategy_multiple_wrappers.json": (
        "pydantic 2.7 dataclass schema construction cannot resolve generated collapsed-root definitions"
    ),
    "jsonschema/collapse_root_models_name_strategy_nested_wrappers.json": (
        "pydantic 2.7 dataclass schema construction cannot resolve generated collapsed-root definitions"
    ),
    "jsonschema/collapse_root_models_name_strategy_with_inheritance.json": (
        "pydantic 2.7 dataclass schema construction cannot resolve generated collapsed-root definitions"
    ),
}
PYDANTIC_V2_DATACLASS_IMPORT_EXCLUDED_CASES: Final[dict[str, str]] = {
    **PYDANTIC_V2_DATACLASS_BUILTIN_NAME_EXCLUDED_CASES,
    **PYDANTIC_V2_DATACLASS_DEFINITION_RESOLUTION_EXCLUDED_CASES,
    **PYDANTIC_V2_DATACLASS_REGEX_EXCLUDED_CASES,
    **PYDANTIC_V2_DATACLASS_MUTABLE_DEFAULT_EXCLUDED_CASES,
    "jsonschema/discriminator_no_literal.json": (
        "dataclass output cannot import when inherited optional discriminator fields precede required fields"
    ),
    "jsonschema/field_has_same_name.json": (
        "pydantic dataclass forward-reference evaluation is confused by a generated field named Field"
    ),
    "openapi/collapse_nullable_roots.yaml::components.schemas.Holder": (
        "an array of a nullable discriminated oneOf writes Field(None, discriminator=...) inside its TypeAliasType, "
        "and Pydantic 2.12 and later refuse that default at import with UnsupportedFieldAttributeWarning (#8045)"
    ),
    **dict.fromkeys(
        (
            "openapi/deprecated_root_models.yaml::components.schemas.Current",
            "openapi/deprecated_root_models.yaml::components.schemas.LegacyAlias",
            "openapi/deprecated_root_models.yaml::components.schemas.LegacyCodes",
            "openapi/deprecated_root_models.yaml::components.schemas.LegacyEither",
            "openapi/deprecated_root_models.yaml::components.schemas.LegacyId",
            "openapi/deprecated_root_models.yaml::components.schemas.LegacyNull",
            "openapi/deprecated_root_models.yaml::components.schemas.Order",
        ),
        "Pydantic 2.12+ warns at import that deprecated has no effect in the Field of a type alias "
        "(UnsupportedFieldAttributeWarning)",
    ),
}
PYDANTIC_V2_DATACLASS_VALIDATION_EXCLUDED_CASES: Final[dict[str, str]] = {
    "jsonschema/deprecated_dataclass.json": (
        "pydantic dataclass validation emits deprecation warnings that the test suite treats as failures"
    ),
    "jsonschema/field_name_shadows_class_name.json": (
        "pydantic dataclass validation resolves a generated field/type name collision to the field value"
    ),
    "openapi/enum_models.yaml::components.schemas.nestedNullableEnum": (
        "pydantic dataclass schema construction warns for defaults attached to nullable enum aliases"
    ),
    "openapi/allof_with_required_inherited_coverage.yaml::components.schemas.MultipleOfBase": (
        "the generated float multipleOf 0.6 rejects schema-valid values such as 10066330.8, the native float contract "
        "of tests/data/payloads/native_float_multiple_contract.json that the Pydantic v2 acceptance check holds"
    ),
    **dict.fromkeys(
        (
            "jsonschema/enum_const_positions.json",
            "jsonschema/integer_enum_null.json",
            "openapi/single_value_enum_as_const/nullable_branches.yaml::components.schemas.Choice",
        ),
        "Pydantic 2.12+ warns that the Field default of an alias for a null-only enum or a null const beside a "
        "string type is unsupported (UnsupportedFieldAttributeWarning)",
    ),
}
DATACLASS_FIELD_ORDER_EXCLUDED_CASES: Final[dict[str, str]] = {
    "jsonschema/discriminator_no_literal.json": (
        "dataclass-like backends cannot import when inherited optional discriminator fields precede required fields"
    ),
}
MSGSPEC_VALIDATION_EXCLUDED_CASES: Final[dict[str, str]] = {
    "jsonschema/typed_dict_narrowed_keys_python_names.json": (
        "msgspec cannot decode a child struct that redefines a base field under another spelling of its wire name"
    ),
    "jsonschema/collapse_root_models_item_count_aliases.json": (
        "msgspec cannot decode a union of two array aliases with the same items"
    ),
    "jsonschema/read_only_write_only_constrained_root_map.json": (
        "msgspec collapses an object that carries the string keyword minLength, which its type cannot take, to a "
        "dict that rejects the declared property"
    ),
    "jsonschema/type_union_constraints/modeled_root.json": (
        "#6490: the render memo check finds a field render plan that differs from the one computed anew"
    ),
    **dict.fromkeys(
        (
            "jsonschema/allof_outer_constraints/integer_date_time_bounds.json",
            "jsonschema/allof_outer_constraints/number_date_time_bounds.json",
        ),
        "msgspec string date-time mappings cannot represent numeric timestamp bounds",
    ),
    **dict.fromkeys(
        (
            "jsonschema/compound_property_names/enum_oneof.json",
            "jsonschema/compound_property_names/enum_refs.json",
            "jsonschema/compound_property_names/extra_enum_disjoint.json",
            "jsonschema/compound_property_names/extra_enum_then_string.json",
        ),
        "msgspec conversion rejects unions containing multiple string-like key types",
    ),
    "jsonschema/type_union_constraints/enum_field.json": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "jsonschema/enum_names_beside_null.json": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "jsonschema/enum_multiple_of_big_integer.json": (
        "msgspec Enum and Literal values only support integers up to 2**63 - 1"
    ),
    "jsonschema/enum_const_integral_float.json": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "jsonschema/enum_const_non_literal.json": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "jsonschema/enum_value_base_kinds.json": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "jsonschema/msgspec_enum_value_base_kept.json": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values; "
        "test_main_jsonschema_msgspec_enum_value_base_kept decodes the --use-subclass-enum form"
    ),
    **dict.fromkeys(
        (
            "jsonschema/msgspec_enum_diagnostics/nullable.json",
            "jsonschema/nullable_enum_literal_typed_dict.json",
            "jsonschema/preset_enum_shapes.json",
        ),
        "default msgspec output keeps the 0.83.0 None member of enums that list null, which msgspec cannot decode "
        "and generation warns about; test_msgspec_enum_diagnostics_preserve_supported_representations decodes the "
        "--use-msgspec-nullable-enum-alias form",
    ),
    **dict.fromkeys(
        (
            "jsonschema/msgspec_enum_diagnostics/boolean.json",
            "jsonschema/msgspec_enum_diagnostics/boolean_false.json",
            "jsonschema/msgspec_enum_diagnostics/boolean_first_alias.json",
            "jsonschema/msgspec_enum_diagnostics/boolean_integer_alias.json",
            "jsonschema/msgspec_enum_diagnostics/boolean_true.json",
            "jsonschema/msgspec_enum_diagnostics/boolean_untyped.json",
            "jsonschema/msgspec_enum_diagnostics/float.json",
            "jsonschema/msgspec_enum_diagnostics/float_first_alias.json",
            "jsonschema/msgspec_enum_diagnostics/large_aliases.json",
            "jsonschema/msgspec_enum_diagnostics/other_backends.json",
            "jsonschema/msgspec_enum_diagnostics/string_alias_before_boolean.json",
            "jsonschema/msgspec_enum_diagnostics/subclass_bool.json",
            "jsonschema/msgspec_enum_diagnostics/subclass_late.json",
            "jsonschema/msgspec_enum_diagnostics/subclass_rejected.json",
            "jsonschema/msgspec_enum_diagnostics/subclass_reverse.json",
        ),
        "msgspec conversion only supports Enum classes with homogeneous str or int values",
    ),
    **dict.fromkeys(
        (
            "jsonschema/explicit_alias_namespace_inheritance/earlier.json",
            "jsonschema/explicit_alias_namespace_inheritance/later.json",
        ),
        "msgspec Struct cannot combine independent field-bearing base layouts",
    ),
    **dict.fromkeys(
        (
            "jsonschema/allof_constraint_intersections/complex.json",
            "jsonschema/allof_constraint_intersections/metadata.json",
        ),
        "msgspec conversion cannot validate generated empty Enum classes from object or array enum values",
    ),
    **dict.fromkeys(
        (
            "jsonschema/allof_constraint_intersections/scalars_equal.json",
            "jsonschema/allof_constraint_intersections/scalars_partial.json",
        ),
        "msgspec conversion only supports Enum classes with homogeneous str or int values",
    ),
    **dict.fromkeys(
        (
            "jsonschema/custom_template_dependencies_many.json",
            "jsonschema/optional_nested_factory_requirements/union.json",
        ),
        "msgspec conversion requires tagged Struct unions for combined object schemas",
    ),
    "jsonschema/numeric_constraint_precision/large.json": (
        "msgspec Meta cannot represent integer constraints outside its native numeric range"
    ),
    "jsonschema/array_combined.py.json": (
        "msgspec conversion cannot validate generated empty Enum classes from array-valued enum schemas"
    ),
    "jsonschema/all_of_ref_self.json": (
        "msgspec 0.18 cannot evaluate generated null-only union aliases during conversion"
    ),
    "jsonschema/builtin_field_names.json": (
        "msgspec forward-reference evaluation is confused by fields named like builtins"
    ),
    "openapi/builtin_type_field_names.yaml::components.schemas.BuiltinTypeFieldNames": (
        "msgspec forward-reference evaluation is confused by fields named like builtins"
    ),
    "jsonschema/combine_any_of_object.json": (
        "msgspec conversion requires tagged Struct unions for combined object schemas"
    ),
    "jsonschema/combine_one_of_object.json": (
        "msgspec conversion requires tagged Struct unions for combined object schemas"
    ),
    "jsonschema/msgspec_payload_runtime_compatibility.json": (
        "msgspec conversion requires tagged Struct unions, but boolean tag values are not supported"
    ),
    "jsonschema/collapse_root_models_empty_union.json": (
        "msgspec 0.18 cannot evaluate generated null-only union aliases during conversion"
    ),
    "jsonschema/default_factory_nested_model_with_dict.json": (
        "msgspec conversion rejects unions containing multiple dict-like runtime types"
    ),
    **dict.fromkeys(
        (
            "jsonschema/unique_items_union_ref_sibling_2020.json",
            "jsonschema/unique_items_union_ref_sibling_draft7.json",
        ),
        "msgspec conversion rejects unions containing multiple array-like runtime types",
    ),
    "jsonschema/unique_items_union_enum_root.json": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "jsonschema/enum_complex_values_literal.json": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "jsonschema/enum_member_typed_defaults.json": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "jsonschema/enum_object_values.json": (
        "msgspec conversion cannot validate generated empty Enum classes from object-valued enum schemas"
    ),
    "jsonschema/exact_imports_collapse_root_models_module_split_oneof.json": (
        "msgspec conversion requires tagged Struct unions for combined object schemas"
    ),
    "jsonschema/falsy_default_enum_member.json": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "jsonschema/field_has_same_name.json": ("msgspec conversion cannot evaluate generated field/type name collisions"),
    "jsonschema/field_name_shadows_class_name.json": (
        "msgspec conversion cannot evaluate generated field/type name collisions"
    ),
    "jsonschema/field_type_collision_rename_type_double.json": (
        "msgspec conversion cannot evaluate generated field/type name collisions"
    ),
    "jsonschema/has_default_value.json": "msgspec conversion cannot evaluate generated fields named like builtins",
    "openapi/discriminator_float_mapping.yaml::components.schemas.Bar": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "openapi/discriminator_float_mapping.yaml::components.schemas.Foo": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "openapi/enum_models.yaml::components.schemas.Pet": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "openapi/enum_models.yaml::components.schemas.version": (
        "msgspec conversion does not accept nullable enum aliases generated from OpenAPI schemas"
    ),
    "jsonschema/oneof_const_enum_bool.json": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "jsonschema/oneof_const_enum_float.json": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "jsonschema/oneof_const_enum_object.yaml": (
        "msgspec conversion cannot validate generated empty Enum classes from object-valued const schemas"
    ),
    "jsonschema/property_names_anyof_ref.json": (
        "msgspec conversion rejects unions containing multiple string Enum types"
    ),
    "jsonschema/property_names_ref_enum.json": (
        "msgspec conversion does not support generated property-name Enum key aliases"
    ),
    "jsonschema/ref_type_has_null.json": (
        "msgspec 0.18 cannot evaluate generated null-only union aliases during conversion"
    ),
    "jsonschema/recursive_ref.json": "msgspec conversion cannot evaluate generated recursive Struct aliases",
    "jsonschema/recursive_ref_in_defs.json": ("msgspec conversion cannot evaluate generated recursive Struct aliases"),
    "jsonschema/recursive_ref_no_anchor.json": (
        "msgspec conversion cannot evaluate generated recursive Struct aliases"
    ),
    "jsonschema/special_enum.json": (
        "msgspec conversion only supports Enum classes with homogeneous str or int values"
    ),
    "jsonschema/space_field_enum.json": (
        "msgspec conversion cannot evaluate generated enum field/type name collisions"
    ),
    "jsonschema/strict_types_matrix.json": (
        "msgspec generation warns that it leaves Decimal bounds out of Meta; "
        "test_main_msgspec_meta_unsupported_types decodes such models"
    ),
    "jsonschema/anyof_const_with_constraints.json": (
        "msgspec generation warns that it leaves the constraints of union members of one type out of Meta; "
        "test_main_msgspec_union_member_constraints decodes such models"
    ),
    **dict.fromkeys(
        (
            "jsonschema/msgspec_nested_unions.json",
            "jsonschema/type_alias_forward_ref.json",
        ),
        "msgspec generation warns that msgspec cannot decode their unions of untagged Struct types; "
        "test_main_msgspec_nested_unions pins the warning",
    ),
    "jsonschema/invalid_model_name.json": (
        "msgspec conversion does not accept nullable alias shapes generated for this schema"
    ),
    "jsonschema/msgspec_null_field.json": (
        "msgspec conversion does not accept null-only field aliases generated from JSON Schema"
    ),
    "jsonschema/person.json": ("msgspec conversion does not accept nullable alias shapes generated for this schema"),
    "jsonschema/pydantic_v2_dataclass_field.json": (
        "msgspec conversion rejects fractional multipleOf constraint metadata for scalar fields"
    ),
    "jsonschema/use_decimal_for_multiple_of.json": (
        "msgspec conversion rejects fractional multipleOf constraint metadata for scalar fields"
    ),
    "openapi/msgspec_oneof_with_null.yaml::components.schemas.Model": (
        "msgspec conversion rejects nullable oneOf metadata attached to generated aliases"
    ),
    "openapi/type_mappings_byte_to_binary.yaml::components.schemas.Foo": (
        "msgspec conversion treats binary string mappings as strict bytes while JSON Schema treats encoding as "
        "annotation"
    ),
    "jsonschema/pydantic_v2_model_default_dict_non_empty.json": (
        "msgspec default_factory conversion does not preserve dict-of-model defaults for payload construction"
    ),
    "jsonschema/reduce_duplicate_field_types.json": (
        "msgspec conversion requires tagged Struct unions for combined object schemas"
    ),
    **dict.fromkeys(
        (
            "jsonschema/ref_merge_additional_properties.json",
            "jsonschema/ref_merge_field_metadata.json",
        ),
        "msgspec generation warns that it leaves Literal lengths out of Meta; "
        "test_main_msgspec_meta_unsupported_types decodes such models",
    ),
    "jsonschema/reuse_model_collapse_root_models_constraints.json": (
        "msgspec conversion requires tagged Struct unions for combined object schemas"
    ),
    "jsonschema/root_model_with_additional_properties.json": (
        "msgspec conversion requires tagged Struct unions for combined object schemas"
    ),
    "jsonschema/json_pointer.json": ("msgspec conversion requires tagged Struct unions for combined object schemas"),
    "jsonschema/nested_json_pointer.json": (
        "msgspec conversion requires tagged Struct unions for combined object schemas"
    ),
    "jsonschema/object_has_one_of.json": (
        "msgspec conversion requires tagged Struct unions for combined object schemas"
    ),
    "jsonschema/lookaround_anyof_nullable.json": (
        "msgspec conversion rejects generated lookaround regex metadata in non-string containers"
    ),
    "jsonschema/lookaround_dict.json": (
        "msgspec conversion rejects generated lookaround regex metadata in non-string containers"
    ),
    "jsonschema/lookaround_mixed_constraints.json": (
        "msgspec conversion rejects generated lookaround regex metadata in non-string containers"
    ),
    "jsonschema/lookaround_union_types.json": (
        "msgspec conversion rejects generated lookaround regex metadata in non-string containers"
    ),
    "jsonschema/nested_lookaround_array.json": (
        "msgspec conversion rejects generated lookaround regex metadata in non-string containers"
    ),
    "openapi/pattern_lookaround.yaml::components.schemas.info": (
        "msgspec conversion rejects generated lookaround regex metadata in non-string containers"
    ),
}
MSGSPEC_TYPE_STATEMENT_VALIDATION_EXCLUDED_CASES: Final[dict[str, str]] = {
    "jsonschema/unique_items_schema_validators.json": (
        "msgspec conversion rejects unions containing multiple array-like runtime types"
    ),
    "jsonschema/unique_items_union_ref_mapping_root.json": (
        "msgspec conversion rejects unions containing multiple dict-like runtime types"
    ),
}
MSGSPEC_LEGACY_ALIAS_VALIDATION_EXCLUDED_CASES: Final[dict[str, str]] = {
    "jsonschema/compound_property_names/ref_then_any.json": (
        "msgspec conversion cannot resolve forward references in assignment-based property-name aliases"
    ),
    "openapi/read_only_write_only_variant_graph.yaml::components.schemas.ForwardDictKeyMap": (
        "msgspec conversion cannot resolve the forward reference of a dict value in an assignment-based alias"
    ),
}
BACKEND_FULL_MATRIX_EXCLUDED_CASES: Final[dict[PayloadBackend, dict[str, str]]] = {
    PayloadBackend.PYDANTIC_V2_DATACLASS: {
        **PYDANTIC_V2_DATACLASS_IMPORT_EXCLUDED_CASES,
        **PYDANTIC_V2_DATACLASS_VALIDATION_EXCLUDED_CASES,
    },
    PayloadBackend.MSGSPEC: {
        **DATACLASS_FIELD_ORDER_EXCLUDED_CASES,
        **MSGSPEC_VALIDATION_EXCLUDED_CASES,
    },
}
BACKEND_ACCEPTANCE_EXCLUDED_CASES: Final[dict[PayloadBackend, dict[str, str]]] = BACKEND_FULL_MATRIX_EXCLUDED_CASES
BACKEND_REJECTION_EXCLUDED_CASES: Final[dict[PayloadBackend, dict[str, str]]] = {
    **BACKEND_FULL_MATRIX_EXCLUDED_CASES,
    PayloadBackend.MSGSPEC: {
        **BACKEND_FULL_MATRIX_EXCLUDED_CASES[PayloadBackend.MSGSPEC],
        "openapi/discriminator_reuse_variant_base_fields.yaml::components.schemas.Holder": (
            "msgspec checks the tag of a tagged Struct only where it decodes a union, so the lone variant of a "
            "discriminated oneOf takes a payload without its tag"
        ),
        "jsonschema/nested_unique_item_sets.json": (
            "the payloads of arrays of unique arrays of objects are large enough that Hypothesis stops the run with "
            "its data_too_large health check (9 of 29 inputs fit), which the msgspec rejection test does not suppress"
        ),
    },
    PayloadBackend.PYDANTIC_V2_DATACLASS: {
        **BACKEND_FULL_MATRIX_EXCLUDED_CASES[PayloadBackend.PYDANTIC_V2_DATACLASS],
        "openapi/inherited_dataclass_config/schema.yaml::components.schemas.a.Two": (
            "a class with two bases takes the extra of its first base, so the allOf of an open and a closed object "
            "takes an unknown key (#7589)"
        ),
    },
}
DATACLASSES_FULL_MATRIX_EXCLUSION_REASON: Final[str] = (
    "plain dataclasses remain representative because native construction has no JSON Schema runtime validation"
)
PAYLOAD_VALIDATION_BACKENDS: Final[tuple[PayloadBackend, ...]] = (
    PayloadBackend.PYDANTIC_V2,
    PayloadBackend.PYDANTIC_V2_DATACLASS,
    PayloadBackend.MSGSPEC,
)
MSGSPEC_BINARY_FORMAT_EXCLUSION_REASON: Final[str] = (
    "msgspec conversion treats binary format strings as strict bytes while JSON Schema treats format as annotation"
)
MSGSPEC_FRACTIONAL_MULTIPLE_OF_EXCLUSION_REASON: Final[str] = (
    "msgspec conversion rejects schema-valid float values for fractional multipleOf metadata"
)
MSGSPEC_OPTIONAL_NULL_ONLY_EXCLUSION_REASON: Final[str] = (
    "msgspec conversion treats optional null-only properties as omitted-only Unset fields"
)
MSGSPEC_REFUSED_PROPERTY_NAME_EXCLUSION_REASON: Final[str] = (
    "msgspec generation refuses a renamed field name that holds a backslash, a double quote or a control character"
)
SCHEMA_KEYWORD_KINDS: Final[dict[str, str]] = {
    **dict.fromkeys(
        {
            "additionalItems",
            "additionalProperties",
            "allOf",
            "anyOf",
            "contains",
            "contentSchema",
            "else",
            "if",
            "items",
            "not",
            "oneOf",
            "prefixItems",
            "propertyNames",
            "then",
            "unevaluatedItems",
            "unevaluatedProperties",
        },
        "schema",
    ),
    **dict.fromkeys(
        {
            "$defs",
            "definitions",
            "dependentSchemas",
            "patternProperties",
            "properties",
        },
        "schema_map",
    ),
    "dependencies": "dependencies",
    "components": "components",
}
"""How each keyword that holds schemas holds them.

``components`` holds, under ``schemas``, the OpenAPI components that an OpenAPI case references, which its schema
reads like ``$defs``.
"""


def _schema_keyword_kind(keyword: object) -> str | None:
    if not isinstance(keyword, str):
        return None
    return SCHEMA_KEYWORD_KINDS.get(keyword)


def _iter_keyword_schema_nodes(keyword: object, value: object) -> Iterable[dict[str, object]]:
    """Yield child schemas for JSON Schema keywords that carry subschemas."""
    match _schema_keyword_kind(keyword):
        case "schema":
            yield from _iter_schema_nodes(value)
            return
        case "schema_map":
            if not isinstance(value, dict):
                return
            for subschema in value.values():
                yield from _iter_schema_nodes(subschema)
            return
        case "dependencies":
            if not isinstance(value, dict):
                return
            for dependency in value.values():
                if isinstance(dependency, dict):
                    yield from _iter_schema_nodes(dependency)
            return
        case "components":
            yield from _iter_keyword_schema_nodes("$defs", value.get("schemas") if isinstance(value, dict) else None)
        case _:
            return


def _iter_schema_nodes(schema: object) -> Iterable[dict[str, object]]:
    """Yield nested JSON Schema objects."""
    match schema:
        case dict() as mapping:
            yield mapping
            for keyword, value in mapping.items():
                yield from _iter_keyword_schema_nodes(keyword, value)
            return
        case list() | tuple() as values:
            for item in values:
                yield from _iter_schema_nodes(item)
            return
        case _:
            return


def _schema_types(schema: dict[str, object]) -> frozenset[str]:
    """Return the normalized string values from a schema's type keyword."""
    match schema.get("type"):
        case str() as schema_type:
            return frozenset((schema_type,))
        case list() | tuple() as schema_types:
            return frozenset(schema_type for schema_type in schema_types if isinstance(schema_type, str))
    return frozenset()


def _is_null_only_schema(schema: object) -> bool:
    if not isinstance(schema, dict):
        return False

    match _schema_types(schema):
        case schema_types if schema_types == {"null"}:
            return True
        case _:
            return schema.get("enum") == [None] or ("const" in schema and schema["const"] is None)


def _has_optional_null_only_property(schema: dict[str, object]) -> bool:
    """Return whether an object schema has a non-required property that only accepts null."""
    if not isinstance(properties := schema.get("properties"), dict):
        return False

    required = schema.get("required", ())
    required_properties = set(required) if isinstance(required, list | tuple | set) else set()
    return any(
        isinstance(property_name, str)
        and property_name not in required_properties
        and _is_null_only_schema(property_schema)
        for property_name, property_schema in properties.items()
    )


def _has_binary_format(schema: dict[str, object]) -> bool:
    """Return whether a string schema, or one without a type (beside a ``$ref``), uses the binary format annotation."""
    return schema.get("format") == "binary" and (not (types := _schema_types(schema)) or "string" in types)


def _has_msgspec_refused_property_name(schema: dict[str, object]) -> bool:
    """Return whether an object schema has a property msgspec generation refuses to rename (an error, not a model).

    msgspec cannot rename a field to a name that holds a backslash, a double quote or a control character.
    """
    return isinstance(properties := schema.get("properties"), dict) and any(
        isinstance(name, str) and any(character in '\\"' or ord(character) < 0x20 for character in name)
        for name in properties
    )


def _has_fractional_number_multiple_of(schema: dict[str, object]) -> bool:
    """Return whether a number schema uses fractional multipleOf metadata."""
    if (multiple_of := schema.get("multipleOf")) is None:
        return False

    if (schema_types := _schema_types(schema)) and schema_types.isdisjoint({"integer", "number"}):
        return False

    try:
        return Fraction(str(multiple_of)).denominator != 1
    except (TypeError, ValueError):
        return False


def _msgspec_schema_exclusion_reason(case: SchemaCase) -> str | None:
    """Return a schema-derived msgspec compatibility exclusion reason; an OpenAPI case is read with its components."""
    for schema in _iter_schema_nodes(case.source_schema):
        match schema:
            case _ if _has_optional_null_only_property(schema):
                return MSGSPEC_OPTIONAL_NULL_ONLY_EXCLUSION_REASON
            case _ if _has_binary_format(schema):
                return MSGSPEC_BINARY_FORMAT_EXCLUSION_REASON
            case _ if _has_fractional_number_multiple_of(schema):
                return MSGSPEC_FRACTIONAL_MULTIPLE_OF_EXCLUSION_REASON
            case _ if _has_msgspec_refused_property_name(schema):
                return MSGSPEC_REFUSED_PROPERTY_NAME_EXCLUSION_REASON
            case _:
                continue
    return None


def _msgspec_type_statement_exclusion_reason(
    case: SchemaCase,
    target_python_version: PythonVersion = _PAYLOAD_TARGET_PYTHON_VERSION,
) -> str | None:
    """Return msgspec exclusions specific to the generated alias syntax."""
    if not target_python_version.has_type_statement:
        return MSGSPEC_LEGACY_ALIAS_VALIDATION_EXCLUDED_CASES.get(case.id)
    return MSGSPEC_TYPE_STATEMENT_VALIDATION_EXCLUDED_CASES.get(case.id)


def _backend_schema_exclusion_reason(case: SchemaCase, backend: PayloadBackend) -> str | None:
    """Return dynamic full-matrix exclusions derived from schema/runtime semantics."""
    match backend:
        case PayloadBackend.MSGSPEC:
            if reason := _msgspec_type_statement_exclusion_reason(case):
                return reason
            return _msgspec_schema_exclusion_reason(case)
        case _:
            return None


def rejected_mutation_constraints(backend: PayloadBackend) -> frozenset[str]:
    """Return mutation constraints asserted for a backend."""
    return frozenset(BACKEND_REJECTED_MUTATION_CONSTRAINTS.get(backend, {}))


def rejected_mutation_reason(constraint: str, backend: PayloadBackend = PayloadBackend.PYDANTIC_V2) -> str | None:
    """Return the policy reason for generated-model rejection."""
    return BACKEND_REJECTED_MUTATION_CONSTRAINTS.get(backend, {}).get(constraint)


def backend_acceptance_exclusion_reason(case: SchemaCase, backend: PayloadBackend) -> str | None:
    """Return why a backend acceptance case is outside the full scheduled matrix."""
    if backend is PayloadBackend.DATACLASSES:
        return DATACLASSES_FULL_MATRIX_EXCLUSION_REASON
    if reason := BACKEND_ACCEPTANCE_EXCLUDED_CASES.get(backend, {}).get(case.id):
        return reason
    if reason := _backend_schema_exclusion_reason(case, backend):
        return reason
    return None


def backend_rejection_exclusion_reason(case: SchemaCase, backend: PayloadBackend) -> str | None:
    """Return why a backend rejection case is outside the full scheduled matrix.

    A case the Pydantic v2 rejection check leaves out is left out here too: its reasons are the case's (an oracle with
    no mutation to draw, a model that keeps an optional tag or property), whichever backend writes the model.
    """
    if reason := BACKEND_REJECTION_EXCLUDED_CASES.get(backend, {}).get(case.id):
        return reason
    if reason := REJECTION_EXCLUDED_CASES.get(case.id):
        return reason
    if reason := _backend_schema_exclusion_reason(case, backend):
        return reason
    return None
