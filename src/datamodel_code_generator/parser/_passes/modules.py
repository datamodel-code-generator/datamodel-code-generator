"""The module passes (L5): what the models of one output module take while the module is processed.

Each pass is a function of the parser and the models or the state of the module, called from the pipeline tables of
``parser/_passes/_tables.py`` once per output module; the parser comes in through ``ModulesHost`` (importing the
models of other modules, reuse, collapse and discriminator tags through the narrower ``ImportFromHost``, ``ReuseHost``,
``CollapseHost`` and ``DiscriminatorHost``) and the state through ``ModuleStateView``, which ``Parser`` and its module
state satisfy structurally. ``process_each_module`` runs the passes of each module through the
``_process_single_module`` hook (``ModuleLoopHost``); ``settle_kept_parent_roots``, ``apply_base_stand_in_imports``,
``write_rule_aliases_as_classes`` (``RuleAliasHost``), ``name_inner_models_in_rules``, ``settle_discriminated_unions``
and ``type_users_of_looping_ref_chains_by_any`` (``DroppedRootModelUsersHost``) run once every module is processed, on
the run through ``ModulesRun``.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from functools import partial
from itertools import chain
from typing import TYPE_CHECKING, Any, Final, Literal, TypeAlias, cast, final, get_args

from typing_extensions import Protocol, Unpack, override

from datamodel_code_generator._constraint_applicability import (
    ITEM_COUNT_KEYWORDS,
    STRING_KEYWORDS,
    TAG_LITERAL_UNTAKEN_KEYWORD,
)
from datamodel_code_generator._container_kinds import (
    BUILTIN_CONTAINERS,
    CONTAINER_FLAGS,
    CONTAINERS,
    GIVEN_CONTAINERS,
    MAPPINGS,
    SETS,
    UNHASHABLE_CONTAINERS,
)
from datamodel_code_generator._graph import reach
from datamodel_code_generator._graph_links import type_children
from datamodel_code_generator._internal_utils import get_most_of_parent
from datamodel_code_generator._model_keys import (
    ModelKey,
    is_fieldless_site,
    is_item_counts_site,
    model_key_of,
    names_by_path,
)
from datamodel_code_generator._records import mutable_record
from datamodel_code_generator._reference_graph import (
    EdgeKind,
    GraphSnapshot,
    reference_graph,
    walk_graph,
)
from datamodel_code_generator._requirements import pydantic_target_meets, python_target_meets
from datamodel_code_generator._shared_types import _CollapseRootModelsRecursionError
from datamodel_code_generator._user_keys import class_field_key, class_key, model_type_override, record_written_as
from datamodel_code_generator.enums import CollapseRootModelsNameStrategy, FieldTypeCollisionStrategy
from datamodel_code_generator.imports import IMPORT_OPTIONAL, IMPORT_UNION, Import
from datamodel_code_generator.model._decisions.collapse_eligibility import (
    CollapseSiteFacts,
    LaterHolderFacts,
    keeps_root_model_named,
    later_holders_follow,
)
from datamodel_code_generator.model._decisions.enum_kind import decide_enum_kind, holds_inherited_member_value
from datamodel_code_generator.model._decisions.literal_default import decide_literal_default
from datamodel_code_generator.model._decisions.tag_value import (
    struct_tag_field,
)
from datamodel_code_generator.model.base import (
    UNDEFINED,
    ConstraintsBase,
    DataModel,
    DataModelFieldBase,
    _build_for_target,
    _effective_field_owners,
    _find_base_classes,
    _has_root_field_constraints,
    _model_key_of_model,
    _ModelKeys,
    _reference_names_model,
    _root_constraint_keywords,
    _share_path_identity,
    _with_field_origin,
    get_inherited_fields,
    inherited_root_field,
    linearize_data_models,
)
from datamodel_code_generator.model.enum import Enum, Member, _enum_class, enum_value_base, get_raw_enum_member_value
from datamodel_code_generator.model.type_alias import TypeAlias as PlainTypeAlias
from datamodel_code_generator.model.type_alias import TypeAliasBase, _alias_links
from datamodel_code_generator.parser._graph_ids import UNRESOLVED_MODEL_KEY, keyed_models
from datamodel_code_generator.parser._imports_plan import ImportProducer
from datamodel_code_generator.parser._model_shapes import REUSE_MODEL
from datamodel_code_generator.parser._passes._import_binding import (
    ModuleImportTarget,
    ReferenceExpressionHost,
    ReimportHost,
    emitting_module_name,
    import_references,
    reimport_module_references,
)
from datamodel_code_generator.parser._passes._keys import (
    _DERIVED_FROM_KEY,
    site_constraints,
    with_unique_items_set,
)
from datamodel_code_generator.parser._passes._name_allocation import scheme_resolver
from datamodel_code_generator.parser._passes._reference_users import (
    ReferenceUsersHost,
    alias_loops,
    type_additional_properties_users,
    type_reference_users,
)
from datamodel_code_generator.parser._passes._shared import (
    _TYPE_DEPENDENT_CONSTRAINTS_KEY,
    CollapsedReuseHost,
    CollapseRootModelsHost,
    ConstructorInfoHost,
    DataModelTypeHost,
    DeduplicationHost,
    DiscriminatorValue,
    GenerationStoreHost,
    GenericBaseHost,
    GraphBuilderHost,
    MergedDuplicatesHost,
    ModuleMembersHost,
    ModuleScopeView,
    OutputOptionsHost,
    PreparedModulesHost,
    RebuildHost,
    RecursionFactsHost,
    ReplacedRootsHost,
    RootModelHost,
    RootModelTypeHost,
    TargetPythonVersionHost,
    _annotated_reference,
    _assign_module_name,
    _context_models,
    _derived_models,
    _get_model_module_name,
    _ModelPositions,
    _named_data_types,
    _nodes_with_paths,
    _restore_inherited_field_names_for_unique_aliases,
    _rule_data_types,
    _runtime_validation_reference_keys,
    _written_name,
    _written_type_names,
    additional_properties_holder,
    aliases_first,
    assignment_facts_of,
    carried_model_identities,
    class_body_references,
    class_override_import,
    compared_models,
    enum_site_override_import,
    generic_base_config,
    get_constructor_field_adjustment,
    get_inherited_constructor_info,
    holds_own_unique_items_set,
    inherited_attribute_bindings_of,
    keyed_module_members,
    merge_duplicate,
    merged_models,
    module_member_keys,
    module_members,
    rebuilt_as,
    removes_reuse_duplicate,
    require_update_action,
    run_unused_models,
    site_display_name,
    subclass_duplicate,
    takes_hashable_value,
    unhashable_unique_sets,
    unimported_model_keys,
    unique_items_plan,
)
from datamodel_code_generator.parser._passes._state import (
    ConfigT,
    ContextT,
    ModuleImportsView,
    RecursionFacts,
    ResultT,
    _KeptHolder,
    _KeptParentRoot,
)
from datamodel_code_generator.parser._passes._warnings import warn_as_parser_base
from datamodel_code_generator.parser._phases import container_copy, rewrite_additional_properties, rewrite_field_copy
from datamodel_code_generator.parser._tag_plan import (
    KeptTagField,
    MsgspecUnion,
    TagOptions,
    TagPlanHost,
    TagReading,
    UnionSite,
    UnionTagDecision,
    VariantTagField,
    _site_reading,
    appended_takes_struct_tag,
    collapsed_duplicate,
    collapsed_item_site,
    field_namer,
    has_any_variant,
    has_reused_variant,
    iter_tag_field_decisions,
    iter_unbuildable_inlined_unions,
    iter_union_sites,
    listed_schemas_of_member,
    located_mapping,
    mapped_struct_tag,
    nested_variant_tags,
    settle_site,
    shared_site_names,
    site_validity,
    tag_msgspec_unions,
    tag_satisfies_pattern,
    taggable_variant,
    union_site,
    union_view,
)
from datamodel_code_generator.parser._type_overrides import (
    TypeOverridesHost,
    apply_override_to_data_type,
    apply_override_to_field,
    mark_untaken_constraints,
)
from datamodel_code_generator.python_literal import runtime_expression_imports, stable_repr
from datamodel_code_generator.reference import ModelResolver, enum_literal_of, schema_path_of
from datamodel_code_generator.types import (
    DataType,
    Types,
    _alias_quoted_names,
    _copy_data_type,
    _field_constraint_keywords,
    written_union_members,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence

    from datamodel_code_generator._user_keys import ClassScope
    from datamodel_code_generator.config import ParserConfig
    from datamodel_code_generator.enums import TargetPydanticVersion
    from datamodel_code_generator.imports import Imports
    from datamodel_code_generator.model.output import OutputModelContext
    from datamodel_code_generator.parser._field_rows import FieldFacts, FieldRow
    from datamodel_code_generator.parser._graph_ids import KeyedModels
    from datamodel_code_generator.parser._imports_plan import ModuleImportLedger
    from datamodel_code_generator.parser._passes._shared import UniqueItemsPlan
    from datamodel_code_generator.parser._passes._state import (
        ModuleContextView,
        ModuleModels,
        ModulePath,
        ProcessingRun,
        _ConstNarrowing,
    )
    from datamodel_code_generator.parser._tag_plan import (
        DiscriminatorTag,
        MsgspecOutcome,
        TagPlan,
    )
    from datamodel_code_generator.parser.generation import GraphBuilder
    from datamodel_code_generator.reference import ModelType, Reference
    from datamodel_code_generator.types import DataTypeManager


class CollisionRenameHost(Protocol):
    """The options that decide whether the module passes rename a type that a field is named like."""

    @property
    def data_model_type(self) -> type[DataModel]:
        """The model type of the output."""

    @property
    def field_type_collision_strategy(self) -> FieldTypeCollisionStrategy | None:
        """How a field named like its type is told apart from it, if configured."""

    @property
    def rename_redeclared_fields_hiding_types(self) -> bool:
        """Whether a class that redeclares a renamed field that hides its type holds it under the new name."""

    @property
    def rename_fields_hiding_types_from_type_checkers(self) -> bool:
        """Whether a field that a class body assigns and that is named like its type is told apart from it."""


def _hiding_legacy_rows(parser: CollisionRenameHost) -> frozenset[str]:
    rows = set[str]()
    if not parser.rename_redeclared_fields_hiding_types:
        rows.add("legacy-redeclared-hiding-field-keeps-name")
    if not parser.rename_fields_hiding_types_from_type_checkers:
        rows.add("legacy-field-hides-type-from-checkers")
    return frozenset(rows)


def renames_colliding_types(parser: CollisionRenameHost) -> bool:
    """Return whether the run renames a type that a field is named like, instead of the field.

    The strategy asks for it where the output renames types. A type checker reads a field without an alias, which has
    to keep its name, as the field where the class body assigns it, so under
    ``--rename-fields-hiding-types-from-type-checkers`` such an output renames the type.
    """
    model_type = parser.data_model_type
    return (
        parser.field_type_collision_strategy == FieldTypeCollisionStrategy.RenameType
        and model_type.SUPPORTS_FIELD_TYPE_RENAMING
    ) or (
        "legacy-field-hides-type-from-checkers" not in _hiding_legacy_rows(parser)
        and not model_type.SUPPORTS_FIELD_RENAMING
        and model_type.HIDING_FIELD_RESOLUTION == "type"
    )


def renames_hiding_fields(parser: CollisionRenameHost) -> bool:
    model_type = parser.data_model_type
    return model_type.SUPPORTS_FIELD_RENAMING or (
        "legacy-field-hides-type-from-checkers" not in _hiding_legacy_rows(parser)
        and model_type.HIDING_FIELD_RESOLUTION is not None
    )


def follows_hiding_field_renames(parser: CollisionRenameHost) -> bool:
    return "legacy-redeclared-hiding-field-keeps-name" not in _hiding_legacy_rows(parser)


class ModulesHost(
    CollisionRenameHost,
    GenericBaseHost,
    ConstructorInfoHost,
    ReplacedRootsHost,
    TypeOverridesHost,
    GenerationStoreHost,
    MergedDuplicatesHost,
    CollapseRootModelsHost,
    OutputOptionsHost,
    RootModelTypeHost,
    TargetPythonVersionHost,
    TagPlanHost,
    Protocol,
):
    """The options, run state and hooks of the parser that the module passes read and write."""

    @property
    def remove_unused_models_beside_type_overrides(self) -> bool:
        """Whether the unused models leave a module that model-level type overrides take models out of."""

    @property
    def _python_import_target_paths(self) -> set[str]:
        """The paths of the empty models parsed for schemas whose ``x-python-import`` types their uses."""

    @property
    def _output_model_context(self) -> OutputModelContext:
        """The capabilities of the output model types."""

    @property
    def _const_narrowed_values(self) -> dict[int, tuple[DataType, _ConstNarrowing]]:
        """The values typed by an enum that a const narrows, by data type id, with that const."""

    @property
    def _constrained_decimal_alias_model_ids(self) -> set[int]:
        """The models of the modules where a field named ``Decimal`` may shadow the type."""

    @property
    def _enum_admits_other_values(self) -> list[tuple[DataModelFieldBase, _ConstNarrowing]]:
        """The values typed by an enum whose const admits only one of its values, with that const."""

    @property
    def _hidden_named_types(self) -> dict[tuple[ModelKey, str | None], bool]:
        """Whether a field hides the named type of its model, by model key and field name."""

    @property
    def _hiding_field_names(self) -> dict[tuple[ModelKey, str | None], str]:
        """The new names of the fields that hide a named type, by model key and field name."""

    @property
    def _import_ledger(self) -> ModuleImportLedger:
        """The ledger of the imports each module adds."""

    @property
    def _type_override_imports(self) -> dict[str, Import]:
        """The imports of the types that override models and fields, by model name or scoped field name."""

    @property
    @override
    def model_resolver(self) -> ModelResolver:
        """The resolver of model and field names."""

    @property
    def builtin_names(self) -> frozenset[str]:
        """The builtin names of the target Python version."""

    @property
    def keep_model_order(self) -> bool:
        """Whether models keep the order of the schema."""

    @property
    def results(self) -> list[DataModel]:
        """The parsed models."""

    @property
    def set_default_enum_member(self) -> bool:
        """Whether defaults that match an enum member are written as that member."""

    @property
    def snake_case_field(self) -> bool:
        """Whether field names are written in snake case."""

    @property
    def treat_dot_as_module(self) -> bool | None:
        """Whether dots in schema names make modules."""

    @property
    def use_annotated(self) -> bool:
        """Whether field constraints are written inside ``Annotated``."""

    @property
    def use_one_literal_as_default(self) -> bool:
        """Whether a field of one literal takes it as its default."""

    @property
    def use_root_types_for_mixed_union_map_keys(self) -> bool:
        """Whether a union map key with a non-RootModel member is typed by the root types of its RootModels too."""

    @property
    def use_tuple_for_closed_arrays(self) -> bool:
        """Whether closed arrays are written as tuples."""

    @property
    def use_unique_items_as_set_by_value(self) -> bool:
        """Whether the sets are decided on the final types."""

    @property
    def use_unique_items_as_set(self) -> bool:
        """Whether arrays of unique items are written as sets."""

    @property
    def _unique_set_defaults(self) -> dict[int, tuple[DataModelFieldBase, Any]]:
        """The list default of each field whose default --use-unique-items-as-set wrote as a set, by the field's id."""


class ReuseHost(RecursionFactsHost, DeduplicationHost, Protocol):
    """The options, run state and hooks of the parser that module-scope reuse reads and writes."""

    @property
    def config(self) -> ParserConfig:
        """The parser configuration."""

    @property
    def _removed_reuse_users(self) -> dict[int, tuple[DataType, list[str]]]:
        """The data types whose duplicate reuse removed, by id, with the paths they named."""


class ParsedModelsHost(Protocol):
    """The parsed models."""

    @property
    def results(self) -> list[DataModel]:
        """The parsed models."""


def _parsed_and_module_models(parser: ParsedModelsHost, models: Iterable[DataModel]) -> Collection[DataModel]:
    """Return the parsed models and ``models``, each once, in the order they come first."""
    return {id(model): model for model in chain(parser.results, models)}.values()


class InlineVariantHost(Protocol):
    """What deciding which inline variants take the tag they inherit reads of the parser."""

    @property
    def config(self) -> ParserConfig:
        """The parser configuration."""

    @property
    def _tag_plan(self) -> TagPlan:
        """What the tag passes of the parse recorded."""

    @property
    def field_name_model_type(self) -> ModelType:
        """The model type that field names are validated for."""

    @property
    def model_resolver(self) -> ModelResolver:
        """The resolver of model and field names."""

    @property
    def results(self) -> list[DataModel]:
        """The parsed models."""

    @property
    def use_enum_values_in_discriminator(self) -> bool:
        """Whether discriminator tags are written as the members of their enums."""

    @property
    def merge_shared_variant_tags(self) -> bool:
        """Whether a variant that discriminated unions tag differently takes every tag they give it."""

    @property
    def use_unmapped_variant_tag_values(self) -> bool:
        """Whether a variant a mapping names also takes the values of its tag field that nothing else claims."""

    @property
    def read_mapping_keys_by_schema_tag_type(self) -> bool:
        """Whether mapping keys are read against the type the schema declares for the tag field."""

    @property
    def _collapsed_reuse_users(self) -> dict[int, tuple[DataType, Reference]]:
        """The data types collapsed reuse redirected, with the reference each named before."""


class CollapseHost(
    CollisionRenameHost,
    GenericBaseHost,
    InlineVariantHost,
    RecursionFactsHost,
    ReimportHost,
    GenerationStoreHost,
    CollapseRootModelsHost,
    RootModelHost,
    Protocol,
):
    """The options, run state and hooks of the parser that collapsing root models reads and writes."""

    @property
    def _model_type_override_imports(self) -> dict[str, Import]:
        """The imports of the types that override models, by model name; collapse keeps the models they replace."""

    @property
    def _collapses_list_item_root_models(self) -> bool:
        """Whether collapse inlines the root models that list items name."""

    @property
    def use_tuple_for_closed_arrays(self) -> bool:
        """Whether a closed array is written as a tuple."""

    @property
    def keep_constrained_root_models_in_every_container(self) -> bool:
        """Whether a constrained root model stays named inside every container of its holder."""

    @property
    def keep_enum_literal_aliases(self) -> bool:
        """Whether a type alias of the Literal of an enum stays named under collapse."""

    @property
    def keep_reference_null_on_collapsed_root_models(self) -> bool:
        """Whether a site that collapse gives the type of a root model admitting null keeps that null."""

    @property
    def keep_shared_members_on_collapsed_root_models(self) -> bool:
        """Whether a member that inlined copies of a root type share is replaced in every copy under collapse."""

    @property
    def keep_discriminators_on_collapsed_root_models(self) -> bool:
        """Whether collapse keeps the discriminator of a root model it inlines at every nested site, not only items."""

    @property
    def collapse_constrained_root_models_as_annotated(self) -> bool:
        """Whether collapse inlines a constrained string root as a member writing its constraints in ``Annotated``."""

    @property
    def use_annotated(self) -> bool:
        """Whether the output writes field constraints in ``Annotated``."""

    @property
    def target_pydantic_version(self) -> TargetPydanticVersion | None:
        """The Pydantic version the output targets, if configured."""

    @property
    def _const_narrowed_values(self) -> dict[int, tuple[DataType, _ConstNarrowing]]:
        """The values typed by an enum that a const narrows, by data type id, with that const."""

    @property
    def _copy_model_type(self) -> Callable[[DataType], DataType]:
        """The function that copies a data type tree without detaching its model references."""

    @property
    def _kept_parent_roots(self) -> dict[int, _KeptParentRoot]:
        """The roots that the ``parent`` strategy kept for their later holders, by id."""

    @property
    def collapse_root_models_name_strategy(self) -> CollapseRootModelsNameStrategy | None:
        """How collapsed root models name the models that replace them, if configured."""

    @property
    def collapse_shared_parent_wrappers(self) -> bool:
        """Whether every later holder of a root follows the ``parent`` decision of its first holder."""

    @property
    def data_model_field_type(self) -> type[DataModelFieldBase]:
        """The field type of the output."""

    @property
    def field_constraints(self) -> bool:
        """Whether constraints are written as ``Field()`` arguments."""

    @property
    def generate_schema_validators(self) -> bool:
        """Whether models get the schema validator rules the types cannot express."""

    @property
    def _self_named_root_models(self) -> list[DataModel]:
        """The root models naming themselves that the deduplication of root models dropped, whose users name them."""


