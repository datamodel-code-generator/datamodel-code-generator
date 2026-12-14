"""The render preparation passes (L6, ``RENDER_PREPARATION``): what the models take once every decision is written.

Each pass is a function of the parser and the state of one output module (``_PreparedModule``, as
``_process_single_module`` left it) or of every module (``_FinalizeState``, of ``_finalize_modules``), called from the
pipeline tables of ``parser/_passes/_tables.py``; the parser comes in through ``RenderPrepHost``, which ``Parser``
satisfies structurally. Constructor ordering also runs early, in the module body, under the form of
``--order-constructor-fields-by final-names`` off.
"""

from __future__ import annotations

import dataclasses
from itertools import chain, takewhile
from typing import TYPE_CHECKING, Any, Final, TypeAlias, cast

from typing_extensions import Protocol

from datamodel_code_generator._container_kinds import GENERIC_CONTAINERS, ITEM_CONTAINERS, MAPPINGS, SETS
from datamodel_code_generator._graph import reach, reaching
from datamodel_code_generator._graph_links import type_children
from datamodel_code_generator._message_text import english_list, for_count
from datamodel_code_generator._model_keys import model_key_of
from datamodel_code_generator._records import record
from datamodel_code_generator._reference_graph import EdgeKind, GraphSnapshot, GroupGraph, walk_graph
from datamodel_code_generator._requirements import pydantic_target_meets, python_target_meets
from datamodel_code_generator.enums import DefaultValueType
from datamodel_code_generator.model._decisions.assignment import requires_value
from datamodel_code_generator.model._decisions.hashability import set_items_may_keep_builtin_hash
from datamodel_code_generator.model._decisions.union_assembly import FLATTENED, MemberFacts, assemble_union
from datamodel_code_generator.model._render_plan import RENDER_READY
from datamodel_code_generator.model.base import (
    _UNTAKEN,
    DataModel,
    _built_sources,
    _BuiltModel,
    _class_body_fields,
    _default_named_copies,
    _default_parts,
    _default_state,
    _DefaultConstruction,
    _effective_field_owners,
    _field_source_name,
    _hint_body_named_types,
    _hint_types_beyond_fields,
    _model_key_of_model,
    _model_of_reference,
    _renamed_default,
    get_effective_fields,
    ordering_constructor_fields,
    set_item_models_keeping_builtin_hash,
)
from datamodel_code_generator.model.enum import Enum, Member
from datamodel_code_generator.model.type_alias import TypeAliasBase, TypeStatement
from datamodel_code_generator.parser._graph_ids import keyed_models
from datamodel_code_generator.parser._imports_plan import ImportProducer
from datamodel_code_generator.parser._passes._default_reading import (
    DefaultConstructionHost,
    PydanticValidation,
    RuntimeConstruction,
    SelectedValues,
    copied_items,
    copied_mapping,
    deserialized_value,
    read_default,
)
from datamodel_code_generator.parser._passes._import_binding import (
    ModuleImportTarget,
    ReferenceExpressionHost,
    import_references,
)
from datamodel_code_generator.parser._passes._shared import (
    ConstructorInfoHost,
    GenerationStoreHost,
    ImportOptionsHost,
    ModuleMembersHost,
    OutputOptionsHost,
    RecursionFactsHost,
    RootModelTypeHost,
    RuntimeExpressionFlagsHost,
    UnusedModels,
    _context_models,
    _forward_enum_member_literals,
    _hidden_type_names,
    _ModelPositions,
    _named_data_types,
    _unwrap_type_alias,
    assignment_facts_of,
    constructor_base_models,
    definition_reads,
    get_constructor_conflicts,
    get_constructor_field_adjustment,
    get_inherited_constructor_info,
    has_import_override,
    module_member_keys,
    normalize_default_value_constraints,
    register_runtime_expression,
    required_fields_a_default_lacks,
    resolve_default_value_descriptor,
    run_unused_models,
    takes_positional_place,
)
from datamodel_code_generator.parser._passes._warnings import warn_as_parser_base
from datamodel_code_generator.parser._type_overrides import written_classes, written_members
from datamodel_code_generator.python_literal import (
    PythonCode,
    PythonRuntimeExpression,
    _LogicalDefault,
    _text_constructor_expression,
    _UnrepresentableDefault,
    represent_python_value,
    runtime_expression_imports,
)
from datamodel_code_generator.types import (
    DataType,
    _copy_data_type,
    _groups_members,
    _written_alias_values,
    type_expr_of,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
    from contextlib import AbstractContextManager

    from typing_extensions import Unpack

    from datamodel_code_generator._model_keys import ModelKey
    from datamodel_code_generator.config import ParserConfig
    from datamodel_code_generator.imports import Imports
    from datamodel_code_generator.model._render_plan import (
        AssignmentFacts,
        FieldRenderPlan,
        NestedFactoryMetadata,
        PlannedField,
        RenderReady,
    )
    from datamodel_code_generator.model.base import DataModelFieldBase
    from datamodel_code_generator.parser._field_rows import FieldCopyFacts, FieldIdentity
    from datamodel_code_generator.parser._graph_ids import KeyedModels
    from datamodel_code_generator.parser._passes._shared import (
        ConstructorPlaces,
        UnusedModelsHolder,
        _ConstructorFieldAdjustment,
        _InheritedConstructorInfo,
    )
    from datamodel_code_generator.parser._passes._state import (
        ModuleContextView,
        ModulePath,
        _FinalizeState,
        _PreparedModule,
    )
    from datamodel_code_generator.parser.generation import GraphBuilder
    from datamodel_code_generator.reference import Reference
    from datamodel_code_generator.types import DataTypeManager, DefaultValueDescriptor

__all__ = [
    "InheritedFieldCopies",
    "RenderPrepHost",
    "assign_module_forward_reference_fields",
    "collect_all_models",
    "collect_live_models",
    "decide_nested_model_default_factories",
    "deserialize_default_value",
    "finalize_rendered_nullability",
    "finalize_sequence_interface",
    "fix_constructor_field_ordering",
    "fix_constructor_field_ordering_bases_first",
    "fix_tag_opt_out_field_ordering",
    "freeze_field_render_plans",
    "mark_set_item_models_hashable",
    "order_constructor_fields_by_decided_nested_factories",
    "prepare_type_alias_fields",
    "set_validate_default_on_fields",
    "settle_module_unused_models",
    "unbind_hidden_type_fields",
    "update_module_type_aliases",
    "validates_structured_default",
    "warn_required_assignments_after_defaults",
]


class RenderPrepHost(
    ConstructorInfoHost,
    RecursionFactsHost,
    ReferenceExpressionHost,
    ModuleMembersHost,
    RuntimeExpressionFlagsHost,
    GenerationStoreHost,
    OutputOptionsHost,
    RootModelTypeHost,
    ImportOptionsHost,
    Protocol,
):
    """The options, run state and hooks of the parser that the render preparation passes read and write."""

    _decimal_default_warning_count: int
    _decimal_default_warning_examples: list[str] | None

    @property
    def _quotes_hidden_types(self) -> bool:
        """Whether annotations are not deferred, so a type that a field hides is written as a string."""

    @property
    def config(self) -> ParserConfig:
        """The parser configuration."""

    @property
    def data_model_field_type(self) -> type[DataModelFieldBase]:
        """The field type of the output."""

    @property
    def data_type_manager(self) -> DataTypeManager:
        """The data type manager of the output."""

    def _copy_model_field(
        self,
        field: DataModelFieldBase,
        *,
        data_type: DataType | None = None,
        register_references: bool = True,
        identity: FieldIdentity | None = None,
        **facts: Unpack[FieldCopyFacts],
    ) -> DataModelFieldBase:
        """Copy a field and its mutable state without copying model references, made with ``identity`` and ``facts``."""

    def _nested_model_default_factory_decision(
        self,
        modules: Sequence[Sequence[DataModel]],
        require_update: Collection[ModelKey],
    ) -> NestedFactoryMetadata:
        """Decide the declaration order and the reference cycles that the nested models' default factories read."""

    def _register_runtime_expression(self) -> None:
        """Mark a parser-owned expression created after the initial import scan."""


_DECIMAL_WARNING_EXAMPLE_LIMIT: Final = 5
_INTEGER_CLASSES: Final = frozenset({"int", "float", "bool"})
"""The classes (``written_classes``) that take an integer physical value: an Avro ``int`` or ``long``.

A ``bool`` member reads an integer as Python and Pydantic do (Pydantic takes 0 and 1), so a logical type mapped to
boolean (``--type-mappings date=boolean``) keeps the encoded integer that main writes.
"""
_BYTES_CLASSES: Final = frozenset({"bytes"})
"""The classes that take a bytes physical value: an Avro ``bytes`` or ``fixed``."""


@record
class InheritedFieldCopies:
    """The written modules that keyword-only copies of inherited fields go to, and how they name other modules."""

    contexts: Sequence[ModuleContextView]
    internal_modules: set[ModulePath]
    model_path_to_module_name: dict[str, str]


def _assigned_key(model: DataModel) -> Callable[[DataModelFieldBase], bool]:
    """Return the sort key that puts the fields the model's class body assigns after the others.

    A field counts as it takes its place in the constructor (``AssignmentFacts.place_assigned``).
    """
    return lambda field: model._field_assignment_facts(field).place_assigned


def _apply_constructor_field_adjustments(
    builder: GraphBuilder,
    model: DataModel,
    first_adjustment: tuple[DataModelFieldBase, _ConstructorFieldAdjustment],
    adjustments: Iterable[tuple[DataModelFieldBase, _ConstructorFieldAdjustment]],
) -> None:
    """Apply exact required-field assignments and keyword-only ordering fixes."""
    enable_model_keyword_only = False
    for field, adjustment in chain((first_adjustment,), adjustments):
        match adjustment:
            case "assignment":
                builder.force_field_assignment(field)
            case _:
                assert adjustment == "keyword_only"
                if model.REQUIRES_MODEL_LEVEL_KW_ONLY:
                    enable_model_keyword_only = True
                else:
                    builder.set_field_extra(field, "kw_only", value=True)
    if enable_model_keyword_only:
        model.enable_model_keyword_only()


def _takes_validated_defaults(source: DataModel, *, root_model_aliases: bool) -> bool:
    """Return whether Pydantic validates a default into a model: no enum, no alias, or a root model alias (option)."""
    return not isinstance(source, Enum) and (not source.is_alias or (root_model_aliases and source.IS_ROOT_MODEL))


def _contains_model_reference(data_type: DataType, *, root_model_aliases: bool = False) -> bool:
    """Check if a data type tree contains any reference to a non-alias model.

    With ``root_model_aliases`` (``--use-validate-default-for-root-model-type-aliases``) a root model written as an
    alias (``Tags = RootModel[list[str]]``) is such a model too, as the root model class it is at runtime.
    """
    stack = [data_type]
    seen: set[int] = set()
    while stack:
        resolved = _unwrap_type_alias(stack.pop())
        resolved_id = id(resolved)
        if resolved_id in seen:
            continue
        seen.add(resolved_id)
        if (
            resolved.reference
            and isinstance(source := resolved.reference.source, DataModel)
            and _takes_validated_defaults(source, root_model_aliases=root_model_aliases)
        ):
            return True
        stack.extend(type_children(resolved))
    return False


def _needs_validate_default(data_type: DataType, *, root_model_aliases: bool = False) -> bool:
    """Check if a field needs validate_default=True to coerce defaults into model instances."""
    return _contains_model_reference(data_type, root_model_aliases=root_model_aliases)


def _applies_default(field: DataModelFieldBase) -> bool:
    """Return whether the default of a field is one that render preparation reads: set, and in effect for the field."""
    return not (requires_value(field) or _default_state(field.default) != "value" or isinstance(field.default, Member))


def validates_structured_default(field: DataModelFieldBase) -> bool:
    """Return whether render preparation writes ``validate_default=True`` for the default of a field.

    It reads the facts that are final at the end of the module loop: the required state, the default and the type.
    The tag plan asks it for the root of a type alias, never for a type that names a root model written as an alias:
    under ``--use-root-model-type-alias`` the only type aliases are the GraphQL scalars and unions, so
    ``--use-validate-default-for-root-model-type-aliases`` changes no answer it gives.
    """
    return _applies_default(field) and _needs_validate_default(field.data_type)


def _is_generic_class_container(data_type: DataType) -> bool:
    """Return whether the type subscripts a generic class, whose arguments mypy resolves eagerly."""
    return data_type in GENERIC_CONTAINERS or (data_type.is_tuple and data_type.use_standard_collections)


def _iter_alias_references(data_type: DataType, *, in_container: bool = False) -> Iterator[tuple[DataModel, bool]]:
    """Yield each referenced deferrable alias with whether a container encloses the reference."""
    in_container = in_container or _is_generic_class_container(data_type)
    if (
        (reference := data_type.reference)
        and isinstance(source := reference.source, DataModel)
        and source.DEFERS_RECURSIVE_TYPE_HINT
    ):
        yield source, in_container
    for child in type_children(data_type):
        yield from _iter_alias_references(child, in_container=in_container)


def _iter_outermost_containers(
    data_type: DataType, wrappers: tuple[DataType, ...] = ()
) -> Iterator[tuple[DataType, tuple[DataType, ...]]]:
    """Yield each container no other container encloses, with the types that wrap it."""
    if _is_generic_class_container(data_type):
        yield data_type, wrappers
        return
    for child in data_type.data_types:
        yield from _iter_outermost_containers(child, (*wrappers, data_type))


def _only_groups_members(data_type: DataType) -> bool:
    """Return whether the type only groups its members, so an enclosing union can hold them directly."""
    return _groups_members(data_type) and not data_type._is_forward_reference


def _flatten_union_members(data_type: DataType, graph_builder: GraphBuilder) -> None:
    """Hoist grouped members and their ``None`` into the union (row ``flattened``), so ruff finds no nested member.

    Ruff rewrites a union with a nested union or a repeated member into a ``|`` chain, which fails at runtime
    once a member is a string. A grouping member is flattened first, so it holds the ``None`` of its members when its
    own union takes it over.
    """
    members = data_type.data_types
    facts: list[MemberFacts] = []
    for member in members:
        if grouping := _only_groups_members(member):
            _flatten_union_members(member, graph_builder)
        facts.append(MemberFacts("grouping" if grouping else "member", null=member.is_optional))
    plan = assemble_union(facts, FLATTENED)
    for index in plan.null_moved:
        members[index]._materialize_render_state("null-moved-to-union")
    if plan.nullable:
        data_type._materialize_render_state("member-null")
    graph_builder.set_nested_data_types(
        data_type,
        [
            nested
            for index in plan.members
            for nested in (members[index].data_types if index in plan.spread else (members[index],))
        ],
    )


def _container_item_aliases(model: DataModel) -> Iterator[DataModel]:
    """Yield the deferrable aliases that the fields of ``model`` reference as a container item."""
    for field in model.fields:
        for target, in_container in _iter_alias_references(field.data_type):
            if in_container:
                yield target


def _alias_reference_cycles(models: Sequence[DataModel]) -> dict[int, int]:
    """Map each alias on a cycle whose every reference is a container item to that cycle."""
    starts = [model for model in models if model.DEFERS_RECURSIVE_TYPE_HINT]
    walk = walk_graph(
        GraphSnapshot.ALIAS_CYCLES, EdgeKind.CONTAINER_ITEM, starts, _model_key_of_model, _container_item_aliases
    )
    cycles = walk.graph.circular_components((EdgeKind.CONTAINER_ITEM,))
    return {id(walk.node_of[key]): index for index, scc in enumerate(cycles) for key in scc}


def _iter_cycle_containers(
    data_type: DataType, cycle: int, cycles: Mapping[int, int], forward_references: Collection[int]
) -> Iterator[tuple[DataType, tuple[DataType, ...], set[bool]]]:
    """Yield each outermost container with its wrappers and whether its cycle references are forward ones."""
    for container, wrappers in _iter_outermost_containers(data_type):
        yield (
            container,
            wrappers,
            {
                id(nested) in forward_references
                for nested in container.all_data_types
                if nested.reference and cycles.get(id(nested.reference.source)) == cycle
            },
        )


def collect_set_item_references(models: list[DataModel]) -> list[Reference]:
    """Collect the references of all types used as set/frozenset items.

    A type alias among them is read as its value too, once, whose models are the set's items.
    """
    read_aliases: set[int] = set()

    def value_types(data_type: DataType) -> Iterable[DataType]:
        if (
            (reference := data_type.reference) is None
            or not isinstance(alias := reference.source, TypeAliasBase)
            or id(alias) in read_aliases
        ):
            return ()
        read_aliases.add(id(alias))
        return (nested for field in alias.fields for nested in field.data_type.all_data_types)

    item_types = (
        nested
        for model in models
        for field in model.fields
        for data_type in field.data_type.all_data_types
        if data_type in SETS
        for item_type in data_type.data_types
        for nested in item_type.all_data_types
    )
    return [
        reference for data_type in reach(item_types, value_types, id) if (reference := data_type.reference) is not None
    ]


def mark_set_item_models_hashable(parser: RenderPrepHost, models: list[DataModel]) -> None:
    """Mark models used as set/frozenset items with hash flag for __hash__ generation, found by model key."""
    set_item_references = collect_set_item_references(models)
    if not set_item_references:
        return
    keyed = keyed_models(models, "set item models")
    set_item_keys = keyed.keys_of(set_item_references)
    set_item_models = [
        model for model in models if model_key_of(model.reference) in set_item_keys and not isinstance(model, Enum)
    ]
    builtin_hash_keys: set[ModelKey] = set()
    if (
        field_value_hashes := parser.data_model_type._FIELD_VALUE_HASHES
    ) is not None and set_items_may_keep_builtin_hash(user_imports=bool(parser.config.additional_imports)):
        builtin_hash_keys = set_item_models_keeping_builtin_hash(set_item_models, field_value_hashes)
    for model in set_item_models:
        if model_key_of(model.reference) not in builtin_hash_keys:
            model.enable_identity_hash()


def set_validate_default_on_fields(
    parser: RenderPrepHost,
    models: Sequence[DataModel],
) -> None:
    """Set validate_default=True on fields with structured defaults needing validation.

    The fields whose output validates an object default that lacks required fields of its model
    (``required_fields_a_default_lacks``) are named in one warning; --omit-incomplete-model-defaults wrote them without
    the default before (``parser/_incomplete_defaults.py``).
    """
    deserialized_default = False
    incomplete: list[str] = []
    root_model_aliases = parser.config.use_validate_default_for_root_model_type_aliases
    builder, import_overrides = parser._graph_builder, parser._import_overrides
    for model in models:
        if isinstance(model, Enum):
            continue
        for model_field in model.fields:
            if not _applies_default(model_field):
                continue
            if model_field.VALIDATES_STRUCTURED_DEFAULTS and (
                lacks := required_fields_a_default_lacks(model_field, _model_of_reference)
            ):
                incomplete.append(_incomplete_model_default(model, model_field, *lacks))
            if (
                _needs_validate_default(model_field.data_type, root_model_aliases=root_model_aliases)
                and model_field.enable_structured_default_validation()
            ):
                builder.set_field_extra(model_field, "validate_default", value=True)
            if (value := deserialize_default_value(parser, model, model_field, import_overrides)) is None:
                continue
            imports = runtime_expression_imports(value)
            builder.set_field_runtime_default(
                model_field, value, tuple(dict.fromkeys((*model_field.runtime_expression_imports, *imports)))
            )
            if imports:
                register_runtime_expression(parser)
                deserialized_default = True
    if deserialized_default:
        normalize_default_value_constraints(
            parser,
            models,
            data_type_manager=parser.data_type_manager,
            import_overrides=import_overrides,
        )
    if incomplete:
        warn_as_parser_base(_incomplete_model_defaults_message(incomplete), UserWarning, stacklevel=2)


def _incomplete_model_default(model: DataModel, field: DataModelFieldBase, target: DataModel, lacked: list[str]) -> str:
    """Describe a field whose default lacks required fields of its model: ``Spec.template ({} lacks 'a' of Pod)``."""
    default, names = represent_python_value(field.default), english_list(map(repr, lacked), "and")
    return f"{model.class_name}.{field.name} ({default} lacks {names} of {target.class_name})"


def _incomplete_model_defaults_message(fields: list[str]) -> str:
    """Return the warning naming the fields whose object default their model rejects, as it lacks required fields."""
    count = len(fields)
    return (
        f"The {for_count(count, 'default')} of {english_list(fields, 'and')} {for_count(count, 'lacks', 'lack')} "
        f"required fields of {for_count(count, 'its model', 'their models')}, which the generated "
        f"{for_count(count, 'model validates', 'models validate')}, so valid input that leaves "
        f"{for_count(count, 'the property', 'such a property')} out fails (JSON Schema does not validate a default). "
        "--omit-incomplete-model-defaults writes such a property without its default."
    )


def deserialize_default_value(
    parser: RenderPrepHost,
    model: DataModel,
    field: DataModelFieldBase,
    import_overrides: dict[str, str] | None,
) -> object | None:
    """Return the default of a field as the Python value its type gives it, None to keep it as it is.

    Where Pydantic validates the default (``validate_default``), the strict types it reaches take the value
    ``read_default`` gives under ``PydanticValidation``; otherwise one backend-declared scalar default under
    ``--deserialize-default-values`` (``deserialize_decimal_default``, which records the warning of a default it
    cannot take). A type whose imports ``import_overrides`` redirect keeps its default.
    """
    if (
        not model.SUPPORTS_DESERIALIZED_DEFAULT_VALUES
        or field.has_default_factory
        or isinstance(field.default, (PythonCode, PythonRuntimeExpression))
    ):
        return None
    if (
        field.extras.get("validate_default") is True
        and (
            value := read_default(
                model,
                field.data_type,
                field.default,
                PydanticValidation(
                    parser.data_type_manager, import_overrides, alias_generator=bool(parser.config.alias_generator)
                ),
            )
        )
        is not field.default
    ):
        return value
    if (resolved := resolve_default_value_descriptor(parser.data_type_manager, field.data_type)) is None:
        return None
    annotation_import, descriptor = resolved
    if has_import_override(import_overrides, annotation_import, descriptor.constructor_import):
        return None
    return deserialize_decimal_default(parser, model, field, descriptor)


def deserialize_decimal_default(
    parser: RenderPrepHost,
    model: DataModel,
    field: DataModelFieldBase,
    descriptor: DefaultValueDescriptor,
) -> object | None:
    """Return the Decimal default of one Decimal recipe after backend classification, or record its warning."""
    default_type = type(field.default)
    if default_type.__module__ == "decimal" and default_type.__name__ == "Decimal":
        # Retain the constructor identity for alias resolution.
        return _text_constructor_expression(descriptor.constructor_import, str(field.default))
    if (
        descriptor.option_kind not in parser.deserialize_default_value_types
        or (value := deserialized_value(descriptor.recipe, descriptor.constructor_import, field.default)) is None
    ):
        record_decimal_default_warning(parser, model, field)
        return None
    return value


def record_decimal_default_warning(parser: RenderPrepHost, model: DataModel, field: DataModelFieldBase) -> None:
    """Record a bounded example set without retaining every affected field."""
    parser._decimal_default_warning_count += 1
    if (examples := parser._decimal_default_warning_examples) is None:
        examples = parser._decimal_default_warning_examples = []
    if len(examples) < _DECIMAL_WARNING_EXAMPLE_LIMIT:
        examples.append(f"{model.class_name}.{field.name or '<root>'}")


def fix_tag_opt_out_field_ordering(
    parser: RenderPrepHost, opted_out: list[DataModel], contexts: Sequence[ModuleContextView]
) -> None:
    """Make keyword-only the structs that opted out of a tag, and those inheriting from them, when they need it.

    A field named like the inherited tag field is then a field of its own after the inherited ones, as the base
    declares the tag field as a class variable instead, so a required one can follow a default. Bases are fixed
    before the structs inheriting from them, as their keyword-only fields are not positional there.
    """
    if not opted_out:
        return
    opted_out_ids = {id(model) for model in opted_out}
    for model, ancestors in sorted(
        (
            (model, ancestors)
            for model in _context_models(contexts)
            if (ancestors := constructor_base_models(parser, model, bases="parsed"))
            and not opted_out_ids.isdisjoint(map(id, (model, *ancestors)))
        ),
        key=lambda item: len(item[1]),
    ):
        effective_fields = {
            name: (field, owner, None)
            for name, (owner, field) in _effective_field_owners(model, ancestors, class_vars="no-place").items()
        }
        if get_constructor_conflicts(
            model,
            effective_fields,
            set(),
            assignment_facts_of(model),
            placed_bases=(ancestors, {}),
        ).own:
            model.enable_model_keyword_only()


def fix_constructor_field_ordering(
    parser: RenderPrepHost,
    models: list[DataModel],
    *,
    early: bool = False,
    copies: InheritedFieldCopies | None = None,
    bases_first: bool = False,
) -> None:
    """Fix constructor field ordering after inherited defaults are resolved.

    ``early`` runs it where the modules are processed, before the overrides replace the bases and before every
    field has its final name, the form of ``--order-constructor-fields-by final-names`` off. The rendered nullability
    is final only after the modules, so it then counts the defaults as the construction key gives them. With
    ``copies``, a written model gets a keyword-only copy of each inherited field that two of its bases put after a
    default. The nested factories read row ``legacy-nested-factory-order-before-nullability``. With ``bases_first``,
    each model follows the models it inherits from. It returns at once when no model can change
    (``constructor_ordering_models``).
    """
    if not (ordered := constructor_ordering_models(models)):
        return
    if bases_first:
        ordered.sort(key=lambda model: len(constructor_base_models(parser, model)))
    with ordering_constructor_fields(before_nullability=True, construction_defaults=early):
        fix_constructor_field_ordering_of(parser, ordered, early=early, copies=copies)


def constructor_ordering_models(models: Iterable[DataModel]) -> list[DataModel]:
    """Return the models whose constructor ordering can write: the loop of ``fix_constructor_field_ordering_of``.

    The loop writes a model only through ``restore_required_inherited_field_state`` (the base hook restores nothing),
    ``get_inherited_constructor_info`` (``None`` without ``SUPPORTS_KW_ONLY``) and
    ``get_local_constructor_ordering_key`` (which the loop asks only of a model with ``SUPPORTS_KW_ONLY``), so any
    other model is left as it is.
    """
    restore = DataModel.restore_required_inherited_field_state.__func__
    return [
        model
        for model in models
        if model.SUPPORTS_KW_ONLY or type(model).restore_required_inherited_field_state.__func__ is not restore
    ]


def fix_constructor_field_ordering_bases_first(
    parser: RenderPrepHost, models: list[DataModel], copies: InheritedFieldCopies
) -> None:
    """Fix the constructor field ordering of every module's models, each after the models it inherits from.

    A model then reads its bases as this pass left them: the fields they make keyword-only and the copies they take.
    """
    fix_constructor_field_ordering(parser, models, copies=copies, bases_first=True)


def order_constructor_fields_by_decided_nested_factories(parser: RenderPrepHost, state: _FinalizeState[Any]) -> None:
    """Order constructor fields again by the nested factories render preparation decided.

    Under ``--order-constructor-fields-by written-defaults`` the orderings before the decision leave the nested
    factories out, so a factory that a reference cycle drops moves no field.
    """
    with _nested_factories_decided():
        fix_constructor_field_ordering(parser, state.all_models)


def _nested_factories_decided() -> AbstractContextManager[None]:
    """Return the block in which the fields' nested factories answer as render preparation decided them."""
    return cast("RenderReady", RENDER_READY.get()).nested_factories_decided()


def fix_constructor_field_ordering_of(
    parser: RenderPrepHost, models: Sequence[DataModel], *, early: bool, copies: InheritedFieldCopies | None = None
) -> None:
    """Fix the constructor field ordering of ``models`` (``fix_constructor_field_ordering``)."""
    written = {} if copies is None else {id(model): ctx for ctx in copies.contexts for model in ctx.models}
    places: ConstructorPlaces = "collected" if early else "legacy-struct-conflicts-at-collected-places"
    for model in models:
        restored_inherited_state = False
        for field in model.fields:
            restored_inherited_state = (
                parser._graph_builder.restore_required_inherited_field(model, field) or restored_inherited_state
            )

        if (inherited := get_inherited_constructor_info(parser, model, early=early, places=places)) is None:
            if model.SUPPORTS_KW_ONLY and (order_key := get_local_constructor_ordering_key(model)) is not None:
                parser._graph_builder.set_fields(model, sorted(model.fields, key=order_key))
            continue
        if (
            copies is not None
            and (ctx := written.get(id(model))) is not None
            and (copied := copy_inherited_conflicts(parser, model, inherited, ctx, written, copies))
        ):
            parser._graph_builder.set_fields(model, [*copied, *model.fields])
            inherited = cast("_InheritedConstructorInfo", get_inherited_constructor_info(parser, model, places=places))
        field_adjustments: Iterator[tuple[DataModelFieldBase, _ConstructorFieldAdjustment]] = (
            (field, adjustment)
            for field in model.fields
            if (adjustment := get_constructor_field_adjustment(field, inherited)) is not None
        )
        first_adjustment: tuple[DataModelFieldBase, _ConstructorFieldAdjustment] | None = next(
            field_adjustments,
            None,
        )
        if first_adjustment is not None:
            _apply_constructor_field_adjustments(parser._graph_builder, model, first_adjustment, field_adjustments)
        if first_adjustment is not None or restored_inherited_state:
            parser._graph_builder.set_fields(model, sorted(model.fields, key=_assigned_key(model)))


def copy_inherited_conflicts(  # noqa: PLR0917
    parser: RenderPrepHost,
    model: DataModel,
    inherited: _InheritedConstructorInfo,
    ctx: ModuleContextView,
    written: Mapping[int, ModuleContextView],
    copies: InheritedFieldCopies,
) -> list[DataModelFieldBase]:
    """Copy into ``model`` the inherited fields that follow a constructor default its bases set up.

    ``dataclasses`` rejects such a class, and only ``model`` joins the bases, so each copy becomes one of its own
    fields, which the ordering then makes keyword-only. A copy names the models of its type from the module of
    ``model``. A field of a model that is not written, a stand-in or a base a model-level override replaced, is left
    as it is.
    """
    if not inherited.inherited_conflicts:
        return []
    members = module_member_keys(parser, ctx.models, row="members")
    module = ModuleImportTarget.of(parser.imports, ctx, copies)
    copied_fields: list[DataModelFieldBase] = []
    for field, declaring_model in inherited.inherited_conflicts:
        if id(declaring_model) not in written:
            continue
        copied = parser._copy_model_field(field)
        import_references(
            parser,
            module,
            model,
            copied.data_type.all_data_types,
            members=members,
            producer=ImportProducer("inherited-keyword-only-copies", model),
        )
        copied_fields.append(copied)
    return copied_fields


def get_local_constructor_ordering_key(
    model: DataModel,
) -> Callable[[DataModelFieldBase], tuple[bool, bool, bool, bool]] | None:
    """Return the positional order key that keeps constructor defaults last, when a local required field follows one.

    The model has ``SUPPORTS_KW_ONLY``: the loop of ``fix_constructor_field_ordering_of`` asks no other.

    A required field rendered as ``= Field(...)`` is a dataclass default but required in the validator's
    signature, so it also precedes fields with real defaults when the output model asks for that order.
    Otherwise only the assignments the output model keeps among the required fields precede them. Fields that the
    written defaults tie are then ordered as they take their places (``AssignmentFacts.place_assigned``), the order
    of 0.86.0. Each field is classified once, for the check and the key.
    """
    facts_of = assignment_facts_of(model)
    if model.orders_required_assignments_before_defaults():

        def written_key(field: DataModelFieldBase, field_facts: AssignmentFacts) -> tuple[bool, bool]:  # noqa: ARG001
            return field_facts.assigned, field_facts.has_default

    else:

        def written_key(field: DataModelFieldBase, field_facts: AssignmentFacts) -> tuple[bool, bool]:
            return (
                assigned := field_facts.assigned,
                assigned and not model.keeps_assignment_with_required_fields(field),
            )

    def order_key(field: DataModelFieldBase) -> tuple[bool, bool, bool, bool]:
        key = written_key(field, field_facts := facts_of(field))
        return (*key, *(key if field_facts.place_assigned else (False, False)))

    previous_key = (False, False, False, False)
    for field in model.fields:
        if not takes_positional_place(facts_of(field), field, model):
            continue
        if (key := order_key(field)) < previous_key:
            return order_key
        previous_key = key
    return None


def warn_required_assignments_after_defaults(parser: RenderPrepHost, models: Sequence[DataModel]) -> None:
    """Warn once per model whose signature lists a required ``= Field(...)`` field after a default.

    Such a field, its own or inherited, is a dataclass default, so the class is created, but its validator
    signature cannot be read on Pydantic 2.13+, which Python 3.10 does while creating a subclass.
    """
    for model in models:
        if (
            model.REQUIRED_ASSIGNMENT_COUNTS_AS_CONSTRUCTOR_DEFAULT
            and not model.orders_required_assignments_before_defaults()
            and has_required_assignment_after_default(parser, model)
        ):
            warn_as_parser_base(
                f"{model.class_name} has a required field after a field with a default, in its own fields or "
                "those of its bases: Pydantic 2.13 and later cannot read its signature, and on Python 3.10 its "
                "subclasses fail at import. Pass --target-pydantic-version 2.14 to write required fields first.",
                UserWarning,
                stacklevel=2,
            )


def has_required_assignment_after_default(parser: RenderPrepHost, model: DataModel) -> bool:
    """Return whether a positional field without a signature default follows one with a default."""
    seen_default = False
    ancestors = constructor_base_models(parser, model, bases="parsed")
    for owner, field in _effective_field_owners(model, ancestors).values():
        if not takes_positional_place(facts := model._field_assignment_facts(field), field, owner):
            continue
        has_default = facts.has_default
        if seen_default and not has_default:
            return True
        seen_default = seen_default or has_default
    return False


def disable_union_operator_for_forward_ref(
    data_type: DataType,
    graph_builder: GraphBuilder,
    inlined_holders: Callable[[DataType], tuple[DataType, ...]],
    *,
    use_typing_generics: bool = False,
) -> None:
    """Keep a quoted name out of ``|`` and, with ``use_typing_generics``, out of builtin generics.

    A name written as quoted text climbs past a container, as released: every union above it through its parent stops
    using ``|``, containers included. The unquoted name of a string alias stops at a container, as released:
    ``list[EventRef] | None`` evaluates. A string cannot be an operand of ``|``, so every union that joins the name,
    itself or through the unions it spreads, and every type whose hint is the name, as it joins its ``None``, stop
    using it too where they hold the name through a type sharing the parent's children, as the sites of a collapsed
    root model do (``inlined_holders``). A container ends this walk: it takes the name inside its brackets. With
    ``use_typing_generics``, every type above the name through its parent and every type holding the name itself
    writes the ``typing`` generic, as a builtin generic before Python 3.11 does not resolve a string it holds.
    """
    graph_builder.drop_union_operator(data_type)
    parent = data_type.parent if data_type.is_quoted_text else None
    while isinstance(parent, DataType):
        if parent.is_union:
            graph_builder.drop_union_operator(parent)
        if use_typing_generics:
            graph_builder.use_typing_generics(parent)
        parent = parent.parent
    pending = [(data_type, True)]
    seen: set[int] = set()
    while pending:
        node, writes_name = pending.pop()
        for holder in (node.parent, *inlined_holders(node)):
            if not isinstance(holder, DataType) or id(holder) in seen or holder._own_text:
                continue
            seen.add(id(holder))
            joins_members = holder.is_union and not holder.is_tuple
            wraps_members = holder._is_container
            if joins_members or (writes_name and not wraps_members):
                graph_builder.drop_union_operator(holder)
            if use_typing_generics and node is data_type:
                graph_builder.use_typing_generics(holder)
            if not wraps_members:
                pending.append((holder, writes_name and not joins_members))


def field_forward_references(
    field: DataModelFieldBase,
    model: DataModel,
    positions: _ModelPositions,
    index: int,
    hidden_names: Collection[str | None] = (),
    *,
    quotes_type_statements: bool = False,
) -> list[tuple[DataType, str]]:
    """Collect the field's references that the module quotes in the model at ``index`` (``positions.forward_name``)."""
    return [
        (data_type, name)
        for data_type in field.data_type.all_data_types
        if (
            name := positions.forward_name(
                data_type, model, index, hidden_names, quotes_type_statements=quotes_type_statements
            )
        )
        is not None
    ]


def quote_forward_rule_types(model: DataModel, positions: _ModelPositions, index: int) -> None:
    """Write each schema validator rule type that names a model declared at or after the model as one string.

    The class body evaluates its rules when it runs, before the model and the later models of its module are bound;
    the validator helper resolves the string in the module when it validates. The rules get quoted copies, so
    another holder of the rules or their types keeps them.
    """
    if not (runtime_validation := model.schema_runtime_validation) or not runtime_validation.pattern_properties:
        return

    def quoted(data_type: DataType) -> DataType:
        if not any(
            (reference := nested.reference) is not None
            and isinstance(source := reference.source, DataModel)
            and source.module_path == model.module_path
            and positions.names_at_or_after(reference, index, view="legacy-forward-by-name")
            for nested in data_type.all_data_types
        ):
            return data_type
        forward = type(data_type)(data_types=[_copy_data_type(data_type)])
        forward._set_forward_reference()
        return forward

    rules = [
        dataclasses.replace(
            rule,
            pattern_properties=tuple((pattern, quoted(data_type)) for pattern, data_type in rule.pattern_properties),
            additional_property_type=(
                None if (additional := rule.additional_property_type) is None else quoted(additional)
            ),
        )
        for rule in runtime_validation.pattern_properties
    ]
    if all(
        new_type is old_type
        for rule, old_rule in zip(rules, runtime_validation.pattern_properties, strict=True)
        for new_type, old_type in zip(rule.data_types, old_rule.data_types, strict=True)
    ):
        return
    model._set_internal_template_data(
        "schema_runtime_validation",
        runtime_validation._replace_pattern_properties(rules),
    )


def deferrable_alias_cycles(models: Sequence[DataModel], positions: _ModelPositions) -> dict[int, int]:
    """Find the container cycles among aliases that quoted containers resolve for mypy and pyright alike.

    mypy cannot resolve a cycle of aliases that only reference each other as container items, unless
    the containers holding the forward references are strings. pyright cannot resolve, from inside such a string,
    an alias of the cycle that it is still resolving through another string. The head of a cycle, its first alias
    in the module, is resolved at its own statement when no model before it reaches the cycle, so a container that
    references the cycle both forward and backward is a string too when every backward reference names that head;
    any other such container keeps the names of its cycle quoted one by one.
    """
    cycles = _alias_reference_cycles(models)
    heads: dict[int, DataModel] = {}
    for model in models:
        if (cycle := cycles.get(id(model))) is not None:
            heads.setdefault(cycle, model)
    unresolvable: set[int] = set()
    reached_before_head: dict[int, bool] = {}
    for index, model in enumerate(models):
        if (cycle := cycles.get(id(model))) is None or cycle in unresolvable:
            continue
        for field in model.fields:
            forward = {id(data_type) for data_type, _ in field_forward_references(field, model, positions, index)}
            for container, _, kinds in _iter_cycle_containers(field.data_type, cycle, cycles, forward):
                if len(kinds) <= 1:
                    continue
                if cycle not in reached_before_head:
                    reached_before_head[cycle] = _reached_before_head(models, heads[cycle], cycles, cycle)
                if reached_before_head[cycle] or any(
                    nested.reference.source is not heads[cycle]
                    for nested in container.all_data_types
                    if nested.reference
                    and cycles.get(id(nested.reference.source)) == cycle
                    and id(nested) not in forward
                ):
                    unresolvable.add(cycle)
    return {alias: cycle for alias, cycle in cycles.items() if cycle not in unresolvable}


def _reached_before_head(models: Sequence[DataModel], head: DataModel, cycles: Mapping[int, int], cycle: int) -> bool:
    """Return whether a model the module defines before ``head`` reaches an alias of the cycle, through any field."""
    reached = reaching(
        (alias for alias, member in cycles.items() if member == cycle),
        (
            (id(model), (id(nested.reference.source) for nested in field.data_type.all_data_types if nested.reference))
            for model in models
            for field in model.fields
        ),
    )
    return any(id(model) in reached for model in takewhile(lambda model: model is not head, models))


def defer_recursive_containers(
    field: DataModelFieldBase,
    model: DataModel,
    *,
    alias_cycles: Mapping[int, int],
    positions: _ModelPositions,
    index: int,
    graph_builder: GraphBuilder,
) -> None:
    """Quote each outermost container that forward-references the model's cycle, with its names unquoted.

    Collapsed root models share nested types between their sites, so the field first gets its own copy.
    A string cannot be an operand of ``|``, so the container and its wrappers stop using the union operator.
    """
    if (cycle := alias_cycles.get(id(model))) is None:
        return
    forward = {id(data_type) for data_type, _ in field_forward_references(field, model, positions, index)}
    if not any(True in kinds for *_, kinds in _iter_cycle_containers(field.data_type, cycle, alias_cycles, forward)):
        return
    graph_builder.replace_field_type(field, _copy_data_type(field.data_type))
    forward = {id(data_type) for data_type, _ in field_forward_references(field, model, positions, index)}
    deferred = [
        (container, wrappers)
        for container, wrappers, kinds in _iter_cycle_containers(field.data_type, cycle, alias_cycles, forward)
        if True in kinds
    ]
    for container, wrappers in deferred:
        container._set_forward_reference()
        for quoted in (container, *wrappers):
            graph_builder.drop_union_operator(quoted)
        for nested in container.all_data_types:
            if (reference := nested.reference) and nested._is_quoted_reference:
                graph_builder.name_reference(nested, reference.short_name)
    for root in deferred[0][1][:1]:
        _flatten_union_members(root, graph_builder)


def quote_forward_enum_member_literals(
    field: DataModelFieldBase,
    positions: _ModelPositions,
    index: int,
    graph_builder: GraphBuilder,
    inlined_holders: Callable[[DataType], tuple[DataType, ...]],
    *,
    use_typing_generics: bool,
) -> bool:
    """Write each enum member literal of the field whose enum is defined later as a string; return whether any."""
    member_literals = _forward_enum_member_literals(field, positions, index)
    for member_literal in member_literals:
        member_literal._set_forward_reference()
        disable_union_operator_for_forward_ref(
            member_literal, graph_builder, inlined_holders, use_typing_generics=use_typing_generics
        )
    return bool(member_literals)


def update_type_aliases(
    models: list[DataModel],
    pydantic_v2_root_model_type: type[DataModel] | None,
    *,
    use_deferred_annotations: bool = True,
    defers_annotations_natively: bool,
    defers_recursive_containers: bool,
    graph_builder: GraphBuilder,
    inlined_holders: Callable[[DataType], tuple[DataType, ...]],
    hidden_type_names: Callable[[DataModel], Collection[str | None]],
    quotes_forward_enum_member_literals: bool,
    use_typing_generics: bool,
) -> None:
    """Update type aliases and RootModels to properly handle forward references per PEP 484.

    When annotations are not deferred (no ``from __future__ import annotations`` and no
    native PEP 649 deferred annotations), self-referencing fields in regular DataModel
    classes also need their type aliased to a quoted string so that static analysers
    (e.g. Ruff F821) and older runtimes do not trip over the forward reference. The same
    holds, even for native deferred annotations, for the types that ``hidden_type_names`` reports as hidden
    by a field of the model, and for the fields that ``fields_evaluated_at_definition`` returns, which the
    statement defining the model evaluates as it runs (the functional TypedDict, with the fields it inherits).
    A ``type`` statement the module defines later is quoted only where the runtime evaluates its name as the model is
    defined: in those fields, in aliases and root models, in every field unless the annotations are deferred, by
    ``use_deferred_annotations`` or by the target (``defers_annotations_natively``), and in a field that needs
    immediate resolution unless the target defers its annotations.
    An enum member literal whose enum the module defines later is written as a string wherever a forward name
    is quoted, and with ``quotes_forward_enum_member_literals`` in every model, as no deferred annotation holds it.
    ``use_typing_generics`` tells that ``typing`` cannot resolve ``list["Name"]``, so a hidden type, and any
    quoted name of a model that asks for it, is written as ``List["Name"]``.
    """
    positions = _ModelPositions(models, "type aliases")
    alias_cycles: Mapping[int, int] | None = None
    quotes_in_typing_generics = use_typing_generics and not use_deferred_annotations
    evaluates_annotations = not (use_deferred_annotations or defers_annotations_natively)

    for i, model in enumerate(models):
        quote_forward_rule_types(model, positions, i)
        # When annotations are deferred (from __future__ or native PEP-649) only
        # TypeAliasBase / RootModel need quoting; regular DataModels are fine as-is.
        # Typed extra annotations are an exception: class-body __annotations__ dicts
        # are evaluated immediately, and Pydantic can force native deferred annotations
        # while constructing the class, so their forward references must stay quoted.
        evaluated_fields = definition_reads(
            model, root_model_type=pydantic_v2_root_model_type, evaluates_annotations=evaluates_annotations
        )
        runs_at_definition = evaluated_fields is not None
        process_all_fields = runs_at_definition or not use_deferred_annotations
        quotes_type_statements = runs_at_definition or evaluates_annotations
        quotes_member_literals = process_all_fields or quotes_forward_enum_member_literals
        hidden_names = hidden_type_names(model)
        if (
            not quotes_member_literals
            and not hidden_names
            and not any(field.requires_immediate_forward_reference_resolution for field in model.fields)
        ):
            continue
        if isinstance(model, TypeStatement):
            continue

        has_aliased_forward_ref = False
        for field in model.fields if evaluated_fields is None else evaluated_fields:
            if quotes_member_literals and quote_forward_enum_member_literals(
                field,
                positions,
                i,
                graph_builder,
                inlined_holders,
                use_typing_generics=quotes_in_typing_generics and model.WRITES_QUOTED_NAMES_IN_TYPING_GENERICS,
            ):
                has_aliased_forward_ref = True
            if (
                hidden_only := not process_all_fields and not field.requires_immediate_forward_reference_resolution
            ) and not hidden_names:
                continue
            forward_references = field_forward_references(
                field,
                model,
                positions,
                i,
                hidden_names,
                quotes_type_statements=quotes_type_statements
                or (field.requires_immediate_forward_reference_resolution and not defers_annotations_natively),
            )
            if hidden_only:
                forward_references = [reference for reference in forward_references if reference[1] in hidden_names]
            if not forward_references:
                continue
            for data_type, name in forward_references:
                graph_builder.name_reference(data_type, f'"{name}"')
                disable_union_operator_for_forward_ref(
                    data_type,
                    graph_builder,
                    inlined_holders,
                    use_typing_generics=quotes_in_typing_generics
                    and (model.WRITES_QUOTED_NAMES_IN_TYPING_GENERICS or name in hidden_names),
                )
            if defers_recursive_containers and model.DEFERS_RECURSIVE_TYPE_HINT:
                if alias_cycles is None:
                    alias_cycles = deferrable_alias_cycles(models, positions)
                defer_recursive_containers(
                    field,
                    model,
                    alias_cycles=alias_cycles,
                    positions=positions,
                    index=i,
                    graph_builder=graph_builder,
                )
            has_aliased_forward_ref = True

        if has_aliased_forward_ref and process_all_fields and not model.has_forward_reference:
            graph_builder.mark_forward_references(model)


def assign_module_forward_reference_fields(parser: RenderPrepHost, models: list[DataModel]) -> None:
    """Let each model render fields by assignment when ``Field()`` inside ``Annotated`` would be unsafe.

    A model that writes fields by assignment may reorder them.
    """
    positions = _ModelPositions(models, "forward reference fields").paths
    for index, model in enumerate(models):
        parser._graph_builder.use_assignment_for_forward_references(model, positions, index, refresh="deferred")


def unbind_hidden_type_fields(parser: RenderPrepHost, state: _PreparedModule[Any]) -> None:
    """Leave fields unbound where they hide a type of their class's annotations and the model can."""
    for model in state.model_list:
        if (names := _hidden_type_names(model)) and model.unbind_fields(names):
            parser._graph_builder.note_changed_models(model)


def update_module_type_aliases(parser: RenderPrepHost, state: _PreparedModule[Any]) -> None:
    """Quote forward references and defer recursive containers; without future imports a hidden type is a string."""
    update_type_aliases(
        state.model_list,
        parser.pydantic_v2_root_model_type,
        use_deferred_annotations=state.config.use_deferred_annotations,
        defers_annotations_natively=python_target_meets(
            "python.deferred_annotations", parser.target_python_version.version_key
        ),
        defers_recursive_containers=pydantic_target_meets(
            "pydantic.type_alias_module_namespace", parser.target_pydantic_version
        ),
        graph_builder=parser._graph_builder,
        inlined_holders=parser.generation_store.index.inlined_holders_of,
        hidden_type_names=_hidden_type_names if parser._quotes_hidden_types else lambda _: (),
        quotes_forward_enum_member_literals=parser._quotes_hidden_types,
        use_typing_generics=not python_target_meets(
            "python.builtin_generic_strings", parser.target_python_version.version_key
        ),
    )


def keep_string_alias_names_out_of_union_operator(
    parser: RenderPrepHost, contexts: Sequence[ModuleContextView]
) -> None:
    """Keep the name of a ``TypeAlias`` whose value is a string out of ``|``, as a quoted name is kept out of it.

    ``EventRef: TypeAlias = "Event"`` binds the name to the string ``"Event"``, so ``EventRef | None`` fails as the
    module or the model library evaluates it (#7650). Every union that joins such a name, and its None join, writes
    ``Union`` and ``Optional`` as for a quoted name (``disable_union_operator_for_forward_ref``), but a union of a
    container holding the name keeps ``|``: ``list[EventRef] | None`` evaluates. It runs once every module's aliases
    are quoted (``update_type_aliases``), as a module may name the alias of another one.
    """
    models = _context_models(contexts)
    if not any(isinstance(model, TypeAliasBase) and model.writes_evaluated_alias for model in models):
        return
    store = parser.generation_store
    builder, inlined_holders = store.builder(), store.index.inlined_holders_of
    for model in models:
        for field in model.fields:
            for data_type in field.data_type.all_data_types:
                if data_type.names_string_alias:
                    disable_union_operator_for_forward_ref(data_type, builder, inlined_holders)


def settle_module_unused_models(
    parser: RenderPrepHost, prepared_modules: Iterable[_PreparedModule[Any]], run: UnusedModelsHolder
) -> None:
    """Keep, of the unused models each module added, the ones that unused-model removal takes out of a written list.

    One that removal leaves written in a merged module (``run_unused_models``) stays live there (#5905).
    """
    if not run.unused_models:
        return
    leaving = run_unused_models(parser, run)
    for prepared in prepared_modules:
        if prepared.current_unused_models:
            prepared.current_unused_models = [model for model in prepared.current_unused_models if model in leaving]


def collect_live_models(state: _PreparedModule[Any]) -> None:
    """Take the models of the module that are not unused."""
    if not (unused_models := state.current_unused_models):
        state.live_models = state.model_list
        return
    state.live_models = UnusedModels(unused_models).written(state.model_list)


def finalize_type_alias_users(parser: RenderPrepHost, state: _FinalizeState[ModuleContextView]) -> None:
    """Let the backend configure its models from their final patterns, then import what the hints it writes name.

    The model hook (``DataModel.finalize_type_alias_users``) may make a model write copies of inherited fields
    (``_redeclared_fields``), whose types name the models of the module of their base, and hints that write the body
    of a type alias in its place, whose types name the models of the alias's module: each field keeps its own copy of
    those (``GenerationStore.record_hint_body_types``). The model names them all from its own module
    (``_hint_types_beyond_fields``), importing those of others. A hint also writes the value of an evaluated alias of
    another module in its place where the value quotes a name that only the alias's module resolves
    (``_written_alias_values``).
    """
    parser.data_model_type.finalize_type_alias_users(state.all_models)
    builder = parser.generation_store.builder()
    reused = {id(model.reused_reference): model for model in state.all_models if model.reused_reference is not None}
    for ctx in state.contexts:
        members = module_member_keys(parser, ctx.models, row="members")
        for field in (field for model in ctx.models for field in _class_body_fields(model)):
            if values := _hint_alias_values(field, reused, members, ctx.imports):
                builder.record_hint_alias_values(field, values)
    record_hint_body_types = builder.record_hint_body_types
    for field in (field for model in state.all_models for field in _class_body_fields(model)):
        if named := _hint_body_named_types(field):
            record_hint_body_types(field, named)
    holders = [
        (ctx, model, written)
        for ctx in state.contexts
        for model in ctx.models
        if (written := list(_hint_types_beyond_fields(model)))
    ]
    if not holders:
        return
    for ctx, model, written in holders:
        import_references(
            parser,
            ModuleImportTarget.of(parser.imports, ctx, state),
            model,
            written,
            members=module_member_keys(parser, ctx.models, row="members"),
            producer=ImportProducer("redeclared-python-rejected-copies", model),
        )


def write_converted_defaults_in_final_types(parser: RenderPrepHost, state: _FinalizeState[ModuleContextView]) -> None:
    """Write each default that a schema converter read as a logical value in the form its field's final type takes.

    An XML Schema converter writes a date, time, dateTime or dayTimeDuration default as the expression that builds the
    logical object and keeps the text it read (``_LogicalDefault``); an Avro converter writes a date, time, timestamp,
    decimal or duration default so and keeps its text and the physical value it encodes, or that value and the error
    met where the logical class cannot hold it (``_UnrepresentableDefault``). The type a field is written as is final
    only after the output's mappings and ``--type-overrides`` (``apply_field_type_overrides``), so it is read here
    (``written_classes``, which reads a root model or a type alias by the type it holds): the default takes the first
    form a member of the type takes (``_logical_default_in``). The items of a list default are read by the item types,
    the values of a mapping by the value types of the first mapping member, and the keys of an object by the fields of
    the first model a member names, by their schema names. A field that no longer writes an expression no longer
    imports what it named. A generation whose field defaults hold no logical default reads no type.
    """
    holders = [
        field
        for ctx in state.contexts
        for model in ctx.models
        for field in model.fields
        if _holds_converted_default(field.default)
    ]
    if not holders:
        return
    builder = parser.generation_store.builder()
    for field in holders:
        if (written := _converted_default_in_types(field.default, (field.data_type,))) is field.default:
            continue
        stale = runtime_expression_imports(field.default)
        kept = tuple(import_ for import_ in field.runtime_expression_imports if import_ not in stale)
        builder.set_field_runtime_default(field, written, (*kept, *runtime_expression_imports(written)))


def _holds_converted_default(value: object) -> bool:
    """Return whether ``value`` is a logical default or a list or mapping default holding one, reading no type."""
    if isinstance(value, _LogicalDefault | _UnrepresentableDefault):
        return True
    if isinstance(value, list):
        return any(_holds_converted_default(item) for item in value)
    return isinstance(value, dict) and any(_holds_converted_default(item) for item in value.values())


def _converted_default_in_types(value: object, data_types: Sequence[DataType]) -> object:
    """Return ``value`` with each logical default in it written as the union of ``data_types`` takes it.

    The value itself where nothing changes.
    """
    if isinstance(value, _LogicalDefault | _UnrepresentableDefault):
        return _logical_default_in(value, written_classes(data_types))
    if isinstance(value, list):
        item_types = [
            item for member in written_members(data_types) if member in ITEM_CONTAINERS for item in member.data_types
        ]
        return copied_items(value, [_converted_default_in_types(item, item_types) for item in value])
    if isinstance(value, dict):
        value_types = _mapping_value_types(written_members(data_types), value)
        return copied_mapping(
            value, {key: _converted_default_in_types(item, value_types[key]) for key, item in value.items()}
        )
    return value


def _logical_default_in(value: _LogicalDefault | _UnrepresentableDefault, classes: frozenset[str]) -> object:
    """Return a logical default in the first form that a member written as one of ``classes`` takes.

    The forms, in order: the logical object, where a member is its class (``kind``); the text, where a member is
    ``str``; the physical value the schema encodes it as, where a member is ``int``, ``float`` or ``bool`` for an
    integer and ``bytes`` for bytes. A default no member takes keeps the logical object, which a default the logical
    class cannot hold has not: its error is raised.
    """
    if isinstance(value, _LogicalDefault) and value.kind in classes:
        return value
    if isinstance(value, _LogicalDefault) and "str" in classes:
        return value.text
    if value.physical is not None and not classes.isdisjoint(_physical_classes(value.physical)):
        return value.physical
    if isinstance(value, _UnrepresentableDefault):
        raise value.error
    return value


def _physical_classes(physical: object) -> frozenset[str]:
    """Return the classes that take a physical value: an integer, the integer classes; bytes, the bytes classes."""
    return _INTEGER_CLASSES if isinstance(physical, int) else _BYTES_CLASSES


def _mapping_value_types(members: Iterable[DataType], value: dict[str, object]) -> dict[str, Sequence[DataType]]:
    """Return the types each value of a mapping default is read by, by key; none where no member holds a mapping.

    The first member that does: a mapping reads every value by its value types, an object model each value by the type
    of the field the schema names by the key (none for a key it does not name). No member that does: no types.
    """
    for member in members:
        if member in MAPPINGS:
            return dict.fromkeys(value, member.data_types)
        if (reference := member.reference) is not None and (
            (target := _model_of_reference(reference)) is not None and target.form == "object"
        ):
            fields = {_field_source_name(field): (field.data_type,) for field in target.effective_fields}
            return {key: fields.get(key, ()) for key in value}
    return dict.fromkeys(value, ())


def build_default_values(parser: RenderPrepHost, state: _FinalizeState[ModuleContextView]) -> None:
    """Write the defaults of fields as the Python values that build the models they hold, where the backend builds them.

    The model type of a field declares how (``DataModel._default_construction``). Under ``--deserialize-default-values
    model`` a default is read whole by ``read_default`` under that construction and written into ``field.default``;
    a default it does not take whole is written as without the value: the released row (``released_value``) builds
    the field's model from one object default, which the field keeps beside its default (``_built_default``), so a
    custom template still reads the object. Every default is read first, from its JSON value, then decided and
    written (``_decided_default_values``), so the order of the fields does not change what is built. Defaults are read
    with the nested factories decided (``decide_nested_model_default_factories`` runs before): a field the decision
    gives its nested model's factory has a constructor default, one whose factory a reference cycle drops has none. A
    model or enum named through another field's type is named through the field's own copy of that type
    (``GenerationStore.record_default_named_types``), which the field's module imports.

    A value whose building never ends is not built: the dataclass writes and what the runtime of Pydantic and msgspec
    builds of a default it validates or converts (``_runtime_builds``) go to one walk of the construction states
    (``_endless_builds``); a dataclass write it finds is left out, so the field keeps its JSON default as one
    ``builds_again`` refuses does, and a runtime build is withdrawn (``GenerationStore.withdraw_default_build``).
    """
    selected = SelectedValues(
        parser.data_type_manager,
        parser.config.import_overrides or None,
        frozenset(parser.deserialize_default_value_types),
    )
    every_depth = DefaultValueType.Model in selected.deserializers
    with _nested_factories_decided():
        reads = [
            (ctx, model, field, construction, value, released)
            for ctx in state.contexts
            for model in ctx.models
            if (construction := _construction_of(model, selected)) is not None
            for field in model.fields
            if not field.has_default_factory and isinstance(field.default, list | dict | set)
            for released in (construction.released_value(field),)
            if (value := _read_default_value(model, field, construction if every_depth else None, released)) is not None
        ]
        runtime = _runtime_builds(parser, state)
        if not reads and not runtime:
            return
        decided = _decided_default_values(reads)
    holders = {id(model): model for _, model, *_ in reads} | {id(model): model for model, _, _ in runtime}
    endless = _endless_builds(
        holders.values(),
        {id(field): value for _, _, field, value, _ in decided},
        {id(field): value for _, field, value in runtime},
    )
    writes = [write for write in decided if id(write[2]) not in endless]
    builder = parser.generation_store.builder()
    for _, field, _ in runtime:
        if id(field) in endless:
            builder.withdraw_default_build(field)
    for _, _, field, value, named in writes:
        if isinstance(value, _BuiltModel) and value.row == "legacy-defaults-build-only-the-field-model":
            builder.record_built_default(field, value)
            continue
        if named:
            builder.record_default_named_types(field, named)
        written = _renamed_default(value, _default_named_copies(field)) if named else value
        imports = runtime_expression_imports(written)
        builder.set_field_runtime_default(
            field, written, tuple(dict.fromkeys((*field.runtime_expression_imports, *imports)))
        )
        if imports:
            register_runtime_expression(parser)
    for ctx, model, field, _, named in writes:
        if named:
            import_references(
                parser,
                ModuleImportTarget.of(parser.imports, ctx, state),
                model,
                _default_named_copies(field).values(),
                members=module_member_keys(parser, ctx.models, row="members"),
                producer=ImportProducer("default-values", model, field),
            )


def _runtime_builds(
    parser: RenderPrepHost, state: _FinalizeState[ModuleContextView]
) -> list[tuple[DataModel, DataModelFieldBase, object]]:
    """Return each field whose default the runtime builds models of when a call leaves the field out, with the build.

    The field declares the build (``DataModelFieldBase.runtime_build``); the default is read by
    ``RuntimeConstruction``; a default that builds no model is left out.
    """
    alias_generator = bool(parser.config.alias_generator)
    return [
        (model, field, value)
        for ctx in state.contexts
        for model in ctx.models
        for field in model.fields
        if (build := field.runtime_build()) is not None
        for value in (
            read_default(model, build.data_type, field.default, RuntimeConstruction(build.names, alias_generator)),
        )
        if any(isinstance(part, _BuiltModel) for part in _default_parts(value))
    ]


_ConstructionState: TypeAlias = "tuple[DataModel, frozenset[int]]"
"""A model as one call builds it: the model and the ``id`` of each field the call sets."""


def _endless_builds(
    holders: Iterable[DataModel], written: Mapping[int, object], runtime: Mapping[int, object]
) -> frozenset[int]:
    """Return the ``id`` of each field whose built default lies on a cycle of construction states.

    A state is a model with the fields its call sets. Building it builds the default of every other field as the
    runtime builds it, by field ``id``: the ``__init__`` of a dataclass runs the factory of every other field
    (``written``), an ``init=False`` field too, Pydantic validates a default it is told to and msgspec runs a converting
    factory (``runtime``); and so it builds the state of each ``_BuiltModel`` the value holds, at any depth. A walk
    from each of ``holders`` with no field set takes the states; a field whose state and one it builds are of one
    component builds its state again without end. A call that sets the field that would close the cycle builds another
    state, which ends. It reads what the renderer writes: a required field's default is not written (``requires_value``:
    unless ``--use-default`` keeps it), so it builds nothing, and a dataclass whose decorator writes ``init=False``
    (``written_dataclass_arguments``: with ``--keep-false-dataclass-arguments``) generates no ``__init__``, so building
    it runs no factory. A Pydantic dataclass inserts its own ``__init__`` under ``init=False`` and a msgspec ``Struct``
    always has one, so a runtime build is read whatever the decorator writes.
    """
    edges_of: dict[_ConstructionState, tuple[tuple[int, _ConstructionState], ...]] = {}
    initialized = {**written, **runtime}

    def visit(state: _ConstructionState) -> list[_ConstructionState]:
        model, given = state
        built = initialized if model.written_dataclass_arguments.get("init", True) else runtime
        edges_of[state] = edges = tuple(
            (id(field), (part.model, frozenset(id(argument) for argument, _ in part.arguments)))
            for field in get_effective_fields(model)
            if id(field) not in given and not requires_value(field) and (value := built.get(id(field))) is not None
            for part in _default_parts(value)
            if isinstance(part, _BuiltModel)
        )
        return [target for _, target in edges]

    reach([(holder, frozenset()) for holder in holders], visit)
    order = {state: index for index, state in enumerate(edges_of)}
    graph = GroupGraph({order[state]: {order[target] for _, target in edges} for state, edges in edges_of.items()})
    component_of = {state: index for index, component in enumerate(graph.components()) for state in component}
    return frozenset(
        field
        for state, edges in edges_of.items()
        for field, target in edges
        if component_of[order[target]] == component_of[order[state]]
    )


def _construction_of(model: DefaultConstructionHost, selected: SelectedValues) -> _DefaultConstruction | None:
    """Return how the runtime builds the models the defaults of a model's fields hold, as its type declares."""
    return model.default_construction(selected)


_DefaultRead: TypeAlias = (
    "tuple[ModuleContextView, DataModel, DataModelFieldBase, _DefaultConstruction, object, _BuiltModel | None]"
)
"""A field's default as read, with its module, its model, the construction of its model and the released row's value."""
_DefaultWrite: TypeAlias = "tuple[ModuleContextView, DataModel, DataModelFieldBase, object, list[DataType]]"
"""A field's default to write, with its module, its model and the types of other fields' types it names."""


def _read_default_value(
    model: DataModel, field: DataModelFieldBase, reading: _DefaultConstruction | None, released: _BuiltModel | None
) -> object:
    """Return the default as ``reading`` reads it where it changes, else the released row's value, None for neither."""
    if reading is None:
        return released
    value = read_default(model, field.data_type, field.default, reading)
    return released if value is _UNTAKEN or value is field.default else value


def _decided_default_values(reads: Sequence[_DefaultRead]) -> list[_DefaultWrite]:
    """Return the defaults to write: each value read, or the released row's where the value read cannot be written.

    It cannot where its models would build themselves again through the values read (``builds_again``), or where it
    names a model of a module the field's module names no model of yet, as a new import could close a cycle.
    """
    read_values = {id(field): value for _, _, field, _, value, _ in reads}
    named_modules: dict[int, set[str]] = {}
    writes: list[_DefaultWrite] = []
    for ctx, model, field, construction, value, released in reads:
        own = {id(node) for node in field.data_type.all_data_types}
        named = [part.node for part in _default_parts(value) if id(part.node) not in own]
        if value is released or not (
            any(construction.builds_again(source, read_values) for source in _built_sources(value))
            or (named and not _names_no_new_module(named, _cached_named_modules(named_modules, ctx)))
        ):
            writes.append((ctx, model, field, value, named))
        elif released is not None:
            writes.append((ctx, model, field, released, []))
    return writes


def _named_modules(ctx: ModuleContextView) -> set[str]:
    """Return the modules of the models of a module and of the models they name."""
    return {model.module_name for model in ctx.models} | {
        source.module_name
        for model in ctx.models
        for data_type in _named_data_types(model)
        if (reference := data_type.reference) is not None and (source := _model_of_reference(reference)) is not None
    }


def _cached_named_modules(cache: dict[int, set[str]], ctx: ModuleContextView) -> set[str]:
    """Return ``_named_modules`` of a module, computed once per module and kept in ``cache`` by its ``id``."""
    if (modules := cache.get(id(ctx))) is None:
        modules = cache[id(ctx)] = _named_modules(ctx)
    return modules


def _names_no_new_module(named: Iterable[DataType], modules: set[str]) -> bool:
    """Return whether each model the types ``named`` name is of one of ``modules``."""
    return all(
        (reference := node.reference) is not None
        and (source := _model_of_reference(reference)) is not None
        and source.module_name in modules
        for node in named
    )


def _hint_alias_values(
    field: DataModelFieldBase, reused: Mapping[int, DataModel], members: KeyedModels, imports: Imports
) -> dict[int, DataType]:
    """Return the values the hint of ``field`` writes in place of evaluated aliases, by the ``id`` of their reference.

    The hint writes the value of an evaluated alias whose value quotes a name (``_written_alias_values``) where the
    field's module does not resolve the name as the alias's module does. An alias of the field's own module (one of
    ``members``) is kept. Where the field's module binds every quoted name to the model the value names by it
    (``_binds_quoted_name``), the string resolves to that model, as it always did, and the alias is kept; a name the
    module leaves unbound or binds to another class (a class of its own, an import of another module's class of that
    name) is written (#7678). A reference names its model, or the one ``--reuse-model`` writes in its place
    (``reused``, by the ``id`` of the reference it replaced).
    """

    def model_of(reference: Reference) -> object:
        return reused.get(id(reference), reference.source)

    return _written_alias_values(
        (reference for data_type in field.data_type.all_data_types if (reference := data_type.reference) is not None),
        model_of,
        lambda reference: members.key_of(reference) in members.models,
        lambda name, quoted: _binds_quoted_name(name, quoted, imports),
    )


def _binds_quoted_name(name: str, reference: Reference, imports: Imports) -> bool:
    """Return whether the module of ``imports`` binds ``name`` to the model ``reference`` names, quoted as ``name``.

    Only an import of that model that binds that name does (``Imports.reference_paths``, with the alias the import
    takes); a class of the module's own of that name is another class. The model is never one of the module's own: an
    alias of another module whose value reached it would make the two modules import each other, and modules that do
    are written as one.
    """
    return (import_ := imports.reference_paths.get(reference.path)) is not None and imports.get_effective_name(
        import_.from_, import_.import_
    ) == name


def prepare_type_alias_fields(parser: RenderPrepHost, state: _FinalizeState[Any]) -> None:
    """Prepare alias bodies once every module has collapsed its roots.

    A type alias has no model config to select Python's regex engine, so its patterns carry it,
    and its constraints use ``Annotated`` because type checkers reject ``con*`` calls in aliases.
    Module imports drop the replaced ``con*`` imports; finalization adds the annotation imports.
    """
    prepare_field = cast("Callable[..., bool]", parser.data_model_field_type.PREPARE_TYPE_ALIAS_FIELD)
    prepared_patterns: dict[str, PythonRuntimeExpression] = {}
    unused = run_unused_models(parser, state)
    replace_field_type = parser.generation_store.builder().replace_field_type
    for ctx in state.contexts:
        for model in ctx.models:
            if not isinstance(model, TypeAliasBase) or model in unused or not model.fields:
                continue
            previous_imports = model.imports
            if prepare_field(field := model.fields[0], prepared_patterns, replace_field_type):
                field.invalidate_semantic_caches()
                current_imports = model.imports
                parser._import_ledger.remove(
                    ctx.imports,
                    [import_ for import_ in previous_imports if import_ not in current_imports],
                    ImportProducer("type-alias-fields", model, field),
                )
                parser._register_runtime_expression()


def finalize_rendered_nullability(parser: RenderPrepHost, state: _FinalizeState[Any]) -> None:
    """Write the None each type hint of every model renders, once per node, before imports and rendering read it.

    It runs after the module bodies: the members' hints read the union operator and the quotes that updating type
    aliases writes (row ``legacy-member-null-from-hint-text``).
    """
    seen: set[int] = set()
    for model in _context_models(state.contexts):
        for field in model.fields:
            for data_type in field.data_type.all_data_types:
                if id(data_type) not in seen:
                    seen.add(id(data_type))
                    parser._graph_builder.write_rendered_null(data_type)


def collect_all_models(state: _FinalizeState[Any]) -> None:
    """Take the models of every module, before unused models leave them."""
    state.all_models = _context_models(state.contexts)


def finalize_sequence_interface(state: _FinalizeState[Any]) -> None:
    """Let each root model decide whether it renders the sequence interface."""
    for model in state.all_models:
        model.finalize_sequence_interface()


def decide_nested_model_default_factories(parser: RenderPrepHost, state: _FinalizeState[Any]) -> None:
    """Decide the nested models' default factories over the model lists the modules write, unused models gone."""
    leaving = run_unused_models(parser, state)
    cast("RenderReady", RENDER_READY.get()).nested_factories = parser._nested_model_default_factory_decision(
        [leaving.written(ctx.models) for ctx in state.contexts],
        parser._recursion_facts["require_update"],
    )


def freeze_field_render_plans(state: _FinalizeState[Any]) -> None:
    """Freeze one render plan for every field of the models that render fields from plans (B2 follows).

    Each plan is built from the field's facts, final here, and kept with the expression of the field's type hint.
    Under row ``legacy.L-NF`` the plan reads the nested-factory decision, and a field whose factory it changes
    keeps the plan without it for the import snapshot.
    """
    ready = cast("RenderReady", RENDER_READY.get())
    for model in state.all_models:
        if not model._FREEZES_FIELD_RENDER_PLANS:
            continue
        for model_field in model.fields:
            if (plan := model_field._build_frozen_render_plan()) is None:
                continue
            field = cast("PlannedField", model_field)
            import_plan = None
            if ready.nested_factories is not None:
                import_text = field._render_plan_text(plan)
                with ready.nested_factories_decided():
                    decided = cast("FieldRenderPlan", field._build_frozen_render_plan())
                    if field._render_plan_text(decided) != import_text:
                        import_plan = plan
                plan = decided
            ready.freeze(field, plan, import_plan, type_expr_of(model_field.data_type))
