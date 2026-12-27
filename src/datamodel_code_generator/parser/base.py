"""Abstract base parser and utilities for schema parsing.

Provides the Parser abstract base class that defines the parsing algorithm,
along with helper functions for model sorting, import resolution, and
code generation.
"""

from __future__ import annotations

import contextlib
import importlib
import operator
import re
from abc import ABC, abstractmethod
from collections import Counter as Counter
from collections import (
    defaultdict,
)
from contextvars import ContextVar
from copy import deepcopy as deepcopy
from functools import cached_property, partial
from itertools import chain
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Any,
    ClassVar,
    Final,
    Generic,
    NamedTuple,
    Optional,
    TypeAlias,
    TypeVar,
    cast,
)
from urllib.parse import ParseResult
from warnings import warn

from pydantic import BaseModel, ConfigDict
from pydantic_core import SchemaValidator, core_schema
from typing_extensions import Unpack, final

from datamodel_code_generator._caches import cached_path_exists as cached_path_exists
from datamodel_code_generator._constraint_applicability import (
    overridden_declared_constraints as overridden_declared_constraints,
)
from datamodel_code_generator._constraint_applicability import (
    resplit_overridden_constraints as resplit_overridden_constraints,
)
from datamodel_code_generator._constraint_applicability import untaken_minimums as untaken_minimums
from datamodel_code_generator._container_kinds import CONTAINERS
from datamodel_code_generator._context_scope import context_values
from datamodel_code_generator._graph import reaching
from datamodel_code_generator._internal_utils import HashableComparable
from datamodel_code_generator._internal_utils import get_most_of_parent as _get_most_of_parent
from datamodel_code_generator._json_pointer import fragment_part as _fragment_part
from datamodel_code_generator._json_pointer import fragment_tokens
from datamodel_code_generator._lazy_exports import module_hooks as _module_hooks
from datamodel_code_generator._model_keys import ModelKey, is_item_counts_site, model_key_of
from datamodel_code_generator._module_paths import (
    dotted_module,
    expanded_path,
    is_below,
    is_package_init,
    join_module,
    normalized_path,
    relative,
    written_names,
)
from datamodel_code_generator._mro import c3_merge as c3_merge
from datamodel_code_generator._name_words import pascal_words
from datamodel_code_generator._parse_memo import PARSE_MEMO, MemoTable
from datamodel_code_generator._parsed_roots import parsed_roots_restarted
from datamodel_code_generator._parser_context import ParserSourceContext
from datamodel_code_generator._paths import absolute_form, input_files_under, working_directory
from datamodel_code_generator._python_syntax import normalize_newlines as normalize_newlines
from datamodel_code_generator._python_target_names import target_builtin_names
from datamodel_code_generator._records import mutable_record, record
from datamodel_code_generator._reference_graph import (
    EdgeKind,
    GraphSnapshot,
)
from datamodel_code_generator._regex_syntax import PATTERN_SEARCH
from datamodel_code_generator._requirements import REQUIREMENTS as REQUIREMENTS
from datamodel_code_generator._shared_types import (
    DefaultPutDict,
    Error,
    LiteralType,
)
from datamodel_code_generator._source import YamlValue as YamlValue
from datamodel_code_generator._source import (
    _is_parsed_source_cache_enabled,
    _read_parser_source_data_from_path,
)
from datamodel_code_generator._source import input_text as _input_text
from datamodel_code_generator._target_unicode import title
from datamodel_code_generator._template_data import copy_extra_template_data
from datamodel_code_generator._url_redaction import named_location, redact_reference
from datamodel_code_generator._user_keys import (
    ClassScope,
    ConstructionKeys,
    ModelNameKeys,
    class_field_key,
    field_keys,
    first_given,
    first_present,
    mapped_base_class,
    model_level_type_override,
    scoped_key,
)
from datamodel_code_generator._user_keys import RecordedOverrides as _RecordedOverrides
from datamodel_code_generator._user_keys import TypeOverrideLookups as _TypeOverrideLookups
from datamodel_code_generator._user_keys import class_scope as _class_scope_of
from datamodel_code_generator._warning_control import quiet
from datamodel_code_generator.base_config import (
    _check_config_named_paths,
    _schema_validator_base_class_name_error,
    _validate_additional_import_paths,
)
from datamodel_code_generator.enums import (
    AllExportsCollisionStrategy,
    AllExportsScope,
    AllOfClassHierarchy,
    AllOfMergeMode,
    ConstructorFieldOrder,
    DefaultValueType,
    FieldTypeCollisionStrategy,
    ModuleSplitMode,
    NamingStrategy,
    ReadOnlyWriteOnlyModelType,
    ReuseScope,
    StrictTypes,
)
from datamodel_code_generator.imports import (
    IMPORT_ANNOTATIONS,
    Import,
    Imports,
    _iter_import_bindings,
)
from datamodel_code_generator.model._decisions.enum_kind import enum_is_open, open_enum_base
from datamodel_code_generator.model._render_plan import RENDER_READY, NestedFactoryMetadata, RenderReady
from datamodel_code_generator.model.base import ALL_MODEL as ALL_MODEL
from datamodel_code_generator.model.base import (
    UNDEFINED as _UNDEFINED,
)
from datamodel_code_generator.model.base import BaseClassDataType as BaseClassDataType
from datamodel_code_generator.model.base import ConstraintsBase as ConstraintsBase
from datamodel_code_generator.model.base import (
    DataModel,
    DataModelFieldBase,
    _bind_bare_loads,
    _build_for_target,
    _class_body_fields,
    _default_named_types,
    _has_root_field_constraints,
    _hint_replaced_alias_types,
    _keep_inherited_dataclass_config,
    _merge_config_of_generated_bases,
    _model_of_reference,
    _model_package_class,
    _set_nested_model_default_factory_order,
    forget_model_memos,
    get_resolve_reference_action_capabilities,
)
from datamodel_code_generator.model.enum import (
    Enum,
    enum_class_base,
)
from datamodel_code_generator.model.enum import escape_characters as _enum_escape_characters
from datamodel_code_generator.model.output import (
    OutputModelContext,
    prepare_output_model_config,
)
from datamodel_code_generator.model.type_alias import TypeStatement
from datamodel_code_generator.parser import (
    _inheritance_check,
    _init_exports,
    _intersection,
    _stdout_repair,
    _type_overrides,
)
from datamodel_code_generator.parser._field_copies import (
    _copy_data_model_field,
    _copy_resolved_inherited_field,
)
from datamodel_code_generator.parser._field_rows import (
    FIELD_OPTIONS_LEFT_OUT,
    FIELD_ROWS_BUILT_WITHOUT_VALIDATION,
    FIELD_ROWS_WITHOUT_VALIDATION_ALIASES,
    field_options_left_out,
    uses_default_with_required,
)
from datamodel_code_generator.parser._graph_ids import (
    keyed_models,
)
from datamodel_code_generator.parser._held_null import OMIT_HELD_NULL
from datamodel_code_generator.parser._imports_plan import (
    ImportProducer,
    ModuleImportLedger,
)
from datamodel_code_generator.parser._incomplete_defaults import OMIT_INCOMPLETE_MODEL_DEFAULTS
from datamodel_code_generator.parser._model_shapes import (
    KeySlot,
    ModelShapes,
    ReuseGroups,
    ShapeRow,
)
from datamodel_code_generator.parser._model_shapes import stdout_fingerprint as stdout_fingerprint
from datamodel_code_generator.parser._naming import NamingFrames, NamingPlan, NamingRules, rw_variant_class_name
from datamodel_code_generator.parser._passes import _shared, _state, settle, structure
from datamodel_code_generator.parser._passes import modules as _modules
from datamodel_code_generator.parser._passes import plans as _plans
from datamodel_code_generator.parser._passes import render_prep as _render_prep
from datamodel_code_generator.parser._passes._import_aliases import alias_shadowed_imports
from datamodel_code_generator.parser._passes._import_edges import NO_IMPORT_CYCLE_SEEDS, ImportCycleSeeds
from datamodel_code_generator.parser._passes._name_allocation import scheme_resolver
from datamodel_code_generator.parser._passes._shared import (
    DiscriminatorValue,
    _assign_module_name,
    _data_types_beside_fields,
    _forward_enum_member_literals,
    _hidden_type_names,
    _ModelPositions,
    _parsed_rule_data_types,
    _ReuseOptimizationContext,
    _string_or_identifier_pattern,
    apply_inherited_field_default,
    enum_discriminator_literal,
    enum_discriminator_members,
    field_name_model_type_of,
    normalize_default_value_constraints,
    unique_items_positions,
)
from datamodel_code_generator.parser._passes._shared import add_model_path_to_list as add_model_path_to_list
from datamodel_code_generator.parser._passes._shared import enum_site_override_import as enum_site_override_import
from datamodel_code_generator.parser._passes._shared import placeholder_identity as placeholder_identity
from datamodel_code_generator.parser._passes._state import (
    ForwarderMap,
    ModuleModels,
    ModulePath,
    RecursionFacts,
    SortedDataModels,
    _ConstNarrowing,
    _FinalizeState,
    _KeptParentRoot,
    _ModuleState,
    _ParseArgs,
    _PipelineRun,
    _PreparedModule,
    _StructureState,
)
from datamodel_code_generator.parser._passes._tables import FINALIZE_SEGMENTS, MODULE_BODY, PIPELINE, STRUCTURE_BODY
from datamodel_code_generator.parser._passes.imports import (
    _FUTURE_IMPORTS,
    builtin_name_bindings,
    reject_unimportable_imports,
)
from datamodel_code_generator.parser._pipeline import PARSE_CALLER, Runner, parse_caller
from datamodel_code_generator.parser._schema_graph import SCHEMA_GRAPH
from datamodel_code_generator.parser._serialize_as_any import SERIALIZE_AS_ANY_FOR_EVERY_SUBCLASS
from datamodel_code_generator.parser._stdout_repair import _TOP_LEVEL_FUTURE_IMPORT_PATTERN
from datamodel_code_generator.parser._str_like_unions import MERGE_MSGSPEC_STR_LIKE_UNION_MEMBERS
from datamodel_code_generator.parser._tag_plan import (
    TagCapabilities,
    TagPlan,
    declared_variant_tags,
    field_namer,
    tag_capabilities,
    writes_member_values,
)
from datamodel_code_generator.parser._union_constraints import OMIT_UNTAKEN_UNION_CONSTRAINTS
from datamodel_code_generator.parser._union_member_order import ORDER_BOOL_BEFORE_FLOAT_UNION_MEMBERS
from datamodel_code_generator.parser._unique_sets import WRITE_UNIQUE_ITEMS_AS_SETS
from datamodel_code_generator.parser.generation import GenerationStore
from datamodel_code_generator.parser.schema_version import SchemaFeaturesT
from datamodel_code_generator.python_literal import runtime_expression_imports, stable_repr
from datamodel_code_generator.reference import (
    ModelResolver,
    ModelType,
    Reference,
    SchemaLocation,
    _rw_suffix,
    _rw_variant_of,
    location_of,
)
from datamodel_code_generator.reference import split_module_name as split_module_name
from datamodel_code_generator.types import NONE as NONE
from datamodel_code_generator.types import (
    DataType,
    DataTypeManager,
    _copy_data_type,
)
from datamodel_code_generator.types import build_union as build_union
from datamodel_code_generator.types import union_members as union_members
from datamodel_code_generator.util import record_watch_dependency, yaml_number_reading

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Generator, Hashable, Iterable, Iterator, Mapping, Sequence
    from types import ModuleType

    from datamodel_code_generator._format_types import Formatter, PythonVersion
    from datamodel_code_generator._python_type_annotation import PythonTypeExpr
    from datamodel_code_generator._types import ParserConfigDict
    from datamodel_code_generator.config import ParserConfig
    from datamodel_code_generator.format import CodeFormatter
    from datamodel_code_generator.http import _HTTPFetchSession
    from datamodel_code_generator.model._decisions.enum_kind import OpenEnumSetting
    from datamodel_code_generator.model_metadata import GeneratedModelMetadata, ModelFieldMetadata, ModelMetadata
    from datamodel_code_generator.parser._facts import Phase
    from datamodel_code_generator.parser._field_rows import FieldAliasRow, FieldFacts, FieldIdentity, FieldRow
    from datamodel_code_generator.parser._phases import DecisionPass
    from datamodel_code_generator.parser._schema_graph import SchemaGraphBuilder
    from datamodel_code_generator.parser._usage_sides import UsageSides
    from datamodel_code_generator.parser.generation import GraphBuilder


# Preserve the existing parser.base export while sharing one canonical escape table.
escape_characters = _enum_escape_characters
MAX_RECURSION_COUNT = settle.MAX_RECURSION_COUNT
sort_base_classes_for_mro = settle.sort_base_classes_for_mro
sort_data_models = settle.sort_data_models
get_module_directory = structure.get_module_directory
get_most_of_parent = _get_most_of_parent
modules = _modules
plans = _plans
render_prep = _render_prep
override_required_field = _shared.override_required_field
SPECIAL_PATH_FORMAT: str = _shared.SPECIAL_PATH_FORMAT
get_special_path = _shared.get_special_path
PydanticFloors = _state.PydanticFloors
pydantic_floors_recorded = _state.pydantic_floors_recorded
settle_diagnostics_reported_once = _state.settle_diagnostics_reported_once

ParserConfigT = TypeVar("ParserConfigT", bound="ParserConfig")
_ModelT = TypeVar("_ModelT", bound="DataModel | None")


_TOP_LEVEL_RELATIVE_IMPORT_PATTERN: Final = re.compile(r"(?m)^from \.")


_ADDITIONAL_IMPORTS: Final = ImportProducer("additional-imports")
_DEFERRED_ANNOTATIONS: Final = ImportProducer("deferred-annotations")


def _pydantic_core_search(pattern: str, value: str) -> bool:
    """Return whether pydantic-core's default engine finds a pattern in a string, as ``re.search`` finds it.

    The engine runs in time linear in the string: the parse searches the patterns of a schema read under
    ``--untrusted-input`` with it (``PATTERN_SEARCH``).
    """
    return SchemaValidator(core_schema.str_schema(pattern=pattern, strict=True)).isinstance_python(value)


def _get_model_field_constructor(
    field_type: type[DataModelFieldBase],
) -> Callable[..., DataModelFieldBase]:
    """Resolve an exact output field's parser construction capability."""
    if constructor := field_type.__dict__.get("PARSER_CONSTRUCTOR"):
        return cast("Callable[..., DataModelFieldBase]", constructor)
    return field_type


def _get_field_dependency_ordering_model_type(model_type: type[DataModel]) -> type[DataModel] | None:
    """Return the configured model type when its fields require dependency ordering."""
    return model_type if model_type.REQUIRES_FIELD_DEPENDENCY_ORDERING else None


def _dataclass_model() -> ModuleType:
    """Return the dataclass model module, imported on the first read of ``dataclass_model``."""
    from datamodel_code_generator.model import dataclass as dataclass_model  # noqa: PLC0415

    return dataclass_model


def _msgspec_model() -> ModuleType:
    """Return the msgspec model module, imported on the first read of ``msgspec_model``."""
    from datamodel_code_generator.model import msgspec as msgspec_model  # noqa: PLC0415

    return msgspec_model


_LAZY_EXPORTS = {
    "dataclass_model": _dataclass_model,
    "msgspec_model": _msgspec_model,
    "Child": "datamodel_code_generator._internal_utils",
    "T": "datamodel_code_generator._internal_utils",
    "to_hashable": "datamodel_code_generator._internal_utils",
}
__getattr__, __dir__ = _module_hooks(__name__, _LAZY_EXPORTS, missing_message="name")


DroppedConstraintFields: TypeAlias = frozenset[tuple[ModulePath, str]]
DocumentRoles: TypeAlias = tuple[tuple[str, tuple[str, ...]], ...]
"""The OpenAPI object roles that references held each document's root as, by document (``hold_document_root``)."""


@mutable_record(slots=True)
class DroppedConstraints:
    """The dropped-constraint warnings of the parse whose models a generation returns, each with its module."""

    warnings: DroppedConstraintFields = frozenset()


_DROPPED_CONSTRAINTS: ContextVar[DroppedConstraints | None] = ContextVar("dropped_constraints", default=None)