class DiscriminatorHost(InlineVariantHost, CollapsedReuseHost, RootModelHost, Protocol):
    """The options, run state and hooks of the parser that writing discriminator tags reads and writes."""

    @property
    def _import_ledger(self) -> ModuleImportLedger:
        """The ledger of the imports each module adds."""

    @property
    def force_optional_for_required_fields(self) -> bool:
        """Whether required fields are made optional."""

    @property
    def tag_msgspec_by_payload_name(self) -> bool:
        """Whether msgspec tag fields are named by their payload names."""

    @property
    def use_msgspec_tagged_unions(self) -> bool:
        """Whether msgspec unions are tagged by their discriminators."""

    def _create_discriminator_data_type(
        self,
        enum_source: Enum | None,
        discriminator_values: list[DiscriminatorValue],
        discriminator_model: DataModel,
        imports: Imports,
    ) -> DataType:
        """Return the type of a tag field, of the members of its enum if it has one."""

    def _build_field(
        self,
        row: FieldRow,
        /,
        data_type: DataType,
        *,
        source_name: str | None = None,
        scope: ClassScope | None = None,
        **facts: Unpack[FieldFacts],
    ) -> DataModelFieldBase:
        """Build a field of a model the parser writes, with the configured options its ``row`` takes."""


class ImportFromHost(ReferenceExpressionHost, ModuleMembersHost, GraphBuilderHost, Protocol):
    """The option, the import ledger, the replaced roots, the stand-ins and the dropped roots that importing reads."""

    @property
    def _self_named_root_models(self) -> list[DataModel]:
        """The root models naming themselves that the deduplication of root models dropped, whose users name them."""


class DroppedRootModelUsersHost(ReferenceUsersHost, Protocol):
    """The dropped roots, the store and the data types that typing the users of a dropped root model reads."""

    @property
    def _self_named_root_models(self) -> list[DataModel]:
        """The root models naming themselves that the deduplication of root models dropped, whose users name them."""

    @property
    def data_type_manager(self) -> DataTypeManager:
        """The data type manager of the parser."""


class ModuleLoopHost(RecursionFactsHost, TagPlanHost, Protocol[ConfigT, ContextT, ResultT]):
    """The hook and run state of the parser that processing the output modules one by one calls and writes."""

    def _process_single_module(  # noqa: PLR0917
        self,
        module_: ModulePath,
        models: list[DataModel],
        results: dict[ModulePath, ResultT],
        config: ConfigT,
        internal_modules: set[ModulePath],
        model_path_to_module_name: dict[str, str],
        require_update_action_models: list[str],
        unused_models: list[DataModel],
    ) -> ContextT:
        """Process a single module and return its context."""


class ModuleOrderHost(PreparedModulesHost, GraphBuilderHost, Protocol):
    """The output modules and the builder that the passes moving models write the model lists through."""


class RuleAliasHost(ImportFromHost, DataModelTypeHost, RebuildHost, PreparedModulesHost, Protocol):
    """The options, run state and hook of the parser that writing rule aliases as classes reads and calls."""


class PlainAliasHost(RuleAliasHost, Protocol):
    """The option of the parser that writing the aliases of recursive classes as plain aliases reads."""

    @property
    def use_plain_alias_for_recursive_models(self) -> bool:
        """Whether a Pydantic alias of a class that names itself or names the alias is a plain ``TypeAlias``."""


class PlainAliasMoveHost(PlainAliasHost, RecursionFactsHost, Protocol):
    """The parser that writes the aliases of recursive classes as plain aliases and moves those the class names back.

    The classes the aliases move after take the reference update action (``require_update_action``).
    """


class AliasReadMoveHost(ModulesHost, PreparedModulesHost, Protocol):
    """The parser that writes the plain aliases whose quoted names a class's namespace binds after their classes."""


class ModuleStateView(ModuleScopeView, ModuleImportsView, Protocol):
    """What the module passes read and write of the state of one ``_process_single_module`` call."""

    model_list: list[DataModel]
    model_list_before_override_removal: list[DataModel]
    all_module_fields: set[str]
    unused_models_start: int
    current_unused_models: Sequence[DataModel]

    @property
    def unused_models(self) -> list[DataModel]:
        """The models no module writes, collected over the modules processed so far."""


class ModulesRun(ModuleScopeView, Protocol):
    """What the module passes that run once every module is processed read of the run."""

    @property
    def contexts(self) -> Sequence[ModuleContextView]:
        """The processed modules, in module order."""

    @property
    def unused_models(self) -> list[DataModel]:
        """The models no module writes."""

    @property
    def model_to_module_models(self) -> dict[DataModel, tuple[ModulePath, list[DataModel]]]:
        """The module and the model list the module structure recorded for each model."""

    @property
    def module_models(self) -> ModuleModels:
        """The model list the module structure recorded for each module."""


def _named_enum(source: DataModel) -> Enum | None:
    """Return the enum a value typed by ``source`` names: ``source``, or the enum the root of a nullable enum types.

    None when the root types no enum, as when its const already makes it a Literal.
    """
    if isinstance(source, Enum):
        return source
    return next(
        (
            nested_source
            for root in source.fields[:1]
            for nested in root.data_type.all_data_types
            if nested.reference is not None and isinstance(nested_source := nested.reference.source, Enum)
        ),
        None,
    )


ModelName: TypeAlias = str
ModelNames: TypeAlias = set[ModelName]
ModelDeps: TypeAlias = dict[ModelName, set[ModelName]]


def _is_builtin_type_collision(current_name: str, data_type: DataType) -> bool:
    if data_type.type == current_name and not data_type.import_:
        return True

    if (slot := BUILTIN_CONTAINERS.get(current_name)) is not None:
        return bool(getattr(data_type, CONTAINER_FLAGS[slot])) or (
            (given := data_type.given_container) is not None and GIVEN_CONTAINERS[given].written.name == current_name
        )

    return False


_KEEP_MODEL_ORDER_EDGES: Final = (EdgeKind.DEFINITION, EdgeKind.FIELD)
"""The edges keep model order keeps the models of one cycle together over."""


def _keep_model_order_deps(
    models: list[DataModel],
    imported: ModelNames,
    *,
    pydantic_v2_root_model_type: type[DataModel] | None,
    use_deferred_annotations: bool,
) -> tuple[ModelDeps, ModelDeps]:
    """Return the models each model depends on through its bases, and through its bases and fields, by class name.

    Only models of the module that it does not import count. The fields count where the definition of the model reads
    them (``definition_reads``, row ``legacy-keep-order-type-statement``), the annotations of a class unless
    ``use_deferred_annotations`` defers them, whatever the target defers natively; schema validator rules count as
    bases.
    Row ``legacy-keep-order-short-name``: a reference names a model of the module by its short name, so it also adds a
    false dependency on a same-named model of another module imported as a module.
    """
    model_names: ModelNames = {model.class_name for model in models}
    runtime_validation_references = _runtime_validation_reference_keys(models, same_module=False)
    class_names = (
        {model_key_of(model.reference): model.class_name for model in models} if runtime_validation_references else {}
    )
    strong_deps: ModelDeps = {}
    all_deps: ModelDeps = {}

    def names_by_short_name(references: Iterable[Reference], class_name: str) -> set[ModelName]:
        return {
            r
            for r in {reference.short_name for reference in references}
            if r in model_names and r not in imported and r != class_name
        }

    for model in models:
        class_name = model.class_name
        references = list(
            class_body_references(
                model,
                row="legacy-keep-order-type-statement",
                root_model_type=pydantic_v2_root_model_type,
                evaluates_annotations=not use_deferred_annotations,
            )
        )
        strong = names_by_short_name((reference for edge, reference in references if edge == "base"), class_name)
        deps = names_by_short_name((reference for _, reference in references), class_name)
        if reference_keys := runtime_validation_references.get(model_key_of(model.reference)):
            runtime_validation_deps = {class_names[reference_key] for reference_key in reference_keys} - imported
            strong |= runtime_validation_deps
            deps |= runtime_validation_deps
        strong_deps[class_name] = strong
        all_deps[class_name] = deps
    return strong_deps, all_deps


def _kept_model_order(
    models: Sequence[DataModel],
    imports: Imports,
    *,
    pydantic_v2_root_model_type: type[DataModel] | None,
    use_deferred_annotations: bool,
) -> list[DataModel]:
    """Return the models in a deterministic order based on their dependencies.

    Starts from class_name order and only moves models when required to satisfy dependencies.
    Cycles are kept as SCC groups, in the order of their dependencies over the quotient of the snapshot; within each
    SCC, base-class dependencies are prioritized.
    """
    models = sorted(models, key=lambda x: x.class_name)
    imported: ModelNames = {i for v in imports.values() for i in v}
    model_by_name = {m.class_name: m for m in models}
    order_index = {m.class_name: i for i, m in enumerate(models)}
    strong_deps, all_deps = _keep_model_order_deps(
        models,
        imported,
        pydantic_v2_root_model_type=pydantic_v2_root_model_type,
        use_deferred_annotations=use_deferred_annotations,
    )
    key_of_name = {name: model_key_of(model.reference) for name, model in model_by_name.items()}
    name_of_key = {key: name for name, key in key_of_name.items()}
    graph = reference_graph(
        GraphSnapshot.KEEP_MODEL_ORDER,
        key_of_name.values(),
        {
            EdgeKind.DEFINITION: {
                key_of_name[name]: map(key_of_name.__getitem__, strong_deps[name]) for name in strong_deps
            },
            EdgeKind.FIELD: {
                key_of_name[name]: map(key_of_name.__getitem__, deps - strong_deps[name])
                for name, deps in all_deps.items()
            },
        },
    )
    components = [
        sorted(map(name_of_key.__getitem__, scc), key=order_index.__getitem__)
        for scc in graph.components(_KEEP_MODEL_ORDER_EDGES)
    ]
    components.sort(key=lambda members: order_index[members[0]])
    component_of = {name: i for i, members in enumerate(components) for name in members}
    component_graph = graph.quotient(
        {key: component_of[name] for key, name in name_of_key.items()}, _KEEP_MODEL_ORDER_EDGES
    )
    ordered_names: list[ModelName] = []
    for component_id in component_graph.dependency_order(lambda component_id: order_index[components[component_id][0]]):
        members = components[component_id]
        if len(members) > 1:
            members = [
                name_of_key[key]
                for key in graph.dependency_order(
                    (EdgeKind.DEFINITION,),
                    [key_of_name[name] for name in members],
                    lambda key: order_index[name_of_key[key]],
                )
            ]
        ordered_names.extend(members)
    return [model_by_name[name] for name in ordered_names]


def _replace_default_enum_list_members(
    default: list[Any],
    enum_source: Enum,
    alias: str | None,
    enum_members: list[Any] | None,
) -> list[Any] | None:
    values = default if enum_members is None else enum_members
    for index, value in enumerate(values):
        if isinstance(value, Member):
            continue
        if (enum_member := enum_source.find_member(value)) is None:
            continue
        if enum_members is None:
            enum_members = default.copy()
        enum_members[index] = enum_member
        if alias:
            enum_member.alias = alias
    return enum_members


def _value_positions(field: DataModelFieldBase) -> list[tuple[DataModelFieldBase | DataType, DataType]]:
    """Return each data type of ``field`` with the field or data type that holds it, the field's type first."""
    return [
        (field, field.data_type),
        *((holder, nested) for holder in field.data_type.all_data_types for nested in type_children(holder)),
    ]


def _named_reference(field: DataModelFieldBase, name: str | None) -> Reference | None:
    """Return the referenced type that the field's annotation names ``name``."""
    return next((ref for written, ref in _written_type_names((field,)) if written == name), None)


def _keeps_field_names(model: DataModel, model_type: type[DataModel]) -> bool:
    return isinstance(model, Enum) or (not model.BASE_CLASS and not isinstance(model, model_type))


def _same_named_references(model: DataModel, name: str | None, *, skips_aliases: bool) -> Iterator[Reference]:
    """Yield the types named ``name`` that the model's annotations refer to, by that name with ``skips_aliases``."""
    names = "written" if skips_aliases else "short-name"
    return (ref for written, ref in _written_type_names(model.fields, names=names) if written == name)


def _model_family(
    model: DataModel,
    derived_models: Mapping[ModelKey, list[DataModel]],
    *,
    keeps: Callable[[DataModel], bool] = lambda _: True,
) -> dict[ModelKey, DataModel]:
    """Return the models that the model inherits from or passes its fields on to, transitively, by model key.

    A walk goes on only through the models ``keeps`` holds, and a model it does not hold is not in the family.
    """
    keys = _ModelKeys()
    return {
        keys.of(kin): kin
        for kin in reach(
            (model,),
            lambda current: (
                kin
                for kin in chain(_find_base_classes(current), derived_models.get(model_key_of(current.reference), ()))
                if keeps(kin)
            ),
            keys.of,
        )
    }


def _family_field_names(family: Mapping[ModelKey, DataModel]) -> set[str]:
    return {
        name
        for member in family.values()
        for field in member.fields
        for name in (field.name, field.alias, *(field.validation_aliases or ()))
        if name is not None
    }


def _field_type_resolver(parser: ModulesHost, exclude_names: set[str] | None = None) -> ModelResolver:
    """Return a resolver of the ``field-type`` scheme around ``exclude_names``."""
    return scheme_resolver(
        "field-type",
        exclude_names=exclude_names,
        snake_case_field=parser.snake_case_field,
        target_python_version=parser.target_python_version,
    )


_DIRECTLY_REFERENCED: Final = "it is directly referenced by non-wrapper models"


def _parent_strategy_skipped(inner_class_name: str, reason: str) -> str:
    """Return the warning that the ``parent`` strategy leaves the root models of an inner model, for ``reason``."""
    return f"Cannot apply 'parent' strategy for '{inner_class_name}' - {reason}. Skipping collapse."


def _reached_ids(data_type: DataType) -> set[int]:
    """Return the ids of ``data_type`` and the types under it, through nested data types and dict keys."""
    reached: set[int] = set()
    data_type.walk(lambda _: None, reached)
    return reached


def _tag_discriminator_unions(builder: GraphBuilder, outcomes: list[tuple[MsgspecUnion, MsgspecOutcome, str]]) -> None:
    """Tag the msgspec unions the tag plan lets take struct tags (``tag_msgspec_unions``), recording each outcome.

    The unions it leaves untagged are warned about; those that wait for a later module are left as they are.
    """
    for union, outcome, reason in outcomes:
        union.decision.msgspec = outcome
        match outcome:
            case "applied":
                _apply_discriminator_tags(builder, union.tags, union.tag_field)
            case "deferred":
                continue
            case _:
                warn_as_parser_base(
                    f"Discriminator {stable_repr(union.tag_field)} of {union.decision.site.model.class_name} cannot be "
                    f"represented as msgspec tags: {reason}; its variants are left untagged.",
                    UserWarning,
                    stacklevel=2,
                )


def _apply_discriminator_tags(builder: GraphBuilder, tags: list[DiscriminatorTag], tag_field: str) -> None:
    for model, field, value in tags:
        if model.apply_discriminator_tag(field, tag_field, value):
            builder.set_field_extra(field, "is_classvar", value=True)


def _discriminator_tag_constraints(field: DataModelFieldBase) -> tuple[ConstraintsBase, dict[str, Any], str] | None:
    """Return the constraints of a tag an output model writes as ``Field()`` arguments, their values and pattern."""
    if not field.SUPPORTS_FIELD_CONSTRAINTS or not isinstance(constraints := field.constraints, ConstraintsBase):
        return None
    values = constraints.model_dump(by_alias=True, exclude_unset=True)
    if (pattern := values.pop(TAG_LITERAL_UNTAKEN_KEYWORD, None)) is None:
        return None
    return constraints, values, pattern


def _drop_discriminator_tag_patterns(
    builder: GraphBuilder,
    tag_fields: Iterable[VariantTagField],
    *,
    union_name: str,
    property_name: str,
) -> None:
    """Write the tags of a union without patterns where an output model writes constraints as ``Field()`` arguments.

    Pydantic checks a pattern on the tag's ``Literal`` by validating the value again as a ``str``, which hides the
    ``Literal`` from the discriminator, so the module does not import; the ``Literal`` decides a tag value inside its
    pattern anyway. A tag value outside its pattern is warned about, as the schema accepts no variant with that tag.
    The other constraints stay.
    """
    for variant, field, tag_values in tag_fields:
        if (found := _discriminator_tag_constraints(field)) is None:
            continue
        constraints, values, pattern = found
        for value in tag_values:
            if not tag_satisfies_pattern(value, pattern):
                warn_as_parser_base(
                    f"Discriminator {stable_repr(property_name)} of {union_name} tags {variant.class_name} with "
                    f"{stable_repr(value)}, which the pattern {stable_repr(pattern)} of its tag field rejects, so the "
                    f"schema accepts no {variant.class_name} with that tag; the tag is written without the pattern.",
                    UserWarning,
                    stacklevel=2,
                )
        builder.set_field_constraints(field, type(constraints).model_validate(values))
        field.invalidate_semantic_caches()


def record_listed_schemas(parser: InlineVariantHost, models: list[DataModel]) -> None:
    """Record the tags of the schemas each union lists (``listed_schemas_of_member``), while it still names them."""
    plan, users = parser._tag_plan, parser._collapsed_reuse_users
    reading = TagOptions(
        enum_member_tags=False, every_value=False, schema_key_types=True, schema_inherited_types=True
    ).reading({}, plan.union_written)
    for site in iter_union_sites(models):
        data_type = site.field.data_type
        plan.listed_unions.append([
            listed
            for member in written_union_members(data_type.data_types or (data_type,))
            for listed in listed_schemas_of_member(site, member, reading, users)
        ])


def write_listed_schema_tags(parser: DiscriminatorHost, _run: object) -> None:
    """Write the tags of the schemas the unions list (``TagPlan.listed_schema_tags``), and record them in the plan.

    A struct takes the first tag alone. A default that a pass wrote for the one tag of a field becomes the first of
    them. One the schema declares stays where it is one of them.
    """
    builder, plan = parser._graph_builder, parser._tag_plan
    plan.merged_variants = written = {**(plan.merged_variants or {})}
    for field, variant, joined in plan.listed_schema_tags(parser.results):
        key = (id(variant.model), variant.property_name)
        tags = joined[:1] if field.is_class_var else joined
        if field.is_class_var and (struct_tag := variant.model.discriminator_tag) is not None:
            variant.model.apply_discriminator_tag(field, struct_tag[0], tags[0])
        if field.default in field.data_type.literals and not (field.has_default and field.default in tags):
            builder.set_field_default(field, tags[0])
        builder.replace_field_type(field, field.data_type.__class__(literals=[*tags]))
        written[key] = tags
        if (recorded := plan.first_tags.get(key)) is not None:
            recorded.kept = [*dict.fromkeys((*recorded.kept, *tags))]
            recorded.struct_tags = [*joined] if field.is_class_var else []


def tag_reading(parser: InlineVariantHost) -> TagReading:
    """Return what the tags of the variants of the unions are read with (``TagReading``).

    The inline variants that may take the tag they inherit are asked first (``inline_variant_tags``), then the merged
    tags of the variants unions tag differently (``merged_variant_tags``), without ``--merge-shared-variant-tags`` only
    those ``write_listed_schema_tags`` recorded.
    """
    plan = parser._tag_plan
    namer = field_namer(parser.model_resolver, parser.field_name_model_type)
    options = TagOptions(
        parser.use_enum_values_in_discriminator,
        parser.use_unmapped_variant_tag_values,
        parser.read_mapping_keys_by_schema_tag_type,
        parser.config.read_allof_sites_by_their_schema,
    )
    return options.reading(plan.inline_variant_tags(parser.results, namer, options), plan.union_written).with_merged(
        plan.merged_variant_tags(parser.results, namer, options, collapsed_users=parser._collapsed_reuse_users)
        if parser.merge_shared_variant_tags
        else plan.merged_variants or {}
    )


def _get_single_discriminator_default(
    data_type: DataType,
    enum_source: Enum | None,
    expected_value: DiscriminatorValue | None,
) -> DiscriminatorValue | Member | None:
    if len(literals := data_type.literals) == 1:
        return literals[0]
    if (
        len(data_type.enum_member_literals) != 1
        or enum_source is None
        or (member := enum_source.find_member(expected_value, coerce_strings=True)) is None
    ):
        return None
    return member


def record_decimal_alias_models(parser: ModulesHost, state: ModuleStateView) -> None:
    """Remember the models of a module where a field named ``Decimal`` may shadow the type."""
    if "Decimal" in state.all_module_fields:
        parser._constrained_decimal_alias_model_ids.update(map(id, state.model_list))


def replace_unique_list_to_set(parser: ModulesHost, models: list[DataModel]) -> None:
    """Write the uniqueItems arrays of each field's own schema that ``unique_items_plan`` decides as sets.

    A field typed as another container, such as a ``Sequence``, keeps its type and its default. The array of a type
    list and the arrays a nested schema declares unique wait for reuse (``replace_merged_unique_list_to_set``). The type
    aliases are decided first, so the arrays of their holders read the sets their values hold (``aliases_first``). This
    is row ``legacy-unique-items-decided-before-collapse``: under --use-unique-items-as-set-by-value every array stays a
    list for the decision on the final types (``parser/_unique_sets.py``). The models the items name are read once
    root models collapsed (``replace_unhashable_unique_set_to_list``).
    """
    for model in aliases_first(models):
        for model_field in model.fields:
            if (
                plan := unique_items_plan(model_field, keeps_tuples=parser.use_tuple_for_closed_arrays, sources="field")
            ).sets:
                _write_unique_sets(parser, model_field, plan)


def replace_merged_unique_list_to_set(parser: ModulesHost, models: list[DataModel]) -> None:
    """Write the other uniqueItems arrays as sets where every model merged into its model declares them too.

    They are the array of ``type: [array, string]``, which reads ``uniqueItems`` since 0.89.0, and the arrays that a
    member of an anyOf or oneOf, the items of an array or the values of a map declare unique. Deduplication and reuse
    compared them as lists, so a model merged into the field's model may declare no ``uniqueItems`` at the same place,
    or declare it through a base: the array then keeps the list, which takes the values of both. An array in a union
    beside another member of its kind, an array or a map, that keeps its lists keeps the list too, as a msgspec union
    holds one of each. An array of the field's own schema that ``replace_unique_list_to_set`` kept a list, as its items
    were lists then, is read again with them: it becomes a set where the sets they become hash, frozen sets under
    --use-generic-container-types, and every model merged into its model declares it too. The type aliases are decided
    first, as in ``replace_unique_list_to_set``, so a holder never reads a set its alias's value keeps a list. The type
    of the additional properties that the settings of a model write (TypedDict ``extra_items``) is read as the field
    built from the additionalProperties schema, whose arrays are all those of nested schemas
    (``additional_properties_holder``). Under --use-unique-items-as-set-by-value the decision on the final types writes
    them (``parser/_unique_sets.py``).
    """
    keeps_tuples = parser.use_tuple_for_closed_arrays
    for model in aliases_first(models):
        merged = merged_models(parser, model)
        for model_field in model.fields:
            if (
                plan := unique_items_plan(
                    model_field,
                    keeps_tuples=keeps_tuples,
                    sources="merged",
                    merged=[_field_named(other, model_field.name) for other in merged],
                )
            ).sets:
                _write_unique_sets(parser, model_field, plan)
        if (holder := additional_properties_holder(model)) is not None and (
            plan := unique_items_plan(
                holder,
                keeps_tuples=keeps_tuples,
                sources="merged",
                merged=[additional_properties_holder(other) for other in merged],
            )
        ).sets:
            rewrite_additional_properties(
                parser._graph_builder,
                _copy_data_type,
                model,
                plan.sets,
                _unique_items_copy,
            )


def _field_named(model: DataModel, name: str | None) -> DataModelFieldBase | None:
    """Return the field ``name`` of a model, its own or else the one it inherits."""
    found = None
    for model_field in model.iter_all_fields():
        if model_field.name == name:
            found = model_field
    return found


def _write_unique_sets(parser: ModulesHost, model_field: DataModelFieldBase, plan: UniqueItemsPlan) -> None:
    """Write the lists of a field's type that ``plan`` decides as sets, and the field's list default as its set.

    Each set records that it is one (``with_unique_items_set``) and takes the place of its list in the type that holds
    it: a field's type holds its arrays, as the union an array's type is built in does (``legacy-non-array-first``).
    The field's list default is kept for ``replace_unhashable_unique_set_to_list``.
    """
    builder = parser._graph_builder
    for list_type in plan.sets:
        builder.swap_data_type(list_type, _unique_items_copy(list_type), refresh="deferred")
    if plan.default is not None:
        parser._unique_set_defaults[id(model_field)] = (model_field, model_field.default)
        builder.set_field_default(model_field, plan.default)
    builder.replace_field_type(model_field, model_field.data_type)


def _unique_items_copy(data_type: DataType, *, is_set: bool = True) -> DataType:
    """Return the set --use-unique-items-as-set writes from a list, which records that it is one.

    With ``is_set`` false, return the list that such a set turns back into, without the set record.
    """
    return with_unique_items_set(container_copy(data_type, is_set=is_set), wrote=is_set)


def replace_unhashable_unique_set_to_list(parser: ModulesHost, models: list[DataModel]) -> None:
    """Write back as lists the uniqueItems sets that cannot hold their items once root models collapsed.

    ``replace_unique_list_to_set`` and ``replace_merged_unique_list_to_set`` write the sets before collapse, which may
    still inline the model that the items of a set name, a RootModel written as an alias. Once it has, a set whose
    items take no hashable value, read with the class of the models they name, or that sits beside a member of its
    kind that such a set turned back into, is a list again (``unhashable_unique_sets``), asked for until none is left;
    a field none of whose sets of its own level is left takes back its list default. The type aliases are decided
    first, as in ``replace_unique_list_to_set``, so a holder reads the lists their values hold again. The type of the
    additional properties that the settings of a model write is read as a field (``additional_properties_holder``).
    A field takes a copy of its type tree, as collapse shares the nodes of a root type with every holder, whose sets
    at those paths are lists (``rewrite_field_copy`` by path, as the decision reads where each set sits).
    """
    builder, defaults = parser._graph_builder, parser._unique_set_defaults
    keeps_tuples = parser.use_tuple_for_closed_arrays
    config = generic_base_config(parser)
    for model in aliases_first(models):
        for model_field in model.fields:
            lists: set[tuple[int, ...]] = set()
            while paths := unhashable_unique_sets(
                model_field, keeps_tuples=keeps_tuples, generic_base_config=config, lists=lists
            ):
                rewrite_field_copy(
                    builder,
                    _copy_data_type,
                    model_field,
                    partial(_unique_items_copy, is_set=False),
                    paths=paths,
                )
                lists.update(paths)
            if id(model_field) in defaults and not holds_own_unique_items_set(model_field):
                builder.set_field_default(model_field, defaults.pop(id(model_field))[1])
        reverted: set[tuple[int, ...]] = set()
        while (holder := additional_properties_holder(model)) is not None and (
            paths := unhashable_unique_sets(
                holder, keeps_tuples=keeps_tuples, generic_base_config=config, lists=reverted
            )
        ):
            nodes = dict(_nodes_with_paths(holder.data_type, ()))
            rewrite_additional_properties(
                builder,
                _copy_data_type,
                model,
                (nodes[path] for path in paths),
                partial(_unique_items_copy, is_set=False),
            )
            reverted.update(paths)


def _merged_open_enum_base(enums: Sequence[Enum]) -> str | list[str] | None:
    """Return the open enum base a merged enum takes: that of the first enum it merges, when every one of them has one.

    An open enum's base is the ``--open-enum-base-class-map`` entry of its class, which the merged enum keeps; it stays
    closed when one of the enums it merges is closed.
    """
    return enums[0].custom_base_class if all(enum.custom_base_class is not None for enum in enums) else None


def extract_inherited_enum(model: DataModel) -> DataModel:
    """Return the enum that merges the Enum bases of ``model`` and takes its place, or ``model`` without such a base."""
    enums: list[Enum] = []
    for base_model in model.base_classes:
        if not base_model.reference:
            continue
        source_model = base_model.reference.source
        if isinstance(source_model, Enum):
            enums.append(source_model)
    if not enums:
        return model
    value_type = enum_value_base(type(enums[0]), row="legacy-merged-enum-specialized-only")
    kind = decide_enum_kind("merged", first_specialized=value_type is not None)
    return _build_for_target(
        model.target_python_version,
        _enum_class(kind, enums[0].__class__),
        fields=[
            f
            for e in enums
            for f in e.fields
            if value_type is None or holds_inherited_member_value(value_type, get_raw_enum_member_value(f.default))
        ],
        description=model.description,
        reference=model.reference,
        custom_base_class=_merged_open_enum_base(enums),
    )


def extract_module_inherited_enums(parser: ModulesHost, state: ModuleStateView) -> None:
    """Merge the enums that subclasses inherit, each merged enum taking the list and store place of its subclass.

    A class with an Enum base is written as the merged enum whether or not it has fields of its own: an enum with
    members cannot be extended, so such a class fails on import, and object keywords constrain no enum member.
    """
    models = state.model_list.copy()
    merged = [extract_inherited_enum(model) for model in models]  # built before the write, outside its scope
    parser._graph_builder.set_module_models(state.model_list, merged)
    for model, merged_enum in zip(models, state.model_list, strict=True):
        if merged_enum is not model:
            parser._graph_builder.replace_model(model, merged_enum)


def mark_unused_models_start(state: ModuleStateView) -> None:
    state.unused_models_start = len(state.unused_models)


def set_reference_default_value_to_field(
    parser: ModulesHost,
    models: Sequence[DataModel],
) -> None:
    for model in models:
        for model_field in model.fields:
            if (
                (reference := model_field.data_type.reference)
                and not model_field.has_default
                and isinstance(source := reference.source, DataModel)
                and source.default != UNDEFINED
            ):
                parser._graph_builder.set_field_default(model_field, source.default)


def reuse_model(parser: ReuseHost, models: list[DataModel], require_update_action_models: list[str]) -> None:
    duplicates = []
    updated_models: list[DataModel] = []
    reuse_candidates = compared_models(parser, REUSE_MODEL, models.copy())
    groups = parser._reuse_groups
    canonical_models: dict[int, DataModel] = {}
    shapes = parser._model_shapes(REUSE_MODEL)
    for first_model, duplicate_model in shapes.iter_matching_duplicates(reuse_candidates, keyed=True):
        cached_model, model = groups.canonical_pair(canonical_models.get(id(first_model), first_model), duplicate_model)
        if model is not duplicate_model:
            canonical_models[id(first_model)] = cached_model
        if (
            groups.is_typed_map_value(model)
            and not parser.collapse_reuse_models
            and parser.generation_store.has_users_in_other_modules(model)
        ):
            # A module written earlier names the value, as a field of a collapsed root model does, so it stays.
            continue
        if removes_reuse_duplicate(parser, model, inherits=True):
            redirect_removed_reuse_users(parser, model, cached_model)
            duplicates.append(model)
        elif groups.is_typed_map_value(model):
            merge_duplicate(parser, model, cached_model, REUSE_MODEL, keeps_duplicate_tags=False)
            duplicates.append(model)
        elif (updated := subclass_duplicate(parser, model, cached_model, models, models)) is not None:
            updated_models.append(updated)

    parser._graph_builder.set_module_models(models, [model for model in models if model not in duplicates])
    if updated_models:
        require_update_action(parser, updated_models, require_update_action_models)


def redirect_removed_reuse_users(parser: ReuseHost, duplicate: DataModel, canonical: DataModel) -> None:
    """Redirect every user of a duplicate that reuse removes, remembering what each user referred to.

    Modules processed earlier already imported the duplicate, so their imports are corrected after processing.
    """
    users = parser._removed_reuse_users
    for user in merge_duplicate(parser, duplicate, canonical, REUSE_MODEL, keeps_duplicate_tags=True):
        users.setdefault(id(user), (user, []))[1].append(duplicate.reference.path)


def collapse_module_root_models(parser: CollapseHost, state: ModuleStateView) -> None:
    try:
        collapse_root_models(
            parser,
            state.model_list,
            state.unused_models,
            state.imports,
            state.scoped_model_resolver,
            state.model_path_to_module_name,
            is_init=state.is_init,
            internal_modules=state.internal_modules,
        )
    except _CollapseRootModelsRecursionError:
        raise
    except RecursionError as exc:
        raise _CollapseRootModelsRecursionError from exc


def collapse_root_models(  # noqa: PLR0917
    parser: CollapseHost,
    models: list[DataModel],
    unused_models: list[DataModel],
    imports: Imports,
    scoped_model_resolver: ModelResolver,
    model_path_to_module_name: dict[str, str] | None = None,
    *,
    is_init: bool = False,
    internal_modules: set[ModulePath] | None = None,
) -> None:
    """Inline the root models that the models of a module reference, under ``--collapse-root-models``."""
    collapse_root_models_in_scope(
        parser,
        models,
        unused_models,
        ModuleImportTarget(
            imports,
            scoped_model_resolver,
            {} if model_path_to_module_name is None else model_path_to_module_name,
            is_init,
            internal_modules or set(),
            parser.imports,
        ),
    )


def _root_type_models(model: DataModel) -> list[DataModel]:
    """Return the models that the type of the root field of ``model`` names."""
    if not model.fields:
        return []
    return [
        source_model
        for data_type in model.fields[0].data_type.all_data_types
        if data_type.reference and isinstance(source_model := data_type.reference.source, DataModel)
    ]


def _constrains_root_field(model: DataModel) -> bool:
    """Return whether the root field of ``model`` carries a constraint other than ``unique_items``."""
    return bool(model.fields) and bool(_root_constraint_keywords(model.fields[0]))


def _has_preservable_root_constraints(model: DataModel) -> bool:
    """Return whether flattening a root wrapper would discard field-owned constraints.

    True when ``model``, or a model the snapshot of root types reaches from it, constrains its root field. The alias
    of an item-count site that the walk reaches keeps its counts once ``model`` is inlined, as its holder names it, so
    only the models it reaches count.
    """
    walk = walk_graph(
        GraphSnapshot.ROOT_CONSTRAINTS, EdgeKind.ROOT_TYPE, (model,), _model_key_of_model, _root_type_models
    )
    return any(
        _constrains_root_field(node)
        for key, node in walk.node_of.items()
        if key in walk.starts or not is_item_counts_site(node.reference)
    )


def _wrapped_model_reference(root_data_type: DataType) -> Reference | None:
    """Return the reference of the model a root type is, which the holder names in its place, or None.

    The alias of an item-count site stands for the array that was inline there up to 0.89.0, so a root type that
    names it alone is inlined as any other type.
    """
    if (reference := root_data_type.reference) is None or is_item_counts_site(reference):
        return None
    return reference


def _site_needs_model_regex_engine(model: DataModel) -> bool:
    """Return whether ``model`` is a fieldless site (``FIELDLESS_SITE_KEY``) whose pattern needs its holder's engine.

    The engine is one in the config of the model that holds the pattern.
    """
    return is_fieldless_site(model.reference) and (
        (needs_engine := model.fields[0].NEEDS_MODEL_REGEX_ENGINE) is not None and needs_engine(model.fields)
    )


def collapse_site_facts(
    parser: CollapseHost,
    model_field: DataModelFieldBase,
    data_type: DataType,
    root_model: DataModel,
    circular_root_models: Collection[ModelKey],
) -> CollapseSiteFacts:
    """Return the facts ``keeps_root_model_named`` reads about a site of ``model_field`` that names ``root_model``.

    The walk over the root types and the containers of the holder's type are read only where a rule reads them.
    Without ``--keep-enum-literal-aliases`` a type alias of an enum's ``Literal`` is inlined (row
    ``legacy-collapse-enum-literal-aliases``).
    """
    if not root_model.fields:
        return CollapseSiteFacts()
    field_constraints = parser.field_constraints
    root_field = root_model.fields[0]
    root_data_type = root_field.data_type
    constrained_root_field = _has_root_field_constraints(root_field, row="declared")
    constrained_root = _has_root_field_constraints(root_field)
    member_carries_constraints = (
        field_constraints
        and constrained_root_field
        and isinstance(data_type.parent, DataType)
        and annotated_member_type(parser, root_field) is not None
    )
    return CollapseSiteFacts(
        has_root_field=True,
        type_overridden=class_override_import(parser, root_model.reference) is not None,
        named_by_python_type=isinstance(parent := data_type.parent, DataType) and parent.python_type is not None,
        circular=model_key_of(root_model.reference) in circular_root_models,
        runtime_object_validation=root_model.has_runtime_object_validation,
        unhashable_set_item=isinstance(holder := data_type.parent, DataType)
        and holder in SETS
        and not root_model.IS_ALIAS
        and not root_model._instances_never_hash(generic_base_config(parser))
        and not takes_hashable_value(
            root_data_type,
            keeps_tuples=parser.use_tuple_for_closed_arrays,
            generic_base_config=generic_base_config(parser),
        ),
        enum_literal_alias=parser.keep_enum_literal_aliases
        and isinstance(root_model, TypeAliasBase)
        and enum_literal_of(root_data_type),
        needs_model_regex_engine=_site_needs_model_regex_engine(root_model),
        field_constraints=field_constraints,
        constrains_through_root_types=not field_constraints and _has_preservable_root_constraints(root_model),
        constrained_root_field=constrained_root_field,
        constrained_root=constrained_root,
        root_type_is_map=root_data_type in MAPPINGS,
        root_type_names_model=_wrapped_model_reference(root_data_type) is not None,
        names_inner_models=parser.collapse_root_models_name_strategy is not None,
        member_carries_constraints=member_carries_constraints,
        holder_has_container=field_constraints
        and constrained_root
        and not member_carries_constraints
        and any(
            member.is_union
            or member
            in (
                CONTAINERS
                if parser.keep_constrained_root_models_in_every_container
                else CONTAINERS.without("legacy-collapse-beside-lists-and-dicts")
            )
            for member in model_field.data_type.all_data_types
        ),
        list_item=isinstance(parent := data_type.parent, DataType) and parent.is_list,
        collapses_list_items=parser._collapses_list_item_root_models,
    )