@contextlib.contextmanager
def dropped_constraints_recorded() -> Generator[DroppedConstraints]:
    """Record the dropped-constraint warnings of the generations run inside, for the parse whose models they return.

    A warning counts once per module and message, so same-named fields of different modules count apart, and a parse
    a generation discards, such as a compatibility retry it does not take, adds nothing.
    """
    record = DroppedConstraints()
    with context_values({_DROPPED_CONSTRAINTS: record}):
        yield record


class ModuleContext(NamedTuple):
    """Context for processing a single module during code generation."""

    module: ModulePath
    module_key: ModulePath
    models: list[DataModel]
    is_init: bool
    imports: Imports
    scoped_model_resolver: ModelResolver


class ParseConfig(NamedTuple):
    """Configuration for the parse operation."""

    with_import: bool
    use_deferred_annotations: bool
    code_formatter: CodeFormatter | None
    module_split_mode: ModuleSplitMode | None
    all_exports_scope: AllExportsScope | None
    all_exports_collision_strategy: AllExportsCollisionStrategy | None


class StdoutBindingContext(NamedTuple):
    """Inputs required to validate bindings across concatenated modules."""

    common_imports: Imports
    models_by_name: Mapping[str, list[tuple[ModulePath, DataModel]]]
    treat_dot_as_module: bool | None


def _source_path_from_reference_path(reference_path: str) -> list[str] | None:
    if (fragment := _fragment_part(reference_path)) is None:
        return None
    return list(tokens) if (tokens := fragment_tokens(fragment)) is not None else None


def _metadata_location(location: str, input_document: str | None) -> str:
    """Name a schema location as the model metadata does: the document of the one input file is ``#``.

    ``input_document`` is the name of that document, None when the input is not one file; other documents keep
    their names.
    """
    if input_document is not None and location.startswith(f"{input_document}#"):
        return location.removeprefix(input_document)
    return location


@record
class ParserRunContext:
    """Immutable parser settings scoped to one facade-managed run."""

    diagnostic_source_path: Path | None = None
    prefetched_source: tuple[Path, bytes] | None = None
    formatter_cwd: Path | None = None
    preserve_circular_root_models: bool = False
    suppress_parse_warnings: bool = False
    untyped_nullable_maps: bool = False
    yielding_names: tuple[tuple[str, tuple[str, str | None]], ...] = ()
    document_roles: DocumentRoles = ()
    read_yaml_numbers_where_strings_required: bool = False
    """Whether the YAML 1.1-only numbers read as text where a string is required: in a run they refused as numbers."""
    model_name_keys: ModelNameKeys | None = None
    records_model_names: bool = False
    final_name_keys: tuple[tuple[str, tuple[str, ...]], ...] = ()
    import_cycle_seeds: ImportCycleSeeds = NO_IMPORT_CYCLE_SEEDS
    planned_names: tuple[tuple[str, tuple[str, str | None]], ...] = ()
    """The name and duplicate name of every reference that a naming plan gave in an earlier parse, by path."""
    """What an earlier attempt of the run found to fail as the output is imported, which this one lays out otherwise."""
    header_may_bind_annotated: bool = False
    """Whether the custom file header, which every module writes, may bind a name only the written types hold."""


_DEFAULT_PARSER_RUN_CONTEXT = ParserRunContext()
_RESOLVER_NAMING_METHODS: Final = (
    "add",
    "add_ref",
    "get_class_name",
    "_get_unique_name",
    "default_class_name_generator",
)
"""The methods of ``ModelResolver`` that name models, which a resolver class outside the package may override."""


def _naming_rules_of(
    naming_strategy: NamingStrategy | None, resolver_class: type[ModelResolver], *, allof_union_members: bool
) -> NamingRules:
    """Return the naming rules the options turn on, for the models a resolver of ``resolver_class`` names.

    They are ``--naming-strategy`` and ``--name-allof-union-members-after-branches`` (``allof_union_members``). A
    resolver class outside the package that overrides how ``ModelResolver`` names models keeps the names it gives:
    the rules stay off, with a warning that names the options.
    """
    rules = NamingRules(
        definitions_first=naming_strategy is NamingStrategy.DefinitionsFirst,
        enclosing_model=naming_strategy is NamingStrategy.EnclosingModel,
        allof_union_members=allof_union_members,
    )
    if rules.legacy or not (
        overridden := [
            name
            for name in _RESOLVER_NAMING_METHODS
            if (owner := next(cls for cls in resolver_class.__mro__ if name in vars(cls))) is not ModelResolver
            and not owner.__module__.startswith("datamodel_code_generator.")
        ]
    ):
        return rules
    options = [
        *((f"--naming-strategy {cast('NamingStrategy', naming_strategy).value}",) if rules.strategy else ()),
        *(("--name-allof-union-members-after-branches",) if allof_union_members else ()),
    ]
    warn(
        f"{', '.join(options)}: {resolver_class.__qualname__} overrides {', '.join(overridden)} of ModelResolver, so "
        "the models keep the names it gives",
        UserWarning,
        stacklevel=2,
    )
    return NamingRules()


def dump_templates(templates: list[DataModel]) -> str:
    """Join model templates into a single code string."""
    return _joined_models(str(m) for m in templates)


def _hint_data_types(model: DataModel) -> Iterator[tuple[DataModelFieldBase, DataType]]:
    """Yield each field the class body of a model writes with the type its hint writes (``_hint_data_type``)."""
    for field in _class_body_fields(model):
        yield field, field._hint_data_type()  # noqa: SLF001


def _joined_models(texts: Iterable[str]) -> str:
    return "\n\n\n".join(texts)


def _forward_root_model_aliases(models: Sequence[DataModel], positions: _ModelPositions) -> set[ModelKey]:
    """Return the keys of the RootModel aliases of a module whose value names a model at their own or a later position.

    The module writes such a name quoted, and Pydantic resolves it only when the alias is rebuilt: the alias is no
    class, so no class of the module rebuilds it, and every use of it fails as not fully defined until then.
    ``positions`` indexes ``models``.
    """
    return {
        model_key_of(model.reference)
        for index, model in enumerate(models)
        if model.is_alias
        and model.REQUIRES_FIELD_DEPENDENCY_ORDERING
        and any(
            positions.names_at_or_after(reference, index, view="model-key")
            for field in model.fields
            for data_type in field.data_type.all_data_types
            if (reference := data_type.reference) is not None
        )
    }


def _incomplete_at_module_end(models: Sequence[DataModel], positions: _ModelPositions) -> set[ModelKey]:
    """Return the keys of the classes of a module that stay incomplete after the module ran, without a rebuild call.

    A class reads, as Pydantic builds it, the names of its field types and bases, and through them the models they
    name. It stays incomplete when those names reach a model at a later position, which the module binds only after
    the class, or the class itself through the value of a ``type`` statement, which Pydantic evaluates from the
    module's globals before the class name is bound, or by its alias (``DataModel.class_alias``). An earlier class the
    walk meets is complete or in the result already: a complete one reaches no model after it, so the walk does not
    enter it. ``positions`` indexes ``models``.
    """
    models_by_key = positions.keyed.models
    incomplete: set[ModelKey] = set()
    for index, model in enumerate(models):
        if model.is_alias:
            continue
        pending = [(reference, False) for reference in _class_body_references(model)]
        entered: set[tuple[ModelKey, bool]] = set()
        while pending:
            reference, through_type_statement = pending.pop()
            if (position := positions.rank(reference, view="model-key")) > index or (
                position == index and (through_type_statement or model.class_alias is not None)
            ):
                incomplete.add(model_key_of(model.reference))
                break
            if (
                position < 0
                or position == index
                or (marker := (model_key_of(reference), through_type_statement)) in entered
            ):
                continue
            entered.add(marker)
            if not (target := models_by_key[marker[0]]).is_alias and marker[0] not in incomplete:
                continue
            is_type_statement = isinstance(target, TypeStatement)
            pending.extend((name, is_type_statement) for name in _class_body_references(target))
    return incomplete


def _class_body_references(model: DataModel) -> Iterator[Reference]:
    """Yield the references of the field types and the bases of ``model``, which its class body names."""
    for data_type in model.all_data_types:
        if (reference := data_type.reference) is not None:
            yield reference


ReferenceMapSet = dict[str, set[str]]
_NO_RECURSION: Final = RecursionFacts(require_update=frozenset(), circular_roots=frozenset())


def title_to_class_name(title: str) -> str:
    """Convert a schema title to a valid Python class name."""
    return pascal_words(title, title=str.title)


class Result(BaseModel):
    """Generated code result with optional source file reference."""

    model_config = ConfigDict(defer_build=True)

    body: str
    future_imports: str = ""
    source: Optional[Path] = None


class Source(BaseModel):
    """Schema source file with path and content."""

    model_config = ConfigDict(defer_build=True)

    path: Path
    text: str = ""
    raw_data: Any | None = None

    @classmethod
    def from_path(
        cls,
        path: Path,
        base_path: Path,
        encoding: str,
        *,
        data: bytes | None = None,
    ) -> Source:
        """Create a Source from a file path relative to base_path."""
        record_watch_dependency(path)
        return cls(
            path=path.relative_to(base_path),
            text=_input_text(path, encoding, data),
        )

    @classmethod
    def from_cached_path(
        cls, path: Path, base_path: Path, encoding: str, *, keep_text: bool = False, data: bytes | None = None
    ) -> Source:
        """Create a Source from a cached parsed file path relative to base_path."""
        data, raw_data = _read_parser_source_data_from_path(path, encoding, data=data)
        return cls(
            path=path.relative_to(base_path),
            text=data.decode(encoding) if keep_text else "",
            raw_data=raw_data,
        )

    @classmethod
    def from_dict(cls, data: dict[str, YamlValue]) -> Source:
        """Create a Source from a dict."""
        return cls(path=Path(), raw_data=data)


@final
@record
class _ModelShapeSource:
    """What the dedup and reuse keys of ``parser/_model_shapes.py`` read off the live models.

    A model writes what its rendering decides before it renders for a key (``DataModel._prepare_dedup_key``), so the
    rendering writes nothing.
    """

    target_python_version: PythonVersion
    naming_plan: NamingPlan
    unique_items: bool = False
    """Under --use-unique-items-as-set-by-value, the keys hold the positions of the arrays whose schemas declare
    ``uniqueItems`` (``unique_items_positions``), as the decision on the final types writes sets there; without it
    (row ``legacy-dedup-keys-without-unique-items``) they hold the rendering alone, in which such an array is the list
    it still is, as 0.89.0 compared them."""
    numbered_variant_name: Callable[[Reference], str] | None = None
    """Under --dedupe-numbered-request-response-variants, the name a read or write variant of a numbered model was
    numbered from (``Parser._numbered_rw_variant_name``)."""

    def own_class_name(self, model: DataModel) -> str | None:
        """Return the class name the model shares with its duplicates, or None for the name it renders under.

        It is the name the model was numbered from (``NamingPlan.base_of``), for a read or write variant of a numbered
        model under ``numbered_variant_name`` the one it gives (``Page1Request`` shares ``PageRequest``).
        """
        if self.numbered_variant_name is not None and (name := self.numbered_variant_name(model.reference)):
            return name
        return self.naming_plan.base_of(model)

    def render(self, model: DataModel, class_name: str | None) -> tuple[str, Hashable, tuple[Hashable, ...]]:
        """Return the model rendered under a class name, its imports and its values as written, uncached."""
        rendered, imports, *written = model._fresh_dedup_key(class_name)  # noqa: SLF001
        return rendered, imports, (*written, *self._key_facts(model))

    def dedup_key(self, model: DataModel, slot: KeySlot) -> tuple[Any, ...]:
        """Return the dedup key the memo keeps for the model in a slot, rendering and keeping it for an empty slot."""
        class_name, use_default = slot
        return (*model.get_dedup_key(class_name, use_default=use_default), *self._key_facts(model))

    def _key_facts(self, model: DataModel) -> tuple[Hashable, ...]:
        """Return what the keys add to the rendering: the mark of an item-count alias and the uniqueItems positions.

        The type alias of an item-count site (``ITEM_COUNTS_SITE_KEY``), an array that was inline up to 0.89.0, is
        compared only with other such aliases, so deduplication and reuse group the models those releases wrote as
        they did: none of them becomes a duplicate of such an alias, which a root model naming it would then reach.
        The uniqueItems positions of the fields are added where they hold any (``unique_items``); without it, none are
        (row ``legacy-dedup-keys-without-unique-items``).
        """
        site = (("item-counts-site",),) if is_item_counts_site(model.reference) else ()
        return (*site, ("unique-items", unique_items_positions(model))) if self.unique_items else site

    def forget_dedup_keys(self, model: DataModel) -> None:  # noqa: PLR6301
        """Drop the dedup keys the parse's memo keeps for the model."""
        forget_model_memos(model, MemoTable.DEDUP_KEYS)

    def mask_pattern(self, text: str) -> re.Pattern[str]:
        """Return the pattern that finds string literals, field declarations and names as the target names them."""
        return _string_or_identifier_pattern(text, self.target_python_version)

    def references(self, model: DataModel) -> list[Reference]:  # noqa: PLR6301
        """Return the references of the model's data types in render order."""
        return [reference for data_type in model.all_data_types if (reference := data_type.reference)]

    def rule_references(self, model: DataModel) -> list[Reference]:  # noqa: PLR6301
        """Return the references of the types that the model's schema validator rules name, in order."""
        return [reference for data_type in _parsed_rule_data_types(model) if (reference := data_type.reference)]

    def model_of(self, reference: Reference) -> DataModel | None:  # noqa: PLR6301
        """Return the model a reference names, or None when it names no model."""
        return _model_of_reference(reference)

    def identity(self, reference: Reference) -> ModelKey:  # noqa: PLR6301
        """Return what tells apart the models that references name: the model key."""
        return model_key_of(reference)


def _resolve_module_file(module_: ModulePath, results: dict[ModulePath, Result]) -> tuple[ModulePath, bool]:
    """Return the file of a module and whether it is a package ``__init__.py``, adding its missing parent packages.

    A top-level module adds the root ``__init__.py``; a nested one, the ``__init__.py`` of each package above it.
    """
    if not module_:
        return ("__init__.py",), False
    for i in range(len(module_) > 1, len(module_)):
        if (parent := (*module_[:i], "__init__.py")) not in results:
            results[parent] = Result(body="")
    if (*module_, "__init__.py") in results:
        return (*module_, "__init__.py"), True
    return written_names((*module_[:-1], f"{module_[-1]}.py")), False


def _format_body_safe(body: str, code_formatter: CodeFormatter, *, generated_code: bool = False) -> str:
    try:
        return code_formatter._format_generated_code(body) if generated_code else code_formatter.format_code(body)  # noqa: SLF001
    except Exception as exc:  # noqa: BLE001
        warn(
            f"Failed to format code: {stable_repr(exc)}. Emitting unformatted output.",
            stacklevel=1,
        )
        return body