def annotated_member_type(parser: CollapseHost, root_field: DataModelFieldBase) -> DataType | None:
    """Return the string type that writes the ``Field()`` constraints of ``root_field`` in its ``Annotated`` form.

    Under --collapse-constrained-root-models-as-annotated with --use-annotated, where the root type is the string type
    and its constraints are string keywords, which the type manager writes into the string type as a dict key schema
    writes them (``root_key_data_type``); None for any other root, and where the output writes no constraint in a type.
    """
    if not (parser.collapse_constrained_root_models_as_annotated and parser.use_annotated):
        return None
    keywords = _root_constraint_keywords(root_field)
    root_type = root_field.data_type
    string_type = parser.data_type_manager.get_data_type(Types.string)
    if (
        not keywords
        or not keywords.keys() <= STRING_KEYWORDS
        or root_type.is_optional
        or (root_type.type, root_type.import_) != (string_type.type, string_type.import_)
    ):
        return None
    member = parser.data_type_manager.get_data_type(
        Types.string, use_annotated=True, target_pydantic_version=parser.target_pydantic_version, **keywords
    )
    return member if member.kwargs else None


def collapse_root_models_in_scope(  # noqa: PLR0912, PLR0914, PLR0915
    parser: CollapseHost,
    models: list[DataModel],
    unused_models: list[DataModel],
    module: ModuleImportTarget,
) -> None:
    """Collapse the root models that this module's models reference.

    A holder of a root model whose root type is a reference to another model gets the output it would get if it
    referenced that model directly. Under the ``parent`` strategy that model takes the root model's name in its
    own module and replaces the root model, decided at the root model's first holder from the references the
    schema gives, so that every holder follows the same decision; where a later pass can still rename the root model
    apart from that model (``later_holders_follow``), the later holders keep naming the root model until
    ``settle_kept_parent_roots`` decides it once every module is processed. A root model that a schema validator rule
    names stays written after its holders inline it: the rule checks values through its class. A root model that its
    inner model replaces leaves; once every module is processed, the rules name the inner model instead
    (``name_inner_models_in_rules``). The model of a site that earlier releases wrote as a model without fields
    (``FIELDLESS_SITE_KEY``) keeps the types it names, so collapsing leaves every model those releases wrote. The type
    alias of an item-count site (``ITEM_COUNTS_SITE_KEY``) is read as the inline array it was up to 0.89.0: a root model
    that names it is inlined as that array was, and its holder names the alias.
    """
    imports, model_path_to_module_name = module.imports, module.module_names
    generation_store = parser.generation_store
    generation_index = generation_store.index
    graph_builder = parser._graph_builder
    circular_root_models = parser._recursion_facts["circular_roots"]
    rule_named_roots = frozenset(
        model_key_of(reference)
        for holder in (parser.results if parser.generate_schema_validators else ())
        for rule_data_type in _rule_data_types(holder, unwritable=True)
        if (reference := rule_data_type.reference) is not None
    )
    is_root_model = parser._is_root_model
    redirected_holders: list[tuple[DataModel, DataType, Import | None]] = []

    for model in models:  # noqa: PLR1702
        if is_fieldless_site(model.reference):
            continue
        for model_field in model.fields:
            for data_type in model_field.data_type.all_data_types:
                reference = data_type.reference
                if (
                    not reference
                    or not is_root_model(root_type_model := cast("DataModel", reference.source))
                    or keeps_root_model_named(
                        site_facts := collapse_site_facts(
                            parser, model_field, data_type, root_type_model, circular_root_models
                        )
                    )
                    is not None
                ):
                    continue
                root_type_field = root_type_model.fields[0]
                if (inner_reference := _wrapped_model_reference(root_type_field.data_type)) is not None:
                    inner_model = cast("DataModel", inner_reference.source)

                    if (kept_root := parser._kept_parent_roots.get(id(root_type_model))) is not None:
                        kept_root.holders.append(
                            _KeptHolder(
                                model,
                                data_type,
                                inner_model.class_name,
                                imports.reference_paths.get(root_type_model.path),
                            )
                        )
                        continue
                    if first_parent_holder := (
                        parser.collapse_root_models_name_strategy == CollapseRootModelsNameStrategy.Parent
                        and id(root_type_model) not in parser._replaced_root_models
                    ):
                        root_model_wrappers, direct_refs = generation_index.root_collapse_reference_usage(
                            inner_reference,
                            excluded_model=root_type_model,
                            is_root_model=is_root_model,
                        )

                        if len(root_model_wrappers) > 1:
                            warn_as_parser_base(
                                _parent_strategy_skipped(
                                    inner_model.class_name,
                                    "it is referenced by multiple root models: "
                                    f"{[m.class_name for m in root_model_wrappers]}",
                                ),
                                UserWarning,
                                stacklevel=2,
                            )
                            continue

                        if direct_refs:
                            warn_as_parser_base(
                                _parent_strategy_skipped(inner_model.class_name, _DIRECTLY_REFERENCED),
                                UserWarning,
                                stacklevel=2,
                            )
                            continue

                        name_inner_after_root(parser, root_type_model, inner_model, model_path_to_module_name)

                    has_remaining_root_references = generation_index.has_data_type_references_other_than(
                        root_type_model.reference, data_type
                    )
                    if first_parent_holder:
                        if (
                            has_remaining_root_references
                            and later_holders_follow(
                                later_holder_facts := first_holder_facts(
                                    parser, root_type_model, inner_model, model_path_to_module_name
                                )
                            )
                            is None
                        ):
                            parser._kept_parent_roots[id(root_type_model)] = _KeptParentRoot(
                                root_type_model, inner_model, [], later_holder_facts
                            )
                        else:
                            retire_root(parser, root_type_model, inner_model, model_path_to_module_name)
                    graph_builder.collapse_root_data_type(data_type, inner_reference)
                    carry_const_narrowings(parser, root_type_field.data_type, data_type)
                    keep_root_null(parser, root_type_field, data_type)

                    redirected_holders.append((
                        model,
                        data_type,
                        imports.reference_paths.get(root_type_model.path),
                    ))
                    if not has_remaining_root_references and (
                        id(root_type_model) in parser._replaced_root_models
                        or model_key_of(root_type_model.reference) not in rule_named_roots
                    ):
                        unused_models.append(root_type_model)

                    continue

                source_module_name = _get_model_module_name(root_type_model, model_path_to_module_name)
                target_module_name = _get_model_module_name(model, model_path_to_module_name)
                if site_facts.member_carries_constraints:
                    copied_data_type = cast("DataType", annotated_member_type(parser, root_type_field))
                elif isinstance(data_type.parent, DataType) and any(
                    dropped is root_type_model for dropped in parser._self_named_root_models
                ):
                    copied_data_type = parser.data_type_manager.get_data_type(Types.null)
                elif source_module_name != target_module_name:
                    copied_data_type = parser._copy_model_type(root_type_field.data_type)
                else:
                    copied_data_type = graph_builder.inline_shared(root_type_field.data_type, data_type)
                carry_const_narrowings(parser, root_type_field.data_type, copied_data_type)
                carry_site_constraints(parser, data_type, copied_data_type)
                has_remaining_root_references = generation_index.has_data_type_references_other_than(
                    root_type_model.reference, data_type
                )

                shared_holders: tuple[DataType, ...] = ()
                if isinstance(field_ := data_type.parent, parser.data_model_field_type):
                    # for field
                    # override empty field by root-type field
                    graph_builder.set_field_extras(model_field, {**root_type_field.extras, **model_field.extras})
                    if root_type_field.runtime_expression_imports:
                        model_field._set_runtime_expression_imports((
                            *model_field.runtime_expression_imports,
                            *runtime_expression_imports(model_field.extras),
                        ))
                    graph_builder.apply_const(model_field, refresh="deferred")

                    if parser.field_constraints:
                        graph_builder.set_field_constraints(
                            model_field,
                            ConstraintsBase.merge_constraints(root_type_field.constraints, model_field.constraints),
                            type_dependent=root_type_field.__dict__.get(_TYPE_DEPENDENT_CONSTRAINTS_KEY),
                            union_siblings={
                                **(root_type_field.union_sibling_constraints or {}),
                                **(model_field.union_sibling_constraints or {}),
                            }
                            or None,
                        )

                    replacement_context = generation_store._replace_data_type_and_detach_data_type_ref(
                        data_type,
                        copied_data_type,
                        owner=field_,
                        replacement_kind="field",
                    )

                elif isinstance(parent_data_type := data_type.parent, DataType):
                    shared_holders, kept_holders = shared_member_holders(parser, data_type, copied_data_type)
                    has_remaining_root_references = has_remaining_root_references or bool(kept_holders)
                    if (
                        parent_data_type.is_list
                        and parser.field_constraints
                        and not site_facts.member_carries_constraints
                    ):
                        graph_builder.set_field_constraints(
                            model_field,
                            ConstraintsBase.merge_constraints(root_type_field.constraints, model_field.constraints),
                        )
                    if (
                        discriminator := inlined_root_discriminator(
                            parser, root_type_model, root_type_field, copied_data_type, parent_data_type
                        )
                    ) is not None:
                        graph_builder.set_inlined_discriminator(copied_data_type, *discriminator)
                    replacement_context = generation_store._replace_data_type_and_detach_data_type_ref(
                        data_type,
                        copied_data_type,
                        owner=parent_data_type,
                        replacement_kind="nested",
                        holders=(shared_holders, kept_holders),
                    )
                else:  # pragma: no cover - not proven unreachable
                    continue

                model_field.inherit_unconstrained_union_members(root_type_field)
                model_field.inherit_untaken_constraints(
                    root_type_field, whole_type=isinstance(field_, parser.data_model_field_type)
                )
                if isinstance(owner := data_type.parent, DataType) and id(owner) in _reached_ids(copied_data_type):
                    msg = (
                        f"Inlining {root_type_model.class_name} into {model.class_name} would make a data type "
                        "contain itself"
                    )
                    raise _CollapseRootModelsRecursionError(msg)
                producer = ImportProducer("collapse-root-models", model, model_field)
                with replacement_context:
                    import_references(
                        parser,
                        module,
                        model,
                        copied_data_type.all_data_types,
                        members=None,
                        producer=producer,
                        row="legacy-collapse-internal-module-import",
                    )

                    original_field = get_most_of_parent(data_type, DataModelFieldBase)
                    if original_field:
                        # TODO: Improve detection of reference type
                        # Use list instead of set because Import is not hashable
                        excluded_imports = [IMPORT_OPTIONAL, IMPORT_UNION]
                        field_imports = [i for i in original_field.imports if i not in excluded_imports]
                        parser._import_ledger.append(
                            imports, field_imports, ImportProducer("collapse-root-models", model, original_field)
                        )

                parser._import_ledger.remove_referenced_imports(imports, root_type_model.path, producer)
                keep_root_null(parser, root_type_field, copied_data_type, shared_holders)
                if (
                    not has_remaining_root_references
                    and model_key_of(root_type_model.reference) not in rule_named_roots
                ):
                    unused_models.append(root_type_model)

    reimport_module_references(parser, module, models, redirected_holders, row="collapse-root-models")


def inlined_root_discriminator(
    parser: CollapseHost, root_model: DataModel, root_field: DataModelFieldBase, copied: DataType, parent: DataType
) -> tuple[str, UnionSite] | None:
    """Return the discriminator and union site of ``copied``, the root type of ``root_model`` inlined into ``parent``.

    ``parent`` holds it as a list item, a map value, a member of a union or in another container. ``copied`` is the
    copy collapse puts there, which no holder takes before the store replaces the site with it, so writing the
    discriminator on it changes no other holder of the root type. It is the discriminator the root field declares, by
    the Python name of the variants' tag field (row ``legacy-collapse-python-name-mode``), where Pydantic builds it
    with that name; once every module wrote its tags, ``settle_discriminated_unions`` corrects a name Pydantic cannot
    build. None where the site writes the plain union: without --keep-discriminators-on-collapsed-root-models every
    site but a list item, as in 0.108.0.
    """
    sites: Literal["nested", "legacy-collapse-discriminator-in-list-items-only"] = (
        "nested"
        if parser.keep_discriminators_on_collapsed_root_models
        else "legacy-collapse-discriminator-in-list-items-only"
    )
    if sites == "legacy-collapse-discriminator-in-list-items-only" and not parent.is_list:
        return None
    members = copied.data_types
    if (
        (site := collapsed_item_site(root_model, root_field, members)) is not None
        and (
            site_reading := _site_reading(
                site,
                field_namer(parser.model_resolver, parser.field_name_model_type),
                row="legacy-collapse-python-name-mode",
            )
        ).writes_argument
        and not has_any_variant(members)
        and site_validity(
            members,
            site_reading,
            site.mapping,
            field_type=type(root_field),
            reading=tag_reading(parser),
        )
        == "tagged"
    ):
        return site_reading.names.field_name, site
    return None


def shared_member_holders(
    parser: CollapseHost, member: DataType, replacement: DataType
) -> tuple[tuple[DataType, ...], tuple[DataType, ...]]:
    """Return the inlined copies holding ``member`` beside its parent that take ``replacement``, and those that keep it.

    Under --keep-shared-members-on-collapsed-root-models; without it no copy takes ``replacement`` and ``member``
    leaves its reference, so the copies write an empty member, as in 0.90.0. A copy that ``replacement`` reaches keeps
    ``member``, which then keeps naming its model: putting ``replacement`` there would make a type contain itself.
    """
    if not parser.keep_shared_members_on_collapsed_root_models or not (
        holders := parser.generation_store.index.inlined_holders_of(member)
    ):
        return (), ()
    reached = _reached_ids(replacement)
    return (
        tuple(holder for holder in holders if id(holder) not in reached),
        tuple(holder for holder in holders if id(holder) in reached),
    )


def keep_root_null(
    parser: CollapseHost, root_field: DataModelFieldBase, site: DataType, shared_holders: tuple[DataType, ...] = ()
) -> None:
    """Put the type that collapse gave ``site`` inside a type admitting null, where the root model admits null.

    Under --keep-reference-null-on-collapsed-root-models. The null is the root field's own (``nullable``, as an
    OpenAPI 3.0 ``nullable: true`` root reads), which the root type inlined at ``site`` does not write; a type that
    is optional itself already writes its null. The inlined copies ``shared_holders`` that hold ``site`` beside its
    parent (``shared_member_holders``) take the same type in its place. That type is the plain type of the type
    manager, not the class of ``site``, which can write its own text (the ``Annotated`` string type of
    --collapse-constrained-root-models-as-annotated) in place of its members'.
    """
    if not parser.keep_reference_null_on_collapsed_root_models or root_field.nullable is not True or site.is_optional:
        return
    graph_builder = parser._graph_builder
    holder = parser.data_type_manager.data_type(is_optional=True)
    graph_builder.swap_data_type(site, holder)
    for shared_holder in shared_holders:
        graph_builder.set_nested_data_types(
            shared_holder, [holder if member is site else member for member in shared_holder.data_types]
        )
    graph_builder.set_nested_data_types(holder, [site])


def carry_const_narrowings(parser: CollapseHost, source: DataType, copied: DataType) -> None:
    """Give each node of ``copied`` that collapse inlines the const narrowing of the ``source`` node it copies.

    A copy has the shape of its source; a node that the copy shares with its source already has its narrowing.
    """
    if not (narrowed := parser._const_narrowed_values):
        return
    for source_node, copied_node in zip(source.all_data_types, copied.all_data_types, strict=True):
        if (entry := narrowed.get(id(source_node))) is not None and entry[0] is source_node:
            narrowed[id(copied_node)] = (copied_node, entry[1])


def carry_site_constraints(parser: CollapseHost, replaced: DataType, copied: DataType) -> None:
    """Give ``copied``, which collapse inlines in place of ``replaced``, the constraints its allOf site adds.

    They are those of ``replaced`` (``site_constraints``) over those ``copied`` takes from the root type it copies,
    which the site of the root model's own type adds: the site's are the intersection of its parts, the root model's
    schema among them.
    """
    if site := site_constraints(replaced):
        parser._graph_builder.record_site_constraints(copied, {**site_constraints(copied), **site})


def take_recursion_facts(parser: CollapseHost, model: DataModel, path_owner: DataModel) -> None:
    """Give ``model``, which takes the path of ``path_owner``, the recursion facts of ``path_owner``, not its own.

    Legacy row ``legacy-recursion-follows-path``: the facts were reference paths that only the relocation into
    ``_internal`` modules followed, so a model that took another model's path took that model's facts.
    """
    recursion_facts = parser._recursion_facts
    key, owner_key = model_key_of(model.reference), model_key_of(path_owner.reference)

    def taken(keys: frozenset[ModelKey]) -> frozenset[ModelKey]:
        if (key in keys) == (owner_key in keys):
            return keys
        return keys ^ {key}

    parser._recursion_facts = RecursionFacts(
        require_update=taken(recursion_facts["require_update"]),
        circular_roots=taken(recursion_facts["circular_roots"]),
    )


def name_inner_after_root(
    parser: CollapseHost,
    root_model: DataModel,
    inner_model: DataModel,
    model_path_to_module_name: dict[str, str],
) -> None:
    """Give the inner model the class name of the root model it replaces, in the module that emits it.

    The inner model also takes the root model's path, which tag values read. Modules processed earlier imported the
    inner model by its old name under its old path, which the rename records (``import_renamed_types``).
    """
    inner_module_name = emitting_module_name(parser, inner_model, model_path_to_module_name)
    _share_path_identity(root_model, inner_model)
    parser._graph_builder.rename_model(
        inner_model,
        class_name=root_model.class_name,
        new_path=root_model.reference.path,
        scheme="collapsed-root",
        schema_path=schema_path_of(root_model.reference),
    )
    take_recursion_facts(parser, inner_model, root_model)
    _assign_module_name(model_path_to_module_name, inner_model, inner_module_name)


def retire_root(
    parser: CollapseHost,
    root_model: DataModel,
    inner_model: DataModel,
    model_path_to_module_name: dict[str, str],
) -> None:
    parser._replaced_root_models[id(root_model)] = root_model, inner_model
    _assign_module_name(
        model_path_to_module_name,
        root_model,
        emitting_module_name(parser, inner_model, model_path_to_module_name),
    )


def first_holder_facts(
    parser: CollapseHost,
    root_model: DataModel,
    inner_model: DataModel,
    model_path_to_module_name: dict[str, str],
) -> LaterHolderFacts:
    """Return the facts ``later_holders_follow`` reads at the first holder of a root model that it collapsed.

    The modules are looked up only where the options leave the decision open.
    """
    shared = parser.collapse_shared_parent_wrappers
    renames = renames_colliding_types(parser)
    return LaterHolderFacts(
        shared_parent_wrappers=shared,
        renames_colliding_types=renames,
        same_module=not shared
        and renames
        and emitting_module_name(parser, root_model, model_path_to_module_name)
        == emitting_module_name(parser, inner_model, model_path_to_module_name),
    )


def settle_kept_parent_roots(parser: CollapseHost, run: ModulesRun) -> None:
    """Decide the roots that the ``parent`` strategy kept for their later holders, once every module is processed.

    A kept root that still has the class name of the inner model that took its name would hide that model in their
    module: its holders follow the first holder, importing the inner model as collapse does where their module writes
    them (a model-level type override may have replaced a holder since), and the root leaves the output: a type that
    still names it, such as a field that reuse left in a duplicate it made a subclass, writes the name of the inner
    model. A kept root that a pass renamed apart from its inner model stays for its holders, as in 0.86.0, which
    warned about each of them. The class names are final only once every module is processed: a pass of the module
    of either model, processed after a holder's, may rename it. A rename after this pass (the alias-string rename)
    gives a name no class has, so it cannot make a root renamed apart share its inner model's name again.
    """
    if not (kept_roots := parser._kept_parent_roots):
        return
    contexts = {id(model): ctx for ctx in run.contexts for model in ctx.models}
    model_path_to_module_name = run.model_path_to_module_name
    graph_builder = parser._graph_builder
    for kept_root in kept_roots.values():
        root_model, inner_model = kept_root.root, kept_root.inner
        if not later_holders_follow(
            replace(kept_root.facts, renamed_apart=root_model.class_name != inner_model.class_name)
        ):
            for holder in kept_root.holders:
                warn_as_parser_base(
                    _parent_strategy_skipped(holder.inner_class_name, _DIRECTLY_REFERENCED), UserWarning, stacklevel=2
                )
            continue
        retire_root(parser, root_model, inner_model, model_path_to_module_name)
        root_field = root_model.fields[0]
        holders_by_module: dict[int, tuple[ModuleContextView, list[tuple[DataModel, DataType, Import | None]]]] = {}
        for holder in kept_root.holders:
            graph_builder.collapse_root_data_type(holder.data_type, inner_model.reference)
            carry_const_narrowings(parser, root_field.data_type, holder.data_type)
            keep_root_null(parser, root_field, holder.data_type)
            if (ctx := contexts.get(id(holder.model))) is not None:
                holders_by_module.setdefault(id(ctx), (ctx, []))[1].append((
                    holder.model,
                    holder.data_type,
                    holder.root_import,
                ))
        for ctx, redirected_holders in holders_by_module.values():
            reimport_module_references(
                parser,
                ModuleImportTarget.of(parser.imports, ctx, run),
                ctx.models,
                redirected_holders,
                row="collapse-root-models",
            )
        run.unused_models.append(root_model)


def set_default_enum_member(
    parser: ModulesHost,
    models: Sequence[DataModel],
) -> None:
    for model in models:
        for model_field in model.fields:
            if model_field.default is None:
                continue
            default = model_field.default
            enum_members: list[Any] | None = None
            for data_type in model_field.data_type.all_data_types:
                if (reference := data_type.reference) is None:
                    continue
                if not isinstance(enum_source := reference.source, Enum):
                    continue
                match default:
                    case list():
                        enum_members = _replace_default_enum_list_members(
                            default,
                            enum_source,
                            data_type.alias,
                            enum_members,
                        )
                    case _:
                        if (enum_member := enum_source.find_member(default)) is None:
                            continue
                        default = enum_member
                        if data_type.alias:
                            enum_member.alias = data_type.alias
                        break
            default = enum_members or default
            if default is model_field.default:
                continue
            parser._graph_builder.set_field_default(model_field, default)


def sort_models(
    parser: ModulesHost,
    models: list[DataModel],
    imports: Imports,
    *,
    use_deferred_annotations: bool,
) -> None:
    kept = _kept_model_order(
        models,
        imports,
        pydantic_v2_root_model_type=parser.pydantic_v2_root_model_type,
        use_deferred_annotations=use_deferred_annotations,
    )
    parser._graph_builder.set_module_models(models, kept)


def _rename_keeping_wire_name(parser: ModulesHost, field: DataModelFieldBase, new_name: str) -> None:
    parser._graph_builder.rename_field(field, new_name, alias=field.name)


def _record_hiding_name(parser: ModulesHost, family: Iterable[ModelKey], old: str | None, new: str) -> None:
    """Record that the classes of the family write the field ``old`` that hides its type as ``new``."""
    parser._hiding_field_names.update(dict.fromkeys(((key, old) for key in family), new))


def _recorded_hiding_name(parser: ModulesHost, key: ModelKey, old: str | None) -> str | None:
    """Return the name the model of ``key`` writes its field ``old`` that hides its type as, if one is recorded."""
    return parser._hiding_field_names.get((key, old))


def change_field_name(
    parser: ModulesHost,
    models: list[DataModel],
) -> None:
    rename_type = renames_colliding_types(parser)
    all_class_names = {cast("str", model.class_name) for model in models if model.class_name} if rename_type else set()
    resolver: ModelResolver | None = None
    follows = follows_hiding_field_renames(parser)
    derived_models: Mapping[ModelKey, list[DataModel]] | None = None

    for model in models:
        if _keeps_field_names(model, parser.data_model_type):
            continue

        for field in (field for field in model.fields if field.name != parser.data_model_type.TYPED_EXTRA_FIELD_NAME):
            field_name = field.name
            reference_type_names: set[str] = set()
            colliding_reference: Reference | None = None

            for reference_name, reference in _written_type_names(
                (field,),
                names="written" if rename_type else "short-name",
                references="legacy-reference-only",
            ):
                reference_type_names.add(reference_name)
                if rename_type and colliding_reference is None and reference_name == field_name:
                    colliding_reference = reference

            if colliding_reference is not None:
                rename_named_type(parser, field, colliding_reference, all_class_names, (), {})
            elif not rename_type:
                resolver = resolver or _field_type_resolver(parser)
                resolver._reset_for_reuse(reference_type_names)
                new_field_name = resolver._get_unique_field_name(cast("str", field_name))
                if field_name != new_field_name:
                    _rename_keeping_wire_name(parser, field, new_field_name)
                    if follows and field_name in reference_type_names:
                        derived_models = derived_models or _derived_models(_parsed_and_module_models(parser, models))
                        _record_hiding_name(parser, _model_family(model, derived_models), field_name, new_field_name)

            if (current_name := field.name) in parser.builtin_names and any(
                _is_builtin_type_collision(current_name, dt) for dt in field.data_type.all_data_types
            ):
                parser._graph_builder.rename_field(field, f"{current_name}_", alias=field_name)


def _holds_wire_key(model: DataModel, old: str, new: str) -> bool:
    """Return whether the model's class holds the wire key ``old``, as its field ``old`` or its field ``new`` aliased.

    A field the class inherits counts as one it declares, so a walk goes on through a class that only inherits it.
    """
    return any(
        (field.name == old and field.alias in {None, old}) or (field.name == new and field.alias == old)
        for field in model.effective_fields
    )


def follow_hiding_field_renames(parser: ModulesHost, run: ModulesRun) -> None:
    """Hold each field that a class redeclares under the name its base gave the field that hides its type.

    The renames of ``change_field_name`` and ``rename_fields_hiding_types`` are recorded for the family of the class
    (``_hiding_field_names``). A class that redeclares the field with a type its name does not hide has no reason of
    its own to rename it, so it would hold a second field for the wire key its base renamed. The rename follows along
    the classes that hold that wire key, declared or inherited: bases and subclasses of a class that holds the renamed
    field, and no class that only shares another base with one. A field of another wire key keeps its name, and so does
    a field in a class that holds a field of the new name already, declared or inherited. The classes of a module are
    processed before the modules that come after it, so this runs once every module is.
    """
    models = [model for ctx in run.contexts for model in ctx.models]
    derived_models = _derived_models(_parsed_and_module_models(parser, models))
    sources: dict[tuple[str, str], list[DataModel]] = {}
    for model in models:
        key = model_key_of(model.reference)
        for field in model.fields:
            alias, name = field.alias, field.name
            if alias is not None and name is not None and _recorded_hiding_name(parser, key, alias) == name:
                sources.setdefault((alias, name), []).append(model)
    for (old, new), starts in sources.items():
        for start in starts:
            for member in _model_family(
                start, derived_models, keeps=lambda kin, old=old, new=new: _holds_wire_key(kin, old, new)
            ).values():
                if any(field.name == new and field.alias != old for field in member.effective_fields):
                    continue
                for field in member.fields:
                    if field.name == old and field.alias in {None, old}:
                        _rename_keeping_wire_name(parser, field, new)


def restore_inherited_field_names_for_unique_aliases(parser: ModulesHost, models: Sequence[DataModel]) -> None:
    for model in models:
        if model.REQUIRES_UNIQUE_FIELD_ALIASES:
            _restore_inherited_field_names_for_unique_aliases(
                parser._graph_builder,
                model.fields,
                get_inherited_fields(_find_base_classes(model)),
            )


def apply_discriminator_type(  # noqa: PLR0912, PLR0914, PLR0915
    parser: DiscriminatorHost,
    models: list[DataModel],
    imports: Imports,
) -> None:
    """Write the tags that the discriminated unions of a module give their variants, and tag msgspec unions.

    The tag plan decides; this pass writes each decision through the store as it reads the next, since a variant may
    read a tag field the write for an earlier variant changed, and records the decisions in the plan. Without
    ``--use-msgspec-tagged-unions`` it asks the option's decision too, applying nothing, to record why it would leave a
    union untagged: the tag fields the run without it made class variables are instance fields to that decision.
    """
    tagged_unions = parser.use_msgspec_tagged_unions
    tag_by_payload_name = tagged_unions or parser.tag_msgspec_by_payload_name
    unions: list[MsgspecUnion] = []
    plan = parser._tag_plan
    builder = parser._graph_builder
    discriminator_data_type = parser._create_discriminator_data_type
    namer = field_namer(parser.model_resolver, parser.field_name_model_type)
    for site in iter_union_sites(models):
        model, field = site.model, site.field
        reading = tag_reading(parser)
        site_reading = _site_reading(site, namer)
        names = site_reading.names
        mapping = site.mapping
        discriminator = {**site.discriminator, "propertyName": names.field_name}
        builder.set_field_extra(field, "discriminator", discriminator)
        plan.unions[id(field)] = decision = UnionTagDecision(
            site,
            names,
            site_validity(field.data_type.data_types, site_reading, mapping, field_type=type(field), reading=reading),
        )
        if decision.status != "tagged":
            builder.drop_field_discriminator(field)
            continue
        enum_tagged, tag_fields = nested_variant_tags(
            field.data_type.data_types, site_reading, enum_values=parser.use_enum_values_in_discriminator
        )
        set_nested_discriminator_literal_defaults(parser, tag_fields)

        if site_reading.writes_argument:
            decision.names = names = shared_site_names(names, field.data_type.data_types, namer)
            discriminator["propertyName"] = names.field_name
        view = union_view(names, mapping, site_reading.view_mode, reading, field.data_type.data_types)
        field_name = names.field_name

        tags: list[DiscriminatorTag] = []
        option_tags: list[DiscriminatorTag] = []
        union_name = site_display_name(parser, model, field)
        collapsed_unions: list[tuple[str, list[DataType], dict[str, str]]] = []
        for _, duplicate, removed in parser._collapsed_reuse_unions.get(id(field), ()):
            if len(types := removed.data_type.data_types) != len(field.data_type.data_types):
                continue  # pragma: no cover - not proven unreachable
            collapsed_unions.append((
                site_display_name(parser, duplicate, removed),
                types,
                located_mapping(removed.extras["discriminator"].get("mapping"), types),
            ))
        reused_variant = has_reused_variant(field.data_type.data_types)
        for index, data_type in (
            *enumerate(field.data_type.data_types),
            *((None, enum_tagged_type) for enum_tagged_type in enum_tagged),
        ):
            if not data_type.reference:
                continue
            if (taggable := taggable_variant(data_type, type(field))) is None:
                continue
            discriminator_model, struct_tags = taggable[0], taggable[1].struct_tags

            annotates_new_tag = index is not None and reused_variant and not (tagged_unions and struct_tags)
            # A resolved Python name can equal a different field's wire name.
            discriminator_values = view.tags("nested" if index is None else "variant", discriminator_model)
            if index is not None:
                plan.record_variant_tags(discriminator_model, union_name, view, discriminator_values)
                for collapsed_name, collapsed_types, collapsed_mapping in (
                    (union_name, field.data_type.data_types, mapping),
                    *collapsed_unions,
                ):
                    if (
                        removed := collapsed_duplicate(parser._collapsed_reuse_users, collapsed_types[index])
                    ) is not None:
                        plan.record_collapsed_tags(
                            discriminator_model,
                            collapsed_name,
                            view,
                            discriminator_values,
                            removed=removed,
                            mapping=collapsed_mapping,
                        )
            has_one_literal = False
            for decided in iter_tag_field_decisions(
                discriminator_model,
                view,
                discriminator_values,
                const_tags=not tagged_unions and struct_tags,
                enum_values=parser.use_enum_values_in_discriminator,
            ):
                has_one_literal = True
                discriminator_field = decided.field
                match decided:
                    case KeptTagField(form="kept-literal"):
                        tag_fields.append((discriminator_model, discriminator_field, (decided.tag,)))
                        if not reused_variant:
                            plan.record_reused_tag_field(discriminator_field, annotates_tag=False)
                        if struct_tags:
                            tags.append((discriminator_model, discriminator_field, decided.tag))
                        else:
                            set_tag_literal_default(parser, discriminator_field, decided.tag, "tag")
                    case KeptTagField():
                        tags.append((discriminator_model, discriminator_field, decided.tag))
                    case _:
                        enum_source = decided.enum_source
                        for field_data_type in discriminator_field.data_type.all_data_types:
                            if field_data_type.reference:
                                builder.detach_data_type_ref(field_data_type)

                        new_discriminator_data_type = discriminator_data_type(
                            enum_source,
                            discriminator_values,
                            discriminator_model,
                            imports,
                        )
                        builder.replace_field_type(discriminator_field, new_discriminator_data_type)
                        discriminator_field.data_type.parent = discriminator_field
                        tag_fields.append((discriminator_model, discriminator_field, discriminator_values))
                        plan.record_reused_tag_field(discriminator_field, annotates_tag=annotates_new_tag)
                        literal_default = None
                        if struct_tags:
                            (tags if tagged_unions else option_tags).append((
                                discriminator_model,
                                discriminator_field,
                                mapped_struct_tag(discriminator_values, enum_source),
                            ))
                        if not (tagged_unions and struct_tags) and parser.force_optional_for_required_fields:
                            literal_default = _get_single_discriminator_default(
                                new_discriminator_data_type, enum_source, decided.first_tag
                            )
                        set_tag_literal_default(parser, discriminator_field, literal_default, "written-tag")
                        parser._import_ledger.append(
                            imports,
                            discriminator_field.imports,
                            ImportProducer("discriminator", discriminator_model, discriminator_field),
                        )
            if not has_one_literal:
                new_data_type = discriminator_data_type(
                    base_enum_source := view.inherited_enum(discriminator_model),
                    discriminator_values,
                    discriminator_model,
                    imports,
                )
                builder.append_field(
                    discriminator_model,
                    discriminator_field := _with_field_origin(
                        parser._build_field(
                            "legacy-alias-option-only",
                            new_data_type,
                            name=field_name,
                            alias=names.alias,
                            original_name=names.property_name,
                            source_name=names.property_name,
                            scope=parser.model_resolver.class_scope(
                                "reference-name", discriminator_model.reference, discriminator_model.reference.path
                            ),
                            required=True,
                        ),
                        "tag",
                        None,
                    ),
                )
                if parser.config.aliases:
                    builder.record_alias_resolution_scope(
                        discriminator_field,
                        parser.model_resolver.class_scope(
                            "class-name", discriminator_model.reference, discriminator_model.reference.path
                        ),
                    )
                    parser.model_resolver.prepare_explicit_field_aliases(
                        [discriminator_field], discriminator_model.reference, parser.field_name_model_type
                    )
                plan.record_reused_tag_field(discriminator_field, annotates_tag=annotates_new_tag)
                if struct_tags:
                    (
                        tags
                        if appended_takes_struct_tag(
                            discriminator_model,
                            view,
                            union_size=len(field.data_type.data_types),
                            tagged_unions=tagged_unions,
                            struct_tags=struct_tags,
                        )
                        else option_tags
                    ).append((
                        discriminator_model,
                        discriminator_field,
                        mapped_struct_tag(discriminator_values, base_enum_source),
                    ))
        _drop_discriminator_tag_patterns(builder, tag_fields, union_name=union_name, property_name=names.property_name)
        if tags and not tagged_unions:
            decision.msgspec = "applied"
            decision.tagged_without_option = tuple(tag_field for _, tag_field, _ in tags)
            _apply_discriminator_tags(
                builder,
                tags,
                struct_tag_field(
                    property_name=names.property_name, field_name=field_name, by_payload_name=tag_by_payload_name
                ),
            )
        if tags or option_tags:
            unions.append(
                MsgspecUnion(
                    decision,
                    [*tags, *option_tags],
                    struct_tag_field(property_name=names.property_name, field_name=field_name, by_payload_name=True),
                )
            )
    if (deferred := plan.deferred_msgspec) or unions:
        outcomes = tag_msgspec_unions(
            [*deferred, *unions],
            _derived_models(_parsed_and_module_models(parser, models)),
            defers_related=plan.defers_related,
            class_vars={
                **{id(tag_field): False for site in plan.unions.values() for tag_field in site.tagged_without_option},
                **{id(tag_field): True for site in plan.unions.values() for tag_field in site.tagged_by_option},
            },
        )
        plan.deferred_msgspec = [union for union, outcome, _ in outcomes if outcome == "deferred"]
        for union, outcome, reason in outcomes:
            union.decision.untagged_by_option = reason or None
            if outcome == "applied":
                union.decision.tagged_by_option = tuple(tag_field for _, tag_field, _ in union.tags)
        if tagged_unions:
            _tag_discriminator_unions(builder, outcomes)


def set_tag_literal_default(
    parser: DiscriminatorHost,
    discriminator_field: DataModelFieldBase,
    literal: DiscriminatorValue | Member | None,
    source: Literal["tag", "written-tag"],
) -> None:
    """Write the default, required and nullability a discriminator tag gives its field (``decide_literal_default``).

    Pydantic rejects an optional tag, as its None or ``MISSING`` sentinel joins the type, so such a tag is the
    field's default instead; a tag whose type L5 writes (``written-tag``) is required unless forced optional.
    """
    decision = decide_literal_default(
        source,
        literal,
        required=discriminator_field.required,
        has_default=discriminator_field.has_default,
        nullable=discriminator_field.nullable,
        type_has_null=discriminator_field.type_has_null,
        force_optional=parser.force_optional_for_required_fields,
        missing_sentinel=discriminator_field.use_missing_sentinel,
        discriminator_argument=discriminator_field.SUPPORTS_DISCRIMINATOR,
    )
    parser._graph_builder.apply_literal_default(discriminator_field, decision)


def set_nested_discriminator_literal_defaults(parser: DiscriminatorHost, tag_fields: Iterable[VariantTagField]) -> None:
    for _, tag_field, values in tag_fields:
        if tag_field.data_type.literals == [*values]:
            set_tag_literal_default(parser, tag_field, values[0], "tag")