class Parser(ABC, Generic[ParserConfigT, SchemaFeaturesT]):
    """Abstract base class for schema parsers.

    Provides the parsing algorithm and code generation. Subclasses implement
    parse_raw() to handle specific schema formats.

    Type Parameters:
        ParserConfigT: The configuration type for this parser.
        SchemaFeaturesT: The schema features type (JsonSchemaFeatures or subclass).
    """

    @property
    @abstractmethod
    def schema_features(self) -> SchemaFeaturesT:
        """Get schema features based on detected version.

        Returns:
            Schema features instance with version-specific flags.
        """

    _generation_store_factory = staticmethod(GenerationStore.create_with_results)
    _model_resolver_factory = staticmethod(ModelResolver)
    _copy_model_field = staticmethod(partial(_copy_data_model_field))
    _copy_model_type = staticmethod(partial(_copy_data_type))

    _config_class_name: ClassVar[str] = "ParserConfig"
    _cache_local_sources_during_parse: ClassVar[bool] = False
    _cache_parsed_sources_from_path: ClassVar[bool] = False
    _collapses_list_item_root_models: ClassVar[bool] = True
    _DECISION_PASSES: ClassVar[tuple[DecisionPass, ...]] = (
        OMIT_HELD_NULL,
        SERIALIZE_AS_ANY_FOR_EVERY_SUBCLASS,
        MERGE_MSGSPEC_STR_LIKE_UNION_MEMBERS,
        OMIT_UNTAKEN_UNION_CONSTRAINTS,
        WRITE_UNIQUE_ITEMS_AS_SETS,
        ORDER_BOOL_BEFORE_FLOAT_UNION_MEMBERS,
        OMIT_INCOMPLETE_MODEL_DEFAULTS,
    )
    """The decisions of the decision phase, in registration order; ``parser/_phases.py`` says how they run."""
    _http_fetch_session: _HTTPFetchSession | None = None
    _dropped_constraint_fields: DroppedConstraintFields = frozenset()
    _schema_graph: SchemaGraphBuilder | None = None

    @property
    def _graph_builder(self) -> GraphBuilder:
        """The capability through which the passes change the graph of the generation store."""
        return self.generation_store.builder()

    def _copy_inherited_field(
        self, field: DataModelFieldBase, inherited_field: DataModelFieldBase, **options: Any
    ) -> DataModelFieldBase | None:
        """Resolve a deferred inherited field without copying its reference graph, writing through the builder."""
        return _copy_resolved_inherited_field(self._graph_builder, field, inherited_field, **options)

    @property
    def _tag_capabilities(self) -> TagCapabilities:
        """The rows of the output's model and field classes that the tag passes read."""
        return tag_capabilities(self.data_model_type, self.data_model_field_type)

    @property
    def run_context(self) -> ParserRunContext:
        """Return the immutable settings for the current facade-managed run."""
        return self._run_context or _DEFAULT_PARSER_RUN_CONTEXT

    def configure_run_context(
        self,
        *,
        diagnostic_source_path: Path | None = None,
        prefetched_source: tuple[Path, bytes] | None = None,
        formatter_cwd: Path | None = None,
        preserve_circular_root_models: bool = False,
        suppress_parse_warnings: bool = False,
        untyped_nullable_maps: bool = False,
        yielding_names: tuple[tuple[str, tuple[str, str | None]], ...] = (),
        document_roles: DocumentRoles = (),
        read_yaml_numbers_where_strings_required: bool = False,
        model_name_keys: ModelNameKeys | None = None,
        records_model_names: bool = False,
        final_name_keys: tuple[tuple[str, tuple[str, ...]], ...] = (),
        import_cycle_seeds: ImportCycleSeeds | None = None,
        planned_names: tuple[tuple[str, tuple[str, str | None]], ...] = (),
        header_may_bind_annotated: bool = False,
    ) -> None:
        """Configure parser run state without exposing implementation attributes.

        ``model_name_keys`` is the translated ``--model-name-map`` the run applies; ``records_model_names`` records
        what the run names (``ModelResolver.model_name_record``) for that translation. ``final_name_keys`` are the
        output names keys name of the models renamed after L2, by the path of the model (``translate_final_name_keys``):
        the lookups of the model at a path read them after its own names, and the template data of each name joins
        that of the path, before the entry of the model's name. ``planned_names`` are the names every reference ended
        with in a parse whose naming plan renamed a model that such keys name, which the references take when created.
        """
        context = ParserRunContext(
            diagnostic_source_path=diagnostic_source_path,
            prefetched_source=prefetched_source,
            formatter_cwd=formatter_cwd,
            preserve_circular_root_models=preserve_circular_root_models,
            suppress_parse_warnings=suppress_parse_warnings,
            untyped_nullable_maps=untyped_nullable_maps,
            yielding_names=yielding_names,
            document_roles=document_roles,
            read_yaml_numbers_where_strings_required=read_yaml_numbers_where_strings_required,
            model_name_keys=model_name_keys,
            records_model_names=records_model_names,
            final_name_keys=final_name_keys,
            import_cycle_seeds=import_cycle_seeds or NO_IMPORT_CYCLE_SEEDS,
            planned_names=planned_names,
            header_may_bind_annotated=header_may_bind_annotated,
        )
        self._run_context = None if context == _DEFAULT_PARSER_RUN_CONTEXT else context
        self.model_resolver.assigned_yielding_names = dict(yielding_names)
        self.model_resolver._assigned_names = dict(planned_names)  # noqa: SLF001
        if final_name_keys:
            self.model_resolver.final_name_keys = dict(final_name_keys)
            for path, names in final_name_keys:
                for name in names:
                    if (entry := self.extra_template_data.get(name)) is not None:
                        self.extra_template_data[path].update(entry)
        if model_name_keys is not None:
            self.model_resolver.apply_model_name_keys(model_name_keys)
        if records_model_names:
            self.model_resolver.record_model_names()
        if document_roles:
            self._seed_document_roles(document_roles)

    @property
    def document_roles_to_seed(self) -> DocumentRoles:
        """Return the roles of documents a new attempt of a failed run starts from: none for a parser without roles."""
        return ()

    def _seed_document_roles(self, document_roles: DocumentRoles) -> None:
        """Start the roles of documents from those an earlier attempt recorded, where the parser reads roles."""

    @property
    def _field_option_kwargs(self) -> dict[str, Any]:
        """The configured field options; a field ``_build_field`` builds takes each unless its row leaves it out."""
        return {
            "strip_default_none": self.strip_default_none,
            "order_constructor_fields_by_written_defaults": self.order_constructor_fields_by_written_defaults,
            "use_field_description": self.use_field_description,
            "use_field_description_example": self.use_field_description_example,
            "use_inline_field_description": self.use_inline_field_description,
            "use_annotated": self.use_annotated,
            "use_serialize_as_any": self.use_serialize_as_any,
            "use_default_kwarg": self.use_default_kwarg,
            "use_frozen_field": self.use_frozen_field,
            "use_serialization_alias": self.use_serialization_alias,
            "use_default_factory_for_optional_nested_models": self.use_default_factory_for_optional_nested_models,
        }

    @cached_property
    def _field_policy(self) -> Mapping[FieldRow, partial[DataModelFieldBase]]:
        """The constructor of each row with the configured options it takes, read once, at the run's first field."""
        options = self._field_option_kwargs
        policy: dict[FieldRow, partial[DataModelFieldBase]] = {}
        for row in FIELD_OPTIONS_LEFT_OUT:
            left_out = field_options_left_out(row, every_field=self.apply_field_options_to_every_field)
            policy[row] = partial(
                _get_model_field_constructor(self.data_model_field_type)
                if row in FIELD_ROWS_BUILT_WITHOUT_VALIDATION
                else self.data_model_field_type,
                **{key: value for key, value in options.items() if key not in left_out},
            )
        return policy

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
        """Build a field of a model the parser writes, with the configured options its ``row`` takes.

        The field gets exactly the ``facts`` given, which also override the options they name. A given ``alias`` splits
        into the alias and the validation aliases, beside the ``--serialization-aliases`` entry of the class ``scope``
        for a field with a ``name`` and the ``source_name`` it is read from. A default that holds runtime expressions,
        as a converted Avro or XML Schema default does, records the imports they name.
        """
        aliases: dict[str, Any] = {}
        if "alias" in facts:
            aliases["alias"], validation_aliases, aliases["serialization_alias"] = self._field_aliases(
                facts.pop("alias"), name=facts.get("name"), source_name=source_name, scope=scope
            )
            if row not in FIELD_ROWS_WITHOUT_VALIDATION_ALIASES:
                aliases["validation_aliases"] = validation_aliases
        field = self._field_policy[row](
            data_type=data_type, **{**aliases, **facts}, **self._data_model_field_common_kwargs_cache
        )
        if (
            (default := field.default) is not None
            and default is not _UNDEFINED
            and (imports := runtime_expression_imports(default))
        ):
            self._graph_builder.set_field_runtime_default(field, field.default, imports)
        return field

    def _field_aliases(
        self,
        alias: str | list[str] | None,
        *,
        name: str | None,
        source_name: str | None,
        scope: ClassScope | None,
    ) -> tuple[str | None, list[str] | None, str | None]:
        """Return the alias, validation aliases and serialization alias of a field ``name`` read from ``source_name``.

        ``alias`` (the output alias or the list of validation aliases) splits into the first two; the third is the
        ``--serialization-aliases`` entry of the class ``scope``, looked up only for a field with both names.
        """
        single_alias, validation_aliases = self._split_field_alias(alias)
        return (
            single_alias,
            validation_aliases,
            self.get_serialization_alias(
                source_name,
                name,
                None if scope is None else scope.name,
                output_names=() if scope is None else scope.output_names,
            )
            if source_name is not None and name is not None
            else None,
        )

    def _take_field_aliases(
        self,
        field: DataModelFieldBase,
        name: str,
        alias: str | list[str] | None,
        *,
        source_name: str,
        scope: ClassScope,
        row: FieldAliasRow,
        inherits: bool | None = None,
    ) -> None:
        """Give a field built earlier the name ``name`` and the aliases ``_field_aliases`` derives, by ``row``.

        ``inherits`` tells whether its class has a generated base class (the model that holds the field says so when
        it is not given).
        """
        single_alias, validation_aliases, serialization_alias = self._field_aliases(
            alias, name=name, source_name=source_name, scope=scope
        )
        identity: FieldIdentity = {"name": name, "alias": single_alias}
        if row == "required-copy":
            identity["original_name"] = source_name
            identity["use_serialization_alias"] = self.use_serialization_alias
        if row != "rename":
            identity["validation_aliases"] = validation_aliases
        if row != "final-class" or (
            self.serialization_aliases
            and (
                field.serialization_alias is None
                or not self.serialization_aliases.keys().isdisjoint(
                    class_field_key(class_name, field_name)
                    for class_name in scope.keys
                    for field_name in (source_name, name)
                )
            )
            and serialization_alias is not None
        ):
            identity["serialization_alias"] = serialization_alias
        self._graph_builder.set_field_identity(field, identity, inherits=inherits)

    @classmethod
    def _get_config_class(cls) -> type[ParserConfig]:
        """Return the config class for this parser.

        Uses _config_class_name class variable to dynamically import the config class.
        Subclasses should set _config_class_name to their config class name.
        """
        module = importlib.import_module("datamodel_code_generator.config")
        return getattr(module, cls._config_class_name)

    @classmethod
    def _create_default_config(cls, options: ParserConfigDict) -> ParserConfigT:
        """Create a default config from options.

        Uses _get_config_class() to determine which config class to instantiate.
        """
        from datamodel_code_generator.config import _rebuild_config_model  # noqa: PLC0415

        config_class = cls._get_config_class()

        _rebuild_config_model(
            config_class,
            {
                "StrictTypes": StrictTypes,
                "DataModel": DataModel,
                "DataModelFieldBase": DataModelFieldBase,
                "DataTypeManager": DataTypeManager,
            },
        )
        return config_class.model_validate(options)  # ty: ignore[invalid-explicit-return]

    def _create_data_model(self, model_type: type[DataModel] | None = None, **kwargs: Any) -> DataModel:
        """Create data model instance with dataclass_arguments support for DataClass."""
        if self.config.aliases and (fields := kwargs.get("fields")):
            self.model_resolver.prepare_explicit_field_aliases(fields, kwargs["reference"], self.field_name_model_type)
        if "decorators" not in kwargs and self.class_decorators:
            kwargs["decorators"] = list(self.class_decorators)
        data_model_class = model_type or self.data_model_type
        data_model_class.prepare_constructor_arguments(
            kwargs,
            dataclass_arguments=self.dataclass_arguments,
            frozen=self.frozen_dataclasses,
            keyword_only=self.keyword_only,
        )
        return self._new_model(data_model_class, **kwargs)

    def _new_model(self, factory: Callable[..., _ModelT], /, **kwargs: Any) -> _ModelT:
        """Build a model with ``factory``, a model class or a model factory, for the run's target Python.

        Every model the parser builds is built here; a model built from another one takes over that model's target.
        """
        return _build_for_target(self.target_python_version, factory, **kwargs)

    def _model_resolver_class(self, config: ParserConfigT) -> Callable[..., ModelResolver]:
        """Return the model resolver of the parser, which keys pointers canonically under --read-escaped-ref-pointers.

        Without the option, row ``legacy-ref-spelling-keys``, a reference is keyed by its spelling. A parser class whose
        own resolver keys pointers already (the ``api`` scope) keeps its keys, and with the option matches a
        ``--model-name-map`` path key in any spelling too (``_api_reference.ESCAPED_POINTER_RESOLVERS``).
        """
        if not config.read_escaped_ref_pointers:
            return self._model_resolver_factory
        from datamodel_code_generator.parser._api_reference import ESCAPED_POINTER_RESOLVERS  # noqa: PLC0415

        return ESCAPED_POINTER_RESOLVERS.get(self._model_resolver_factory, self._model_resolver_factory)

    def __init__(  # noqa: PLR0915
        self,
        source: str | Path | list[Path] | ParseResult | dict[str, YamlValue],
        *,
        config: ParserConfigT | None = None,
        **options: Unpack[ParserConfigDict],
    ) -> None:
        """Initialize the Parser with configuration options.

        Args:
            source: The schema source to parse.
            config: Optional ParserConfig object with all configuration options.
            **options: Individual configuration options (alternative to config).

        Raises:
            ValueError: If both config and **options are provided.
        """
        if config is not None and options:
            msg = "Cannot specify both 'config' and keyword arguments. Use one or the other."
            raise ValueError(msg)

        if config is None:
            config = self._create_default_config(options)

        self.config = config
        self._source_context = getattr(config, "_source_context", None) or ParserSourceContext.of(
            config, getattr(config, "remote_lock", None)
        )
        self._has_bound_python_types = False
        self._has_runtime_expressions = False
        self._constrained_decimal_alias_model_ids: set[int] = set()
        self._hidden_named_types: dict[tuple[ModelKey, str | None], bool] = {}
        self._hiding_field_names: dict[tuple[ModelKey, str | None], str] = {}
        self._tag_plan = TagPlan()
        """What the tag passes of the parse recorded: the union tags reuse compares, then the run's tag ledger."""
        self._prepared_modules: list[_PreparedModule] = []
        """The output modules ``_process_single_module`` processed, in module order, for their render preparation."""
        self._base_stand_ins: dict[int, Reference | None] = {}
        """The reference of each base that a model-level type override replaced, by the base's id: its model stands
        in for the replacing class in constructor ordering."""
        self._generic_base_model: DataModel | None = None
        """The empty base model ``--use-generic-base-class`` generated, which constructor ordering reads as no base."""
        self._removed_reuse_users: dict[int, tuple[DataType, list[str]]] = {}
        self._replaced_root_models: dict[int, tuple[DataModel, DataModel]] = {}
        """Each root model that collapse replaced by its inner model, by id: the root model and its inner model."""
        self._kept_parent_roots: dict[int, _KeptParentRoot] = {}
        """Each root model that the ``parent`` strategy named its inner model after and kept for its later holders,
        by id, until ``settle_kept_parent_roots`` decides it once every module is processed."""
        self._unique_set_defaults: dict[int, tuple[DataModelFieldBase, Any]] = {}
        """The list default of each field whose default --use-unique-items-as-set wrote as a set, with the field, by
        the field's id, which the field takes back where its sets turn back into lists after collapse."""
        self._emitting_module_names: dict[int, str] = {}
        self._emitting_module_lists: list[tuple[str, list[DataModel]]] = []
        self._collapsed_reuse_unions: dict[int, list[tuple[DataModelFieldBase, DataModel, DataModelFieldBase]]] = {}
        self._merged_duplicates: dict[int, list[DataModel]] = {}
        """The duplicates deduplication and reuse merged into each model, by the id of that model."""
        self._collapsed_reuse_users: dict[int, tuple[DataType, Reference]] = {}
        self._self_named_root_models: list[DataModel] = []
        """The root models whose root names the model itself, which the deduplication of root models dropped while
        their users still name them, for ``reject_alias_cycles_without_schema``."""
        self._folded_ref_chains: dict[str, tuple[tuple[str, str], ...]] = {}
        """The definitions parsed as their ``$ref`` alone whose users a model that named them took, so that its root
        names itself, by the path of that model: the name and path of each, from the one it named."""
        self._recursion_facts: RecursionFacts = _NO_RECURSION
        self._usage_sides: UsageSides = {}
        """The sides of the operations of the input that reach each schema, final before the first schema is parsed
        (``OpenAPIParser.parse_raw`` under ``--open-enums responses``); empty, no side known, elsewhere."""
        self._quotes_hidden_types = False

        self.keyword_only = config.keyword_only
        self.target_pydantic_version = config.target_pydantic_version
        self.frozen_dataclasses = config.frozen_dataclasses
        self.data_type_manager: DataTypeManager = config.data_type_manager_type(
            python_version=config.target_python_version,
            use_standard_collections=config.use_standard_collections,
            use_generic_container_types=config.use_generic_container_types,
            use_non_positive_negative_number_constrained_types=config.use_non_positive_negative_number_constrained_types,
            use_decimal_for_multiple_of=config.use_decimal_for_multiple_of,
            strict_types=config.strict_types,
            use_union_operator=config.use_union_operator,
            use_pendulum=config.use_pendulum,
            use_standard_primitive_types=config.use_standard_primitive_types,
            use_object_type=config.use_object_type,
            target_datetime_class=config.target_datetime_class,
            target_date_class=config.target_date_class,
            treat_dot_as_module=config.treat_dot_as_module or False,
            use_serialize_as_any=config.use_serialize_as_any,
        )
        self.data_type_manager.use_untyped_value_type(config.untyped_value_type)
        self.data_type_manager.use_target_pydantic_version(config.target_pydantic_version)
        self.data_type_manager.use_str_for_formats_msgspec_cannot_decode(
            enabled=config.use_str_for_formats_msgspec_cannot_decode
        )
        self.data_type_manager.omit_redundant_constraints = config.omit_redundant_constraints
        self.data_type_manager.read_length_keywords_by_type = config.read_length_keywords_by_type
        self.data_type_manager.read_msgspec_union_bounds_exactly = config.read_msgspec_union_bounds_exactly
        self.data_type_manager.keep_string_keywords_beside_formats = config.keep_string_keywords_beside_formats
        self.data_type_manager.use_decimal_in_field_forms = config.use_decimal_in_field_forms
        self.data_type_manager.use_encoded_str_for_constrained_base64 = config.use_encoded_str_for_constrained_base64
        self.data_type_manager.use_strict_str_for_base64 = config.use_strict_str_for_base64
        self.data_type_manager.use_msgspec_meta_for_map_keys = config.use_msgspec_meta_for_map_keys
        self.data_model_type: type[DataModel] = config.data_model_type
        self.data_model_root_type: type[DataModel] = config.data_model_root_type
        self.pydantic_v2_root_model_type: type[DataModel] | None = _get_field_dependency_ordering_model_type(
            self.data_model_root_type
        )
        self.data_model_field_type: type[DataModelFieldBase] = config.data_model_field_type
        self._configured_generation_types_are_builtin = all(
            _model_package_class(generation_type)
            for generation_type in (
                self.data_model_type,
                self.data_model_root_type,
                self.data_model_field_type,
                type(self.data_type_manager),
            )
        ) and all(
            (generation_type := getattr(config, attribute, None)) is None or _model_package_class(generation_type)
            for attribute in ("data_model_scalar_type", "data_model_union_type")
        )
        self._uses_standard_generation_templates = False

        self._import_ledger = ModuleImportLedger()
        self.imports: Imports = Imports(config.use_exact_imports)
        self.use_exact_imports: bool = config.use_exact_imports
        self.use_type_checking_imports: bool | None = config.use_type_checking_imports
        if (
            message := _schema_validator_base_class_name_error(
                config.schema_validator_base_class_name, config.target_python_version
            )
        ) is not None:
            raise Error(message)
        self._append_additional_imports(config.additional_imports, config.target_python_version)
        _check_config_named_paths(config, config.target_python_version)
        self.class_decorators: list[str] = config.class_decorators or []

        self.base_class: str | None = config.base_class
        self.base_class_map: dict[str, str | list[str]] | None = config.base_class_map
        self.target_python_version: PythonVersion = config.target_python_version
        self.builtin_names: frozenset[str] = target_builtin_names(self.target_python_version.version_key)
        self.generation_store, self.results = self._generation_store_factory()
        self._merged_copies: set[DataModel] = set()
        self.model_metadata: ModelMetadata | None = None
        self.model_metadata_identities: tuple[str, ...] = ()
        self.generated_class_names: tuple[tuple[str, str], ...] = ()
        self.invalid_dotted_stdout_repair_modules: tuple[ModulePath, ...] = ()
        self.generated_model_inventory: tuple[str, ...] | None = None
        self.source_data_fingerprint: bytes | None = None
        self.stdout_result_usable: bool = True
        self.dump_resolve_reference_action: Callable[[Iterable[str]], str] | None = config.dump_resolve_reference_action
        self.validation: bool = config.validation
        self.field_constraints: bool = config.field_constraints
        self.snake_case_field: bool = config.snake_case_field
        self.strip_default_none: bool = config.strip_default_none
        self.serialization_aliases: Mapping[str, str] = config.serialization_aliases or {}
        self.apply_default_values_for_required_fields: bool = config.apply_default_values_for_required_fields
        self.force_optional_for_required_fields: bool = config.force_optional_for_required_fields
        self.use_schema_description: bool = config.use_schema_description
        self.use_field_description: bool = config.use_field_description
        self.use_field_description_example: bool = config.use_field_description_example
        self.use_inline_field_description: bool = config.use_inline_field_description
        self.use_single_line_docstring: bool = config.use_single_line_docstring
        self.use_default_kwarg: bool = config.use_default_kwarg
        self.apply_field_options_to_every_field: bool = config.apply_field_options_to_every_field
        self.apply_default_values_to_true_properties: bool = config.apply_default_values_to_true_properties
        self.use_missing_sentinel: bool = config.use_missing_sentinel
        self.deserialize_default_value_types: frozenset[DefaultValueType] = frozenset(config.deserialize_default_values)
        self._decimal_default_warning_count = 0
        self._object_rules: list[tuple[Reference, list[tuple[SchemaLocation | None, dict[str, int]]]]] = []
        self._decimal_default_warning_examples: list[str] | None = None
        self.checks_literal_values = config.filter_literal_values or config.omit_redundant_constraints
        self.intersects_allof_keywords = config.intersect_allof_keywords
        self.intersects_combined_schema_keywords = config.intersect_combined_schema_keywords
        self._data_model_field_common_kwargs_cache: dict[str, Any] = {
            "use_missing_sentinel": self.use_missing_sentinel,
            "target_python_version": self.target_python_version,
        }
        self.reuse_model: bool = config.reuse_model
        self._reuse_groups = ReuseGroups()
        self._naming_plan = NamingPlan()
        self._naming_frames: NamingFrames | None = None
        """The naming frames and claims L1 records (``_start_naming_frames``), else None."""
        self._const_narrowed_references: list[tuple[Reference, _ConstNarrowing]] = []
        self._const_narrowed_values: dict[int, tuple[DataType, _ConstNarrowing]] = {}
        self._enum_admits_other_values: list[tuple[DataModelFieldBase, _ConstNarrowing]] = []
        self.typed_nullable_maps = False
        self.yielding_names_to_assign: tuple[tuple[str, tuple[str, str | None]], ...] = ()
        self.planned_names_to_assign: tuple[tuple[str, tuple[str, str | None]], ...] = ()
        self.final_name_keys_to_assign: tuple[tuple[str, tuple[str, ...]], ...] = ()
        self.import_cycle_seeds_to_apply: ImportCycleSeeds | None = None
        self.fails_to_import = False
        self.hidden_class_refusal: str | None = None
        self._hidden_submodule_renames: tuple[tuple[ModulePath, str], ...] = ()
        self._renamed_module_inputs: dict[Path, Path] = {}
        self._written_imports: list[tuple[ModulePath, Imports]] = []
        self.typed_nullable_map_reference_ids: set[ModelKey] = set()
        self._literal_under_all_enum_reference_ids: set[ModelKey] = set()
        self._site_model_keys: set[ModelKey] = set()
        self.typed_map_values_may_move_models = False
        self.model_placement: dict[ModulePath, frozenset[str]] = {}
        self.reuse_scope: ReuseScope | None = config.reuse_scope
        self.shared_module_name: str = config.shared_module_name
        self.encoding: str = self._source_context.encoding
        self.enum_field_as_literal: LiteralType | None = config.enum_field_as_literal
        self.enum_field_as_literal_map: dict[str, str] = config.enum_field_as_literal_map or {}
        self.open_enums: OpenEnumSetting | None = config.open_enums.value if config.open_enums else None
        self.open_enum_base_class_map: dict[str, str] = config.open_enum_base_class_map or {}
        self.ignore_enum_constraints: bool = config.ignore_enum_constraints
        self.set_default_enum_member: bool = config.set_default_enum_member
        self.use_subclass_enum: bool = config.use_subclass_enum
        self.use_specialized_enum: bool = config.use_specialized_enum
        self.strict_nullable: bool = config.strict_nullable
        self.omit_redundant_reference_null: bool = config.omit_redundant_reference_null
        self.merge_msgspec_str_like_union_members: bool = config.merge_msgspec_str_like_union_members
        self.keep_reference_null_on_merged_models: bool = config.keep_reference_null_on_merged_models
        self.use_generic_container_types: bool = config.use_generic_container_types
        self.use_union_operator: bool = config.use_union_operator
        self.enable_faux_immutability: bool = config.enable_faux_immutability
        self.custom_class_name_generator: Callable[[str], str] | None = config.custom_class_name_generator
        self.repair_invalid_dotted_stdout: bool = config.repair_invalid_dotted_stdout
        self.forced_invalid_dotted_stdout_repair_modules: tuple[ModulePath, ...] = (
            config.forced_invalid_dotted_stdout_repair_modules
        )
        self.field_extra_keys: set[str] = config.field_extra_keys or set()
        self.field_extra_keys_without_x_prefix: set[str] = config.field_extra_keys_without_x_prefix or set()
        self.model_extra_keys: set[str] = config.model_extra_keys or set()
        self.model_extra_keys_without_x_prefix: set[str] = config.model_extra_keys_without_x_prefix or set()
        self.field_include_all_keys: bool = config.field_include_all_keys

        self.remote_text_cache: DefaultPutDict[str, str] = self._source_context.remote_text_cache or DefaultPutDict()
        self.current_source_path: Path | None = None
        self._run_context: ParserRunContext | None = None
        self.use_title_as_name: bool = config.use_title_as_name
        self.use_tag_as_union_variant_name: bool = config.use_tag_as_union_variant_name
        self.infer_union_variant_names: bool = config.infer_union_variant_names or self.use_tag_as_union_variant_name
        self.use_operation_id_as_name: bool = config.use_operation_id_as_name
        self.use_unique_items_as_set: bool = config.use_unique_items_as_set
        self.use_unique_items_as_set_by_value: bool = config.use_unique_items_as_set_by_value
        self.use_tuple_for_fixed_items: bool = config.use_tuple_for_fixed_items
        self.use_tuple_for_closed_arrays: bool = config.use_tuple_for_closed_arrays
        self.use_tuple_for_fixed_length_arrays: bool = config.use_tuple_for_fixed_length_arrays
        self.use_total_false_for_typed_dict: bool = config.use_total_false_for_typed_dict
        self.use_closed_typed_dict: bool = config.use_closed_typed_dict
        self.allof_merge_mode: AllOfMergeMode = config.allof_merge_mode
        self.allof_class_hierarchy: AllOfClassHierarchy = config.allof_class_hierarchy
        self.dataclass_arguments = config.dataclass_arguments

        if self._source_context.base_path:
            self.base_path = self._source_context.base_path
        elif isinstance(source, Path):
            self.base_path = absolute_form(source) if source.is_dir() else absolute_form(source).parent
        else:
            self.base_path = working_directory()

        self.source: str | Path | list[Path] | ParseResult | dict[str, YamlValue] = source
        self._cache_local_sources = False
        self._local_source_cache: tuple[Source, ...] | None = None
        self._use_parsed_source_cache = (
            _is_parsed_source_cache_enabled()
            and self._cache_parsed_sources_from_path
            and isinstance(source, Path | list)
        )
        self.custom_template_dir = config.custom_template_dir
        self.extra_template_data: defaultdict[str, Any] = (
            copy_extra_template_data(data) if (data := config.extra_template_data) else defaultdict(dict)
        )
        self.validators = config.validators
        self._construction_keys = ConstructionKeys.of(
            (config.base_class_map, config.extra_template_data, config.validators),
            (config.aliases, config.serialization_aliases, config.default_value_overrides),
        )
        self.generate_schema_validators: bool = config.generate_schema_validators
        self.check_pattern_maps_strictly: bool = config.check_pattern_maps_strictly
        self._set_typed_extra_annotation_mode(use_deferred_annotations=True)

        self.data_model_type.configure_required_fields(
            self.extra_template_data,
            target_python_version=self.target_python_version,
            use_total_false=self.use_total_false_for_typed_dict,
        )
        self.data_model_type.configure_closed_typed_dict(
            self.extra_template_data, use_closed_typed_dict=self.use_closed_typed_dict
        )
        self.data_model_type.configure_dataclass_arguments(
            self.extra_template_data, keep_false_dataclass_arguments=config.keep_false_dataclass_arguments
        )
        if config.keep_inherited_dataclass_config:
            _keep_inherited_dataclass_config(self.extra_template_data)
        if config.merge_config_of_generated_bases:
            _merge_config_of_generated_bases(self.extra_template_data)

        self.use_generic_base_class: bool = config.use_generic_base_class
        self.keep_bases_beside_generic_base_class: bool = config.keep_bases_beside_generic_base_class
        self.keep_bases_of_typed_dicts_listed_before_their_parents: bool = (
            config.keep_bases_of_typed_dicts_listed_before_their_parents
        )
        self.generic_base_class_config = prepare_output_model_config(
            self.extra_template_data,
            validators=config.validators,
            use_generic_base_class=config.use_generic_base_class,
            allow_population_by_field_name=config.allow_population_by_field_name,
            alias_generator=config.alias_generator,
            no_alias=config.no_alias,
            allow_extra_fields=config.allow_extra_fields,
            extra_fields=config.extra_fields,
            use_msgspec_forbid_unknown_fields=config.use_msgspec_forbid_unknown_fields,
            enable_faux_immutability=config.enable_faux_immutability,
            use_attribute_docstrings=config.use_attribute_docstrings,
            use_single_line_docstring=config.use_single_line_docstring,
            target_pydantic_version=config.target_pydantic_version,
            schema_validator_base_class_name=config.schema_validator_base_class_name,
            generate_schema_validators=config.generate_schema_validators,
            schema_validator_check_instances=config.schema_validator_check_instances,
            pin_aliases_with_alias_generator=config.pin_aliases_with_alias_generator,
        )

        self.model_resolver = self._model_resolver_class(config)(
            base_url=source.geturl() if isinstance(source, ParseResult) else None,
            singular_name_suffix="" if config.disable_appending_item_suffix else None,
            singularize_last_word_of_item_names=config.singularize_last_word_of_item_names,
            keep_singular_words_in_item_names=config.keep_singular_words_in_item_names,
            aliases=config.aliases,
            model_name_map=config.model_name_map,
            empty_field_name=config.empty_enum_field_name,
            snake_case_field=config.snake_case_field,
            custom_class_name_generator=config.custom_class_name_generator,
            base_path=self.base_path,
            original_field_name_delimiter=config.original_field_name_delimiter,
            special_field_name_prefix=config.special_field_name_prefix,
            remove_special_field_name_prefix=config.remove_special_field_name_prefix,
            capitalise_enum_members=config.capitalise_enum_members,
            capitalise_numbered_enum_members=config.capitalise_numbered_enum_members,
            no_alias=config.no_alias,
            use_subclass_enum=config.use_subclass_enum,
            target_python_version=config.target_python_version,
            parent_scoped_naming=config.parent_scoped_naming,
            treat_dot_as_module=config.treat_dot_as_module,
            strict_dotted_module_names=config.strict_dotted_module_names,
            naming_strategy=config.naming_strategy,
            duplicate_name_suffix_map=config.duplicate_name_suffix,
            class_name_prefix=config.class_name_prefix,
            class_name_suffix=config.class_name_suffix,
            class_name_affix_scope=config.class_name_affix_scope,
            skip_affix_for_root=config.class_name is not None,
            default_value_overrides=config.default_value_overrides,
            http_backend=self._source_context.http_backend,
            read_ids_with_empty_fragment=config.read_ids_with_empty_fragment,
            field_name_resolver_classes=(
                {self.field_name_model_type: field_name_resolver_class}
                if (field_name_resolver_class := self.data_model_type.FIELD_NAME_RESOLVER_CLASS) is not None
                else None
            ),
        )
        self._naming_rules = _naming_rules_of(
            config.naming_strategy,
            type(self.model_resolver),
            allof_union_members=config.name_allof_union_members_after_branches,
        )
        self.class_name: str | None = config.class_name
        self.allow_leading_underscore_class_name: bool = config.allow_leading_underscore_class_name
        self.wrap_string_literal: bool | None = config.wrap_string_literal
        self.untrusted_input: bool = self._source_context.untrusted_input
        self.allow_remote_refs: bool | None = False if self.untrusted_input else self._source_context.allow_remote_refs
        self.strict_refs: bool = self._source_context.strict_refs
        self.allow_private_network: bool = self._source_context.allow_private_network
        self.http_backend = self._source_context.http_backend
        self.http_headers: Sequence[tuple[str, str]] | None = self._source_context.http_headers
        self.http_local_ref_path: Path | None = self._source_context.http_local_ref_path
        self.http_query_parameters: Sequence[tuple[str, str]] | None = self._source_context.http_query_parameters
        self.http_ignore_tls: bool = self._source_context.http_ignore_tls
        self.http_timeout: float | None = self._source_context.http_timeout
        self._remote_response_observer = self._source_context.remote_response_observer
        self.use_annotated: bool = config.use_annotated
        if self.use_annotated and not self.field_constraints:
            msg = "`use_annotated=True` has to be used with `field_constraints=True`"
            raise Exception(msg)  # noqa: TRY002
        self._output_model_context = OutputModelContext.from_generation_types(
            data_model_type=self.data_model_type,
            data_model_root_type=self.data_model_root_type,
            data_model_field_type=self.data_model_field_type,
            data_type_manager_type=type(self.data_type_manager),
            configured_types_are_builtin=self._configured_generation_types_are_builtin,
            use_annotated=self.use_annotated,
        )
        """The capabilities of the output model types."""
        self.use_serialize_as_any: bool = config.use_serialize_as_any
        self.use_non_positive_negative_number_constrained_types = (
            config.use_non_positive_negative_number_constrained_types
        )
        self.use_double_quotes = config.use_double_quotes
        self.allow_responses_without_content = config.allow_responses_without_content
        self.collapse_root_models = config.collapse_root_models
        self.collapse_root_models_name_strategy = config.collapse_root_models_name_strategy
        self.collapse_shared_parent_wrappers = config.collapse_shared_parent_wrappers
        self.keep_constrained_root_models_in_every_container = config.keep_constrained_root_models_in_every_container
        self.keep_enum_literal_aliases = config.keep_enum_literal_aliases
        self.keep_reference_null_on_collapsed_root_models = config.keep_reference_null_on_collapsed_root_models
        self.keep_shared_members_on_collapsed_root_models = config.keep_shared_members_on_collapsed_root_models
        self.keep_discriminators_on_collapsed_root_models = config.keep_discriminators_on_collapsed_root_models
        self.collapse_constrained_root_models_as_annotated = config.collapse_constrained_root_models_as_annotated
        self.remove_unused_models_beside_type_overrides = config.remove_unused_models_beside_type_overrides
        self.keep_self_referencing_array_items = config.keep_self_referencing_array_items
        self.keep_defaults_of_inherited_required_fields = config.keep_defaults_of_inherited_required_fields
        self.omit_incomplete_model_defaults = config.omit_incomplete_model_defaults
        self.collapse_reuse_models = config.collapse_reuse_models
        self.skip_root_model = config.skip_root_model
        self.use_root_model_sequence_interface = config.use_root_model_sequence_interface
        self.use_type_alias = config.use_type_alias
        self.use_plain_alias_for_recursive_models = config.use_plain_alias_for_recursive_models
        self.capitalise_enum_members = config.capitalise_enum_members
        self.keep_model_order = config.keep_model_order
        self.order_constructor_fields_by_final_names = (
            ConstructorFieldOrder.FinalNames in config.order_constructor_fields_by
        )
        self.order_constructor_fields_by_written_defaults = (
            ConstructorFieldOrder.WrittenDefaults in config.order_constructor_fields_by
        )
        self.use_one_literal_as_default = config.use_one_literal_as_default
        self.use_enum_values_in_discriminator = config.use_enum_values_in_discriminator
        self.merge_shared_variant_tags = config.merge_shared_variant_tags
        self.use_unmapped_variant_tag_values = config.use_unmapped_variant_tag_values
        self.read_mapping_keys_by_schema_tag_type = config.read_mapping_keys_by_schema_tag_type
        self.use_root_types_for_mixed_union_map_keys = config.use_root_types_for_mixed_union_map_keys
        self.rename_redeclared_fields_hiding_types = config.rename_redeclared_fields_hiding_types
        self.rename_fields_hiding_types_from_type_checkers = config.rename_fields_hiding_types_from_type_checkers
        self.use_msgspec_tagged_unions = config.use_msgspec_tagged_unions
        self.tag_msgspec_by_payload_name = config.tag_msgspec_by_payload_name
        self.use_msgspec_nullable_enum_alias = config.use_msgspec_nullable_enum_alias
        self.use_msgspec_forbid_unknown_fields = config.use_msgspec_forbid_unknown_fields
        self.use_typed_nullable_map_values = config.use_typed_nullable_map_values
        self.use_typed_map_values_beside_other_types = config.use_typed_map_values_beside_other_types
        self.use_single_dict_for_object_maps = config.use_single_dict_for_object_maps
        self.keep_constrained_map_roots_as_classes = config.keep_constrained_map_roots_as_classes
        self.keep_root_model_bases_of_fieldless_children = config.keep_root_model_bases_of_fieldless_children
        self.read_unevaluated_properties = config.read_unevaluated_properties
        self.read_kubernetes_extensions = config.read_kubernetes_extensions
        self.read_yaml_1_1_numbers_as_text = config.read_yaml_1_1_numbers_as_text
        self.use_single_value_enum_as_const = config.use_single_value_enum_as_const
        self.read_format_as_annotation = config.read_format_as_annotation
        self.read_uuid6_uuid7_uuid8_formats = config.read_uuid6_uuid7_uuid8_formats
        self.read_const_beside_enum = config.read_const_beside_enum
        self.known_third_party = config.known_third_party
        self.custom_formatter = config.custom_formatters
        self.custom_formatters_kwargs = config.custom_formatters_kwargs
        self.treat_dot_as_module = config.treat_dot_as_module
        self.strict_dotted_module_names = config.strict_dotted_module_names
        self.default_field_extras: dict[str, Any] | None = config.default_field_extras
        self.formatters: list[Formatter] | None = config.formatters
        self.builtin_format_line_length: int | None = config.builtin_format_line_length
        self.defer_formatting: bool = config.defer_formatting
        self._import_overrides: dict[str, str] | None = config.import_overrides or None
        self.type_mappings: dict[tuple[str, str], str] = Parser._parse_type_mappings(config.type_mappings)
        self.type_overrides: dict[str, str] = config.type_overrides or {}
        self.type_overrides_replace_whole_type: bool = config.type_overrides_replace_whole_type
        self.use_x_python_type_as_written: bool = config.use_x_python_type_as_written
        self.use_x_python_type_for_every_object: bool = config.use_x_python_type_for_every_object
        self.use_bytes_for_content_media_type: bool = config.use_bytes_for_content_media_type
        self.use_bounds_for_float_const: bool = config.use_bounds_for_float_const
        self._unavailable_imports: dict[tuple[str | None, str], str] = {}
        self._type_override_imports: dict[str, Import] = {
            key: Import.from_full_path(_type_overrides.get_emitted_python_type_path(self, value.strip() or value))
            for key, value in self.type_overrides.items()
        }
        self._model_type_override_imports: dict[str, Import] = {
            key: import_ for key, import_ in self._type_override_imports.items() if model_level_type_override(key)
        }
        self._type_override_lookups: _TypeOverrideLookups | None = None
        """The lookups of the ``--type-overrides`` keys, which the two dicts above record when the option gives keys."""
        if self._type_override_imports:
            self._type_override_lookups = lookups = _TypeOverrideLookups()
            self._type_override_imports = _RecordedOverrides(self._type_override_imports, lookups)
            if self._model_type_override_imports:
                self._model_type_override_imports = _RecordedOverrides(self._model_type_override_imports, lookups)
        self._base_stand_in_imports: dict[ModelKey, Import] = {}
        """The import of the class each stand-in model stands for, by model key: a schema that a base names and the
        output types by an import (``--external-ref-mapping``, ``x-python-import``) is parsed into a model that is
        never written, which the passes read as the generated base until that import replaces the base."""
        self._python_import_target_paths: set[str] = set()
        """The paths of the empty models parsed for schemas whose ``x-python-import`` types their uses, which the
        passes leave out where no model names them as a base (#5533)."""
        self._declared_class_stand_ins: set[ModelKey] = set()
        """The stand-ins of schemas whose ``x-python-import`` declares the class: that class is the base whatever the
        schema describes, so the stand-in is never dropped as a generated root model is."""
        self._reuse_optimization_context = _ReuseOptimizationContext.from_type_overrides(self.type_overrides)
        self.read_only_write_only_model_type: ReadOnlyWriteOnlyModelType | None = config.read_only_write_only_model_type
        self.dedupe_request_response_variants: bool = config.dedupe_request_response_variants
        self.dedupe_numbered_request_response_variants: bool = config.dedupe_numbered_request_response_variants
        self.use_frozen_field: bool = config.use_frozen_field
        self.use_serialization_alias: bool = config.use_serialization_alias
        self.use_default_factory_for_optional_nested_models: bool = (
            config.use_default_factory_for_optional_nested_models
        )
        self.field_type_collision_strategy: FieldTypeCollisionStrategy | None = config.field_type_collision_strategy

    def _split_field_alias(  # noqa: PLR6301
        self,
        alias: str | list[str] | None,
    ) -> tuple[str | None, list[str] | None]:
        """Split one output alias from multiple validation aliases."""
        match alias:
            case list() as validation_aliases:
                return None, validation_aliases
            case single_alias:
                return single_alias, None

    def _effective_default_state(
        self,
        field_name: str,
        default: Any,
        *,
        has_default: bool,
        required: bool,
        scope: ClassScope | None,
    ) -> tuple[Any, bool, bool]:
        """Resolve an overridden default and its required-field constructor policy."""
        effective_default, effective_has_default = self.model_resolver.resolve_default_value(
            field_name,
            default,
            has_default,
            class_name=None if scope is None else scope.name,
            output_names=() if scope is None else scope.output_names,
        )
        return (
            effective_default,
            effective_has_default,
            uses_default_with_required(
                required=required,
                has_default=effective_has_default,
                use_default=self.apply_default_values_for_required_fields,
            ),
        )

    def _should_preserve_explicit_root_class_name(self, class_name: str) -> bool:
        if not self.allow_leading_underscore_class_name:
            return False
        if class_name != self.class_name:
            return False
        return class_name.startswith("_") and ModelResolver.validate_name(class_name, self.target_python_version)

    @property
    def field_name_model_type(self) -> ModelType:
        """Get the ModelType for field name validation based on data_model_type.

        Returns ModelType.PYDANTIC for Pydantic models (which have reserved attributes
        like 'schema', 'model_fields', etc.), ModelType.MSGSPEC for msgspec Structs
        (whose imported ``field`` must not be shadowed by a field named ``field``), and
        ModelType.CLASS for other model types (TypedDict, dataclass) which don't have
        such constraints.
        """
        return field_name_model_type_of(self.data_model_type)

    def get_serialization_alias(
        self,
        original_field_name: str,
        field_name: str,
        class_name: str | None = None,
        *,
        output_names: tuple[str, ...] = (),
    ) -> str | None:
        """Get an explicit serialization alias for a field; ``output_names`` are the class's output names keyed."""
        if not self.serialization_aliases:
            return None
        scope = _class_scope_of(class_name, output_names)
        return first_present(self.serialization_aliases, field_keys(scope, original_field_name, field_name))[0]

    def _apply_final_class_field_aliases(
        self,
        fields: list[DataModelFieldBase],
        scope: ClassScope,
        original_class_name: str,
        base_classes: list[Reference],
    ) -> None:
        """Apply final class scopes after name allocation, retaining already resolved fallback aliases.

        ``scope`` is the scope of the allocated name, which the keys of the field aliases it resolves read.
        """
        if (class_name := scope.name) == original_class_name or not (aliases := self.config.aliases):
            return
        if not any(part == class_name for key in aliases for part, _ in scoped_key(key, row="every-dot")):
            return
        scoped_aliases = {
            field.original_name
            for field in fields
            if field.original_name is not None
            and first_given(aliases, (class_field_key(class_name, field.original_name),)) is not None
        }
        if not scoped_aliases:
            return
        reserved_names = {field.name for field in fields if field.original_name not in scoped_aliases and field.name}
        resolved_aliases: dict[str, tuple[str, str | list[str] | None]] = {}
        for field in fields:
            if (original_name := field.original_name) is None or original_name not in scoped_aliases:
                continue
            if original_name not in resolved_aliases:
                resolved_aliases[original_name] = self.model_resolver.get_valid_field_name_and_alias(
                    original_name,
                    excludes=reserved_names,
                    model_type=self.field_name_model_type,
                    class_name=class_name,
                    output_names=scope.output_names,
                )
                reserved_names.add(resolved_aliases[original_name][0])
            self._take_field_aliases(
                field,
                *resolved_aliases[original_name],
                source_name=original_name,
                scope=scope,
                row="final-class",
                inherits=bool(base_classes),
            )
            self._graph_builder.record_alias_resolution_scope(field, scope)

    @staticmethod
    def _parse_type_mappings(type_mappings: list[str] | None) -> dict[tuple[str, str], str]:
        """Parse type mappings from CLI format to internal format.

        Supports two formats:
        - "type+format=target" (e.g., "string+binary=string")
        - "format=target" (e.g., "binary=string", assumes type="string")

        Returns a dict mapping (type, format) tuples to target type names.
        """
        if not type_mappings:
            return {}

        result: dict[tuple[str, str], str] = {}
        for mapping in type_mappings:
            if "=" not in mapping:
                msg = (
                    f"Invalid type mapping format: {stable_repr(mapping)}. Expected 'type+format=target' or "
                    "'format=target'."
                )
                raise ValueError(msg)

            source, target = mapping.split("=", 1)
            if "+" in source:
                type_, format_ = source.split("+", 1)
            else:
                # Default to "string" type if only format is specified
                type_ = "string"
                format_ = source

            result[type_, format_] = target

        return result

    @property
    def iter_source(self) -> Iterator[Source]:
        """Iterate over all source files to be parsed."""
        if self._cache_local_sources:
            if (cached_sources := self._local_source_cache) is None:
                cached_sources = tuple(self._iter_source_uncached())
                self._local_source_cache = cached_sources
            for source in cached_sources:
                if source.raw_data is None:
                    yield Source(path=source.path, text=source.text)
                else:
                    yield source.model_copy(deep=True)
            return
        yield from self._iter_source_uncached()

    def _iter_source_uncached(self) -> Iterator[Source]:
        match self.source:
            case str():
                yield Source(path=Path(), text=self.source)
            case dict():
                yield Source.from_dict(self.source)
            case Path() as path:
                if path.is_dir():
                    for source_path, data in self._directory_input_files(path):
                        yield self._source_from_path(source_path, data=data)
                else:
                    yield self._source_from_path(path)
            case list() as paths:
                for path in paths:
                    yield self._source_from_path(path)
            case _:
                yield Source(
                    path=Path(self.source.path),
                    text=self.remote_text_cache.get_or_put(
                        self.source.geturl(), default_factory=self._get_text_from_url
                    ),
                )

    def _directory_input_files(self, directory: Path) -> Iterable[tuple[Path, bytes | None]]:
        """Return each input file of a directory input in file-name order, with the bytes read to recognize it, if any.

        The generator's own output and model metadata inside the directory are not inputs (``DirectoryInputFilter``).
        """
        files = input_files_under(directory, order="name", encoding=self.encoding)
        if (input_filter := self._source_context.directory_input_filter) is None:
            return ((path, None) for path in files)
        return input_filter.iter_files(files, self.encoding)

    def _prefetched_data(self, path: Path) -> bytes | None:
        """Return the bytes generation read from ``path`` before parsing, which a pipe yields to one read only."""
        prefetched_source = self.run_context.prefetched_source
        return prefetched_source[1] if prefetched_source is not None and path == prefetched_source[0] else None

    def _source_from_path(self, path: Path, *, data: bytes | None = None) -> Source:
        try:
            data = self._prefetched_data(path) if data is None else data
            if self._use_parsed_source_cache:
                return Source.from_cached_path(
                    path, self.base_path, self.encoding, keep_text=self.validation, data=data
                )
            return Source.from_path(path, self.base_path, self.encoding, data=data)
        except FileNotFoundError as exc:
            msg = f"File not found: {path}"
            raise Error(msg) from exc

    def _source_path_for_diagnostics(self, source_path: Path | None = None) -> str:
        """Return source context without changing parser path semantics."""
        if source_path is not None and source_path.parts:
            return source_path.as_posix()
        if (diagnostic_source_path := self.run_context.diagnostic_source_path) is not None:
            return diagnostic_source_path.as_posix()
        return "<input>"

    def _append_additional_imports(self, additional_imports: list[str] | None, target: PythonVersion) -> None:
        if not additional_imports:
            return

        for additional_import_string in _validate_additional_import_paths(additional_imports, target) or []:
            new_import = Import.from_full_path(additional_import_string)
            self._import_ledger.append(self.imports, new_import, _ADDITIONAL_IMPORTS)

    def _enum_is_open(
        self, *, marker: bool | None, member_count: int, const_beside: bool, response_only: bool = False
    ) -> bool:
        """Return whether an enum accepts the values of its type that it does not list (``enum_is_open``).

        ``response_only`` says that only the responses of the input's operations reach the enum (``_usage_sides``).
        """
        return enum_is_open(
            setting=self.open_enums,
            marker=marker,
            member_count=member_count,
            const_beside=const_beside,
            response_only=response_only,
        )

    def _open_enum_base(self, enum_class: type[Enum]) -> str | None:
        """Return the ``--open-enum-base-class-map`` entry an open enum of ``enum_class`` takes as its base, if any."""
        return open_enum_base(enum_class_base(enum_class), self.open_enum_base_class_map)

    def _resolve_base_class(
        self, scope: ClassScope, custom_base_path: str | list[str] | None = None
    ) -> str | list[str] | None:
        """Resolve base class(es) with priority: base_class_map (each name of a scope) > customBasePath > base_class."""

        def normalize(value: str | list[str] | None) -> str | list[str] | None:
            if isinstance(value, list):
                result = list(dict.fromkeys(v for v in value if isinstance(v, str) and v))
                if not result:
                    return None
                return result[0] if len(result) == 1 else result
            return value or None

        mapped, found = mapped_base_class(self.base_class_map, scope)
        if found:
            return normalize(mapped)
        if custom_base_path:
            from datamodel_code_generator.validators import _validate_schema_python_import_path  # noqa: PLC0415

            self._refuse_untrusted_code("customBasePath", custom_base_path)
            for path in custom_base_path if isinstance(custom_base_path, list) else (custom_base_path,):
                _validate_schema_python_import_path(path, "customBasePath", self.target_python_version)
            return normalize(custom_base_path)
        return self.base_class or None

    def _refuse_untrusted_code(self, keyword: str, value: object, location: SchemaLocation | None = None) -> None:
        """Refuse, under --untrusted-input, a schema keyword whose value the generated module imports or evaluates.

        A keyword at ``location`` of a document converted from another format as a whole, such as an XML Schema input,
        is written by its converter, not taken from the input, and stays. A schema converted inside a document, such as
        the merged headers of an AsyncAPI message or an embedded XML Schema, holds schema text and does not.
        """
        if not self.untrusted_input or (
            location is not None
            and cast("SchemaGraphBuilder", self._schema_graph).is_converted(SchemaLocation(location.document, ()))
        ):
            return
        msg = (
            f"{keyword} {stable_repr(value)} is refused under --untrusted-input: the generated module would import or "
            "evaluate it as Python code. Remove the keyword from the schema, or generate without --untrusted-input "
            "when the schema is trusted."
        )
        raise Error(msg)

    def _get_text_from_url(self, url: str) -> str:
        def fetch(remote_url: str) -> str:
            from datamodel_code_generator.http import _get_configured_body, _HTTPFetchSession  # noqa: PLC0415

            if (session := self._http_fetch_session) is None:
                self._http_fetch_session = session = _HTTPFetchSession(
                    self.http_backend,
                    response_observer=self._remote_response_observer,
                )
            return _get_configured_body(remote_url, self, session=session)

        return self.remote_text_cache.get_or_put(
            url,
            default_factory=fetch,
        )

    @classmethod
    def get_url_path_parts(cls, url: ParseResult) -> list[str]:
        """Split URL into scheme/host and path components."""
        return [
            f"{url.scheme}://{url.netloc}",
            *url.path.split("/")[1:],
        ]

    @property
    def data_type(self) -> type[DataType]:
        """Get the DataType class from the type manager."""
        return self.data_type_manager.data_type

    @abstractmethod
    def parse_raw(self) -> None:
        """Parse the raw schema source. Must be implemented by subclasses."""
        raise NotImplementedError

    def _get_duplicate_root_reference(
        self,
        model: DataModel,
        root_data_type: DataType,
        models_set: set[DataModel],
    ) -> Reference | None:
        if not (root_reference := root_data_type.reference) or root_data_type in CONTAINERS:
            return None
        if root_reference.source not in models_set or (
            self.config.use_site_models_for_constrained_refs and _has_root_field_constraints(model.fields[0])
        ):
            return None
        expected_name = self.model_resolver.get_class_name(model.reference.original_name, unique=False).name
        if root_reference.name != expected_name:
            return None
        return root_reference

    def _model_shapes(self, row: ShapeRow) -> ModelShapes[DataModel, Reference]:
        """Return the keys of one comparison pass of the dedup or reuse user of a row."""
        return ModelShapes(
            row,
            _ModelShapeSource(
                self.target_python_version,
                self._naming_plan,
                unique_items=self.use_unique_items_as_set and self.use_unique_items_as_set_by_value,
                numbered_variant_name=(
                    self._numbered_rw_variant_name if self.dedupe_numbered_request_response_variants else None
                ),
            ),
            self._tag_plan.reuse_snapshot,
        )

    def _numbered_rw_variant_name(self, reference: Reference) -> str:
        """Return the name a read or write variant of a numbered model was numbered from, else ``""``.

        It is the name the variant reference holds where its model was not numbered: that of the variant of the name
        the model was numbered from (``Page1Request`` of ``Page1``, numbered from ``Page``, was numbered from
        ``PageRequest``), as ``_rw_split.get_rw_model_variant_reference`` names it.
        ``--dedupe-numbered-request-response-variants`` deduplicates the variant by it, as a numbered model by the name
        it asked for.
        """
        resolver = self.model_resolver
        if (
            (variant := _rw_variant_of(reference.path)) is None
            or (base := resolver.references.get(variant[0])) is None
            or not (asked := self._naming_plan.reference_base_of(base))
        ):
            return ""
        return resolver.get_valid_field_name(
            rw_variant_class_name(resolver, asked, _rw_suffix(variant[1]), unique=False), model_type=ModelType.CLASS
        )

    def _create_discriminator_data_type(
        self,
        enum_source: Enum | None,
        discriminator_values: list[DiscriminatorValue],
        discriminator_model: DataModel,
        imports: Imports,  # noqa: ARG002
    ) -> DataType:
        """Create a data type for discriminator field, using enum literals if available."""
        if enum_source:
            if self.use_enum_values_in_discriminator:
                enum_class_name = enum_source.reference.short_name
                members = [
                    member
                    for member in enum_discriminator_members(enum_source, discriminator_values).members
                    if member.field.name
                ]
                data_type = self.data_type(
                    enum_member_literals=[(enum_class_name, cast("str", member.field.name)) for member in members],
                    enum_member_tag_values=tuple(member.value for member in members)
                    if writes_member_values(discriminator_model, enum_source)
                    else (),
                )
                data_type._set_enum_member_literal_reference(enum_source.reference)  # noqa: SLF001
            else:
                data_type = self.data_type(
                    literals=[
                        Parser._get_enum_discriminator_literal(enum_source, value) for value in discriminator_values
                    ]
                )
        else:
            data_type = self.data_type(literals=discriminator_values)
        return data_type

    @staticmethod
    def _get_enum_discriminator_literal(enum_source: Enum, value: DiscriminatorValue) -> DiscriminatorValue:
        return enum_discriminator_literal(enum_source, value)

    def _variant_tags(
        self, property_name: str, mapping: dict[str, str], members: Sequence[DataType]
    ) -> Iterator[tuple[DataModel, list[DiscriminatorValue]]]:
        """Yield the variants of a union that declares a discriminator with their tags, read after L7.

        A union whose field writes ``discriminator=`` selects its variant itself, so none is read there; otherwise each
        variant takes the tags the tag passes read for it (``declared_variant_tags``).
        """
        if self._tag_capabilities.writes_argument:
            return iter(())
        namer = field_namer(self.model_resolver, self.field_name_model_type)
        return declared_variant_tags(property_name, mapping, members, namer, _modules.tag_reading(self))

    def record_dropped_constraints(self) -> None:
        """Record this parse's dropped-constraint warnings as those of the generation that returns its models."""
        if (record := _DROPPED_CONSTRAINTS.get()) is not None:
            record.warnings = self._dropped_constraint_fields

    def _apply_inherited_field_default(
        self,
        field: DataModelFieldBase,
        inherited_field: DataModelFieldBase,
        *,
        scope: ClassScope,
    ) -> None:
        """Resolve an inherited schema default in the derived class scope."""
        apply_inherited_field_default(
            field,
            inherited_field,
            scope=scope,
            model_resolver=self.model_resolver,
            apply_default_values_for_required_fields=self.apply_default_values_for_required_fields,
        )

    def _resolve_type_name_from_definitions(  # noqa: PLR6301
        self,
        type_name: str,  # noqa: ARG002
    ) -> Import | PythonTypeExpr | Reference | None:
        """Resolve a type name by the definitions of the document, which only a JSON Schema document has."""
        return None

    @property
    def _result_modules_postprocessor(self) -> Callable[..., dict[tuple[str, ...], Result]]:
        """Resolve the legacy postprocessor dynamically for each render."""
        return self.__postprocess_result_modules

    @classmethod
    def __postprocess_result_modules(
        cls, results: dict[tuple[str, ...], Result], *, empty_init: bool = False
    ) -> dict[tuple[str, ...], Result]:
        """Give each package of the dotted modules an ``__init__.py``: the first written one, else an empty one.

        An output without modules has no package, and stays empty.
        """
        results = {expanded_path(k): v for k, v in results.items()}
        inits = () if empty_init else (v for k, v in results.items() if is_package_init(k[-1]))
        init_result = next(iter(inits), Result(body=""))
        folders = {t[:-1] if t[-1].endswith(".py") else t for t in results}
        for folder in folders:
            for i in range(len(folder)):
                subfolder = folder[: i + 1]
                init_file = (*subfolder, "__init__.py")
                results.setdefault(init_file, init_result)
        return results

    @staticmethod
    def _make_prefixed_name(
        name: str,
        path: tuple[str, ...],
        used: set[str],
        *,
        minimal: bool,
        target_python_version: PythonVersion | None = None,
    ) -> str:
        """Generate a prefixed name, using minimal or full prefix."""
        prefixes = [title(part, target_python_version).replace("_", "") for part in path]
        if minimal:
            for depth in range(1, len(path) + 1):
                if (candidate := "".join(prefixes[-depth:]) + name) not in used:
                    return candidate
        return "".join(prefixes) + name

    @classmethod
    def _collect_used_names_from_models(
        cls,
        models: list[DataModel],
        model_imports: Mapping[DataModel, tuple[Import, ...]] | None = None,
    ) -> set[str]:
        """Collect identifiers referenced by models before rendering."""
        names: set[str] = set()

        def add(name: str | None) -> None:
            if not name:
                return
            names.add(name.split(".")[0])

        def collect_data_type_names(data_type: DataType) -> None:
            if data_type.alias:
                add(data_type.alias)
            elif data_type.python_type:
                from datamodel_code_generator._python_type_annotation import (  # noqa: PLC0415
                    iter_python_type_expr_names,
                    iter_python_type_expr_qualified_names,
                )

                expression = data_type.python_type.expression
                for name in iter_python_type_expr_names(expression):
                    add(name)
                for qualified_name in iter_python_type_expr_qualified_names(expression):
                    add(qualified_name)
            else:
                add(data_type.type)
                for enum_class, _ in data_type.enum_member_literals:
                    add(enum_class)
            if data_type.reference:
                add(data_type.reference.short_name)

        for model in models:
            add(model.class_name)
            add(model.duplicate_class_name)
            for base in model.base_classes:
                add(base.type_hint)
            imports = model_imports[model] if model_imports is not None else model.imports
            for import_ in imports:
                add(import_.alias or import_.import_.split(".")[-1])
            for field, hint_type in _hint_data_types(model):
                if field.is_class_var:
                    continue
                add(field.name)
                add(field.alias)
                hint_type.walk(collect_data_type_names)
                for data_type in _hint_replaced_alias_types(field):
                    collect_data_type_names(data_type)
            for data_type in _default_named_types(model):
                data_type.walk(collect_data_type_names)
            for data_type in _data_types_beside_fields(model):
                collect_data_type_names(data_type)
        return names

    def __generate_forwarder_content(
        self,
        original_module: tuple[str, ...],
        names: Sequence[tuple[tuple[str, ...], str, str]],
        *,
        is_init: bool = False,
        written_module: ModulePath,
    ) -> str:
        """Generate forwarder module content that imports the names it binds from the modules that write them.

        Args:
            original_module: The original module tuple (e.g., ("issuing",) or ())
            names: ``(module, name, bound name)`` of each model it binds (``Forwarder.names``)
            is_init: True if this is a package __init__.py, False for regular .py files
            written_module: The path of the file the forwarder is written to

        Returns:
            The forwarder module content as a string
        """
        original_str = ".".join(original_module)
        package = (*original_module, "__init__") if is_init else original_module
        imports = Imports()
        for source, name, bound_name in sorted(names, key=operator.itemgetter(2)):
            if is_below(package, source):
                from_ = "." * (len(package) - len(source))
            else:
                left, right = relative(
                    original_str, ".".join(source), reference_is_module=True, current_is_init=is_init
                )
                from_ = join_module(left, right)
            imports.append(Import(from_=from_, import_=name, alias=None if bound_name == name else bound_name))

        self._reject_unimportable_imports(original_module, imports, is_init=is_init)
        self._record_written_imports(written_module, imports)
        return f"{imports.dump()}\n\n{imports.dump_all()}\n"

    def __get_resolve_reference_action_parts(
        self,
        models: list[DataModel],
        require_update: Collection[ModelKey],
        *,
        use_deferred_annotations: bool,
    ) -> list[str]:
        """Return the trailing rebuild/update calls for the given module's models."""
        if self.dump_resolve_reference_action is None:
            return []

        positions = _ModelPositions(models, "reference update actions")
        keyed = positions.keyed
        required_keys_in_module = {key for key in keyed.models if key in require_update}

        if (
            use_deferred_annotations
            and required_keys_in_module
            and get_resolve_reference_action_capabilities(self.dump_resolve_reference_action).filter_forward_references
        ):
            forward_needed: set[ModelKey] = set()
            for model in models:
                if (key := model_key_of(model.reference)) not in required_keys_in_module:
                    continue
                index = positions.rank(model.reference, view="legacy-forward-by-name")
                if any(
                    positions.names_at_or_after(reference, index, view="legacy-forward-by-name")
                    for field in model.fields
                    for data_type in field.data_type.all_data_types
                    if (reference := data_type.reference) is not None
                ):
                    forward_needed.add(key)

            required_keys_in_module = reaching(
                forward_needed,
                (
                    (
                        model_key_of(model.reference),
                        (keyed.key_of(b.reference) for b in model.base_classes if b.reference),
                    )
                    for model in models
                ),
            )
        required_keys_in_module |= _forward_root_model_aliases(models, positions)
        required_keys_in_module |= _incomplete_at_module_end(models, positions)

        return [
            "\n",
            self.dump_resolve_reference_action(
                m.reference.short_name for m in models if model_key_of(m.reference) in required_keys_in_module
            ),
        ]

    def _uses_deferred_annotations(
        self,
        *,
        with_import: bool | None,
        disable_future_imports: bool,
    ) -> bool:
        if (
            disable_future_imports or not with_import
        ) and self.data_model_type.REQUIRES_EXPLICIT_DEFERRED_ANNOTATIONS_FOR_FORWARD_REFS:
            return False
        return bool(
            self.target_python_version.has_native_deferred_annotations or (with_import and not disable_future_imports)
        )

    def _has_forward_references(self, models: list[DataModel]) -> bool:  # noqa: PLR6301
        """Return whether a module contains a self or forward model reference.

        A type hidden by a field of its class counts as one: the library has to resolve it from a string.
        This remains an instance method because ``snooper_to_methods`` does not
        preserve staticmethod descriptors on parser subclasses.
        """
        positions = _ModelPositions(models, "forward references")
        for index, model in enumerate(models):
            hidden_names = _hidden_type_names(model)
            for field in model.fields:
                for data_type in field.data_type.all_data_types:
                    if (reference := data_type.reference) and (
                        positions.names_at_or_after(reference, index)
                        or (
                            reference.short_name in hidden_names
                            and not data_type.alias
                            and positions.get(reference) is not None
                        )
                    ):
                        return True
        return False

    def _requires_explicit_deferred_annotations(self, models: list[DataModel], config: ParseConfig) -> bool:
        """Return whether a module needs the future annotations import on a target with native deferred annotations.

        A type hidden by a field of its class needs it too: ``dataclasses`` evaluates a native annotation while the
        class still binds the field's name, and ``typing`` resolves a string from the module first. So does an enum
        member literal whose enum the module defines later, which a native annotation cannot hold.
        """
        if not (config.with_import and config.use_deferred_annotations):
            return False
        if self.data_model_type.REQUIRES_EXPLICIT_DEFERRED_ANNOTATIONS_FOR_FORWARD_REFS:
            return self._has_forward_references(models)
        if self._quotes_hidden_types:
            return False
        if any(model.resolves_hidden_types_from_strings() and _hidden_type_names(model) for model in models):
            return True
        positions = _ModelPositions(models, "forward enum member literals")
        return any(
            _forward_enum_member_literals(field, positions, index)
            for index, model in enumerate(models)
            for field in model.fields
        )

    def _writes_module_future_annotations(self, models: list[DataModel], config: ParseConfig) -> bool:
        """Return whether a module writes ``from __future__ import annotations`` of its own, beside the shared imports.

        Only a target with native deferred annotations leaves it to the module, which needs it for its ``models``.
        """
        return (
            self.target_python_version.has_native_deferred_annotations
            and self._requires_explicit_deferred_annotations(models, config)
        )

    def _get_module_future_imports(
        self,
        ctx: ModuleContext,
        config: ParseConfig,
        future_imports_str: str,
    ) -> str:
        if not self._writes_module_future_annotations(ctx.models, config):
            return future_imports_str
        self._import_ledger.append(ctx.imports, IMPORT_ANNOTATIONS, _DEFERRED_ANNOTATIONS)
        future_imports = self._import_ledger.extract_future(ctx.imports, _FUTURE_IMPORTS)
        return "\n".join(import_ for import_ in (future_imports_str, str(future_imports)) if import_)

    def _set_typed_extra_annotation_mode(self, *, use_deferred_annotations: bool) -> None:
        """Let the selected output configure its annotation representation."""
        self.data_model_type.configure_annotations(
            self.extra_template_data,
            target_python_version=self.target_python_version,
            use_deferred_annotations=use_deferred_annotations,
        )

    def _prepare_parse_config(
        self,
        *,
        with_import: bool | None,
        disable_future_imports: bool,
        all_exports_scope: AllExportsScope | None,
        all_exports_collision_strategy: AllExportsCollisionStrategy | None,
        module_split_mode: ModuleSplitMode | None,
    ) -> ParseConfig:
        use_deferred_annotations = self._uses_deferred_annotations(
            with_import=with_import, disable_future_imports=disable_future_imports
        )
        self._quotes_hidden_types = disable_future_imports or not with_import

        if (
            with_import
            and not disable_future_imports
            and not self.target_python_version.has_native_deferred_annotations
        ):
            self._import_ledger.append(self.imports, IMPORT_ANNOTATIONS, _DEFERRED_ANNOTATIONS)

        return ParseConfig(
            with_import=bool(with_import),
            use_deferred_annotations=use_deferred_annotations,
            code_formatter=None,
            module_split_mode=module_split_mode,
            all_exports_scope=all_exports_scope,
            all_exports_collision_strategy=all_exports_collision_strategy,
        )

    def _build_code_formatter(
        self,
        settings_path: Path | None,
        *,
        is_multi_module_output: bool,
    ) -> CodeFormatter:
        from datamodel_code_generator.format import CodeFormatter, _model_formatter_arguments  # noqa: PLC0415

        return CodeFormatter(
            settings_path=settings_path,
            known_third_party=self.known_third_party,
            defer_formatting=self.defer_formatting,
            formatter_cwd=self.run_context.formatter_cwd,
            **_model_formatter_arguments(
                self,
                custom_formatters=self.custom_formatter,
                backend=self.data_model_type,
                is_multi_module_output=is_multi_module_output,
            ),
        )

    @staticmethod
    def _stdout_model_fingerprint(model: DataModel) -> HashableComparable:
        """Return the final rendered definition without using the pre-processing dedup cache."""
        return _stdout_repair.stdout_model_fingerprint(model)

    @staticmethod
    def _find_shadowed_stdout_models(
        contexts: list[ModuleContext],
        results: dict[ModulePath, Result],
        binding_context: StdoutBindingContext,
    ) -> set[DataModel]:
        """Return generated models hidden by a later import in concatenation order."""
        context_by_module = {ctx.module: ctx for ctx in contexts}
        generated_names = binding_context.models_by_name.keys()
        last_model_binding: dict[str, DataModel | None] = {}
        normalized_to_module = {
            normalized_path(module, treat_dot_as_module=binding_context.treat_dot_as_module): module
            for module in results
        }
        for normalized_module in sorted(normalized_to_module):
            module = normalized_to_module[normalized_module]
            if (ctx := context_by_module.get(module)) is None:
                continue
            for name in chain(
                _iter_import_bindings(binding_context.common_imports),
                _iter_import_bindings(ctx.imports),
            ):
                if name in generated_names:
                    last_model_binding[name] = None
            for model in ctx.models:
                last_model_binding[model.class_name] = model

        return {
            model
            for name, binding in last_model_binding.items()
            if binding is None
            for _, model in binding_context.models_by_name[name]
        }

    @staticmethod
    def _find_stdout_defect_models(
        contexts: list[ModuleContext],
        results: dict[ModulePath, Result],
        common_imports: Imports,
        *,
        with_import: bool,
        treat_dot_as_module: bool | None,
    ) -> set[DataModel]:
        """Return final models involved in an unusable concatenated stdout result."""
        nonempty_contexts = [ctx for ctx in contexts if ctx.models]
        live_models = [model for ctx in nonempty_contexts for model in ctx.models]
        defect_models: set[DataModel] = set()
        models_by_name: defaultdict[str, list[tuple[ModulePath, DataModel]]] = defaultdict(list)
        for ctx in nonempty_contexts:
            for model in ctx.models:
                models_by_name[model.class_name].append((ctx.module_key, model))

        if len(nonempty_contexts) > 1:
            for bindings in models_by_name.values():
                if len({module for module, _ in bindings}) == 1:
                    continue
                if len({Parser._stdout_model_fingerprint(model) for _, model in bindings}) > 1:
                    defect_models.update(model for _, model in bindings)

            # Concatenated modules share one namespace. Reject a result when a
            # later import hides a generated model binding.
            if with_import:
                defect_models.update(
                    Parser._find_shadowed_stdout_models(
                        nonempty_contexts,
                        results,
                        StdoutBindingContext(
                            common_imports,
                            models_by_name,
                            treat_dot_as_module,
                        ),
                    )
                )

        result_bodies = [result.body for result in results.values() if result.body]
        if (
            any(_TOP_LEVEL_RELATIVE_IMPORT_PATTERN.search(body) for body in result_bodies)
            or sum(bool(_TOP_LEVEL_FUTURE_IMPORT_PATTERN.search(body)) for body in result_bodies) > 1
        ):
            defect_models.update(live_models)
        return defect_models

    def _get_source_data_fingerprint(self) -> bytes | None:
        """Hash parsed root and reference data without allocating one serialized copy."""
        return _stdout_repair.get_source_data_fingerprint(self)

    def _inspect_invalid_dotted_stdout(
        self,
        contexts: list[ModuleContext],
        sorted_data_models: SortedDataModels,
        config: ParseConfig,
        results: dict[ModulePath, Result],
    ) -> None:
        """Record a narrow repair plan after every module transformation has completed."""
        _stdout_repair.inspect_invalid_dotted_stdout(self, contexts, sorted_data_models, config, results)

    def _apply_forced_invalid_dotted_stdout_repair(
        self,
        module_models: ModuleModels,
        module_split_mode: ModuleSplitMode | None,
    ) -> bool:
        """Apply the repair roots proven necessary by a completed legacy pass."""
        return _stdout_repair.apply_forced_invalid_dotted_stdout_repair(self, module_models, module_split_mode)

    def _build_module_structure(
        self,
        sorted_data_models: SortedDataModels,
        module_split_mode: ModuleSplitMode | None,
        all_exports_scope: AllExportsScope | None,
        model_identities: Mapping[DataModel, str] | None = None,
    ) -> tuple[
        ModuleModels,
        set[ModulePath],
        ForwarderMap,
        dict[DataModel, tuple[ModulePath, list[DataModel]]],
        dict[str, str],
        Mapping[DataModel, str] | None,
    ]:
        """Build module structure from sorted models.

        Reuse compares the tags of discriminated unions as their mappings give them before any model is merged,
        since merging redirects the variants of a union to models that its mapping does not name. The reference path
        of each model (``model_identities``, for the model metadata) is returned with the model that replaces it.
        """
        state = _StructureState(
            sorted_data_models, module_split_mode, all_exports_scope, model_identities=model_identities
        )
        self.__runner().run_steps(STRUCTURE_BODY, self, state)
        return (
            state.module_models,
            state.internal_modules,
            state.forwarder_map,
            state.model_to_module_models,
            state.model_path_to_module_name,
            state.model_identities,
        )

    def _process_single_module(  # noqa: PLR0917
        self,
        module_: ModulePath,
        models: list[DataModel],
        results: dict[ModulePath, Result],
        config: ParseConfig,
        internal_modules: set[ModulePath],
        model_path_to_module_name: dict[str, str],
        require_update_action_models: list[str],
        unused_models: list[DataModel],
    ) -> ModuleContext:
        imports = Imports(self.use_exact_imports)
        module, is_init = _resolve_module_file(module_, results)
        module_name = dotted_module(module_)
        # Tree-scope reuse creates synthetic models without a file_path. Keep
        # their ownership in this module for relative import planning without
        # changing the file path used by generated filename headers.
        for model in models:
            _assign_module_name(model_path_to_module_name, model, module_name, keep=True)
        all_module_fields = {field.name for model in models for field in model.fields if field.name is not None}
        scoped_model_resolver = scheme_resolver(
            "imported-name", target_python_version=self.target_python_version, exclude_names=all_module_fields
        )
        state = _ModuleState(
            is_init=is_init,
            model_list=models,
            imports=imports,
            scoped_model_resolver=scoped_model_resolver,
            all_module_fields=all_module_fields,
            config=config,
            internal_modules=internal_modules,
            model_path_to_module_name=model_path_to_module_name,
            require_update_action_models=require_update_action_models,
            unused_models=unused_models,
        )
        self.__runner().run_steps(MODULE_BODY, self, state)
        self._prepared_modules.append(_PreparedModule.of(state))
        return ModuleContext(module, module_, state.model_list, is_init, imports, scoped_model_resolver)

    def _finalize_structured_imports(self, contexts: list[ModuleContext]) -> None:
        """Resolve aliases introduced after generic base classes are applied."""
        has_structured_imports = self._has_bound_python_types or self._has_runtime_expressions
        if not has_structured_imports and not self._constrained_decimal_alias_model_ids:
            return
        if models := [
            model for ctx in contexts for model in ctx.models if id(model) in self._constrained_decimal_alias_model_ids
        ]:
            has_structured_imports = (
                normalize_default_value_constraints(
                    self, models, data_type_manager=self.data_type_manager, import_overrides=self._import_overrides
                )
                or has_structured_imports
            )
        if not has_structured_imports:
            return
        for ctx in contexts:
            all_module_fields = {field.name for model in ctx.models for field in model.fields if field.name is not None}
            alias_shadowed_imports(
                self,
                ctx.models,
                all_module_fields,
                module_imports=ctx.imports,
            )

    def _merge_runtime_expression_imports(
        self,
        contexts: list[ModuleContext],
        model_imports: dict[DataModel, tuple[Import, ...]],
    ) -> None:
        """Merge producer-registered imports only on the runtime-expression path.

        A model whose output takes no deserialized default value (``SUPPORTS_DESERIALIZED_DEFAULT_VALUES``, a
        TypedDict) and a type alias (``IS_ALIAS``) write no field default, so they add none of the imports that only a
        default of their fields names.
        """
        if not self._has_runtime_expressions:
            return
        for ctx in contexts:
            for model in ctx.models:
                runtime_imports: list[Import] = []
                for field, hint_type in _hint_data_types(model):
                    unwritten = (
                        ()
                        if model.SUPPORTS_DESERIALIZED_DEFAULT_VALUES and not model.IS_ALIAS
                        else runtime_expression_imports(field.default)
                    )
                    runtime_imports.extend(
                        import_ for import_ in field.runtime_expression_imports if import_ not in unwritten
                    )
                    for data_type in hint_type.all_data_types:
                        runtime_imports.extend(data_type.runtime_expression_imports)
                if runtime_imports:
                    model_imports[model] = (*model_imports[model], *runtime_imports)
                    self._import_ledger.append(
                        ctx.imports, runtime_imports, ImportProducer("runtime-expressions", model)
                    )

    def _prepare_schema_runtime_validation_module_code(self, contexts: list[ModuleContext]) -> None:
        """Plan opt-in module helpers before their imports are collected."""
        for ctx in contexts:
            self.data_model_type.prepare_module_code(ctx.models)

    def _sync_schema_runtime_validation_module_imports(
        self,
        contexts: list[ModuleContext],
        model_imports: dict[DataModel, tuple[Import, ...]],
    ) -> None:
        """Merge imports added by module planning into finalized module imports."""
        for ctx in contexts:
            for model in ctx.models:
                prepared_imports = model.imports
                self._import_ledger.append(
                    ctx.imports,
                    [import_ for import_ in prepared_imports if import_ not in model_imports[model]],
                    ImportProducer("schema-validators", model),
                )
                model_imports[model] = prepared_imports

    def _finalize_modules(
        self,
        contexts: list[ModuleContext],
        unused_models: list[DataModel],
        model_to_module_models: dict[DataModel, tuple[ModulePath, list[DataModel]]],
        module_to_import: dict[ModulePath, Imports],
        forwarder_map: ForwarderMap,
        *,
        with_import: bool,
        config: ParseConfig,
        internal_modules: set[ModulePath],
        model_path_to_module_name: dict[str, str],
    ) -> None:
        """Finish the render preparation of every module and collect the imports of each module.

        The pipeline runs it after the generic base class, the decision phase and the render preparation of each
        module, which ``_process_single_module`` hands over.
        """
        state = _FinalizeState(
            contexts,
            unused_models,
            model_to_module_models,
            module_to_import,
            forwarder_map,
            with_import,
            config,
            internal_modules,
            model_path_to_module_name,
        )
        memo = self.generation_store._memo  # noqa: SLF001
        current = {RENDER_READY: RenderReady(type(self), memo), PARSE_MEMO: memo}
        with context_values({variable: value for variable, value in current.items() if variable.get() is None}):
            self.__runner().run_steps(FINALIZE_SEGMENTS, self, state)

    def _check_model_inheritance(self, contexts: Sequence[ModuleContext]) -> None:
        """Reject invalid builtin inheritance; an existing topological order needs no DFS."""
        _inheritance_check.check_model_inheritance(self, contexts)

    def _join_base_rules(self, modules: Sequence[Sequence[DataModel]]) -> None:
        """Make each class of ``modules`` check the schema validator rules its bases check; other formats have none."""

    def _nested_model_default_factory_decision(
        self,
        modules: Sequence[Sequence[DataModel]],
        config: ParseConfig,
    ) -> NestedFactoryMetadata:
        """Decide the declaration order and the reference cycles that the nested models' default factories read.

        ``modules`` are the model lists the modules write, in order; a model's position is its index in its list.
        """
        recursive_keys_by_model: dict[ModelKey, frozenset[ModelKey]] = {}
        if self._recursion_facts["require_update"]:
            snapshot = GraphSnapshot.NESTED_MODEL_DEFAULT_FACTORIES
            keyed = keyed_models((model for models in modules for model in models), snapshot.value)
            index = self.generation_store.index
            graph = index.reference_graph(snapshot, keyed)
            for component in graph.circular_components((EdgeKind.REFERENCE,)):
                recursive_keys = frozenset(component)
                recursive_keys_by_model.update(dict.fromkeys(recursive_keys, recursive_keys))
        order = {
            id(model): (module_index, model_index, deferred)
            for module_index, models in enumerate(modules)
            for deferred in (
                self.target_python_version.has_native_deferred_annotations
                and not self._writes_module_future_annotations(list(models), config),
            )
            for model_index, model in enumerate(models)
        }
        return NestedFactoryMetadata(order, recursive_keys_by_model)

    def _set_nested_model_default_factory_metadata(self, contexts: list[ModuleContext]) -> None:  # noqa: PLR6301
        """Publish the nested-factory decision of render preparation on the models of every module.

        The models that render without frozen plans (GraphQL unions, custom output models) read it from here on (row
        ``legacy.L-NF`` of ``model/_render_plan.py``).
        """
        metadata = cast("RenderReady", RENDER_READY.get()).nested_factories
        for ctx in contexts:
            _set_nested_model_default_factory_order(ctx.models, cast("NestedFactoryMetadata", metadata))

    def _generate_module_output(  # noqa: PLR0917
        self,
        ctx: ModuleContext,
        config: ParseConfig,
        contexts: list[ModuleContext],
        forwarder_map: ForwarderMap,
        require_update: Collection[ModelKey],
        future_imports_str: str,
        shared_imports_str: str,
        texts: Sequence[str],
    ) -> Result | None:
        """Generate output for a single module.

        Its header names the input file of its first model, which a module that --rename-submodules-hidden-by-classes
        renamed keeps (``_renamed_module_inputs``). ``shared_imports_str`` is what every module writes of the imports
        all modules share (``ModuleImportLedger.rendered``). ``texts`` are the rendered models of the module
        (``_decide_module_texts``).
        """
        result: list[str] = []
        export_imports: Imports | None = None
        module_future_imports_str = self._get_module_future_imports(ctx, config, future_imports_str)

        if (scope := config.all_exports_scope) is not None and is_package_init(ctx.module[-1]):
            export_imports = self._init_export_imports(
                ctx.module, contexts, scope, config, set(_init_exports.exported_names(ctx.models))
            )

        if ctx.models:
            if config.with_import:
                module_imports = self._import_ledger.rendered(ctx.imports)
                self._reject_unimportable_imports(ctx.module, module_imports, is_init=ctx.is_init)
                self._record_written_imports(ctx.module, module_imports)
                import_parts = [s for s in [module_future_imports_str, shared_imports_str, str(module_imports)] if s]
                result += [*import_parts, "\n"]

            if export_imports:
                self._reject_unimportable_imports(ctx.module, export_imports, is_init=True)
                self._record_written_imports(ctx.module, export_imports)
                result += [str(export_imports), ""]
                for name in _init_exports.exported_names(ctx.models):
                    export_imports.add_export(name)
                result += [export_imports.dump_all(multiline=True) + "\n"]

            module_code = self.data_model_type.render_module_code(ctx.models)
            if module_code and (bindings := builtin_name_bindings(self._import_ledger, ctx.imports)):
                module_code = _bind_bare_loads(module_code, bindings)
            if module_code:
                module_code_insertion_index = self.data_model_type.get_module_code_insertion_index(ctx.models)
                if module_code_insertion_index:
                    result += [
                        _joined_models(texts[:module_code_insertion_index]),
                        "",
                        "",
                        module_code,
                        "",
                        _joined_models(texts[module_code_insertion_index:]),
                    ]
                else:
                    result += [module_code, "", _joined_models(texts)]
            else:
                result += [_joined_models(texts)]

            result += self.__get_resolve_reference_action_parts(
                ctx.models,
                require_update,
                use_deferred_annotations=config.use_deferred_annotations,
            )

        if not result and ctx.module_key in forwarder_map:
            result = [
                self.__generate_forwarder_content(
                    ctx.module_key, forwarder_map[ctx.module_key].names, is_init=ctx.is_init, written_module=ctx.module
                )
            ]

        if not result and not ctx.is_init:
            return None

        file_path = ctx.models[0].file_path if ctx.models else None
        return Result(
            body=self._formatted_body("\n".join(result), config),
            future_imports=module_future_imports_str,
            source=None if file_path is None else self._renamed_module_inputs.get(file_path, file_path),
        )

    def _reject_unimportable_imports(self, module: ModulePath, imports: Imports, *, is_init: bool) -> None:
        """Refuse the import block of ``module`` where it names a module Python cannot import by that name."""
        reject_unimportable_imports(
            module,
            imports,
            is_init=is_init,
            target_python_version=self.target_python_version,
            treat_dot_as_module=self.treat_dot_as_module is True,
        )

    def _record_written_imports(self, module: ModulePath, imports: Imports) -> None:
        """Keep the imports that the file at ``module`` writes, for the import check of the rendered modules."""
        self._written_imports.append((module, imports))

    @property
    def _import_cycle_seeds(self) -> ImportCycleSeeds:
        """What an earlier attempt of the run found to fail as the output is imported (``check_import_reads``)."""
        return self.run_context.import_cycle_seeds

    def _generate_empty_init_exports(
        self,
        results: dict[ModulePath, Result],
        contexts: list[ModuleContext],
        config: ParseConfig,
        future_imports_str: str,
        shared_imports_str: str,
    ) -> None:
        if (scope := config.all_exports_scope) is None:  # pragma: no cover - not proven unreachable
            return
        processed_init_modules = {ctx.module for ctx in contexts if is_package_init(ctx.module[-1])}
        for init_module, init_result in list(results.items()):
            if not is_package_init(init_module[-1]) or init_module in processed_init_modules or init_result.body:
                continue
            if (export_imports := self._init_export_imports(init_module, contexts, scope, config, set())) is None:
                continue
            self._reject_unimportable_imports(init_module, export_imports, is_init=True)
            self._record_written_imports(init_module, export_imports)
            import_parts = [s for s in [future_imports_str, shared_imports_str] if s] if config.with_import else []
            parts = import_parts + (["\n"] if import_parts else [])
            parts += [str(export_imports), "", export_imports.dump_all(multiline=True)]
            results[init_module] = Result(
                body=self._formatted_body("\n".join(parts), config),
                future_imports=future_imports_str,
            )

    def _init_export_imports(
        self,
        module: ModulePath,
        contexts: list[ModuleContext],
        scope: AllExportsScope,
        config: ParseConfig,
        reserved: set[str],
    ) -> Imports | None:
        """Return the imports by which the ``__init__.py`` of ``module`` exports its subpackages' models, or None.

        Names that collide with each other or with ``reserved`` are resolved by ``--all-exports-collision-strategy``.
        """
        return _init_exports.init_export_imports(self, module, contexts, scope, config, reserved)

    def _formatted_body(self, body: str, config: ParseConfig) -> str:
        """Return a module body formatted by the run's code formatter, or as it is without one."""
        if not config.code_formatter:
            return body
        return _format_body_safe(body, config.code_formatter, generated_code=self._uses_standard_generation_templates)

    @staticmethod
    def _field_metadata(field: DataModelFieldBase, *, is_root_model: bool = False) -> ModelFieldMetadata:
        source_name = next((name for name in (field.original_name, field.alias, field.name) if name is not None), "")
        if is_root_model:
            # RootModel renderers use root rather than the IR's synthetic field name.
            name = alias = "root"
        else:
            name = field.name if field.name is not None else source_name
            alias = field.alias if field.alias is not None else source_name
        return {
            "name": name,
            "alias": alias,
            "original_name": field.original_name,
            "type": field.type_hint,
            "required": field.required,
        }

    @classmethod
    def _model_metadata(
        cls, model: DataModel, source: DataModel, module: ModulePath, identity: str, input_document: str | None
    ) -> GeneratedModelMetadata:
        """Describe a generated model by the JSON Pointer location of the schema object it is built from.

        ``source`` is the model parsed from that schema object: ``model`` itself, or the duplicate that the empty
        subclass ``--reuse-model`` writes replaces. A model without a location (GraphQL input, or a schema object a
        custom parser built) keeps its reference path. The document of the one input file is named ``#``
        (``input_document``, see ``_metadata_location``).
        """
        title = source.extra_template_data.get("title")
        location = location_of(source.reference)
        source_ref = _metadata_location(named_location(location, identity), input_document)
        source_path = _source_path_from_reference_path(source_ref) if location is None else list(location.tokens)
        return {
            "class_name": model.class_name,
            "name": model.name,
            "module": dotted_module(module),
            "source_ref": source_ref,
            "source_path": source_path,
            "title": title if isinstance(title, str) else None,
            "fields": [cls._field_metadata(field, is_root_model=model.IS_ROOT_MODEL) for field in model.fields],
        }

    def _build_model_metadata(
        self,
        contexts: list[ModuleContext],
        model_identities: Mapping[DataModel, str],
    ) -> tuple[ModelMetadata, tuple[str, ...]]:
        """Return the metadata of the emitted models and, in the same order, their redacted identity paths.

        The empty subclass that ``--reuse-model`` writes in place of a duplicate is described by the duplicate. The
        locations and the identity paths name the document of the one input file ``#`` alike.
        """
        from datamodel_code_generator.model_metadata import model_metadata_payload  # noqa: PLC0415

        replaced = {id(model.reference): model for model in model_identities}
        models = [
            (model, source, ctx.module)
            for ctx in contexts
            for model in ctx.models
            if (source := model if (reused := model.reused_reference) is None else replaced.get(id(reused), model))
            in model_identities
        ]
        input_document = self._input_file_document()
        return (
            model_metadata_payload([
                self._model_metadata(model, source, module, model_identities[source], input_document)
                for model, source, module in models
            ]),
            tuple(
                _metadata_location(redact_reference(model_identities[source]), input_document)
                for _, source, _ in models
            ),
        )

    def _input_file_document(self) -> str | None:
        """Return the name reference paths give the document of the one input file, or None for any other input.

        A file is read by the parser, or, when its input type was detected, handed over as its text with its name
        (``diagnostic_source_path``).
        """
        if isinstance(self.source, Path) and not self.source.is_dir():
            return self.source.relative_to(self.base_path).as_posix()
        if isinstance(self.source, str) and (path := self.run_context.diagnostic_source_path) is not None:
            return path.as_posix()
        return None

    def _close_http_fetch_session(self) -> None:
        """Close and discard the parser-scoped HTTP session without masking parser results."""
        if (session := self._http_fetch_session) is None:
            return
        self._http_fetch_session = None
        with contextlib.suppress(Exception):
            session.close()

    def _dispose(self) -> None:
        """Break reference cycles in the parsed object graph.

        Models, fields, data types, and references point at each other in
        cycles, which keeps the whole graph alive until a full garbage
        collection pass. Severing the back references lets ordinary reference
        counting reclaim the graph as soon as the parser is dropped, which
        matters for processes that call generate() repeatedly.
        """
        self._close_http_fetch_session()
        self.generation_store._dispose(self.model_resolver.references.values())  # noqa: SLF001
        self.model_resolver.references.clear()
        self._reset_local_source_cache()
        self._schema_graph = None

    def dispose(self) -> None:
        """Release parser-owned resources after a facade-managed run."""
        self._dispose()

    def _is_root_model(self, model: DataModel) -> bool:
        """Return whether model uses the configured root model representation."""
        return isinstance(model, self.data_model_root_type)

    def _root_model_form(self, model: DataModel) -> _shared.RootModelForm | None:
        """Return how model is a root model: in the configured representation, as a root model class, or not at all.

        A root the configured representation cannot write, such as a constrained root under
        ``--use-root-model-type-alias``, is written as a root model class instead (``_concrete_root_model_type``,
        ``write_rule_aliases_as_classes``). A model that keeps a root model class as its base
        (``root_model_base_hold``) is one to Pydantic too, so a chain of such models is read through its bases. The
        readers that keep a root model out of a role only an object model takes, a base of a model Pydantic refuses as
        its subclass or the user of a generated base class, read both forms. A chain that comes back to a model it
        passed (an inheritance cycle) reaches no root model class.
        """
        if self._is_root_model(model):
            return "configured"
        passed: set[int] = set()
        while id(model) not in passed:
            passed.add(id(model))
            if model.IS_ROOT_MODEL:
                return "class"
            reference = next((base.reference for base in model.base_classes if base.reference is not None), None)
            if (
                reference is None
                or not isinstance(base_model := reference.source, DataModel)
                or _shared.root_model_base_hold(
                    model,
                    base_model,
                    configured=self._is_root_model(base_model),
                    fieldless_children=self.keep_root_model_bases_of_fieldless_children,
                    data_type_manager=self.data_type_manager,
                )
                != "base"
            ):
                return None
            model = base_model
        return None

    def _reset_local_source_cache(self) -> None:
        self._cache_local_sources = False
        self._local_source_cache = None

    def _report_parse_diagnostics(self) -> None:
        """Report diagnostics collected while parsing the input schema."""

    def _records_naming_claims(self) -> bool:
        """Return whether L1 records the naming frames and claims of the models, which a naming rule reads."""
        return not self._naming_rules.legacy

    def _start_naming_frames(self) -> None:
        """Open the naming frames before L1 when it records them, and let the resolver record the names models ask."""
        self._naming_frames = NamingFrames() if self._records_naming_claims() else None
        self.model_resolver._records_name_requests = self._naming_frames is not None  # noqa: SLF001

    def _run_with_suppressed_warnings(self, callback: Callable[[], None]) -> None:  # noqa: PLR6301
        """Invoke one retry hook without repeating user-visible warnings."""
        with quiet():
            callback()

    def parse(  # noqa: PLR0917
        self,
        with_import: bool | None = True,  # noqa: FBT001, FBT002
        format_: bool | None = True,  # noqa: FBT001, FBT002
        settings_path: Path | None = None,
        disable_future_imports: bool = False,  # noqa: FBT001, FBT002
        all_exports_scope: AllExportsScope | None = None,
        all_exports_collision_strategy: AllExportsCollisionStrategy | None = None,
        module_split_mode: ModuleSplitMode | None = None,
        collect_model_metadata: bool = False,  # noqa: FBT001, FBT002
    ) -> str | dict[tuple[str, ...], Result]:
        """Parse schema and generate code, returning single file or module dict."""
        parsed_roots_restarted()
        suppress_parse_warnings = self.run_context.suppress_parse_warnings
        run: _PipelineRun[ParseConfig, ModuleContext, Result] = _PipelineRun(
            _ParseArgs(
                with_import,
                format_,
                settings_path,
                disable_future_imports,
                all_exports_scope,
                all_exports_collision_strategy,
                module_split_mode,
                collect_model_metadata,
            ),
            suppress_parse_warnings=suppress_parse_warnings,
            suppress_settle_diagnostics=_state.settle_diagnostics_suppressed(
                suppress_parse_warnings=suppress_parse_warnings
            ),
            default_build_code_formatter=Parser._build_code_formatter,
            result_type=Result,
        )
        with (
            context_values({
                SCHEMA_GRAPH: self._schema_graph,
                RENDER_READY: RenderReady(type(self), self.generation_store._memo),  # noqa: SLF001
                PARSE_MEMO: self.generation_store._memo,  # noqa: SLF001
                PARSE_CALLER: parse_caller(),
                PATTERN_SEARCH: _pydantic_core_search if self.untrusted_input else None,
                _intersection.KEEPS_RULE_PARTS: self.generate_schema_validators,
            }),
            yaml_number_reading(as_text=True) if self.read_yaml_1_1_numbers_as_text else contextlib.nullcontext(),
        ):
            self.__runner().run_steps(PIPELINE, self, run)
        return run.output

    def __runner(self) -> Runner:
        """Return a runner of the pipeline tables for this parser."""
        return Runner(self.__enter_phase)

    def __enter_phase(self, phase: Phase) -> None:
        """Mark that the pipeline enters ``phase`` on the generation store."""
        self.generation_store.enter_phase(phase)