def const_narrowed_data_type(
    parser: ModulesHost, data_type: DataType, narrowing: _ConstNarrowing, enum: Enum
) -> DataType | None:
    """Return the type of a value narrowed to a const: None, ``Literal[<Enum>.<member>]``, or None to keep it."""
    if narrowing.const is None:
        return parser.data_type_manager.get_data_type(Types.null)
    if not narrowing.as_member or (member := enum.find_member(narrowing.const)) is None:
        return None
    new_data_type = parser.data_type(
        enum_member_literals=[(enum.reference.short_name, cast("str", member.field.name))],
        is_optional=data_type.is_optional,
    )
    new_data_type._set_enum_member_literal_reference(enum.reference)
    return new_data_type


def _replace_in_place(builder: GraphBuilder, parent: DataType, old: DataType, new: DataType) -> None:
    """Replace a type nested in ``parent``, its dict key or one of its members, in its place.

    ``GraphBuilder.replace_nested_data_type`` puts a member last (row ``legacy-replacement-last``), so it replaces only
    the key.
    """
    if parent.dict_key is old:
        builder.replace_nested_data_type(parent, old, new)
    else:
        builder.set_nested_data_types(parent, [new if nested is old else nested for nested in parent.data_types])


def type_const_narrowed_values(
    parser: ModulesHost,
    models: Sequence[DataModel],
    imports: Imports,
) -> None:
    """Type each value whose model is built from an enum that a const narrows by that const.

    Runs once the referenced enum is final: after reuse and collapse redirect the value and after member and
    discriminator names are settled. A value of a named enum whose root types no enum, as when its const already
    makes it a Literal or None, keeps its type. The values that keep the enum type are warned about once msgspec
    tags are final. A value that collapse shares between the root model and its holders is replaced in each holder.
    """
    if not (narrowings := parser._const_narrowed_values):
        return
    narrowed: dict[int, DataType] = {}
    for model in models:
        for field in model.fields:
            for owner, data_type in _value_positions(field):
                entry = narrowings.get(id(data_type))
                if entry is None or entry[0] is not data_type or data_type.reference is None:
                    continue
                narrowing = entry[1]
                if (enum := _named_enum(cast("DataModel", data_type.reference.source))) is None:
                    continue
                if (new_data_type := const_narrowed_data_type(parser, data_type, narrowing, enum)) is None:
                    parser._enum_admits_other_values.append((field, narrowing))
                    continue
                narrowed[id(data_type)] = data_type
                if owner is field:
                    parser._graph_builder.replace_field_type(field, new_data_type)
                else:
                    _replace_in_place(parser._graph_builder, cast("DataType", owner), data_type, new_data_type)
                parser._import_ledger.append(
                    imports, new_data_type.imports, ImportProducer("const-narrowed-values", model, field)
                )
    for data_type in narrowed.values():
        parser._graph_builder.detach_data_type_ref(data_type)


def set_one_literal_on_default(parser: ModulesHost, models: Sequence[DataModel]) -> None:
    """Write the default, required and nullability one literal gives its field (``decide_literal_default``)."""
    for model in models:
        for model_field in model.fields:
            if len(literals := model_field.data_type.literals) != 1:
                continue
            decision = decide_literal_default(
                "one-literal",
                literals[0],
                required=model_field.required,
                nullable=model_field.nullable,
                type_has_null=model_field.type_has_null,
            )
            parser._graph_builder.apply_literal_default(model_field, decision)


@final
class _AliasStringReads:
    """The names the classes of a module read through the string parts of the module's plain aliases.

    A plain alias (``EventRef: TypeAlias = Annotated["Event", ...]``, ``writes_evaluated_alias``) is its value at
    runtime. A name in it that the module's order quotes (the alias comes first: ``_ModelPositions.forward_name``) is a
    string, which a library that does not resolve string annotations from the module
    (``RESOLVES_STRING_ANNOTATIONS_FROM_MODULE``) resolves in the namespace of the class whose annotation names the
    alias, where a field bound to that name is found first. The value walker of the aliases (``_alias_quoted_names``,
    row ``first-argument``) reads the names through the aliases of the module; a string of another module's alias is
    resolved in the module of the class, which the hint decides (``backend_config._hint_alias_values``). A name read
    that way that the class holds from a base is the base's field's (``base_reads``), in whichever module the base is.
    The names a class holds from its bases are those the releases the target is tested on bind
    (``DataModel._inherited_attribute_bindings``): the inherited defaults that only Pydantic 2.0 sets
    (``pydantic.dataclass_body_namespace``), below the tested floor of target ``2``, do not count.
    """

    __slots__ = ("_reads", "base_reads", "positions")

    def __init__(self, models: list[DataModel], site: str) -> None:
        """Index the module's ``models``, which ``site`` names in a violation."""
        self._reads: dict[int, tuple[tuple[str, Reference, int], ...]] = {}
        self.positions = (
            _ModelPositions(models, site)
            if any(isinstance(model, TypeAliasBase) and model.writes_evaluated_alias for model in models)
            else None
        )
        """The positions of the module's models, or None where the module writes no plain alias."""
        self.base_reads: list[tuple[Reference, int]] = []
        """The types that the classes of the module read through an alias by the name of a base's field, each with the
        position of the alias whose value quotes it."""
        if self.positions is None:
            return
        for model in models:
            if not (bound := inherited_attribute_bindings_of(model)):
                continue
            owners: dict[str, tuple[DataModel, DataModelFieldBase]] | None = None
            for field in model.fields:
                for name, named, alias in self.of(model, field):
                    if name in bound and name in (
                        owners := owners or _effective_field_owners(model, linearize_data_models([model])[1:])
                    ):
                        self.base_reads.append((named, alias))

    def of(self, model: DataModel, field: DataModelFieldBase) -> tuple[tuple[str, Reference, int], ...]:
        """Return the names the annotation of the model's ``field`` reads through the strings of the module's aliases.

        Each name comes with the type the alias quotes by it and the position of the alias in the module. Empty for a
        model of another module, and for the standard dataclass and msgspec, which resolve the alias's string from the
        module, so that a field of that name does not capture it.
        """
        if (positions := self.positions) is None or type(model).RESOLVES_STRING_ANNOTATIONS_FROM_MODULE:
            return ()
        if (reads := self._reads.get(id(field))) is None:
            reads = self._reads[id(field)] = (
                tuple(
                    (name, named, position)
                    for _, reference in _written_type_names((field,))
                    for name, named, alias in _alias_quoted_names(
                        reference,
                        _reference_source,
                        value_row="first-argument",
                        quoted=partial(_quoted_by_order, positions),
                    )
                    if isinstance(alias, DataModel) and (position := positions.get(alias.reference)) is not None
                )
                if positions.get(model.reference) is not None
                else ()
            )
        return reads


def _reference_source(reference: Reference) -> object:
    """Return the model ``reference`` names."""
    return reference.source


def _quoted_by_order(positions: _ModelPositions, alias: object, held: DataType) -> str | None:
    """Return the name ``update_type_aliases`` quotes ``held`` by in the value of ``alias``, or None.

    It quotes every type of an evaluated alias's value as the alias's definition evaluates it, by the test it asks
    of each (``_ModelPositions.forward_name``, ``type`` statements included); the alias binds no field name in a class
    body, so it hides no type. The module order and the values are final here: the move of such aliases runs after the
    last pass that writes them. An alias of another module is quoted by its own module.
    """
    if not isinstance(alias, DataModel) or (index := positions.get(alias.reference)) is None:
        return None
    return positions.forward_name(held, index, quotes_type_statements=True)


def same_named_fields(parser: ModulesHost, model: DataModel) -> list[DataModelFieldBase]:
    model_type = parser.data_model_type
    if _keeps_field_names(model, model_type):
        return []
    type_names = {name for name, _ in _written_type_names(model.fields, names="short-name")}
    return [
        field for field in model.fields if field.name != model_type.TYPED_EXTRA_FIELD_NAME and field.name in type_names
    ]


def _assigned_by_class_body(
    parser: ModulesHost,
    model: DataModel,
    field: DataModelFieldBase,
    positions: _ModelPositions,
    *,
    use_deferred_annotations: bool,
) -> bool:
    """Return whether the finished class body assigns a value to the field's name.

    The template writes an assignment for a field call or a default, which constructor ordering and the assignment
    form of a forward reference add after ``rename_fields_hiding_types``.
    """
    return (
        model.field_binds_class_attribute(field)
        or (
            (inherited := get_inherited_constructor_info(parser, model)) is not None
            and get_constructor_field_adjustment(field, inherited) is not None
        )
        or (
            parser.use_annotated
            and use_deferred_annotations
            and (index := positions.get(model.reference)) is not None
            and bool(field.field)
            and model.assigns_forward_reference_field(field, positions.paths, index)
        )
    )


def hides_named_type(
    parser: ModulesHost,
    model: DataModel,
    field: DataModelFieldBase,
    positions: _ModelPositions,
    *,
    use_deferred_annotations: bool,
) -> bool:
    """Return whether the finished class hides a type named like the field from an annotation of the class.

    The class body binds the field's name when the template writes an assignment (``_assigned_by_class_body``). The
    annotation is resolved from a string under the future import and as a quoted forward reference, and native
    deferred annotations resolve a forward reference once the class exists as well. The annotation of another field
    sees the binding in any order, as Python 3.14 evaluates every annotation once the class body has run.

    Under ``--rename-fields-hiding-types-from-type-checkers`` the assignment alone hides it: a type checker reads every
    annotation as deferred, however the library resolves it at run time.
    """
    users = [
        (user, reference) for user in model.fields if (reference := _named_reference(user, field.name)) is not None
    ]
    if not users:
        return False
    index = positions.get(model.reference)
    writes_strings = use_deferred_annotations and not python_target_meets(
        "python.deferred_annotations", parser.target_python_version.version_key
    )
    assigned = _assigned_by_class_body(
        parser, model, field, positions, use_deferred_annotations=use_deferred_annotations
    )
    static = "legacy-field-hides-type-from-checkers" not in _hiding_legacy_rows(parser)
    for user, reference in users:
        is_forward = index is not None and positions.names_at_or_after(reference, index)
        if (static and assigned) or model.class_attribute_hides_named_type(
            user,
            assigned=assigned,
            resolved_late=writes_strings or is_forward,
            as_string=writes_strings or (is_forward and not use_deferred_annotations),
        ):
            return True
    return False


def _alias_string_hidings(
    parser: ModulesHost,
    reads: _AliasStringReads,
    positions: _ModelPositions,
    models: list[DataModel],
    *,
    use_deferred_annotations: bool,
) -> Iterator[tuple[Reference, int]]:
    """Yield the types that a class of the module hides where it reads them by name through the string of an alias.

    ``positions`` are those of ``reads``, of a module that writes a plain alias. Each type comes with the position of
    the alias whose value quotes it. The class's own field hides the type where the class attribute of that name hides
    a type that an annotation resolves from a string once the class exists (``class_attribute_hides_named_type``), and
    the field of a base that the class holds in its namespace always (``reads.base_reads``). A model that keeps its
    field names, such as an alias, is left out.
    """
    model_type = parser.data_model_type
    for model in models:
        if _keeps_field_names(model, model_type):
            continue
        users: dict[str, list[DataModelFieldBase]] = {}
        named: dict[str, list[tuple[Reference, int]]] = {}
        for user in model.fields:
            for name, reference, alias in reads.of(model, user):
                users.setdefault(name, []).append(user)
                named.setdefault(name, []).append((reference, alias))
        for field in model.fields:
            if (name := field.name) is None or name not in users:
                continue
            assigned = _assigned_by_class_body(
                parser, model, field, positions, use_deferred_annotations=use_deferred_annotations
            )
            if any(
                model.class_attribute_hides_named_type(user, assigned=assigned, resolved_late=True, as_string=True)
                for user in users[name]
            ):
                yield from named[name]
    yield from reads.base_reads


def _adopt_keyless_references(
    parser: ModulesHost, reference: Reference, all_models: Collection[DataModel]
) -> DataModel | None:
    """Return the model at the path of ``reference``, a reference that no model was built with, or None.

    Row ``legacy-keyless-reference-by-path``: a reference built outside the resolver, such as by a parser extension,
    names the model at its path among the parsed models and ``all_models``. The types that name that model by such a
    reference use the model's own reference from now on, as a reference the resolver built does, so that the rename
    of the model reaches them. A root model that collapse replaced stays among the parsed models at the path of the
    inner model that took its name, and is no candidate: the emitted model is.
    """
    models = [
        model
        for model in _parsed_and_module_models(parser, all_models)
        if id(model) not in parser._replaced_root_models
    ]
    keyed = keyed_models(models, "renamed types")
    if (source := keyed.models.get(keyed.key_at(reference.path))) is None:
        return None
    keyless = {
        id(data_type): data_type
        for model in models
        for data_type in model.all_data_types
        if (named := data_type.reference) is not None and names_by_path(named) and named.path == reference.path
    }
    for data_type in keyless.values():
        parser._graph_builder.replace_data_type_ref(data_type, source.reference)
    return source


def rename_named_type(  # noqa: PLR0917
    parser: ModulesHost,
    field: DataModelFieldBase,
    reference: Reference,
    class_names: set[str],
    all_models: Collection[DataModel],
    derived_models: Mapping[ModelKey, list[DataModel]],
) -> None:
    """Rename the type that the field hides to a name that no class and no field of a family using the type has.

    The families are those of ``all_models`` that use the type, by ``derived_models``.
    """
    source = (
        _adopt_keyless_references(parser, reference, all_models)
        if names_by_path(reference)
        else cast("DataModel", reference.source)
    )
    if source is None:
        return
    resolver = _field_type_resolver(parser, {*class_names, cast("str", field.name)})
    resolver.exclude_names.update(
        name
        for user in all_models
        if any(
            (user_reference := _annotated_reference(data_type)) is not None
            and _reference_names_model(user_reference, source)
            for data_type in user.all_data_types
        )
        for name in _family_field_names(_model_family(user, derived_models))
    )
    parser._graph_builder.rename_model(
        source, class_name=resolver.add(["type"], source.class_name).name, scheme="field-type"
    )
    class_names.add(source.class_name)


def family_hides_named_type(
    parser: ModulesHost,
    model: DataModel,
    field_name: str | None,
    derived_models: Mapping[ModelKey, list[DataModel]],
    positions: _ModelPositions,
    *,
    use_deferred_annotations: bool,
) -> bool:
    """Return whether a class of the model's inheritance family hides the type named like its field.

    The classes of one family write the field under one name, so one decision covers all of them.
    """
    if (hidden := parser._hidden_named_types.get((model_key_of(model.reference), field_name))) is not None:
        return hidden
    family = _model_family(model, derived_models)
    hidden = any(
        field.name == field_name
        and hides_named_type(parser, member, field, positions, use_deferred_annotations=use_deferred_annotations)
        for member in family.values()
        for field in same_named_fields(parser, member)
    )
    parser._hidden_named_types.update(dict.fromkeys(((key, field_name) for key in family), hidden))
    return hidden


def rename_fields_hiding_types(parser: ModulesHost, models: list[DataModel], *, use_deferred_annotations: bool) -> None:
    """Rename a field named like a type of its class's annotations where the finished class hides that type.

    A model that normalizes field names has renamed every field named like its own type already. The classes of
    one family write the field under one new name, which no field of the family has as its name or alias. Under
    ``--field-type-collision-strategy rename-type`` every type of the class named like the field gets a new name
    instead: a root model that the ``parent`` strategy kept and the inner model that took its name are two.
    """
    declarations = [(model, fields) for model in models if (fields := same_named_fields(parser, model))]
    if not declarations:
        return
    positions = _ModelPositions(models, "hidden named types")
    all_models = _parsed_and_module_models(parser, models)
    derived_models = _derived_models(all_models)
    rename_type = renames_colliding_types(parser)
    scope = _HidingRenameScope(
        {model.class_name for model in models} if rename_type else set(),
        all_models,
        derived_models,
        keyed_models(all_models if rename_type else (), "renamed types"),
    )
    for model, fields in declarations:
        for field in fields:
            field_name = field.name
            if (
                not family_hides_named_type(
                    parser,
                    model,
                    field_name,
                    derived_models,
                    positions,
                    use_deferred_annotations=use_deferred_annotations,
                )
                or next(_same_named_references(model, field_name, skips_aliases=rename_type), None) is None
            ):
                continue
            _rename_hiding_field(
                parser,
                model,
                field,
                _same_named_references(model, field_name, skips_aliases=True) if rename_type else (),
                scope,
            )


@mutable_record(slots=True)
class _HidingRenameScope:
    """The models that the rename of a field hiding a type, or of the types it hides, reads."""

    class_names: set[str]
    """The class names of the module of the hidden types, which a renamed type does not take."""
    all_models: Collection[DataModel]
    """The parsed models and those of the modules."""
    derived_models: Mapping[ModelKey, list[DataModel]]
    """The subclasses of each model of ``all_models``."""
    keyed: KeyedModels
    """The keys of ``all_models`` under ``--field-type-collision-strategy rename-type``, else of none."""


def _rename_hiding_field(
    parser: ModulesHost,
    model: DataModel,
    field: DataModelFieldBase,
    hidden: Iterable[Reference],
    scope: _HidingRenameScope,
) -> None:
    """Rename the model's field that hides a type for the model's family, keeping its wire name.

    Under ``--field-type-collision-strategy rename-type`` the ``hidden`` types get new names instead, which neither the
    class names of their module nor a field of a family using them has (``scope``). The classes of the family write
    the field under the name one of them was given first.
    """
    if renames_colliding_types(parser):
        for named in {scope.keyed.key_of(named): named for named in hidden}.values():
            rename_named_type(parser, field, named, scope.class_names, scope.all_models, scope.derived_models)
        return
    field_name = field.name
    if (new_name := _recorded_hiding_name(parser, model_key_of(model.reference), field_name)) is None:
        family = _model_family(model, scope.derived_models)
        new_name = _field_type_resolver(parser, _family_field_names(family))._get_unique_field_name(
            cast("str", field_name)
        )
        _record_hiding_name(parser, family, field_name, new_name)
    _rename_keeping_wire_name(parser, field, new_name)


def write_aliases_read_by_class_namespaces_after_their_classes(
    parser: AliasReadMoveHost,
    run: ModulesRun,
    *,
    use_deferred_annotations: bool,
) -> None:
    """Write each plain alias whose quoted name a class's namespace binds right after the class the name gives.

    The library resolves the string of such an alias in the namespace of the class that reads the alias
    (``_AliasStringReads``), where the class's own field of that name, or the field of a base that the library binds
    there, is found first (``_alias_string_hidings``). Written after the class its value names, the alias names the
    class itself, which ``update_type_aliases`` no longer quotes, so the fields keep their names. The aliases move as
    ``_alias_moves`` orders them, in every model list of the run. It runs once every module is processed, after the
    last pass that writes the module order and the aliases (``write_plain_aliases_for_recursive_models``), so the
    names it reads quoted are those ``update_type_aliases`` quotes (``_quoted_by_order``); the bindings are those of
    the class's module and of its bases, which a module processed after it may hold.
    """
    follows: dict[int, DataModel] = {}
    for ctx in run.contexts:
        reads = _AliasStringReads(ctx.models, "hidden named types")
        if (positions := reads.positions) is None:
            continue
        targets: dict[int, int] = {}
        for named, alias in _alias_string_hidings(
            parser, reads, positions, ctx.models, use_deferred_annotations=use_deferred_annotations
        ):
            if (target := positions.get(named)) is not None and target > targets.get(alias, -1):
                targets[alias] = target
        follows.update(_alias_moves(ctx.models, targets))
    if follows:
        _write_module_orders(parser, run, partial(_beside_their_classes, classes=follows))


def _alias_moves(models: list[DataModel], targets: Mapping[int, int]) -> dict[int, DataModel]:
    """Return the model that each alias moving in the module's list ``models`` is written right after, by its ``id``.

    ``targets`` gives, by position, the model each alias moves after: the last of those its value quotes by a name a
    class hides. An evaluated alias that names a moving alias, between that alias and the class it ends up after, moves
    right after it, as its value would name an alias written later. The result is ordered for
    ``_beside_their_classes``: an alias that moves after another moving alias comes after that alias.
    """
    after = dict(targets)
    pending = list(after)
    while pending:
        moving = pending.pop()
        end = moving
        while end in after:
            end = after[end]
        followers = [
            position
            for position in range(moving + 1, end)
            if position not in after
            and isinstance(model := models[position], TypeAliasBase)
            and model.writes_evaluated_alias
            and id(models[moving].reference) in _names(model)
        ]
        after.update(dict.fromkeys(followers, moving))
        pending.extend(followers)

    def depth(position: int) -> int:
        return 0 if (target := after[position]) not in after else depth(target) + 1

    return {
        id(models[position]): models[after[position]]
        for position in sorted(after, key=lambda position: (depth(position), position))
    }


def remove_overridden_models(parser: ModulesHost, state: ModuleStateView) -> None:
    """Keep the models that custom types override (model-level only), and those imports replace, out of the module.

    Only model-level overrides (keys without dots) cause model removal.
    Scoped overrides (ClassName.field) only affect specific fields. The module keeps its list before the removal.
    Under --remove-unused-models-beside-type-overrides the models leave the list the module structure recorded, which
    stays the list the module writes, so unused-model removal takes the models collapse left out of it
    (``unused_model_lists``); without it the module writes a new list, which keeps them, as in 0.90.0.
    Imports replace the stand-ins, and the unnamed empty models of ``x-python-import`` schemas leave first
    (``_drop_unnamed_python_import_models``).
    """
    if imported := parser._python_import_target_paths:
        _drop_unnamed_python_import_models(parser, state.model_list, imported)
    state.model_list_before_override_removal = models = state.model_list
    if all_overrides := parser._type_override_imports:
        for model in models:
            record_written_as(all_overrides, model.reference.original_name, class_key("class-name", model.reference))
    overrides, stand_ins = parser._model_type_override_imports, parser._base_stand_in_imports
    if not (overrides or stand_ins):
        return
    kept: list[DataModel] = []
    for model in models:
        if (
            model_type_override(overrides, model.reference, row="class-name") is not None
            or enum_site_override_import(parser, model.reference) is not None
            or model_key_of(model.reference) in stand_ins
        ):
            parser._graph_builder.retire_model(model)
        else:
            kept.append(model)
    if parser.remove_unused_models_beside_type_overrides:
        state.model_list_before_override_removal = list(models)
        parser._graph_builder.set_module_models(models, kept)
    else:
        state.model_list = kept


def _drop_unnamed_python_import_models(parser: ModulesHost, models: list[DataModel], imported: set[str]) -> None:
    """Take the empty models of schemas whose ``x-python-import`` types every field that names them out of ``models``.

    Such a model (#5533), or the empty subclass reuse makes of it, leaves once reuse and collapse settled the bases,
    where no model names it as a base: neither one of the module, where reuse builds its subclasses, nor a reference the
    parse recorded. The list stays the one the module writes, from which unused-model removal takes the models collapse
    left.
    """
    has_references = parser.generation_store.index.has_data_type_references
    module_bases = {model_key_of(base.reference) for model in models for base in model.base_classes if base.reference}
    unnamed = [
        model
        for model in models
        if (model.reused_reference or model.reference).path in imported
        and model_key_of(model.reference) not in module_bases
        and not has_references(model.reference)
    ]
    parser._graph_builder.set_module_models(models, [model for model in models if model not in unnamed])
    for model in unnamed:
        parser._graph_builder.retire_model(model)


def derived_override_import(parser: ModulesHost, model: DataModel) -> Import | None:
    """Return the model-level override of the target a site root model is built from, which applies to it too.

    A site model built from one ``$ref`` target and the site's other parts (``_DERIVED_FROM_KEY``) holds the
    target's values, so its root type takes the type that replaces the target, with the constraints that type
    takes.
    """
    if (
        not (model.IS_ROOT_MODEL or model.IS_ALIAS)
        or (target := model.reference.__dict__.get(_DERIVED_FROM_KEY)) is None
    ):
        return None
    return class_override_import(parser, target)


def apply_field_type_overrides(parser: ModulesHost, models: Sequence[DataModel], *, extra_items: bool = False) -> None:
    """Replace field type references with custom import types, before constructor ordering reads the field types.

    Supports two key formats:
    - Model-level: {"CustomType": "my_app.Type"} - applies to all references
    - Scoped: {"User.field": "my_app.Type"} - applies to specific field only

    Scoped overrides take priority over model-level overrides.

    With ``extra_items`` they replace the classes that ``extra_items`` names too, but no name that is bound all the
    same: to the type of that name that a field takes (``{"Money": "b.Money"}``), or to a class a merge renamed. A type
    whose import would take the name of a class, which would rename the class, is not written either.
    """
    overrides = parser._type_override_imports
    for model in models:
        derived_import = derived_override_import(parser, model)
        for field in model.fields:
            key = class_field_key(model.class_name, field.name)
            record_written_as(overrides, class_field_key(model.reference.original_name, field.name), key)
            if override_import := overrides.get(key) or derived_import:
                apply_override_to_field(parser, field, override_import)
            elif parser._model_type_override_imports:
                apply_override_to_data_type(parser, field.data_type)
    if not extra_items:
        return
    bound = {type_.import_.binding_name for model in models for type_ in model.all_data_types if type_.import_}
    classes = {model.class_name for model in models}.difference(bound)
    store = parser.generation_store
    moved = (rename for rename in store.renames if rename.scheme == "internal-module")
    bound.update(rename.class_name for rename in moved if rename.class_name != rename.new_class_name)
    for model in models:
        if (extras := model.additional_properties_type) is not None:
            names = {type_.reference.short_name for type_ in extras.all_data_types if type_.reference}
            if (
                bound.isdisjoint(names)
                and apply_override_to_data_type(parser, typed := _copy_data_type(extras))
                and classes.isdisjoint(import_.binding_name for import_ in typed.all_imports)
            ):
                store.builder().replace_additional_properties_type(model, typed)


def root_key_data_type(parser: ModulesHost, root_model: DataModel) -> DataType | None:
    """Return a root model's root type as a dict key writes it, or None when it cannot be a key.

    The model-level type overrides apply to the copy, as the module of a root model processed later applies them to
    the root type itself. A container cannot be a key. Constraints that the root keeps as ``Field()`` arguments are
    written into the string type as a key schema writes them; a root of another type cannot keep them. The root field
    is that of the root model the empty subclass that reuse makes of it inherits (`inherited_root_field`).
    """
    root_field = inherited_root_field(root_model)
    root_type = root_field.data_type
    keywords = _root_constraint_keywords(root_field)
    string_type = parser.data_type_manager.get_data_type(Types.string)
    if root_type in UNHASHABLE_CONTAINERS or (
        keywords and (root_type.type, root_type.import_) != (string_type.type, string_type.import_)
    ):
        return None
    if keywords:
        return parser.data_type_manager.get_data_type(
            Types.string,
            use_annotated=parser.use_annotated,
            target_pydantic_version=parser.target_pydantic_version,
            **keywords,
        )
    key_type = _copy_data_type(root_type)
    if parser._model_type_override_imports:
        apply_override_to_data_type(parser, key_type)
    return key_type


def _names_only_root_models(key: DataType) -> bool:
    """Return whether every member of a union key is a RootModel.

    0.100.0 wrote such a member with its class, which Pydantic builds an unhashable instance of, so a key of these
    members alone raised ``TypeError`` for every key it accepts (a frozen class hashes and keeps its class below). A
    key with another member (a ``str``, a ``constr`` call, a ``Literal``, ``Any``, an enum) worked for the keys that
    member matches, and the RootModel members only took the keys it rejected: typing them can change what a key that
    both match parses to.
    """
    if (reference := key.reference) is not None:
        return isinstance(source := reference.source, DataModel) and source.IS_ROOT_MODEL
    return bool(key.data_types) and all(_names_only_root_models(member) for member in key.data_types)


def type_dict_keys_by_root_types(parser: ModulesHost, state: ModuleStateView) -> None:
    """Type each dict key of the module that names a root model whose instances cannot be dict keys by its root type.

    Runs once the root types are final: after collapse, const narrowing and type overrides. Such a root model
    named inside the root type a key takes is typed the same way, and a cycle of them stops at the first repeated
    model. A root type that cannot be a dict key keeps the root model. A key that is a reference is read, and so is
    a union key, through its members: Pydantic validates a key by the member that matches it most exactly, a root
    model among them. A union key with a member that is no such RootModel (``_names_only_root_models``) keeps its
    RootModel members unless ``--use-root-types-for-mixed-union-map-keys`` is set: 0.100.0 parsed the keys that member
    matches, and the root types can read a key that both match as another type (a uuid-format root: a ``UUID``). A
    key that the copies of a collapsed root type share
    (``GenerationIndex.inlined_holders_of``) is replaced in each holder as the module of its model reaches it, with
    the imports of that module, and leaves its reference once no holder keeps it: the holder that kept it otherwise
    named the root model through a key that no longer names it. Each changed model refreshes its backend config, as a
    pattern that a key takes may need another regex engine.
    """
    module = ModuleImportTarget.of(parser.imports, state, state)
    imports = module.imports
    index = parser.generation_store.index
    legacy_rows = (
        frozenset[str]()
        if parser.use_root_types_for_mixed_union_map_keys
        else frozenset({"legacy-mixed-union-key-root-models"})
    )
    for model in state.model_list:
        changed = False
        for field in model.fields:
            pending = [
                (key, holder, frozenset[ModelKey]())
                for holder in field.data_type.all_data_types
                if (key := holder.dict_key) is not None
                and (
                    key.reference is not None
                    or "legacy-mixed-union-key-root-models" not in legacy_rows
                    or _names_only_root_models(key)
                )
            ]
            while pending:
                data_type, parent, expanded = pending.pop()
                if (reference := data_type.reference) is None:
                    pending.extend((nested, data_type, expanded) for nested in data_type.data_types)
                    continue
                if (
                    not isinstance(root_model := reference.source, DataModel)
                    or not root_model._keys_take_root_type
                    or model_key_of(root_model.reference) in expanded
                    or (root_type := root_key_data_type(parser, root_model)) is None
                ):
                    continue
                if not any(
                    holder is not parent and isinstance(holder, DataType)
                    for holder in (data_type.parent, *index.inlined_holders_of(data_type))
                ):
                    parser._graph_builder.detach_data_type_ref(data_type)
                _replace_in_place(parser._graph_builder, parent, data_type, root_type)
                producer = ImportProducer("type-dict-keys-by-root-types", model, field)
                import_references(
                    parser,
                    module,
                    model,
                    root_type.all_data_types,
                    members=None,
                    producer=producer,
                    row="legacy-collapse-internal-module-import",
                )
                parser._import_ledger.append(imports, root_type.imports, producer)
                pending.append((root_type, parent, expanded | {model_key_of(root_model.reference)}))
                changed = True
        if changed:
            parser._graph_builder.note_changed_models(model)
            model.refresh_field_config()


def snapshot_module_unused_models(state: ModuleStateView) -> None:
    if state.unused_models_start != len(state.unused_models):
        state.current_unused_models = state.unused_models[state.unused_models_start :]


def apply_base_class_type_overrides(parser: ModulesHost, models: Sequence[DataModel]) -> None:
    """Replace base classes that model-level overrides name with custom import types, before constructor ordering.

    Each replaced base keeps the generated model it referenced as its stand-in: constructor ordering, after the
    decision phase, reads it as the only description of the class that replaces it. A base that names a stand-in of
    the parse is left to ``apply_base_stand_in_imports``.
    """
    stand_ins = parser._base_stand_in_imports
    _replace_bases_by_imports(
        parser, models, lambda reference: reference is None or model_key_of(reference) not in stand_ins
    )


def settle_discriminated_unions(parser: ModulesHost, run: ModulesRun) -> None:
    """Write no ``discriminator=`` that Pydantic cannot build, once every module has written its tags.

    The variants a union lists get their tags from ``apply_discriminator_type``, but not the one variant a union names
    alone by its ``$ref``, and a union of any module may still tag that variant, so a variant without a tag is final
    only once every module is processed. The tag fields the classes of the variants have are final then too, so the
    unions Pydantic refuses for them are found here: one a nested choice of which gives it a variant without the tag in
    the field its class has, and one two of whose choices hold one tag in them, the latter also where
    ``--collapse-root-models`` inlined it into the items of a list. Such an inlined union took its ``discriminator=``
    before the site of its root model wrote the name its variants share, or dropped it, which are final here too: one
    whose choices do not all carry the tag it names takes the decision of that site. The tag plan decides
    (``settle_site``, ``iter_unbuildable_inlined_unions``); this pass writes what it decides and records the drops of
    union sites.
    """
    builder = parser._graph_builder
    root_model_tags = pydantic_target_meets("pydantic.root_model_tag", parser.target_pydantic_version)
    for ctx in run.contexts:
        for model in ctx.models:
            for field in model.fields:
                if (site := union_site(model, field)) is not None and (
                    status := settle_site(site, root_model_tags=root_model_tags)
                ) != "tagged":
                    parser._tag_plan.record_settled(site, status)
                    builder.drop_field_discriminator(field)
                if parser.collapse_root_models:
                    for nested, discriminator in iter_unbuildable_inlined_unions(
                        field, root_model_tags=root_model_tags
                    ):
                        builder.set_type_discriminator(nested, discriminator)


def constrain_fields_by_their_reference_sites(parser: ModulesHost, run: ModulesRun) -> None:
    """Write on each field the constraints that the allOf site of its whole type adds, where that type is no class.

    The parse types such a site by its first ``$ref`` alone and records on that type what the other parts of the site
    add to it (``site_constraints``), which root-model collapse carries to the type it inlines; once every module is
    processed the field types are final. A field whose type is one collapse inlined, or names a type alias, writes those
    that the type it stands for takes (``constrained_value_type``: an alias stands for its root type, a reuse alias for
    that of the alias it reuses): the keywords that type takes in this output (``DataTypeManager.constraint_keywords``,
    as a type override decides them) and the property counts where it is a map, which the render then normalizes for
    that type, as for its own (the integers the bounds of an int admit), and in msgspec, which rejects a constraint
    twice, none the alias sets itself. A keyword a field of that type does not take as its own
    (``types._field_constraint_keywords``) leaves the field's own constraints, where the parse put it as
    a type that names a model takes every keyword (row ``legacy-reference-takes-every-keyword``); the field is generated
    without every site keyword it neither takes nor still holds, with the warning of a field that leaves out what its
    type does not take. Row ``legacy-anyurl-keeps-string-keywords``: a type that names ``AnyUrl`` takes the string
    keywords as its own, so they stay where the parse put them, but a site adds only the keywords the type takes in this
    output, and the field is generated without the others, with the warning; ``--keep-string-keywords-beside-formats``
    writes the format as a ``str``, which takes them. Beside an alias whose value holds null (``DataModel.holds_null``
    of an alias on the way, final once every module is processed) the field keeps only the keywords of the type table,
    as 0.111.0's ``Annotated[Alias, Field(max_length=...)]`` raised ``TypeError`` on a null value. Below the target
    where Pydantic builds an alias of an alias (``pydantic.model_type_alias``, 2.10), the body of a ``TypeAliasType`` or
    ``type`` statement alias that names another alias keeps the constraints the parse gave it, nullable or not, as
    0.111.0 wrote them: Pydantic applies such a keyword with a validator that wraps the named alias, and before 2.10
    only that wrapper lets it build the alias. A field whose type names a class keeps its output, as does a type that
    ``--type-overrides`` replaced, whose constraints left with it.

    Where a ``Field()`` call is a constructor default (``REQUIRED_ASSIGNMENT_COUNTS_AS_CONSTRUCTOR_DEFAULT``, a Pydantic
    dataclass), a field that writes no call takes them in ``Annotated`` metadata, as ``--use-annotated`` writes them,
    and a field that writes one takes them in it: the field keeps the place, the default and the positional use it has
    in the constructor without them.
    """
    builder = parser._graph_builder
    layers = parser._output_model_context.layers_repeated_constraints
    version = parser.target_python_version.version_key
    for ctx in run.contexts:
        for model in ctx.models:
            for field in model.fields:
                if not (site := site_constraints(field.data_type)):
                    continue
                if (links := list(_alias_links(data_type := field.data_type))) and not links[0][1].fields:
                    data_type = links[0][2]
                alias = None if (reference := data_type.reference) is None else reference.source
                if (reference is not None and not isinstance(alias, TypeAliasBase)) or (
                    value_type := field.constrained_value_type(data_type)
                ) is None:
                    continue
                table = parser.data_type_manager.constraint_keywords(value_type, version)
                takes = (
                    table
                    if any(alias.holds_null for _, alias, _ in links)
                    else _field_constraint_keywords(parser.data_type_manager, value_type, version)
                )
                counts = ITEM_COUNT_KEYWORDS if value_type in MAPPINGS else frozenset()
                taken = {key: value for key, value in site.items() if key in counts or key in table}
                if (
                    isinstance(alias, TypeAliasBase)
                    and not layers
                    and isinstance(root := alias.fields[0].constraints, ConstraintsBase)
                ):
                    written = root.set_values()
                    taken = {key: value for key, value in taken.items() if key not in written}
                in_annotated = (
                    bool(taken)
                    and model.REQUIRED_ASSIGNMENT_COUNTS_AS_CONSTRUCTOR_DEFAULT
                    and not (field.use_annotated or field.field)
                )
                untaken = {key: value for key, value in site.items() if key not in counts and key not in takes}
                own: ConstraintsBase | None = field.constraints
                if untaken and own is not None:
                    own = type(own).model_validate({
                        key: value for key, value in own.set_values().items() if key not in untaken
                    })
                keeps_parsed = _alias_body_keeps_parsed_constraints(parser, model, alias)
                written = field.constraints if keeps_parsed else own
                builder.set_field_constraints(
                    field,
                    ConstraintsBase.merge_constraints(
                        written, _field_constraints_class(type(field)).model_validate(taken)
                    )
                    if taken
                    else written,
                )
                if in_annotated:
                    builder.write_field_call_in_annotated(field)
                kept = {
                    *counts,
                    *table,
                    *(field.written_constraints if keeps_parsed else () if own is None else own.set_values()),
                }
                if dropped := {key: value for key, value in site.items() if key not in kept}:
                    mark_untaken_constraints(
                        parser,
                        field,
                        {**field.untaken_constraints[0], **dropped},
                        lambda minimum, value_type=value_type: parser.data_type_manager.constraint_keywords(
                            value_type, version, number_values=True, target_model_version=minimum
                        ),
                    )


def _alias_body_keeps_parsed_constraints(parser: ModulesHost, model: DataModel, alias: object) -> bool:
    """Return whether the alias ``model``, whose value names the alias ``alias``, keeps the constraints of the parse.

    Below the target where Pydantic builds an alias of an alias (``pydantic.model_type_alias``), it builds a
    ``TypeAliasType`` or ``type`` statement that names another alias only through the validator a keyword wraps
    around it, as 0.111.0 wrote it; an alias written as an evaluated ``TypeAlias`` is no such alias.
    """
    return (
        isinstance(model, TypeAliasBase)
        and not model.writes_evaluated_alias
        and isinstance(alias, TypeAliasBase)
        and not pydantic_target_meets("pydantic.model_type_alias", parser.target_pydantic_version)
    )


def _field_constraints_class(field_type: type[DataModelFieldBase]) -> type[ConstraintsBase]:
    """Return the constraints class of the fields of ``field_type``, which their parse validates constraints into."""
    annotation = field_type.model_fields["constraints"].annotation
    return next(arg for arg in get_args(annotation) if isinstance(arg, type) and issubclass(arg, ConstraintsBase))


def type_users_of_looping_ref_chains_by_any(parser: DroppedRootModelUsersHost, run: ModulesRun) -> None:
    """Type every user of a ``$ref`` chain that loops back without reaching a schema by ``Any``, outside the chain.

    Such a chain is a root model whose root names itself, which deduplication dropped (``_self_named_root_models``), or
    a loop of type aliases that only name each other (``alias_loops``): no module writes a type for it, and the output
    names a class it never defines or an alias whose name never resolves. Where nothing builds from the annotations
    (``alias_loop_failure``), its users take ``Any``, what a schema without a type gives, in every place a type names
    it (``type_reference_users``), the typed additional properties of the models included; the aliases of a loop keep
    naming each other, as no class reaches them. Every module is processed: collapse and the type overrides of each
    module have written the types that name it.
    """
    any_type = partial(parser.data_type_manager.get_data_type, Types.any)
    models = _context_models(run.contexts)
    chains = [
        *((dropped, frozenset[int]()) for dropped in parser._self_named_root_models),
        *((loop[0], frozenset(map(id, loop))) for loop in alias_loops(models, ()).values()),
    ]
    if not chains:
        return
    ap_owners: dict[str, list[DataModel]] = defaultdict(list)
    for model in models:
        for path in dict.fromkeys(model.additional_properties_reference_classes):
            ap_owners[path].append(model)
    for head, members in chains:
        reference = head.reference
        type_reference_users(parser, reference, any_type, kept_owners=members)
        for model in ap_owners.get(reference.path, ()):
            classes = model.additional_properties_reference_classes
            type_additional_properties_users(
                parser, model, reference, any_type, {path for path in classes if path != reference.path}
            )


def apply_base_stand_in_imports(parser: ModulesHost, run: ModulesRun) -> None:
    """Replace the bases that name a stand-in by the import of the class it stands for, once every module is processed.

    Until then the passes of every module, whatever the order of the modules, read the stand-in as a generated base
    when they walk the bases of a model of another module; constructor ordering reads it afterwards as model-level
    overrides keep it.
    """
    if not (stand_ins := parser._base_stand_in_imports):
        return
    for ctx in run.contexts:
        _replace_bases_by_imports(
            parser, ctx.models, lambda reference: reference is not None and model_key_of(reference) in stand_ins
        )


def _replace_bases_by_imports(
    parser: ModulesHost, models: Sequence[DataModel], replaces: Callable[[Reference | None], bool]
) -> None:
    """Replace the bases of the models whose reference ``replaces`` takes by their imports, keeping their models."""
    for model in models:
        for base_class in model.base_classes:
            reference = base_class.reference
            if replaces(reference) and apply_override_to_data_type(parser, base_class):
                parser._base_stand_ins[id(base_class)] = reference
                for import_ in base_class.all_imports:
                    parser._graph_builder.add_model_import(model, import_)


def name_inner_models_in_rules(parser: CollapseHost, run: ModulesRun) -> None:
    """Make the schema validator rules that name a root model the ``parent`` strategy replaced name its inner model.

    Collapse redirects the fields that hold such a root model module by module, and the root model leaves the output
    once collapse redirected its last holder, which is final only once every module is processed. The rules, which
    collapse does not redirect, then name the inner model, and their module imports it as a collapsed field's
    module does.
    """
    if not (replaced := parser._replaced_root_models):
        return
    unused = run_unused_models(parser, run)
    inner_references = {
        model_key_of(root_model.reference): inner_model.reference
        for root_model, inner_model in replaced.values()
        if root_model in unused
    }
    for ctx in run.contexts:
        rule_users = [
            (model, data_type, inner_reference, ctx.imports.reference_paths.get(reference.path))
            for model in unused.written(ctx.models)
            for data_type in _rule_data_types(model)
            if (reference := data_type.reference) is not None
            and (inner_reference := inner_references.get(model_key_of(reference))) is not None
        ]
        for _, data_type, inner_reference, _ in rule_users:
            parser._graph_builder.collapse_root_data_type(data_type, inner_reference)
        reimport_module_references(
            parser,
            ModuleImportTarget.of(parser.imports, ctx, run),
            ctx.models,
            [(model, data_type, root_import) for model, data_type, _, root_import in rule_users],
            row="collapse-root-models",
        )


def change_from_import(parser: ImportFromHost, state: ModuleStateView) -> None:
    """Import into a module the models of other modules that its models reference, and name them by their imports.

    A stand-in is no member of its module: it takes no name there, and neither it nor a base that names it imports.
    A root that names itself, which deduplication dropped from every module, has no module to import from. A model
    whose imports follow its written hints, which the new expressions changed, registers its imports again.
    """
    models = module_members(parser, state.model_list, row="members-without-stand-ins")
    unimported = unimported_model_keys(parser)
    members = keyed_module_members(models)
    module = ModuleImportTarget.of(parser.imports, state, state)
    imports = module.imports

    ledger = parser._import_ledger
    for model in models:
        ledger.add_name(imports, module.resolver, [model.path], model.class_name)
    for model in models:
        producer = ImportProducer("change-from-import", model)
        before_import = model.imports
        ledger.append(imports, before_import, producer)
        if import_references(
            parser,
            module,
            model,
            (
                data_type
                for data_type in _named_data_types(model)
                if (reference := data_type.reference) is None or model_key_of(reference) not in unimported
            ),
            members=members,
            producer=producer,
        ) and before_import != (after_import := model.imports):
            ledger.remove(imports, before_import, producer)
            ledger.append(imports, after_import, producer)


def process_each_module(
    parser: ModuleLoopHost[ConfigT, ContextT, ResultT], run: ProcessingRun[ConfigT, ContextT, ResultT]
) -> None:
    """Process every output module through ``_process_single_module``, in module order."""
    module_models = run.module_models
    require_update = parser._recursion_facts["require_update"]
    require_update_action_models = [
        model.path for _, models in module_models for model in models if model_key_of(model.reference) in require_update
    ]
    for position, (module_, models) in enumerate(module_models, 1):
        parser._tag_plan.defers_related = position < len(module_models)
        ctx = parser._process_single_module(
            module_,
            models,
            run.module_results,
            run.config,
            run.internal_modules,
            run.model_path_to_module_name,
            require_update_action_models,
            run.unused_models,
        )
        run.module_to_import[module_] = ctx.imports
        run.contexts.append(ctx)
    settle_update_actions(parser, require_update_action_models, _context_models(run.contexts))


def settle_update_actions(parser: RecursionFactsHost, listed_paths: Iterable[str], models: Iterable[DataModel]) -> None:
    """Give the reference update action to the models at the paths that ``_process_single_module`` listed.

    The parser lists the paths of the models needing the action. A listed path that none of them holds, as one a
    parser extension lists, names the model at it (row ``legacy-keyless-reference-by-path``).
    """
    keyed = keyed_models(models, "listed reference update actions")
    recursion_facts = parser._recursion_facts
    require_update = recursion_facts["require_update"]
    held = {keyed.models[key].path for key in require_update & keyed.models.keys()}
    parser._recursion_facts = RecursionFacts(
        require_update=require_update.union(
            keyed.resolve(path for path in listed_paths if path not in held) - {UNRESOLVED_MODEL_KEY}
        ),
        circular_roots=recursion_facts["circular_roots"],
    )


def define_enums_before_defaults(parser: ModuleOrderHost, run: ModulesRun) -> None:
    """Write each enum before the first class of its module whose body evaluates a member of it for a default.

    The assignment facts of a field, final once the hidden types are unbound, tell that default from one that a factory
    returns later; a TypedDict and a type alias write none. Only the enum moves, as its class body names no other class.
    """
    readers: dict[int, DataModel] = {}
    for ctx in run.contexts:
        rank = _ModelPositions(ctx.models, "enum defaults").rank
        for index, model in enumerate(ctx.models):
            if model.IS_ALIAS or not model.SUPPORTS_DESERIALIZED_DEFAULT_VALUES:
                continue
            for field in model.fields:
                for value in default if isinstance(default := field.default, list) else (default,):
                    if (
                        isinstance(value, Member)
                        and (enum := rank(value.enum.reference)) > index
                        and assignment_facts_of(model)(field).constructor_default == "value"
                    ):
                        readers.setdefault(id(ctx.models[enum]), model)

    if readers:
        _write_module_orders(parser, run, partial(_beside_their_classes, classes=readers, before=True))


def _replace_aliases(
    parser: RuleAliasHost,
    run: ProcessingRun[Any, ModuleContextView, Any],
    aliases: Sequence[DataModel],
    replacements: Mapping[int, DataModel],
    follows: Mapping[int, DataModel],
) -> None:
    """Put each replacement of ``aliases``, by the id of the alias, in its place in every model list of the run.

    ``follows`` maps the id of a replacement to the class it is written right after, in each list that holds both.
    """
    _write_module_orders(
        parser, run, lambda models: _beside_their_classes([replacements.get(id(m), m) for m in models], follows)
    )
    for model in aliases:
        parser._graph_builder.replace_model(model, replacements[id(model)])
    run.model_identities = carried_model_identities(run.model_identities, replacements)


def _write_module_orders(
    parser: ModuleOrderHost,
    run: ModulesRun,
    order: Callable[[list[DataModel]], list[DataModel]],
) -> None:
    """Write every model list of the run as ``order`` gives it."""
    prepared_modules = parser._prepared_modules
    for model_list in chain(
        (ctx.models for ctx in run.contexts),
        (models for _, models in run.module_models),
        (prepared.model_list for prepared in prepared_modules),
        (prepared.model_list_before_override_removal for prepared in prepared_modules),
    ):
        parser._graph_builder.set_module_models(model_list, order(model_list))


def _beside_their_classes(
    models: list[DataModel], classes: Mapping[int, DataModel], *, before: bool = False
) -> list[DataModel]:
    """Return ``models`` with each one that ``classes`` maps to a class of ``models`` moved right after that class.

    The models move in the order of ``classes``, each after those that moved after the same class before it. With
    ``before`` they move right before the class, in the order they have in ``models``.
    """
    present = {id(model) for model in models}
    movers = {key: model for model in models if (key := id(model)) in classes and id(classes[key]) in present}
    order = [model for model in models if id(model) not in movers]
    for key in movers if before else [key for key in classes if key in movers]:
        position = next(index for index, model in enumerate(order) if model is classes[key]) + (not before)
        while not before and position < len(order) and id(order[position]) in movers:
            position += 1
        order.insert(position, movers[key])
    return order


def _alias_chain(model: DataModel) -> tuple[DataModel, tuple[DataModel, ...]] | None:
    """Return the class a Pydantic type alias writes through its chain of aliases, and the aliases of the chain.

    Each alias of the chain is a ``TypeAliasType`` whose whole value, which may carry metadata (``Annotated``), is the
    next alias or the class; the aliases come outermost first, ``model`` among them. A chain that comes back to an
    alias it walked names no class: ``reject_alias_cycles_without_schema`` refuses such a loop where a class uses it.
    """
    if not isinstance(model, TypeAliasBase) or len(model.fields) != 1:
        return None
    links: list[DataModel] = []
    for alias in (model, *(link for _, link, _ in _alias_links(model.fields[0].data_type))):
        if (
            not alias._WRITES_REFERENCE_ALIAS_TYPE
            or len(alias.fields) != 1
            or (reference := (data_type := alias.fields[0].data_type).reference) is None
            or not isinstance(target := reference.source, DataModel)
            or alias.fields[0].type_hint.strip("\"'") != _written_name(data_type, reference)
        ):
            return None
        links.append(alias)
        if not target.IS_ALIAS:
            return target, tuple(links)
    return None


def _names(model: DataModel) -> set[int]:
    """Return the ids of the references that the fields of ``model`` name anywhere in their types."""
    return {id(nested.reference) for field in model.fields for nested in field.data_type.all_data_types}


def write_plain_aliases_for_recursive_models(
    parser: PlainAliasMoveHost, run: ProcessingRun[Any, ModuleContextView, Any]
) -> None:
    """Write each Pydantic type alias of a class that names itself or the alias as a plain ``TypeAlias``.

    The alias's value is the class or an alias of the chain down to it (``_alias_chain``). Pydantic 2 builds the
    schema of such a ``TypeAliasType`` (or ``type`` statement) of a class that names itself for the first model that
    uses it and refuses it in the next one: as a circular reference (``circular-reference-schema``), so the module
    fails to import, or, where the value carries metadata, as a recursion loop as that model validates. Where the class
    names the alias back, Pydantic 2.11 to 2.13 can crash as they build the class. A plain alias is the class itself,
    which every model builds. The module order writes the alias of a class that names itself after the class, as it
    writes every alias after the models its value names; an alias that the class names back, every alias of its chain
    and every alias whose chain runs through it move right after the class, nearest the class first, so that each
    value names a class already written, and the class takes the reference update action that this order gives.

    With ``--use-plain-alias-for-recursive-models`` every such alias takes that form; without it, each alias the class
    names back is warned about, and each alias of a class that names itself that two or more classes use. An alias
    of the chain of one that the class names back is not warned about by itself. Every module is processed: the alias
    values that collapse and reuse rewrite, and the aliases written as classes, are final.
    """
    written = run_unused_models(parser, run).written(_context_models(run.contexts))
    chains = {id(alias): (alias, *found) for alias in written if (found := _alias_chain(alias))}
    names = {id(target): _names(target) for _, target, _ in chains.values()}
    named_back = {key for key, (alias, target, _) in chains.items() if id(alias.reference) in names[id(target)]}
    names_itself = {
        key
        for key, (_, target, _) in chains.items()
        if key not in named_back and id(target.reference) in names[id(target)]
    }
    if not parser.use_plain_alias_for_recursive_models:
        for key, (alias, target, links) in chains.items():
            if key in named_back:
                warn_as_parser_base(
                    _named_back_alias_message(written, chains, alias, target, links), UserWarning, stacklevel=2
                )
            elif key in names_itself and len(users := _users(written, {id(alias.reference)})) > 1:
                warn_as_parser_base(
                    _recursive_alias_message(alias.class_name, links, target.class_name, users),
                    UserWarning,
                    stacklevel=2,
                )
        return
    converted = names_itself.union(id(link) for key in named_back for link in chains[key][2])
    if not (plain := {key: alias for key, (alias, _, _) in chains.items() if key in converted}):
        return
    depths = {
        id(link): depth
        for key, (_, _, links) in chains.items()
        if key in plain and any(id(link) in named_back for link in links)
        for depth, link in enumerate(reversed(links))
    }
    replacements = {key: rebuilt_as(parser, alias, PlainTypeAlias) for key, alias in plain.items()}
    follows = {
        id(replacements[id(model)]): chains[id(model)][1]
        for model in sorted((model for model in written if id(model) in depths), key=lambda model: depths[id(model)])
    }
    _replace_aliases(parser, run, list(plain.values()), replacements, follows)
    moved: dict[int, DataModel] = {}
    for ctx in run.contexts:
        present = {id(model) for model in ctx.models}
        moved.update(
            (id(target), target) for key, target in follows.items() if key in present and id(target) in present
        )
    require_update_action(parser, list(moved.values()))


def _named_back_alias_message(
    written: Sequence[DataModel],
    chains: Mapping[int, tuple[DataModel, DataModel, tuple[DataModel, ...]]],
    alias: DataModel,
    target: DataModel,
    links: Sequence[DataModel],
) -> str:
    reaching = {
        id(model.reference) for model, _, chain_links in chains.values() if any(link is alias for link in chain_links)
    }
    outside = [user for user in _users(written, reaching) if user != target.class_name]
    refused = (
        f", and Pydantic 2.10 and 2.14 can refuse the alias in the second of the other classes that use it "
        f"({', '.join(outside)}): the module fails to import, or that class fails to validate"
        if len(outside) > 1
        else ""
    )
    return (
        f"The class {target.class_name} names its own type alias {alias.class_name}{_through(links)}. Pydantic 2.11 "
        f"to 2.13 can crash with a stack overflow as they build {target.class_name}{refused}. Pass "
        "--use-plain-alias-for-recursive-models to write it as a plain TypeAlias."
    )


def _through(links: Sequence[DataModel]) -> str:
    return f" (through {', '.join(link.class_name for link in links[1:])})" if len(links) > 1 else ""


def _users(written: Sequence[DataModel], references: set[int]) -> list[str]:
    """Return the names of the written classes whose fields name one of ``references`` anywhere in their types."""
    return [model.class_name for model in written if not model.IS_ALIAS and _names(model) & references]


def _recursive_alias_message(alias: str, links: Sequence[DataModel], target: str, users: Sequence[str]) -> str:
    return (
        f"Pydantic refuses the type alias {alias}{_through(links)} of the class {target}, which names itself, in the "
        "second of the "
        f"classes that use it ({', '.join(users)}): the module fails to import, or that class fails to validate. Pass "
        "--use-plain-alias-for-recursive-models to write it as a plain TypeAlias."
    )


def write_rule_aliases_as_classes(parser: RuleAliasHost, run: ProcessingRun[Any, ModuleContextView, Any]) -> None:
    """Write each alias that holds schema validator rules and that collapse left written as the RootModel class.

    An alias has no class body for the rules. Whether collapse inlines an alias into all its holders is final only
    once every module is processed, so each alias still written takes its class here, under its model key and the
    source location the model metadata names for it. The class takes the template data the alias holds, its rules
    among them, not the parser's entry at its path: moving the alias into an ``_internal`` module or onto the path of
    the root model it replaces leaves that entry behind. The class imports the models of other modules that its rules
    name, as ``change_from_import`` imports them for a class that writes its rules from the start.
    """
    if not (
        aliases := [
            model
            for model in run_unused_models(parser, run).written(_context_models(run.contexts))
            if model._unwritable_runtime_rules
        ]
    ):
        return
    root_model_type = cast(
        "Callable[[], type[DataModel]]", parser.data_model_type.SCHEMA_RUNTIME_VALIDATION_ROOT_MODEL
    )()
    replacements = {id(model): rebuilt_as(parser, model, root_model_type) for model in aliases}
    _replace_aliases(parser, run, aliases, replacements, {})
    classes = {id(model) for model in replacements.values()}
    for ctx in run.contexts:
        members = module_member_keys(parser, ctx.models, row="members")
        module = ModuleImportTarget.of(parser.imports, ctx, run)
        for model in ctx.models:
            if id(model) not in classes:
                continue
            import_references(
                parser,
                module,
                model,
                (
                    data_type
                    for data_type in _rule_data_types(model)
                    if (reference := data_type.reference) is not None
                    and members.key_of(reference) not in members.models
                ),
                members=None,
                producer=ImportProducer("change-from-import", model),
            )
