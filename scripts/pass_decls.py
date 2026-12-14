"""What each pass of ``Parser.parse()`` reads and writes, in today's execution order, and the labels of its tables.

One ``PassDecl`` per pass: the methods and named steps of ``parser/base.py`` that the pipeline tables of ``Parser``
(``parser/_passes/_tables.py``) run, joined to their ``PassSpec`` by name. ``reads`` and ``writes`` use the facts of
``scripts/fact_tables.py``. The test suite runs every pass inside the scope of its declaration
(``tests/checks/finality.py``), where ``DATAMODEL_CODE_GENERATOR_CHECK_FACT_FINALITY`` checks the writes against it and
a pass trace records the pass. The writes of ``fact`` rows are checked at run time, and heki's ``pass:<name>``
boundaries (``scripts/build_heki_contracts.py``) check the writes of the calls heki resolves; reads and the writes of
presentation rows are declared from the code; ``after`` edges order the passes whose facts conflict
(``scripts/check_pass_pipeline.py:check_order``). ``PASS_DECLS`` lists every declaration in execution order and is the
source of the generated pass table in ``docs/architecture.md``; ``DECISION_DECLS`` declares the decisions of the
decision registries (``parser/_phases.py``) by name. Building a declaration refuses a repair without ``removed_by`` and
a setup, check or bookkeeping pass that writes facts (a check may write ``STDERR``, the warnings it emits); building
``PASS_DECLS`` refuses a name declared twice and a phase that goes back in execution order.

The tables carry no label that only the checks read: ``BOUNDARY_BEFORE`` names the segments that enter a boundary and
``HOOK_BODIES`` the table that the default implementation of each hook runs.
"""

from __future__ import annotations

from enum import Enum, unique
from typing import Final, NamedTuple

from typing_extensions import final

from datamodel_code_generator._records import record  # noqa: PLC2701
from datamodel_code_generator.parser._facts import Phase  # noqa: PLC2701
from scripts.fact_tables import Fact, RenderFact

__all__ = [
    "ASSIGN_FORWARD_REFERENCE_FIELDS",
    "BOUNDARY_BEFORE",
    "COLLECT_LIVE_MODELS",
    "CONSTRAIN_FIELDS_BY_THEIR_REFERENCE_SITES",
    "DECISION_DECLS",
    "FINALIZE_RENDERED_NULLABILITY",
    "FIX_CONSTRUCTOR_FIELD_ORDERING",
    "FIX_CONSTRUCTOR_FIELD_ORDERING_EARLY",
    "FIX_TAG_OPT_OUT_FIELD_ORDERING",
    "FLATTEN_CONFLICTING_FINAL_LAYOUTS",
    "FLATTEN_NARROWED_INHERITED_FIELDS",
    "HOOK_BODIES",
    "KEEP_STRING_ALIAS_NAMES_OUT_OF_UNION_OPERATOR",
    "NAME_MODELS",
    "PASS_DECLS",
    "REJECT_LONE_SURROGATES_PYDANTIC_READS",
    "RENAME_SUBMODULES_HIDDEN_BY_CLASSES",
    "REPLACE_MERGED_UNIQUE_LIST_TO_SET",
    "REPLACE_UNHASHABLE_UNIQUE_SET_TO_LIST",
    "SETTLE_MODULE_UNUSED_MODELS",
    "SET_VALIDATE_DEFAULT_ON_FIELDS",
    "TYPE_USERS_OF_LOOPING_REF_CHAINS_BY_ANY",
    "UNBIND_HIDDEN_TYPE_FIELDS",
    "UPDATE_TYPE_ALIASES",
    "WARN_REQUIRED_ASSIGNMENTS_AFTER_DEFAULTS",
    "WRITE_PLAIN_ALIASES_FOR_RECURSIVE_MODELS",
    "After",
    "Boundary",
    "PassDecl",
    "PassKind",
    "Scope",
    "in_execution_order",
]


@unique
class Scope(Enum):
    """Whether a pass runs once over every model or once per output module over the models of that module."""

    GLOBAL = "global"
    MODULE = "module"


@unique
class PassKind(Enum):
    """What a pass does with the model graph."""

    TRANSFORM = "transform"
    """Changes model facts."""
    PLAN = "plan"
    """Writes a plan or snapshot that later passes read."""
    REPAIR = "repair"
    """Fixes results built from facts that changed later; ``removed_by`` names the change that removes it."""
    CHECK = "check"
    """Reads only: raises errors and emits warnings."""
    SETUP = "setup"
    """Prepares run configuration and per-run state; writes no fact."""
    BOOKKEEPING = "bookkeeping"
    """Keeps caches and local snapshots; writes no fact."""


class After(NamedTuple):
    """An explicit order edge: the pass runs after ``pass_name`` for ``reason``."""

    pass_name: str
    reason: str


_NO_WRITE_KINDS: Final = frozenset({PassKind.SETUP, PassKind.CHECK, PassKind.BOOKKEEPING})
_CHECK_WRITES: Final = frozenset({RenderFact.STDERR})
"""What a check pass may write: the warnings it emits."""


@final
@record
class PassDecl:
    """The declaration of one pass: its phase and scope, and the facts it reads and writes."""

    name: str
    phase: Phase
    scope: Scope
    kind: PassKind
    reads: frozenset[Fact | RenderFact] = frozenset()
    writes: frozenset[Fact | RenderFact] = frozenset()
    after: tuple[After, ...] = ()
    removed_by: str | None = None
    target: Phase | None = None
    """The phase the pass moves to once the change named in its summary lands."""
    summary: str = ""
    condition: str = ""
    """When the pipeline runs the pass; empty when it always does."""
    module: str = ""
    """The module that defines a decision, as its path below ``src/datamodel_code_generator``."""
    writer_methods: tuple[str, ...] = ()
    """The methods of the decision writer (``parser/_phases.py:_DecisionWriter``) a decision writes through, which no
    other module calls (heki's contracts, ``scripts/build_heki_contracts.py``, which every decision's ``module`` and
    writes are required for; a public method no decision names is the decision phase's)."""

    def __post_init__(self) -> None:
        """Refuse a repair without its removal, and a setup, check or bookkeeping pass that writes facts."""
        if self.kind is PassKind.REPAIR and not self.removed_by:
            msg = f"repair pass {self.name} must name the change that removes it"
            raise ValueError(msg)
        allowed = _CHECK_WRITES if self.kind is PassKind.CHECK else frozenset()
        if self.kind in _NO_WRITE_KINDS and self.writes - allowed:
            msg = f"{self.kind.value} pass {self.name} must not write facts"
            raise ValueError(msg)


def in_execution_order(*declarations: PassDecl) -> tuple[PassDecl, ...]:
    """Return the declarations, refusing a name declared twice and a phase that goes back in execution order."""
    problems: list[str] = []
    seen: set[str] = set()
    previous = None
    for decl in declarations:
        if decl.name in seen:
            problems.append(f"{decl.name} is declared twice")
        seen.add(decl.name)
        if previous is not None and decl.phase.value < previous.phase.value:
            problems.append(f"{decl.name} runs in {decl.phase.name}, before {previous.name} in {previous.phase.name}")
        previous = decl
    if problems:
        raise ValueError("\n".join(problems))
    return declarations


def _facts(*members: Fact | RenderFact) -> frozenset[Fact | RenderFact]:
    return frozenset(members)


REFRESH_CUSTOM_TEMPLATE_PATHS = PassDecl(
    "refresh_custom_template_paths",
    Phase.PARSE,
    Scope.GLOBAL,
    PassKind.SETUP,
    summary="Clears the template lookups of the custom template directory.",
    condition="custom_template_dir",
)
SET_TYPED_EXTRA_ANNOTATION_MODE = PassDecl(
    "set_typed_extra_annotation_mode",
    Phase.PARSE,
    Scope.GLOBAL,
    PassKind.SETUP,
    summary="Chooses how typed extra items are annotated.",
)
PARSE_RAW = PassDecl(
    "parse_raw",
    Phase.PARSE,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    writes=_facts(*Fact, RenderFact.MODEL_ORDER, RenderFact.CLASS_NAMES, RenderFact.PLANS),
    summary=(
        "L0 and L1, the parser subclass hook: builds and registers every model. An OpenAPI parse under `--open-enums "
        "responses` walks the sides the operations of the input documents prepared before the first schema parse "
        "reach (`_usage_sides`): the one input, or every input under `--read-refs-in-their-resources`."
    ),
)
INDEX_CONST_NARROWED_VALUES = PassDecl(
    "index_const_narrowed_values",
    Phase.PARSE,
    Scope.GLOBAL,
    PassKind.BOOKKEEPING,
    reads=_facts(Fact.FIELD_TYPES),
    summary="Indexes the data types whose value a const narrows, by data type.",
)

SETTLE_YIELDING_NAMES = PassDecl(
    "settle_yielding_names",
    Phase.SETTLE,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(RenderFact.CLASS_NAMES),
    writes=_facts(RenderFact.CLASS_NAMES, RenderFact.PLANS),
    summary=(
        "Gives the names that yield to --model-name-map their final form, and records the reuse groups plan: the"
        " models whose names yield, and the site models, yield the canonical place of a group of duplicates."
    ),
)
NAME_MODELS = PassDecl(
    "name_models",
    Phase.SETTLE,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(RenderFact.CLASS_NAMES),
    writes=_facts(RenderFact.CLASS_NAMES, RenderFact.PLANS),
    after=(After("settle_yielding_names", "plans the names the yielding names leave"),),
    summary=(
        "Plans the names of the models after their last claim (parser/_naming.py:NamingPlan), which L3 reads for the"
        " name a model was numbered from; under the legacy policy the plan is empty and no model is renamed."
    ),
)
REPORT_PARSE_DIAGNOSTICS = PassDecl(
    "report_parse_diagnostics",
    Phase.SETTLE,
    Scope.GLOBAL,
    PassKind.CHECK,
    writes=_facts(RenderFact.STDERR),
    summary="Reports dangling references and other parse diagnostics (parser hook).",
)
WARN_ABOUT_UNMATCHED_MODEL_NAME_KEYS = PassDecl(
    "warn_about_unmatched_model_name_keys",
    Phase.SETTLE,
    Scope.GLOBAL,
    PassKind.CHECK,
    writes=_facts(RenderFact.STDERR),
    reads=_facts(RenderFact.CLASS_NAMES),
    after=(After("report_parse_diagnostics", "parse diagnostics are reported first"),),
    condition="no earlier parse of the generation run reported the settle diagnostics",
)
PREPARE_PARSE_CONFIG = PassDecl(
    "prepare_parse_config",
    Phase.SETTLE,
    Scope.GLOBAL,
    PassKind.SETUP,
)
SORT_DATA_MODELS = PassDecl(
    "sort_data_models",
    Phase.SETTLE,
    Scope.GLOBAL,
    PassKind.PLAN,
    reads=_facts(Fact.BASES, Fact.FIELD_TYPES, RenderFact.MODEL_ORDER),
    writes=_facts(RenderFact.MODEL_ORDER, RenderFact.PLANS),
    summary="Orders models by dependency and lists those that need forward-reference updates.",
    after=(
        After("settle_yielding_names", "both write plans; the recursion facts are listed for the named models"),
        After("name_models", "both write plans; the recursion facts are listed for the named models"),
    ),
)
RECORD_SOURCE_REFERENCE_PATHS = PassDecl(
    "record_source_reference_paths",
    Phase.SETTLE,
    Scope.GLOBAL,
    PassKind.BOOKKEEPING,
    reads=_facts(RenderFact.MODEL_ORDER),
    condition="collect_model_metadata",
)
SORT_BASE_CLASSES_FOR_MRO = PassDecl(
    "sort_base_classes_for_mro",
    Phase.SETTLE,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.BASES, RenderFact.MODEL_ORDER),
    writes=_facts(Fact.BASES),
    after=(After("sort_data_models", "the model order reads the bases as parsed; the MRO order of bases follows it"),),
)

GROUP_MODELS_BY_MODULE = PassDecl(
    "group_models_by_module",
    Phase.STRUCTURE,
    Scope.GLOBAL,
    PassKind.PLAN,
    reads=_facts(RenderFact.MODEL_ORDER),
    writes=_facts(RenderFact.MODULE_MEMBERSHIP),
)
RESET_COLLAPSED_REUSE_STATE = PassDecl(
    "reset_collapsed_reuse_state",
    Phase.STRUCTURE,
    Scope.GLOBAL,
    PassKind.BOOKKEEPING,
)
SNAPSHOT_UNION_TAGS = PassDecl(
    "snapshot_union_tags",
    Phase.STRUCTURE,
    Scope.GLOBAL,
    PassKind.PLAN,
    reads=_facts(Fact.DISCRIMINATOR_TAGS),
    writes=_facts(RenderFact.PLANS),
    summary="Records the tags of discriminated unions before any model is merged.",
    condition="reuse_model",
)
DELETE_DUPLICATE_MODELS = PassDecl(
    "delete_duplicate_models",
    Phase.STRUCTURE,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(*Fact, RenderFact.FIELD_ORDER, RenderFact.CLASS_NAMES, RenderFact.MODULE_MEMBERSHIP, RenderFact.PLANS),
    writes=_facts(
        Fact.MODELS_EXIST,
        Fact.BASES,
        Fact.FIELD_ALIASES,
        Fact.FIELD_TYPES,
        Fact.NULLABLE,
        RenderFact.CLASS_NAMES,
        RenderFact.BACKEND_CONFIG,
    ),
    summary="Removes models of the module that render the same as another and redirects their users.",
)
REPLACE_DUPLICATE_NAME_IN_MODULE = PassDecl(
    "replace_duplicate_name_in_module",
    Phase.STRUCTURE,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(RenderFact.CLASS_NAMES, RenderFact.MODULE_IMPORTS, RenderFact.PLANS),
    writes=_facts(Fact.NULLABLE, RenderFact.CLASS_NAMES),
    after=(After("delete_duplicate_models", "renames the duplicates that deletion keeps"),),
    summary="Makes class names unique within a module; row legacy-l3-import-nullability writes nullability first.",
)
ALIAS_FIELDLESS_CHILDREN_OF_ROOT_ALIASES = PassDecl(
    "alias_fieldless_children_of_root_aliases",
    Phase.STRUCTURE,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.MODELS_EXIST,
        Fact.MODEL_KIND,
        Fact.BASES,
        Fact.FIELD_SET,
        Fact.FIELD_TYPES,
        Fact.CONTAINERS,
        RenderFact.BACKEND_CONFIG,
        RenderFact.MODULE_MEMBERSHIP,
    ),
    writes=_facts(Fact.MODELS_EXIST, Fact.MODEL_KIND, Fact.BASES, Fact.FIELD_SET, Fact.FIELD_TYPES),
    summary=(
        "Rebuilds each model that adds nothing to a root model written as a type alias as an alias of that root, "
        "in its place in its module."
    ),
    condition="--keep-root-model-bases-of-fieldless-children",
    after=(After("delete_duplicate_models", "reads the roots deduplication settled and the children it left on them"),),
)
APPLY_FORCED_INVALID_DOTTED_STDOUT_REPAIR = PassDecl(
    "apply_forced_invalid_dotted_stdout_repair",
    Phase.STRUCTURE,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(RenderFact.MODULE_MEMBERSHIP, RenderFact.CLASS_NAMES),
    writes=_facts(RenderFact.MODULE_MEMBERSHIP, RenderFact.CLASS_NAMES),
    after=(
        After("replace_duplicate_name_in_module", "flattens invalid roots under the names deduplication gave"),
        After("alias_fieldless_children_of_root_aliases", "regroups the module lists that hold the rebuilt aliases"),
    ),
    summary="Flattens the modules of dotted stdout output that a retry found invalid, then regroups.",
)
RENAME_SUBMODULES_HIDDEN_BY_CLASSES = PassDecl(
    "rename_submodules_hidden_by_classes",
    Phase.STRUCTURE,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(RenderFact.MODULE_MEMBERSHIP, RenderFact.CLASS_NAMES),
    writes=_facts(RenderFact.MODULE_MEMBERSHIP),
    after=(
        After(
            "apply_forced_invalid_dotted_stdout_repair",
            "reads the class names and module paths of the repaired layout",
        ),
        After("alias_fieldless_children_of_root_aliases", "regroups the module lists that hold the rebuilt aliases"),
    ),
    summary=(
        "Renames each submodule named like a class of its package, by the names an earlier attempt found the package "
        "to bind in its output where the run has them, then regroups."
    ),
    condition="rename_submodules_hidden_by_classes",
)
REUSE_MODEL_TREE_SCOPE = PassDecl(
    "reuse_model_tree_scope",
    Phase.STRUCTURE,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(*Fact, RenderFact.FIELD_ORDER, RenderFact.CLASS_NAMES, RenderFact.MODULE_MEMBERSHIP, RenderFact.PLANS),
    writes=_facts(
        Fact.MODELS_EXIST,
        Fact.BASES,
        Fact.FIELD_SET,
        Fact.FIELD_TYPES,
        Fact.NULLABLE,
        RenderFact.MODULE_MEMBERSHIP,
        RenderFact.CLASS_NAMES,
        RenderFact.PLANS,
    ),
    after=(
        After("apply_forced_invalid_dotted_stdout_repair", "shares the duplicates of the repaired module layout"),
        After("rename_submodules_hidden_by_classes", "shares the duplicates of the renamed submodules"),
        After("alias_fieldless_children_of_root_aliases", "compares the children as the aliases they became"),
    ),
    summary=(
        "Moves models duplicated across modules into a shared module, whose canonicals of one name take distinct "
        "names (the last keeps it); every user names the subclass of a duplicate in an import cycle that an earlier "
        "attempt found to fail."
    ),
    condition="reuse_model with the tree scope",
)
RESOLVE_CIRCULAR_IMPORTS = PassDecl(
    "resolve_circular_imports",
    Phase.STRUCTURE,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES, Fact.BASES, RenderFact.MODULE_MEMBERSHIP),
    writes=_facts(RenderFact.MODULE_MEMBERSHIP, RenderFact.CLASS_NAMES),
    after=(
        After(
            "reuse_model_tree_scope",
            "breaks the cycles of the modules tree-scope reuse leaves, its shared module included",
        ),
        After("rename_submodules_hidden_by_classes", "merges the renamed submodules under the names the merge gives"),
        After("alias_fieldless_children_of_root_aliases", "reads the aliases, which name their roots instead of bases"),
    ),
    summary=(
        "Merges modules that import each other, or whose import an earlier attempt found to fail, into _internal "
        "modules."
    ),
)
CONFIGURE_CODE_FORMATTER = PassDecl(
    "configure_code_formatter",
    Phase.STRUCTURE,
    Scope.GLOBAL,
    PassKind.SETUP,
    reads=_facts(RenderFact.MODULE_MEMBERSHIP),
    condition="format_",
)
DETECT_STANDARD_GENERATION_TEMPLATES = PassDecl(
    "detect_standard_generation_templates",
    Phase.STRUCTURE,
    Scope.GLOBAL,
    PassKind.SETUP,
)

RESET_PER_RUN_STATE = PassDecl(
    "reset_per_run_state",
    Phase.PLAN,
    Scope.GLOBAL,
    PassKind.BOOKKEEPING,
)
FLATTEN_CONFLICTING_BASE_LAYOUTS = PassDecl(
    "flatten_conflicting_base_layouts",
    Phase.PLAN,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.BASES, Fact.FIELD_SET, Fact.DISCRIMINATOR_TAGS, Fact.FIELD_TYPES),
    writes=_facts(Fact.BASES, Fact.FIELD_SET, RenderFact.FIELD_ORDER, RenderFact.BACKEND_CONFIG),
    summary="Copies base fields into msgspec Structs whose generated bases have conflicting layouts.",
    condition="msgspec",
)
UNCONSTRAIN_UNION_MEMBERS = PassDecl(
    "unconstrain_union_members",
    Phase.PLAN,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES),
    writes=_facts(Fact.FIELD_TYPES, Fact.CONSTRAINTS),
    after=(After("flatten_conflicting_base_layouts", "layouts are flattened with the union members as parsed"),),
    condition="msgspec",
)
SET_CIRCULAR_ROOT_MODEL_PATHS = PassDecl(
    "set_circular_root_model_paths",
    Phase.PLAN,
    Scope.GLOBAL,
    PassKind.PLAN,
    reads=_facts(Fact.FIELD_TYPES, RenderFact.MODULE_MEMBERSHIP),
    writes=_facts(RenderFact.PLANS),
    condition="collapse_root_models",
)
RECORD_EMITTING_MODULES = PassDecl(
    "record_emitting_modules",
    Phase.PLAN,
    Scope.GLOBAL,
    PassKind.BOOKKEEPING,
    reads=_facts(RenderFact.MODULE_MEMBERSHIP),
    summary="Records the module that writes each model, for the names --collapse-root-models-name-strategy gives.",
)

RECORD_DECIMAL_ALIAS_MODELS = PassDecl(
    "record_decimal_alias_models",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.BOOKKEEPING,
    reads=_facts(Fact.FIELD_NAMES),
    condition="a field of the module is named Decimal",
)
ALIAS_SHADOWED_IMPORTS = PassDecl(
    "alias_shadowed_imports",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_NAMES, RenderFact.MODULE_IMPORTS),
    writes=_facts(RenderFact.IMPORT_ALIASES, RenderFact.DEFAULT_EXPRESSION),
    summary="Aliases imports that field names shadow, in types and in runtime expressions of defaults.",
)
OVERRIDE_REQUIRED_FIELD = PassDecl(
    "override_required_field",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.BASES, Fact.FIELD_SET, Fact.REQUIRED, Fact.DEFAULTS),
    writes=_facts(Fact.FIELD_SET, Fact.FIELD_NAMES, Fact.FIELD_ALIASES, Fact.REQUIRED, Fact.DEFAULTS),
    summary="Replaces inherited placeholders by copies of the inherited fields.",
    after=(
        After(
            "record_decimal_alias_models",
            "restoring inherited names swaps names within a model, so the names the Decimal check read stay",
        ),
        After(
            "alias_shadowed_imports",
            "restoring inherited names swaps names within a model, so the names the import aliases read stay",
        ),
    ),
)
REPLACE_UNIQUE_LIST_TO_SET = PassDecl(
    "replace_unique_list_to_set",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.CONSTRAINTS, Fact.DEFAULTS, Fact.FIELD_TYPES, Fact.NULLABLE, Fact.REQUIRED),
    writes=_facts(Fact.CONTAINERS, Fact.FIELD_TYPES, Fact.DEFAULTS),
    after=(After("override_required_field", "converts the defaults that inherited required fields bring"),),
    condition="use_unique_items_as_set, not by value",
)
CHANGE_FROM_IMPORT = PassDecl(
    "change_from_import",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES, RenderFact.MODULE_MEMBERSHIP, RenderFact.CLASS_NAMES),
    writes=_facts(Fact.NULLABLE, RenderFact.MODULE_IMPORTS, RenderFact.IMPORT_ALIASES, RenderFact.QUOTING),
    after=(
        After("alias_shadowed_imports", "imports referenced models after shadowed imports took their aliases"),
        After("replace_unique_list_to_set", "writes the nullability of imported types after the sets read it"),
    ),
)
EXTRACT_INHERITED_ENUM = PassDecl(
    "extract_inherited_enum",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.BASES, Fact.FIELD_SET, Fact.MODEL_KIND, RenderFact.MODULE_IMPORTS),
    writes=_facts(Fact.MODEL_KIND, Fact.MODELS_EXIST),
)
MARK_UNUSED_MODELS_START = PassDecl(
    "mark_unused_models_start",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.BOOKKEEPING,
)
SET_REFERENCE_DEFAULT_VALUE_TO_FIELD = PassDecl(
    "set_reference_default_value_to_field",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.DEFAULTS, Fact.FIELD_TYPES),
    writes=_facts(Fact.DEFAULTS),
    after=(After("replace_unique_list_to_set", "turns defaults into references after unique lists became sets"),),
)
REUSE_MODEL = PassDecl(
    "reuse_model",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(*Fact, RenderFact.FIELD_ORDER, RenderFact.PLANS),
    writes=_facts(Fact.MODELS_EXIST, Fact.BASES, Fact.FIELD_SET, Fact.FIELD_TYPES, Fact.NULLABLE, RenderFact.PLANS),
    after=(
        After("set_reference_default_value_to_field", "compares models with their final defaults"),
        After("extract_inherited_enum", "compares models after inherited enums became models of their own"),
    ),
    summary="Replaces duplicates of the module by empty subclasses, or removes them and redirects their users.",
    condition="reuse_model without the tree scope",
)
REPLACE_MERGED_UNIQUE_LIST_TO_SET = PassDecl(
    "replace_merged_unique_list_to_set",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.CONSTRAINTS,
        Fact.DEFAULTS,
        Fact.FIELD_TYPES,
        Fact.MODELS_EXIST,
        Fact.BASES,
        Fact.NULLABLE,
        Fact.REQUIRED,
        RenderFact.BACKEND_CONFIG,
    ),
    writes=_facts(Fact.CONTAINERS, Fact.FIELD_TYPES, Fact.DEFAULTS, RenderFact.BACKEND_CONFIG),
    after=(
        After("reuse_model", "converts the arrays reuse compares as lists once every merge into its model is known"),
    ),
    summary="Writes the other uniqueItems arrays as sets where every model merged into the model declares them.",
    condition="use_unique_items_as_set, not by value",
)
COLLAPSE_ROOT_MODELS = PassDecl(
    "collapse_root_models",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES, Fact.CONSTRAINTS, Fact.MODEL_KIND, Fact.DISCRIMINATOR_TAGS, RenderFact.PLANS),
    writes=_facts(
        Fact.FIELD_TYPES,
        Fact.CONSTRAINTS,
        Fact.NULLABLE,
        Fact.REQUIRED,
        Fact.DEFAULTS,
        Fact.MODELS_EXIST,
        Fact.DISCRIMINATOR_TAGS,
        Fact.METADATA,
        RenderFact.CLASS_NAMES,
        RenderFact.MODULE_IMPORTS,
        RenderFact.PLANS,
    ),
    after=(
        After("reuse_model", "inlines the root models that reuse keeps"),
        After("replace_merged_unique_list_to_set", "inlines root models into the sets written after reuse"),
    ),
    summary="Inlines the root models the module references.",
    condition="collapse_root_models",
)
REPLACE_UNHASHABLE_UNIQUE_SET_TO_LIST = PassDecl(
    "replace_unhashable_unique_set_to_list",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.CONSTRAINTS,
        Fact.CONTAINERS,
        Fact.DEFAULTS,
        Fact.FIELD_TYPES,
        Fact.MODEL_KIND,
        Fact.BASES,
        Fact.NULLABLE,
        Fact.REQUIRED,
        RenderFact.BACKEND_CONFIG,
    ),
    writes=_facts(Fact.CONTAINERS, Fact.FIELD_TYPES, Fact.DEFAULTS, RenderFact.BACKEND_CONFIG),
    after=(
        After("collapse_root_models", "reads the models the items of a set name once collapse inlined root models"),
    ),
    summary="Writes back as lists the uniqueItems sets that cannot hold their items once root models collapsed.",
    condition="use_unique_items_as_set, not by value",
)
SET_DEFAULT_ENUM_MEMBER = PassDecl(
    "set_default_enum_member",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.DEFAULTS, Fact.FIELD_TYPES),
    writes=_facts(Fact.DEFAULTS),
    after=(
        After("collapse_root_models", "writes enum members as defaults of the types collapse inlined"),
        After("replace_merged_unique_list_to_set", "writes enum members as defaults of the sets written after reuse"),
        After(
            "replace_unhashable_unique_set_to_list",
            "writes enum members as defaults of the sets that stay sets after collapse",
        ),
    ),
    condition="set_default_enum_member, or enum members among deserialize_default_value_types",
)
SORT_MODELS = PassDecl(
    "sort_models",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES, Fact.BASES, RenderFact.MODEL_ORDER),
    writes=_facts(RenderFact.MODEL_ORDER),
    condition="keep_model_order",
)
CHANGE_FIELD_NAME = PassDecl(
    "change_field_name",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_NAMES, RenderFact.CLASS_NAMES),
    writes=_facts(Fact.FIELD_NAMES, Fact.FIELD_ALIASES, Fact.FIELD_TYPES, RenderFact.CLASS_NAMES),
    after=(
        After("collapse_root_models", "renames fields against the class names collapse settled"),
        After("record_decimal_alias_models", "the Decimal check reads the field names as parsed"),
        After(
            "set_default_enum_member", "enum defaults read the types before a rename gives a keyless one its model's"
        ),
        After("sort_models", "models are ordered by their types before a rename gives a keyless one its model's"),
    ),
    condition="an output that renames and normalizes field names",
)
RESTORE_INHERITED_FIELD_NAMES_FOR_UNIQUE_ALIASES = PassDecl(
    "restore_inherited_field_names_for_unique_aliases",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_NAMES, Fact.FIELD_ALIASES, Fact.BASES),
    writes=_facts(Fact.FIELD_NAMES, Fact.FIELD_ALIASES),
    after=(After("change_field_name", "restores the inherited names that renaming changed"),),
)
APPLY_DISCRIMINATOR_TYPE = PassDecl(
    "apply_discriminator_type",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.BASES, Fact.DISCRIMINATOR_TAGS, Fact.FIELD_SET, Fact.FIELD_TYPES),
    writes=_facts(
        Fact.FIELD_SET,
        Fact.FIELD_TYPES,
        Fact.REQUIRED,
        Fact.NULLABLE,
        Fact.DEFAULTS,
        Fact.CONSTRAINTS,
        Fact.DISCRIMINATOR_TAGS,
        RenderFact.MODULE_IMPORTS,
    ),
    after=(
        After("sort_models", "models are ordered by their types before tags rewrite the variant types"),
        After("set_default_enum_member", "enum defaults read the types before tags rewrite them"),
        After("change_field_name", "tags are written into the types that a rename gave a keyless one its model's"),
    ),
    summary="Writes the tag of each discriminated union into its variants, in any module.",
)
TYPE_CONST_NARROWED_VALUES = PassDecl(
    "type_const_narrowed_values",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES),
    writes=_facts(Fact.FIELD_TYPES, RenderFact.MODULE_IMPORTS),
    after=(After("apply_discriminator_type", "narrows the types that tags wrote"),),
    summary="Types each value by the const that narrows the enum it names.",
)
SET_ONE_LITERAL_ON_DEFAULT = PassDecl(
    "set_one_literal_on_default",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.REQUIRED, Fact.FIELD_TYPES),
    writes=_facts(Fact.DEFAULTS, Fact.REQUIRED, Fact.NULLABLE),
    condition="use_one_literal_as_default",
)
REFRESH_FIELD_CONFIG = PassDecl(
    "refresh_field_config",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.REQUIRED, Fact.DEFAULTS, Fact.NULLABLE, Fact.FIELD_ALIASES, Fact.CONSTRAINTS),
    writes=_facts(RenderFact.BACKEND_CONFIG),
    summary="Lets each model refresh its backend field configuration (model hook).",
)
RENAME_FIELDS_HIDING_TYPES = PassDecl(
    "rename_fields_hiding_types",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.FIELD_NAMES,
        Fact.BASES,
        Fact.FIELD_SET,
        Fact.REQUIRED,
        Fact.DEFAULTS,
        Fact.NULLABLE,
        RenderFact.CLASS_NAMES,
        RenderFact.KEYWORD_ONLY,
        RenderFact.FORCED_ASSIGNMENT,
    ),
    writes=_facts(Fact.FIELD_NAMES, Fact.FIELD_ALIASES, Fact.FIELD_TYPES, RenderFact.CLASS_NAMES),
    after=(After("refresh_field_config", "the field config is refreshed with the aliases before renaming"),),
    condition="an output that renames fields, or --rename-fields-hiding-types-from-type-checkers",
)
REMOVE_OVERRIDDEN_MODELS = PassDecl(
    "remove_overridden_models",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.TYPE_OVERRIDES, Fact.BASES, RenderFact.CLASS_NAMES),
    writes=_facts(Fact.MODELS_EXIST),
    summary=(
        "Keeps the models that a model-level --type-overrides replaces, the stand-ins and the empty models of "
        "x-python-import schemas that no model names (#5533) out of the module."
    ),
)
APPLY_FIELD_TYPE_OVERRIDES = PassDecl(
    "apply_field_type_overrides",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.TYPE_OVERRIDES, Fact.FIELD_NAMES),
    writes=_facts(Fact.FIELD_TYPES, Fact.CONSTRAINTS, Fact.TYPE_OVERRIDES, RenderFact.MODULE_IMPORTS),
    after=(
        After("remove_overridden_models", "overrides apply to the models kept after model-level overrides (#4958)"),
    ),
    condition="--type-overrides gives a key",
)
TYPE_DICT_KEYS_BY_ROOT_TYPES = PassDecl(
    "type_dict_keys_by_root_types",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES, Fact.CONSTRAINTS, Fact.MODEL_KIND, Fact.METADATA, RenderFact.MODULE_MEMBERSHIP),
    writes=_facts(
        Fact.FIELD_TYPES,
        Fact.CONSTRAINTS,
        RenderFact.MODULE_IMPORTS,
        RenderFact.IMPORT_ALIASES,
        RenderFact.BACKEND_CONFIG,
    ),
    after=(After("apply_field_type_overrides", "types dict keys after field types are overridden"),),
    summary="Types each dict key that names a root model whose instances cannot be dict keys by its root type.",
)
FIX_CONSTRUCTOR_FIELD_ORDERING_EARLY = PassDecl(
    "fix_constructor_field_ordering_early",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.FIELD_SET,
        Fact.FIELD_NAMES,
        Fact.FIELD_TYPES,
        Fact.REQUIRED,
        Fact.NULLABLE,
        Fact.DEFAULTS,
        Fact.MODEL_KIND,
        RenderFact.FIELD_ORDER,
        RenderFact.KEYWORD_ONLY,
        RenderFact.FORCED_ASSIGNMENT,
        RenderFact.BACKEND_CONFIG,
    ),
    writes=_facts(Fact.REQUIRED, RenderFact.FIELD_ORDER, RenderFact.KEYWORD_ONLY, RenderFact.FORCED_ASSIGNMENT),
    summary="Orders constructor fields while the modules are processed, before every field has its final name.",
    condition="without --order-constructor-fields-by final-names",
)
SNAPSHOT_MODULE_UNUSED_MODELS = PassDecl(
    "snapshot_module_unused_models",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.BOOKKEEPING,
)
APPLY_BASE_CLASS_TYPE_OVERRIDES = PassDecl(
    "apply_base_class_type_overrides",
    Phase.MODULES,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.TYPE_OVERRIDES),
    writes=_facts(Fact.BASES, Fact.TYPE_OVERRIDES, RenderFact.MODULE_IMPORTS),
    after=(
        After(
            "type_dict_keys_by_root_types", "both add module imports; base overrides come after field types are final"
        ),
    ),
    condition="--type-overrides gives a model-level key",
)

RENAME_FIELDS_READ_THROUGH_ALIAS_STRINGS = PassDecl(
    "rename_fields_read_through_alias_strings",
    Phase.MODULES,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.FIELD_NAMES,
        Fact.BASES,
        Fact.FIELD_SET,
        Fact.REQUIRED,
        Fact.DEFAULTS,
        Fact.NULLABLE,
        Fact.FIELD_TYPES,
        RenderFact.CLASS_NAMES,
        RenderFact.KEYWORD_ONLY,
        RenderFact.FORCED_ASSIGNMENT,
        RenderFact.MODEL_ORDER,
        Fact.MODEL_KIND,
    ),
    writes=_facts(Fact.FIELD_NAMES, Fact.FIELD_ALIASES, Fact.FIELD_TYPES, RenderFact.CLASS_NAMES),
    summary=(
        "After every module is processed: renames the field, of the class or of a base, that a class reads through "
        "the string of an alias of its module by its name, for the field's family (types under rename-type); the "
        "field of a base of another module only with --untrusted-input."
    ),
    condition="an output that renames fields, or --rename-fields-hiding-types-from-type-checkers",
    after=(
        After("record_decimal_alias_models", "the Decimal check reads the field names as parsed"),
        After("alias_shadowed_imports", "the import aliases read the field names as parsed"),
        After("reuse_model", "reuse reads the field names of the models it merges as parsed"),
        After("change_field_name", "the family name it allocates avoids the names given before"),
        After(
            "restore_inherited_field_names_for_unique_aliases",
            "the inherited names it restores are those before a family rename",
        ),
        After("refresh_field_config", "the field config is refreshed with the aliases before renaming"),
        After("rename_fields_hiding_types", "a family renamed in its own module keeps the name it was given"),
        After("apply_field_type_overrides", "scoped overrides name the fields as parsed"),
        After(
            "fix_constructor_field_ordering_early", "the early ordering reads the names before every field has its own"
        ),
        After(
            "settle_kept_parent_roots",
            "it retires a root only if its inner model has the root's name; the rename gives new names",
        ),
        After(
            "write_rule_aliases_as_classes", "import_renamed_types re-imports what it imports by a renamed class name"
        ),
        After("name_inner_models_in_rules", "import_renamed_types re-imports what it imports by a renamed class name"),
        After(
            "type_users_of_looping_ref_chains_by_any",
            "it follows references by identity, not by the names the rename changes",
        ),
        After(
            "write_plain_aliases_for_recursive_models",
            "it follows references by identity; the rename reads the module order and aliases it leaves final",
        ),
    ),
)
FOLLOW_HIDING_FIELD_RENAMES = PassDecl(
    "follow_hiding_field_renames",
    Phase.MODULES,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_NAMES),
    writes=_facts(Fact.FIELD_NAMES, Fact.FIELD_ALIASES),
    summary=(
        "After every module is processed: holds a field that a class redeclares under the name its family gave the "
        "field that hides its type, so the class has one field for the wire key."
    ),
    condition="--rename-redeclared-fields-hiding-types or --rename-fields-hiding-types-from-type-checkers",
    after=(
        After("record_decimal_alias_models", "the Decimal check reads the field names as parsed"),
        After("alias_shadowed_imports", "the import aliases read the field names as parsed"),
        After("reuse_model", "reuse reads the field names of the models it merges as parsed"),
        After("change_field_name", "applies the renames it recorded for the family"),
        After(
            "restore_inherited_field_names_for_unique_aliases",
            "the inherited names it restores are those before a family rename",
        ),
        After("refresh_field_config", "the field config is refreshed with the aliases before renaming"),
        After("rename_fields_hiding_types", "applies the renames it recorded for the family"),
        After("rename_fields_read_through_alias_strings", "applies the renames it recorded for the family"),
        After("apply_field_type_overrides", "scoped overrides name the fields as parsed"),
        After(
            "fix_constructor_field_ordering_early", "the early ordering reads the names before every field has its own"
        ),
    ),
)
SETTLE_KEPT_PARENT_ROOTS = PassDecl(
    "settle_kept_parent_roots",
    Phase.MODULES,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.MODELS_EXIST, RenderFact.MODULE_MEMBERSHIP, RenderFact.CLASS_NAMES),
    writes=_facts(Fact.FIELD_TYPES, Fact.MODELS_EXIST, RenderFact.MODULE_IMPORTS, RenderFact.IMPORT_ALIASES),
    summary=(
        "After every module is processed: makes the later holders of a root model that the `parent` strategy of "
        "`collapse_root_models` kept follow its first holder where the root model still has its inner model's class "
        "name, and warns for the others."
    ),
    condition="--collapse-root-models-name-strategy parent --field-type-collision-strategy rename-type",
    after=(
        After("remove_overridden_models", "reads the models that model-level overrides kept"),
        After("apply_field_type_overrides", "redirects only the holder types that field overrides left"),
        After("type_dict_keys_by_root_types", "the holders it redirects name object models, which no dict key names"),
        After(
            "fix_constructor_field_ordering_early",
            "a redirected holder keeps its name, default and requiredness; only its type names the same-named inner "
            "model",
        ),
        After("apply_base_class_type_overrides", "adds module imports once every module has written its own"),
    ),
)
WRITE_RULE_ALIASES_AS_CLASSES = PassDecl(
    "write_rule_aliases_as_classes",
    Phase.MODULES,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.MODELS_EXIST, Fact.MODEL_KIND, RenderFact.MODULE_MEMBERSHIP, RenderFact.CLASS_NAMES),
    writes=_facts(Fact.MODEL_KIND, RenderFact.MODULE_IMPORTS, RenderFact.IMPORT_ALIASES),
    summary=(
        "After every module is processed: writes each type alias that holds schema validator rules and that "
        "`collapse_root_models` left written as the RootModel class, under its model key, and imports the models of "
        "other modules that its rules name."
    ),
    condition="--generate-schema-validators",
    after=(
        After("settle_kept_parent_roots", "reads which root models stay written once the kept roots are decided"),
        After(
            "type_dict_keys_by_root_types",
            "the aliases written as classes are object maps, which no dict key names",
        ),
        After(
            "apply_base_class_type_overrides",
            "imports what the rules of the new classes name once every module has written its imports",
        ),
    ),
)
NAME_INNER_MODELS_IN_RULES = PassDecl(
    "name_inner_models_in_rules",
    Phase.MODULES,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.MODELS_EXIST, RenderFact.MODULE_MEMBERSHIP, RenderFact.CLASS_NAMES),
    writes=_facts(Fact.FIELD_TYPES, RenderFact.MODULE_IMPORTS, RenderFact.IMPORT_ALIASES),
    summary=(
        "After every module is processed: makes the schema validator rules that name a root model the `parent` "
        "strategy of `collapse_root_models` replaced name its inner model, and imports it in their modules."
    ),
    condition="--generate-schema-validators --collapse-root-models-name-strategy parent",
    after=(
        After(
            "write_rule_aliases_as_classes",
            "the aliases written as classes import what their rules name, which this pass then redirects",
        ),
        After("fix_constructor_field_ordering_early", "the types of rules are no constructor fields"),
        After("settle_kept_parent_roots", "reads the root models it retires"),
    ),
)
APPLY_BASE_STAND_IN_IMPORTS = PassDecl(
    "apply_base_stand_in_imports",
    Phase.MODULES,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.BASES),
    writes=_facts(Fact.BASES, RenderFact.MODULE_IMPORTS),
    summary=(
        "After every module is processed: replaces the bases that name a stand-in (a schema that a base names and the "
        "output types by an import) by that import, so that the passes of every module read the stand-in as a "
        "generated base whatever the module order."
    ),
    condition="a base names a stand-in",
    after=(
        After(
            "apply_base_class_type_overrides",
            "every module reads the stand-ins as the bases of models of other modules before imports replace them",
        ),
        After("name_inner_models_in_rules", "both add module imports once every module is processed"),
        After("settle_kept_parent_roots", "both add module imports once every module is processed"),
    ),
)
SETTLE_DISCRIMINATED_UNIONS = PassDecl(
    "settle_discriminated_unions",
    Phase.MODULES,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.BASES,
        Fact.DEFAULTS,
        Fact.DISCRIMINATOR_TAGS,
        Fact.FIELD_NAMES,
        Fact.FIELD_SET,
        Fact.FIELD_TYPES,
        Fact.MODEL_KIND,
        Fact.NULLABLE,
        Fact.REQUIRED,
    ),
    writes=_facts(Fact.DISCRIMINATOR_TAGS),
    summary=(
        "After every module is processed: writes no `discriminator=` for the union of a lone `$ref` variant that has "
        "no tag, which a union of any module may still write into it, nor for a lone variant that is no model (a "
        "scalar, `Any` or None, as a collapsed alias or an inline schema leaves it), nor for a union a nested choice "
        "of which gives it a variant without the tag in the field its class has, nor for a union that takes a "
        "root model, or a type alias, with a default as a variant, nor for a union two of whose choices hold one tag "
        "in the tag fields that were written; the last two also where `--collapse-root-models` inlines the union "
        "into the items of a list, where a union whose choices do not all carry the tag it names takes the name the "
        "site of its root model writes, or none."
    ),
    condition="the output fields write `discriminator=`",
    after=(
        After("follow_hiding_field_renames", "finds the tag fields by the Python names the renames gave them"),
        After("type_users_of_looping_ref_chains_by_any", "both retype once every module is processed"),
    ),
)
CONSTRAIN_FIELDS_BY_THEIR_REFERENCE_SITES = PassDecl(
    "constrain_fields_by_their_reference_sites",
    Phase.MODULES,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.FIELD_TYPES,
        Fact.MODEL_KIND,
        Fact.CONSTRAINTS,
        Fact.TYPE_OVERRIDES,
        Fact.REQUIRED,
        Fact.DEFAULTS,
        Fact.FIELD_ALIASES,
        Fact.METADATA,
        RenderFact.ASSIGNMENT_FORM,
    ),
    writes=_facts(Fact.CONSTRAINTS, RenderFact.ASSIGNMENT_FORM),
    summary=(
        "After every module is processed: writes on each field whose whole type an allOf site names by its first "
        "`$ref` alone the constraints the site adds to that target, where the type is one `collapse_root_models` "
        "inlined or names a type alias; a field whose type names a class keeps its output. A Pydantic dataclass "
        "field that writes no `Field()` call takes them in `Annotated`, so it keeps its place in the constructor."
    ),
    condition="output that checks constraints",
    after=(
        After("apply_field_type_overrides", "a field type override replaces a type, and its site constraints, first"),
        After("settle_kept_parent_roots", "reads the types the holders of kept roots settled on"),
    ),
)
TYPE_USERS_OF_LOOPING_REF_CHAINS_BY_ANY = PassDecl(
    "type_users_of_looping_ref_chains_by_any",
    Phase.MODULES,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.MODELS_EXIST, Fact.MODEL_KIND, Fact.FIELD_TYPES, Fact.CONSTRAINTS, RenderFact.BACKEND_CONFIG),
    writes=_facts(Fact.FIELD_TYPES, RenderFact.BACKEND_CONFIG),
    summary=(
        "After every module is processed: types every user of a `$ref` chain that loops back without reaching a schema "
        "by `Any` (fields, types, dict keys and typed additional properties): a root model whose root names itself, "
        "which deduplication dropped, and a loop of type aliases that only name each other, outside the loop, as no "
        "module writes a type for them."
    ),
    condition="output that nothing builds from its annotations",
    after=(
        After("apply_field_type_overrides", "a field type override replaces a type before it is read"),
        After("type_dict_keys_by_root_types", "reads the dict keys that root types typed"),
        After("fix_constructor_field_ordering_early", "the constructor order reads no type it writes"),
        After("settle_kept_parent_roots", "reads the types the holders of kept roots settled on"),
        After("name_inner_models_in_rules", "both retype once every module is processed"),
        After(
            "constrain_fields_by_their_reference_sites",
            "a field types by Any only once its reference site constraints are written beside the type it names",
        ),
    ),
)
WRITE_PLAIN_ALIASES_FOR_RECURSIVE_MODELS = PassDecl(
    "write_plain_aliases_for_recursive_models",
    Phase.MODULES,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.MODELS_EXIST, Fact.MODEL_KIND, Fact.FIELD_TYPES, RenderFact.MODULE_MEMBERSHIP),
    writes=_facts(Fact.MODEL_KIND, RenderFact.MODEL_ORDER, RenderFact.PLANS, RenderFact.STDERR),
    summary=(
        "After every module is processed: writes each Pydantic type alias of a class that names itself or names the "
        "alias, and the aliases between, as a plain `TypeAlias` under --use-plain-alias-for-recursive-models, the "
        "aliases the class names back right after it, and warns about them without it."
    ),
    condition="Pydantic output",
    after=(
        After("write_rule_aliases_as_classes", "reads the aliases that stay aliases once those with rules are classes"),
        After("name_inner_models_in_rules", "reads the alias values once the rules name their inner models"),
        After("type_users_of_looping_ref_chains_by_any", "reads the alias values once every user is typed"),
        After(
            "constrain_fields_by_their_reference_sites",
            "the fields that name a type alias take its site constraints while it is still a type alias",
        ),
    ),
)
TAG_FIELDS_OF_TAGGED_BASES = PassDecl(
    "tag_fields_of_tagged_bases",
    Phase.CROSS_MODULE,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.BASES, Fact.DISCRIMINATOR_TAGS, Fact.FIELD_SET, RenderFact.MODULE_MEMBERSHIP, RenderFact.MODULE_IMPORTS
    ),
    writes=_facts(
        Fact.BASES,
        Fact.DISCRIMINATOR_TAGS,
        Fact.FIELD_SET,
        Fact.FIELD_NAMES,
        Fact.FIELD_TYPES,
        Fact.FIELD_ALIASES,
        RenderFact.MODULE_IMPORTS,
        RenderFact.IMPORT_ALIASES,
    ),
    summary=(
        "Tags the structs that declare the tag field of a tagged base, or opts them out of the tag, and opts out "
        "the structs whose tag field a base keeps as a field, typing their tag field by its const again; a struct "
        "that reuse made an empty subclass of that base declares the fields of its base instead and keeps its tag, "
        "importing the models of other modules that those fields name."
    ),
    condition="msgspec",
)
FLATTEN_CONFLICTING_FINAL_LAYOUTS = PassDecl(
    "flatten_conflicting_final_layouts",
    Phase.CROSS_MODULE,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.TYPE_OVERRIDES,
        Fact.BASES,
        Fact.FIELD_SET,
        Fact.FIELD_NAMES,
        Fact.FIELD_TYPES,
        Fact.CONTAINERS,
        Fact.REQUIRED,
        Fact.NULLABLE,
        Fact.METADATA,
        Fact.DISCRIMINATOR_TAGS,
        RenderFact.MODULE_MEMBERSHIP,
        RenderFact.MODULE_IMPORTS,
    ),
    writes=_facts(
        Fact.BASES,
        Fact.FIELD_SET,
        Fact.FIELD_NAMES,
        Fact.FIELD_TYPES,
        Fact.REQUIRED,
        Fact.DEFAULTS,
        Fact.FIELD_ALIASES,
        RenderFact.FIELD_ORDER,
        RenderFact.BACKEND_CONFIG,
        RenderFact.MODULE_IMPORTS,
        RenderFact.IMPORT_ALIASES,
    ),
    after=(
        After(
            "tag_fields_of_tagged_bases",
            "both make models of any module declare the fields of their bases and import what those fields name",
        ),
    ),
    summary=(
        "Makes a msgspec Struct whose generated bases conflict once every module is processed (the layouts the "
        "L4 prediction of reuse did not foresee) declare every field of its bases without them, bases first, "
        "importing the models of other modules that the copied fields name."
    ),
)
FLATTEN_NARROWED_INHERITED_FIELDS = PassDecl(
    "flatten_narrowed_inherited_fields",
    Phase.CROSS_MODULE,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.BASES,
        Fact.FIELD_SET,
        Fact.FIELD_NAMES,
        Fact.FIELD_TYPES,
        Fact.CONTAINERS,
        Fact.REQUIRED,
        Fact.NULLABLE,
        Fact.METADATA,
        RenderFact.MODULE_MEMBERSHIP,
        RenderFact.MODULE_IMPORTS,
    ),
    writes=_facts(
        Fact.BASES,
        Fact.FIELD_SET,
        Fact.FIELD_TYPES,
        Fact.REQUIRED,
        Fact.DEFAULTS,
        RenderFact.MODULE_IMPORTS,
        RenderFact.IMPORT_ALIASES,
    ),
    after=(
        After(
            "tag_fields_of_tagged_bases",
            "both make models of any module declare the fields of their bases and import what those fields name",
        ),
        After(
            "flatten_conflicting_final_layouts",
            "both make models of any module declare the fields of their bases and import what those fields name",
        ),
    ),
    summary=(
        "Makes a TypedDict whose key narrows a key of a generated base, as a type checker holds to the base's type, "
        "requiredness and ReadOnly, or a functional TypedDict, which writes no base, declare every key of its bases "
        "without them, bases first, importing the models of other modules that the copied keys name."
    ),
    condition="an output whose subclasses keep inherited field types (TypedDict)",
)
WRITE_ENUM_MEMBER_TAGS_AS_VALUES = PassDecl(
    "write_enum_member_tags_as_values",
    Phase.CROSS_MODULE,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES, Fact.DISCRIMINATOR_TAGS),
    writes=_facts(Fact.FIELD_TYPES),
    after=(
        After(
            "tag_fields_of_tagged_bases", "the tags read a member literal as no literal until the structs are tagged"
        ),
        After(
            "flatten_narrowed_inherited_fields",
            "writes the values of the tags that models copy from their bases with the other fields",
        ),
        After(
            "flatten_conflicting_final_layouts",
            "writes the values of the tags that structs copy from their bases with the other fields",
        ),
    ),
    summary="Writes the values of the enum members that tag a variant, where the output's Literal holds no member.",
    condition="an output whose Literal holds no enum member (msgspec)",
)
WARN_ENUMS_ADMITTING_OTHER_VALUES = PassDecl(
    "warn_enums_admitting_other_values",
    Phase.CROSS_MODULE,
    Scope.GLOBAL,
    PassKind.CHECK,
    writes=_facts(RenderFact.STDERR),
    reads=_facts(Fact.FIELD_TYPES, Fact.DISCRIMINATOR_TAGS),
)
IMPORT_REMOVED_REUSE_CANONICALS = PassDecl(
    "import_removed_reuse_canonicals",
    Phase.CROSS_MODULE,
    Scope.GLOBAL,
    PassKind.REPAIR,
    reads=_facts(Fact.MODELS_EXIST, RenderFact.MODULE_MEMBERSHIP, RenderFact.MODULE_IMPORTS),
    writes=_facts(RenderFact.MODULE_IMPORTS, RenderFact.IMPORT_ALIASES),
    after=(
        After(
            "tag_fields_of_tagged_bases",
            "repairs the imports of every module once the fields reused structs copy from their bases import theirs",
        ),
        After(
            "flatten_narrowed_inherited_fields",
            "repairs the imports of every module once the fields models copy from their bases import theirs",
        ),
        After(
            "flatten_conflicting_final_layouts",
            "repairs the imports of every module once the fields structs copy from their bases import theirs",
        ),
    ),
    removed_by="the step that writes imports from module import plans",
)
IMPORT_RENAMED_TYPES = PassDecl(
    "import_renamed_types",
    Phase.CROSS_MODULE,
    Scope.GLOBAL,
    PassKind.REPAIR,
    reads=_facts(RenderFact.CLASS_NAMES, RenderFact.MODULE_IMPORTS),
    writes=_facts(RenderFact.MODULE_IMPORTS, RenderFact.IMPORT_ALIASES),
    after=(
        After(
            "tag_fields_of_tagged_bases",
            "imports renamed types once the fields reused structs copy from their bases import theirs",
        ),
        After(
            "flatten_narrowed_inherited_fields",
            "imports renamed types once the fields models copy from their bases import theirs",
        ),
        After(
            "flatten_conflicting_final_layouts",
            "imports renamed types once the fields structs copy from their bases import theirs",
        ),
        After(
            "import_removed_reuse_canonicals",
            "imports renamed types next to the canonicals of removed reuse duplicates",
        ),
    ),
    removed_by="the step that writes imports from module import plans",
)
IMPORT_ENUM_MEMBER_LITERAL_CLASSES = PassDecl(
    "import_enum_member_literal_classes",
    Phase.CROSS_MODULE,
    Scope.GLOBAL,
    PassKind.REPAIR,
    reads=_facts(Fact.FIELD_TYPES, Fact.DEFAULTS, RenderFact.MODULE_IMPORTS),
    writes=_facts(Fact.FIELD_TYPES, RenderFact.MODULE_IMPORTS, RenderFact.IMPORT_ALIASES),
    after=(
        After("import_renamed_types", "imports literal classes next to the renamed types"),
        After(
            "warn_enums_admitting_other_values", "the warning reads the enum types before literal classes replace them"
        ),
    ),
    removed_by="the step that writes imports from module import plans",
)
APPLY_GENERIC_BASE_CLASS = PassDecl(
    "apply_generic_base_class",
    Phase.CROSS_MODULE,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.BASES,
        RenderFact.BACKEND_CONFIG,
        RenderFact.CLASS_NAMES,
        RenderFact.MODULE_IMPORTS,
        RenderFact.IMPORT_ALIASES,
    ),
    writes=_facts(Fact.BASES, Fact.MODELS_EXIST),
    summary=(
        "Inserts the generated base model, in the module an earlier attempt seeded where its import failed, "
        "renames it while a kept base or another class or import of the output binds its name, and rewrites the "
        "base classes; B1 follows."
    ),
    condition="use_generic_base_class with a configuration for the base class",
)

ASSIGN_FORWARD_REFERENCE_FIELDS = PassDecl(
    "assign_forward_reference_fields",
    Phase.RENDER_PREPARATION,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES, Fact.DEFAULTS, RenderFact.MODEL_ORDER, RenderFact.FIELD_ORDER),
    writes=_facts(RenderFact.ASSIGNMENT_FORM, RenderFact.FIELD_ORDER),
    condition="use_annotated with deferred annotations",
)
FIX_CONSTRUCTOR_FIELD_ORDERING = PassDecl(
    "fix_constructor_field_ordering",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.FIELD_SET,
        Fact.FIELD_NAMES,
        Fact.FIELD_TYPES,
        Fact.REQUIRED,
        Fact.NULLABLE,
        Fact.DEFAULTS,
        Fact.MODEL_KIND,
        RenderFact.FIELD_ORDER,
        RenderFact.KEYWORD_ONLY,
        RenderFact.FORCED_ASSIGNMENT,
        RenderFact.ASSIGNMENT_FORM,
        RenderFact.BACKEND_CONFIG,
        RenderFact.CLASS_NAMES,
        RenderFact.MODULE_IMPORTS,
    ),
    writes=_facts(
        Fact.REQUIRED,
        Fact.FIELD_SET,
        RenderFact.FIELD_ORDER,
        RenderFact.KEYWORD_ONLY,
        RenderFact.FORCED_ASSIGNMENT,
        RenderFact.MODULE_IMPORTS,
        RenderFact.IMPORT_ALIASES,
    ),
    after=(
        After(
            "assign_forward_reference_fields",
            "a field written by assignment is a dataclass default, which ordering reads from the bases of every module",
        ),
    ),
    summary=(
        "Orders constructor fields so that fields without a default come first, reading the fields of bases, each "
        "model after its bases; an inherited field that bases put after a default gets a keyword-only copy."
    ),
)
SETTLE_MODULE_UNUSED_MODELS = PassDecl(
    "settle_module_unused_models",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.BOOKKEEPING,
    summary="Keeps live the unused models that removal leaves written in a merged module (#5905).",
    condition="a module leaves models unused",
)
UNBIND_HIDDEN_TYPE_FIELDS = PassDecl(
    "unbind_hidden_type_fields",
    Phase.RENDER_PREPARATION,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_NAMES, RenderFact.CLASS_NAMES),
    writes=_facts(RenderFact.UNBOUND_FIELDS),
    summary="Leaves fields unbound that hide a type their class names (model hook).",
)
UPDATE_TYPE_ALIASES = PassDecl(
    "update_type_aliases",
    Phase.RENDER_PREPARATION,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.BASES,
        Fact.FIELD_SET,
        Fact.FIELD_NAMES,
        Fact.FIELD_TYPES,
        RenderFact.MODEL_ORDER,
        RenderFact.CLASS_NAMES,
        RenderFact.UNBOUND_FIELDS,
    ),
    writes=_facts(Fact.FIELD_TYPES, Fact.NULLABLE, RenderFact.QUOTING, RenderFact.TYPE_ALIAS_BODY),
    after=(
        After("fix_constructor_field_ordering", "ordering reads the field types before aliases quote them"),
        After("assign_forward_reference_fields", "the forward-reference assignment reads the field types unquoted"),
    ),
    summary="Quotes forward references and defers recursive containers.",
    removed_by="the step that quotes and binds references at render time without writing shared nodes",
)
COLLECT_LIVE_MODELS = PassDecl(
    "collect_live_models",
    Phase.RENDER_PREPARATION,
    Scope.MODULE,
    PassKind.BOOKKEEPING,
)
SET_VALIDATE_DEFAULT_ON_FIELDS = PassDecl(
    "set_validate_default_on_fields",
    Phase.RENDER_PREPARATION,
    Scope.MODULE,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.DEFAULTS,
        Fact.FIELD_TYPES,
        Fact.MODELS_EXIST,
        Fact.BASES,
        Fact.FIELD_SET,
        Fact.FIELD_NAMES,
        Fact.REQUIRED,
        RenderFact.BACKEND_CONFIG,
    ),
    writes=_facts(
        Fact.DEFAULTS,
        Fact.CONSTRAINTS,
        RenderFact.DEFAULT_VALIDATION,
        RenderFact.DEFAULT_EXPRESSION,
        RenderFact.IMPORT_ALIASES,
    ),
    after=(
        After(
            "assign_forward_reference_fields",
            "the forward-reference assignment reads which fields have a default, which deserializing it keeps",
        ),
    ),
)
WARN_REQUIRED_ASSIGNMENTS_AFTER_DEFAULTS = PassDecl(
    "warn_required_assignments_after_defaults",
    Phase.RENDER_PREPARATION,
    Scope.MODULE,
    PassKind.CHECK,
    writes=_facts(RenderFact.STDERR),
    reads=_facts(
        Fact.REQUIRED,
        Fact.DEFAULTS,
        RenderFact.FIELD_ORDER,
        RenderFact.FORCED_ASSIGNMENT,
        RenderFact.KEYWORD_ONLY,
    ),
)
KEEP_STRING_ALIAS_NAMES_OUT_OF_UNION_OPERATOR = PassDecl(
    "keep_string_alias_names_out_of_union_operator",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES, Fact.MODEL_KIND, Fact.NULLABLE, RenderFact.QUOTING, RenderFact.TYPE_ALIAS_BODY),
    writes=_facts(RenderFact.QUOTING),
    after=(
        After(
            "update_type_aliases",
            "an alias's value is a string once its module quotes it, and a module may name the alias of another one",
        ),
    ),
    summary=(
        "Writes Union and Optional where a union joins the name of a TypeAlias whose value is a string; the value of"
        " an alias of a model writes no annotation or call (prepare_type_alias_fields constrains no model)."
    ),
)
FIX_TAG_OPT_OUT_FIELD_ORDERING = PassDecl(
    "fix_tag_opt_out_field_ordering",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.REPAIR,
    reads=_facts(
        Fact.BASES,
        Fact.FIELD_SET,
        Fact.REQUIRED,
        Fact.DEFAULTS,
        RenderFact.FIELD_ORDER,
        RenderFact.KEYWORD_ONLY,
        RenderFact.BACKEND_CONFIG,
    ),
    writes=_facts(RenderFact.KEYWORD_ONLY),
    after=(
        After(
            "warn_required_assignments_after_defaults",
            "the pydantic warning and this msgspec repair never read or write the same models",
        ),
    ),
    removed_by="the step that validates a default only against the type it belongs to",
    condition="msgspec",
)
FINALIZE_RENDERED_NULLABILITY = PassDecl(
    "finalize_rendered_nullability",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES, Fact.NULLABLE, RenderFact.QUOTING),
    writes=_facts(Fact.NULLABLE, Fact.FIELD_TYPES),
    summary=(
        "Writes the None each type hint renders, once, after the module bodies set union operators and quotes;"
        " rendering and import collection write none."
    ),
)
COLLECT_ALL_MODELS = PassDecl(
    "collect_all_models",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.BOOKKEEPING,
)
PREPARE_TYPE_ALIAS_FIELDS = PassDecl(
    "prepare_type_alias_fields",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES, Fact.MODELS_EXIST, Fact.MODEL_KIND),
    writes=_facts(Fact.METADATA, RenderFact.TYPE_ALIAS_BODY, RenderFact.MODULE_IMPORTS),
    summary="Rewrites the bodies of type aliases (alias bodies are not part of FIELD_TYPES) and compiles patterns.",
    condition="an output that prepares the fields of type aliases (Pydantic)",
)
FINALIZE_TYPE_ALIAS_USERS = PassDecl(
    "finalize_type_alias_users",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.BASES,
        Fact.MODEL_KIND,
        Fact.FIELD_TYPES,
        Fact.REQUIRED,
        Fact.DEFAULTS,
        Fact.CONSTRAINTS,
        Fact.METADATA,
        RenderFact.MODULE_MEMBERSHIP,
        RenderFact.CLASS_NAMES,
        RenderFact.MODULE_IMPORTS,
        RenderFact.QUOTING,
        RenderFact.TYPE_ALIAS_BODY,
    ),
    writes=_facts(
        RenderFact.BACKEND_CONFIG,
        RenderFact.HINT_BODY_TYPES,
        RenderFact.MODULE_IMPORTS,
        RenderFact.IMPORT_ALIASES,
    ),
    summary=(
        "Lets the backend configure the regex engine of its models from their final patterns, also through the type "
        "aliases they use, and the arbitrary types they allow from their final field types (model hook), gives each "
        "field its copies of the types naming a model that its hint writes from type alias bodies, and in a module "
        "other than an evaluated alias's own the alias's value where it quotes a name (#7652, #7660), then imports the "
        "models that those and the inherited fields a model redeclares name."
    ),
    after=(After("prepare_type_alias_fields", "the alias bodies, whose patterns the copies leave out, are final"),),
)
WRITE_CONVERTED_DEFAULTS_IN_FINAL_TYPES = PassDecl(
    "write_converted_defaults_in_final_types",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.DEFAULTS,
        Fact.FIELD_TYPES,
        Fact.MODEL_KIND,
        Fact.BASES,
        Fact.FIELD_SET,
        Fact.FIELD_NAMES,
        RenderFact.DEFAULT_EXPRESSION,
    ),
    writes=_facts(Fact.DEFAULTS, RenderFact.DEFAULT_EXPRESSION, RenderFact.MODULE_IMPORTS),
    summary=(
        "Writes each default a schema converter read as a logical value (an XML Schema date, time, dateTime or "
        "dayTimeDuration; an Avro date, time, timestamp, decimal or duration) in the first form a member of the "
        "field's final type takes, a root model or type alias read by the type it holds: the logical object where a "
        "member is its class, the text it read where one is `str`, the physical value Avro encodes it as where one "
        "is `int`, `float` or `bool` for an integer or `bytes` for bytes; else the logical object, or the "
        "conversion's error where the logical class cannot hold the value; the values in a list, a mapping or an "
        "object default are read by the item, value and field types; the imports of an expression left out leave."
    ),
    after=(After("finalize_type_alias_users", "the field types the mappings and type overrides give are final"),),
)
BUILD_DEFAULT_VALUES = PassDecl(
    "build_default_values",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.DEFAULTS,
        Fact.FIELD_TYPES,
        Fact.FIELD_SET,
        Fact.FIELD_NAMES,
        Fact.FIELD_ALIASES,
        Fact.REQUIRED,
        Fact.MODEL_KIND,
        RenderFact.BACKEND_CONFIG,
        RenderFact.DEFAULT_EXPRESSION,
        RenderFact.DEFAULT_VALIDATION,
        RenderFact.MODULE_MEMBERSHIP,
        RenderFact.CLASS_NAMES,
        RenderFact.MODULE_IMPORTS,
        RenderFact.QUOTING,
    ),
    writes=_facts(
        Fact.DEFAULTS,
        RenderFact.DEFAULT_EXPRESSION,
        RenderFact.DEFAULT_VALIDATION,
        RenderFact.MODULE_IMPORTS,
        RenderFact.IMPORT_ALIASES,
    ),
    summary=(
        "Writes the defaults of fields as the values that build the models they hold, as the model type declares "
        "(`DataModel._default_construction`): under `--deserialize-default-values model` read whole at every depth "
        "(`read_default`) into the default; else the released row that builds the field's model from one object "
        "default, kept beside the default, which a custom template still reads as the object (`_built_default`); "
        "each field keeps its copy of the types of other fields' types its default names a model or an enum by, which "
        "its module imports. A field the decided nested factories (decide_nested_model_default_factories, before) "
        "give a factory has a default an object need not set. A default whose building never ends, as one walk of "
        "the construction states over the dataclass writes and what Pydantic validates and msgspec converts tells "
        "(`_endless_builds`), is not built: a dataclass write is left out, and Pydantic no longer validates the "
        "default and msgspec no longer converts it (`withdraw_default_build`)."
    ),
    condition="an output model type that builds the models of defaults (dataclasses, Pydantic v2, msgspec)",
    after=(
        After("finalize_type_alias_users", "the field types and the models their references name are final"),
        After("write_converted_defaults_in_final_types", "reads the converted defaults in the form their types take"),
    ),
)
MARK_SET_ITEM_MODELS_HASHABLE = PassDecl(
    "mark_set_item_models_hashable",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.CONTAINERS, Fact.FIELD_TYPES),
    writes=_facts(RenderFact.SET_ITEM_HASH),
)
APPLY_DECIDED_IMPORT_ALIASES = PassDecl(
    "apply_decided_import_aliases",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        RenderFact.IMPORT_ALIASES,
        Fact.FIELD_TYPES,
        Fact.BASES,
        RenderFact.DEFAULT_EXPRESSION,
        RenderFact.MODULE_MEMBERSHIP,
    ),
    writes=_facts(RenderFact.IMPORT_ALIASES, RenderFact.DEFAULT_EXPRESSION, RenderFact.MODULE_IMPORTS),
    after=(
        After("prepare_type_alias_fields", "aliases the types of alias bodies once they are final"),
        After("finalize_type_alias_users", "aliases the types the copies a model redeclares name"),
        After(
            "build_default_values", "aliases the runtime expressions and the copies of types the defaults built name"
        ),
    ),
    summary=(
        "Writes the import aliases each module decided (alias_shadowed_imports) into the types, annotations, runtime "
        "expressions, base classes and additional imports that passes after the decision wrote, such as type "
        "overrides and collapsed root types."
    ),
)
FINALIZE_STRUCTURED_IMPORTS = PassDecl(
    "finalize_structured_imports",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.DEFAULTS, Fact.CONSTRAINTS, Fact.FIELD_NAMES, RenderFact.MODULE_IMPORTS),
    writes=_facts(RenderFact.DEFAULT_EXPRESSION, RenderFact.IMPORT_ALIASES, RenderFact.MODULE_IMPORTS),
    after=(
        After("prepare_type_alias_fields", "aliases imports after alias bodies dropped their con* imports"),
        After("finalize_type_alias_users", "aliases imports after the copies a model redeclares imported their models"),
        After("apply_decided_import_aliases", "aliases imports after the types written late took the decided aliases"),
        After("build_default_values", "aliases imports after the defaults built imported what they name"),
    ),
    summary="Aliases imports that runtime default expressions shadow.",
    target=Phase.IMPORTS,
)
FINALIZE_SEQUENCE_INTERFACE = PassDecl(
    "finalize_sequence_interface",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.MODEL_KIND, Fact.FIELD_TYPES, RenderFact.CLASS_NAMES),
    writes=_facts(RenderFact.BACKEND_CONFIG),
    after=(
        After("finalize_type_alias_users", "both write backend config; the sequence interface is decided last"),
        After("build_default_values", "the defaults built read the dataclass decorator, which the interface leaves"),
    ),
    condition="use_root_model_sequence_interface",
)
DECIDE_NESTED_MODEL_DEFAULT_FACTORIES = PassDecl(
    "decide_nested_model_default_factories",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.PLAN,
    reads=_facts(Fact.FIELD_TYPES, Fact.MODELS_EXIST, RenderFact.MODEL_ORDER),
    condition="use_default_factory_for_optional_nested_models",
    summary=(
        "Decides, from the final model order and reference cycles, the default factories of optional nested models"
        " that the render plans read (row legacy.L-NF)."
    ),
)
ORDER_CONSTRUCTOR_FIELDS_BY_DECIDED_NESTED_FACTORIES = PassDecl(
    "order_constructor_fields_by_decided_nested_factories",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.FIELD_SET,
        Fact.FIELD_NAMES,
        Fact.FIELD_TYPES,
        Fact.REQUIRED,
        Fact.NULLABLE,
        Fact.DEFAULTS,
        RenderFact.FIELD_ORDER,
        RenderFact.KEYWORD_ONLY,
        RenderFact.FORCED_ASSIGNMENT,
        RenderFact.BACKEND_CONFIG,
    ),
    writes=_facts(Fact.REQUIRED, RenderFact.FIELD_ORDER, RenderFact.KEYWORD_ONLY, RenderFact.FORCED_ASSIGNMENT),
    condition="use_default_factory_for_optional_nested_models and order_constructor_fields_by_written_defaults",
    after=(After("build_default_values", "orders the fields after the defaults they read are written"),),
    summary=(
        "Orders constructor fields again by the decided nested factories, which the orderings before leave out"
        " under --order-constructor-fields-by written-defaults."
    ),
)
FREEZE_FIELD_RENDER_PLANS = PassDecl(
    "freeze_field_render_plans",
    Phase.RENDER_PREPARATION,
    Scope.GLOBAL,
    PassKind.PLAN,
    reads=_facts(
        *Fact,
        RenderFact.FIELD_ORDER,
        RenderFact.KEYWORD_ONLY,
        RenderFact.FORCED_ASSIGNMENT,
        RenderFact.DEFAULT_VALIDATION,
        RenderFact.DEFAULT_EXPRESSION,
        RenderFact.BACKEND_CONFIG,
        RenderFact.HINT_BODY_TYPES,
    ),
    summary="Freezes one render plan per field of the built-in output models, which rendering reads; B2 follows.",
)

SNAPSHOT_MODEL_IMPORTS = PassDecl(
    "snapshot_model_imports",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.PLAN,
    reads=_facts(
        *Fact,
        RenderFact.IMPORT_ALIASES,
        RenderFact.QUOTING,
        RenderFact.TYPE_ALIAS_BODY,
        RenderFact.HINT_BODY_TYPES,
        RenderFact.DEFAULT_EXPRESSION,
        RenderFact.BACKEND_CONFIG,
    ),
    summary="Collects the imports of every model once; B2 precedes it.",
)
APPEND_MODEL_IMPORTS = PassDecl(
    "append_model_imports",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    writes=_facts(RenderFact.MODULE_IMPORTS),
)
REMOVE_UNUSED_MODELS = PassDecl(
    "remove_unused_models",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.MODELS_EXIST),
    writes=_facts(Fact.MODELS_EXIST, RenderFact.MODULE_IMPORTS, RenderFact.MODULE_MEMBERSHIP),
    after=(
        After("append_model_imports", "removes the imports of unused models after every model added its imports"),
        After("snapshot_model_imports", "the snapshot holds the imports of unused models, which leave with them"),
    ),
    summary="Removes the models that collapse left unused from their modules.",
)
VALIDATE_EXPLICIT_FIELD_ALIASES = PassDecl(
    "validate_explicit_field_aliases",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.CHECK,
    reads=_facts(Fact.FIELD_ALIASES, Fact.FIELD_NAMES),
    condition="aliases",
)
PREPARE_SCHEMA_RUNTIME_VALIDATION_MODULE_CODE = PassDecl(
    "prepare_schema_runtime_validation_module_code",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_NAMES, RenderFact.CLASS_NAMES),
    writes=_facts(RenderFact.MODULE_CODE, RenderFact.MODULE_IMPORTS),
    after=(After("remove_unused_models", "plans validator helpers for the kept models"),),
    condition="generate_schema_validators",
)
SYNC_SCHEMA_RUNTIME_VALIDATION_MODULE_IMPORTS = PassDecl(
    "sync_schema_runtime_validation_module_imports",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(RenderFact.MODULE_CODE),
    writes=_facts(RenderFact.MODULE_IMPORTS),
    after=(After("prepare_schema_runtime_validation_module_code", "adds the imports of the planned helpers"),),
    condition="generate_schema_validators",
)
MERGE_RUNTIME_EXPRESSION_IMPORTS = PassDecl(
    "merge_runtime_expression_imports",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(RenderFact.DEFAULT_EXPRESSION),
    writes=_facts(RenderFact.MODULE_IMPORTS),
    after=(
        After(
            "sync_schema_runtime_validation_module_imports",
            "both add module imports; runtime expressions come after validator helpers",
        ),
    ),
    condition="a pass created a runtime expression (_has_runtime_expressions)",
)
REMOVE_UNUSED_IMPORTS = PassDecl(
    "remove_unused_imports",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.REPAIR,
    reads=_facts(Fact.FIELD_TYPES, RenderFact.MODULE_IMPORTS, RenderFact.CLASS_NAMES, RenderFact.MODULE_CODE),
    writes=_facts(RenderFact.MODULE_IMPORTS),
    removed_by="the step that writes imports from module import plans",
    after=(After("merge_runtime_expression_imports", "removes unused imports once every producer added its imports"),),
    summary="Drops the imports no rendered name uses; becomes a check.",
)
RESOLVE_MODULE_IMPORT_CONFLICTS = PassDecl(
    "resolve_module_import_conflicts",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_NAMES, RenderFact.MODULE_IMPORTS),
    writes=_facts(RenderFact.MODULE_IMPORTS, RenderFact.IMPORT_ALIASES),
    after=(After("remove_unused_imports", "resolves the conflicts of the imports that are used"),),
    summary="Lets the backend alias imports that clash with names of the module (model hook).",
)
ALIAS_BUILTIN_SHADOWING_MODULE_IMPORTS = PassDecl(
    "alias_builtin_shadowing_module_imports",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES, RenderFact.MODULE_MEMBERSHIP, RenderFact.MODULE_IMPORTS, RenderFact.IMPORT_ALIASES),
    writes=_facts(RenderFact.MODULE_IMPORTS, RenderFact.IMPORT_ALIASES, RenderFact.QUOTING),
    after=(After("resolve_module_import_conflicts", "aliases the module imports once their names are final"),),
    summary="Aliases a module import named like a builtin that its module also writes bare, e.g. ``list[str]``.",
)
ALIAS_BUILTINS_HIDDEN_BY_SUBMODULES = PassDecl(
    "alias_builtins_hidden_by_submodules",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES, RenderFact.MODULE_MEMBERSHIP, RenderFact.MODULE_IMPORTS, RenderFact.IMPORT_ALIASES),
    writes=_facts(RenderFact.MODULE_IMPORTS, RenderFact.IMPORT_ALIASES, RenderFact.QUOTING),
    after=(
        After("alias_builtin_shadowing_module_imports", "aliases the builtins once the module imports are aliased"),
    ),
    summary=(
        "Renames the import of a model that a package's own submodule hides the name of, and imports a builtin that "
        "it hides, e.g. ``list``, under an alias for its bare uses."
    ),
)
BIND_MODULE_FIELD_NAMES = PassDecl(
    "bind_module_field_names",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.REPAIR,
    reads=_facts(Fact.FIELD_NAMES, RenderFact.MODULE_IMPORTS),
    writes=_facts(RenderFact.IMPORT_ALIASES, RenderFact.UNBOUND_FIELDS),
    after=(
        After("resolve_module_import_conflicts", "binds field names against the final import names"),
        After("alias_builtin_shadowing_module_imports", "binds field names against the aliases of module imports"),
        After("alias_builtins_hidden_by_submodules", "binds field names against the aliases of hidden builtins"),
    ),
    removed_by="the step that writes imports from module import plans",
    condition="a class takes a name its module imports, which ``change_imported_model_name`` reads",
    summary=(
        "Binds the names that a field name hides from the text of its class under aliases (``object_aliased``) "
        "before the renames read the names the module imports; elsewhere the module render binds them."
    ),
)
CHANGE_IMPORTED_MODEL_NAME = PassDecl(
    "change_imported_model_name",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(Fact.FIELD_TYPES, RenderFact.MODULE_IMPORTS, RenderFact.CLASS_NAMES),
    writes=_facts(RenderFact.CLASS_NAMES),
    summary=(
        "Renames models that collide with imports, or with an import every module writes that a type of the module "
        "names as text, the last class-name change."
    ),
)
IMPORT_MODELS_OF_HIDDEN_SUBMODULES = PassDecl(
    "import_models_of_hidden_submodules",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        Fact.FIELD_TYPES,
        Fact.FIELD_NAMES,
        Fact.MODELS_EXIST,
        RenderFact.MODULE_MEMBERSHIP,
        RenderFact.MODEL_ORDER,
        RenderFact.UNBOUND_FIELDS,
        RenderFact.BACKEND_CONFIG,
        RenderFact.CLASS_NAMES,
        RenderFact.MODULE_IMPORTS,
        RenderFact.IMPORT_ALIASES,
    ),
    writes=_facts(RenderFact.MODULE_IMPORTS, RenderFact.IMPORT_ALIASES, RenderFact.QUOTING),
    after=(
        After(
            "change_imported_model_name",
            "decides on the final class names; the new imports take names that no class holds",
        ),
        After(
            "bind_module_field_names",
            "imports the models anew once field names are bound; the new imports take names that no field holds",
        ),
    ),
    summary=(
        "Imports a model of a submodule from the submodule where its package's ``__init__`` binds the submodule's name "
        "itself, by its ``__future__`` import or a class it defines or forwards from an import cycle merge, e.g. "
        "``from .annotations import Item``, or where another "
        "import of the module binds the name of its module import, e.g. ``from .BaseModel import Thing`` beside "
        "``pydantic.BaseModel``, names the enum of an "
        "enum member literal through that import, e.g. ``Literal[Kind.book]``, and imports under an alias what the "
        "``__init__`` imports by the name of a submodule that the output loads, e.g. ``Any_aliased``."
    ),
)
NAME_FINAL_CLASSES_OF_ADDITIONAL_PROPERTIES = PassDecl(
    "name_final_classes_of_additional_properties",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(
        RenderFact.CLASS_NAMES, RenderFact.IMPORT_ALIASES, RenderFact.MODULE_MEMBERSHIP, RenderFact.MODEL_ORDER
    ),
    writes=_facts(RenderFact.BACKEND_CONFIG),
    after=(
        After(
            "import_models_of_hidden_submodules",
            "names the classes of other modules through their final imports; backend config is written after the "
            "hidden submodules are decided, as `decide_config_items` writes it later",
        ),
    ),
    condition="additional properties reference classes",
    summary="Renders backend settings that name the classes of additional properties (TypedDict extra_items) "
    "from their final names, a class of another module through its import (model hook), as a string only where a "
    "class it names is not bound when the class statement runs: the class itself or one its module declares later.",
)
REFRESH_SEQUENCE_INTERFACE_AFTER_RENAMES = PassDecl(
    "refresh_sequence_interface_after_renames",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.REPAIR,
    reads=_facts(RenderFact.CLASS_NAMES),
    writes=_facts(RenderFact.BACKEND_CONFIG),
    removed_by="the step that writes imports from module import plans",
    after=(
        After(
            "name_final_classes_of_additional_properties",
            "both write backend config; the sequence interface is decided last",
        ),
        After(
            "import_models_of_hidden_submodules",
            "backend config is written after the hidden submodules are decided, as `decide_config_items` writes it "
            "later",
        ),
    ),
    condition="use_root_model_sequence_interface and a model was renamed",
)
REPLAN_SCHEMA_VALIDATORS_AFTER_RENAMES = PassDecl(
    "replan_schema_validators_after_renames",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.REPAIR,
    reads=_facts(RenderFact.CLASS_NAMES),
    writes=_facts(RenderFact.MODULE_CODE, RenderFact.MODULE_IMPORTS),
    removed_by="the step that writes imports from module import plans",
    after=(
        After("change_imported_model_name", "plans the validator helpers again for the renamed models"),
        After("bind_module_field_names", "binding reads the module imports before the helpers are planned again"),
        After(
            "import_models_of_hidden_submodules",
            "adds the imports of the helpers once the models of hidden submodules are imported",
        ),
    ),
    condition="generate_schema_validators and a model was renamed",
)
DECIDE_CONFIG_ITEMS = PassDecl(
    "decide_config_items",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.PLAN,
    reads=_facts(Fact.CONSTRAINTS, RenderFact.BACKEND_CONFIG, RenderFact.MODULE_CODE),
    writes=_facts(RenderFact.BACKEND_CONFIG, RenderFact.MODULE_CODE),
    after=(
        After(
            "name_final_classes_of_additional_properties", "both write backend config; config items are decided last"
        ),
        After("refresh_sequence_interface_after_renames", "both write backend config; config items are decided last"),
        After(
            "replan_schema_validators_after_renames",
            "reads the neutral extra config that planning the validator helpers sets on root models",
        ),
    ),
    summary="Decides the config items each model's class writes (model hook).",
)
REMAP_IMPORT_OVERRIDES = PassDecl(
    "remap_import_overrides",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(RenderFact.MODULE_IMPORTS),
    writes=_facts(RenderFact.MODULE_IMPORTS),
    after=(
        After("replan_schema_validators_after_renames", "import overrides move the final imports"),
        After("import_models_of_hidden_submodules", "import overrides move the final imports"),
    ),
    condition="import_overrides",
)
REJECT_UNAVAILABLE_IMPORTS = PassDecl(
    "reject_unavailable_imports",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.CHECK,
    reads=_facts(RenderFact.MODULE_IMPORTS),
    condition="a configured type is unavailable on the target Python",
)

RECORD_GENERATED_CLASS_NAMES = PassDecl(
    "record_generated_class_names",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.BOOKKEEPING,
    reads=_facts(RenderFact.CLASS_NAMES),
    condition="class names are collected, or the run records what it names",
)
TRANSLATE_FINAL_NAME_KEYS = PassDecl(
    "translate_final_name_keys",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.BOOKKEEPING,
    reads=_facts(RenderFact.CLASS_NAMES),
    condition=(
        "a key of the options read at L1 exists, a model was renamed after L2, and the run neither applies such names"
        " nor records what it names"
    ),
    summary=(
        "Records the output names of the models renamed after L2 that keys of the options read at L1 name, by the"
        " path the model had at L2, for the parse again that gives them to those models."
    ),
)
RECORD_MODEL_PLACEMENT = PassDecl(
    "record_model_placement",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.BOOKKEEPING,
    reads=_facts(RenderFact.CLASS_NAMES, RenderFact.MODULE_MEMBERSHIP),
    condition="typed or untyped nullable maps",
)
CHECK_MODEL_INHERITANCE = PassDecl(
    "check_model_inheritance",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.CHECK,
    reads=_facts(Fact.BASES, Fact.FIELD_SET, RenderFact.MODULE_MEMBERSHIP),
)
REJECT_ALIAS_CYCLES_WITHOUT_SCHEMA = PassDecl(
    "reject_alias_cycles_without_schema",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.CHECK,
    reads=_facts(
        Fact.MODELS_EXIST,
        Fact.MODEL_KIND,
        Fact.FIELD_TYPES,
        Fact.CONSTRAINTS,
        Fact.NULLABLE,
        RenderFact.TYPE_ALIAS_BODY,
        RenderFact.MODULE_MEMBERSHIP,
    ),
    condition="output that Pydantic builds or msgspec decodes",
)
REJECT_LONE_SURROGATES_PYDANTIC_READS = PassDecl(
    "reject_lone_surrogates_pydantic_reads",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.CHECK,
    reads=_facts(Fact.MODEL_KIND, Fact.FIELD_SET, Fact.FIELD_ALIASES, Fact.FIELD_TYPES, Fact.DEFAULTS),
    condition="output that Pydantic builds",
)
WARN_ABOUT_DROPPED_CONSTRAINTS = PassDecl(
    "warn_about_dropped_constraints",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.CHECK,
    writes=_facts(RenderFact.STDERR),
    reads=_facts(Fact.CONSTRAINTS, Fact.FIELD_TYPES),
)
WARN_ABOUT_DECIMAL_DEFAULTS = PassDecl(
    "warn_about_decimal_defaults",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.CHECK,
    writes=_facts(RenderFact.STDERR),
    reads=_facts(Fact.DEFAULTS),
    after=(After("warn_about_dropped_constraints", "warnings keep their order"),),
)
WARN_ABOUT_VARIANT_DISCRIMINATOR_TAGS = PassDecl(
    "warn_about_variant_discriminator_tags",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.CHECK,
    writes=_facts(RenderFact.STDERR),
    reads=_facts(Fact.DISCRIMINATOR_TAGS),
    after=(After("warn_about_decimal_defaults", "warnings keep their order"),),
)
WARN_ABOUT_MSGSPEC_DECODING = PassDecl(
    "warn_about_msgspec_decoding",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.CHECK,
    writes=_facts(RenderFact.STDERR),
    reads=_facts(Fact.FIELD_TYPES),
    after=(After("warn_about_variant_discriminator_tags", "warnings keep their order"),),
    condition="msgspec",
)
WARN_ABOUT_UNMATCHED_TYPE_OVERRIDE_KEYS = PassDecl(
    "warn_about_unmatched_type_override_keys",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.CHECK,
    writes=_facts(RenderFact.STDERR),
    reads=_facts(Fact.TYPE_OVERRIDES, Fact.FIELD_NAMES, RenderFact.CLASS_NAMES),
    after=(After("warn_about_msgspec_decoding", "warnings keep their order"),),
    condition="type_overrides",
)
SET_NESTED_MODEL_DEFAULT_FACTORY_METADATA = PassDecl(
    "set_nested_model_default_factory_metadata",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    writes=_facts(RenderFact.DEFAULT_EXPRESSION),
    condition="use_default_factory_for_optional_nested_models",
    summary=(
        "Publishes the nested-factory decision on the models, for the models that render without frozen plans"
        " (GraphQL unions, custom output models; row legacy.L-NF)."
    ),
)
REJECT_PYTHON_REGEX_UNTRUSTED_INPUT = PassDecl(
    "reject_python_regex_untrusted_input",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.CHECK,
    reads=_facts(
        Fact.MODEL_KIND,
        Fact.FIELD_SET,
        Fact.FIELD_TYPES,
        Fact.CONSTRAINTS,
        RenderFact.TYPE_ALIAS_BODY,
        RenderFact.BACKEND_CONFIG,
    ),
    condition="untrusted_input",
)
RECORD_PYDANTIC_FLOOR = PassDecl(
    "record_pydantic_floor",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.CHECK,
    reads=_facts(
        Fact.MODEL_KIND,
        Fact.FIELD_TYPES,
        Fact.CONSTRAINTS,
        Fact.FIELD_ALIASES,
        RenderFact.TYPE_ALIAS_BODY,
        RenderFact.BACKEND_CONFIG,
    ),
    condition="a generation run records the Pydantic floors",
)
ADD_ROOT_INIT_RESULT = PassDecl(
    "add_root_init_result",
    Phase.IMPORTS,
    Scope.GLOBAL,
    PassKind.BOOKKEEPING,
    reads=_facts(RenderFact.MODULE_MEMBERSHIP),
)

RENDER_MODULES = PassDecl(
    "render_modules",
    Phase.RENDER,
    Scope.GLOBAL,
    PassKind.TRANSFORM,
    reads=_facts(*Fact, *RenderFact),
    writes=_facts(Fact.FIELD_TYPES, RenderFact.IMPORT_ALIASES, RenderFact.UNBOUND_FIELDS),
    summary=(
        "L7: renders every module; binds the names that a "
        "field name hides from the text it renders under aliases (``object_aliased``); seeds a parse again where a "
        "module of a modular output fails to import, or where the names a package binds disagree with the renames of "
        "its submodules."
    ),
)

PASS_DECLS: tuple[PassDecl, ...] = in_execution_order(
    REFRESH_CUSTOM_TEMPLATE_PATHS,
    SET_TYPED_EXTRA_ANNOTATION_MODE,
    PARSE_RAW,
    INDEX_CONST_NARROWED_VALUES,
    SETTLE_YIELDING_NAMES,
    NAME_MODELS,
    REPORT_PARSE_DIAGNOSTICS,
    WARN_ABOUT_UNMATCHED_MODEL_NAME_KEYS,
    PREPARE_PARSE_CONFIG,
    SORT_DATA_MODELS,
    RECORD_SOURCE_REFERENCE_PATHS,
    SORT_BASE_CLASSES_FOR_MRO,
    GROUP_MODELS_BY_MODULE,
    RESET_COLLAPSED_REUSE_STATE,
    SNAPSHOT_UNION_TAGS,
    DELETE_DUPLICATE_MODELS,
    REPLACE_DUPLICATE_NAME_IN_MODULE,
    ALIAS_FIELDLESS_CHILDREN_OF_ROOT_ALIASES,
    APPLY_FORCED_INVALID_DOTTED_STDOUT_REPAIR,
    RENAME_SUBMODULES_HIDDEN_BY_CLASSES,
    REUSE_MODEL_TREE_SCOPE,
    RESOLVE_CIRCULAR_IMPORTS,
    CONFIGURE_CODE_FORMATTER,
    DETECT_STANDARD_GENERATION_TEMPLATES,
    RESET_PER_RUN_STATE,
    FLATTEN_CONFLICTING_BASE_LAYOUTS,
    UNCONSTRAIN_UNION_MEMBERS,
    SET_CIRCULAR_ROOT_MODEL_PATHS,
    RECORD_EMITTING_MODULES,
    RECORD_DECIMAL_ALIAS_MODELS,
    ALIAS_SHADOWED_IMPORTS,
    OVERRIDE_REQUIRED_FIELD,
    REPLACE_UNIQUE_LIST_TO_SET,
    CHANGE_FROM_IMPORT,
    EXTRACT_INHERITED_ENUM,
    MARK_UNUSED_MODELS_START,
    SET_REFERENCE_DEFAULT_VALUE_TO_FIELD,
    REUSE_MODEL,
    REPLACE_MERGED_UNIQUE_LIST_TO_SET,
    COLLAPSE_ROOT_MODELS,
    REPLACE_UNHASHABLE_UNIQUE_SET_TO_LIST,
    SET_DEFAULT_ENUM_MEMBER,
    SORT_MODELS,
    CHANGE_FIELD_NAME,
    RESTORE_INHERITED_FIELD_NAMES_FOR_UNIQUE_ALIASES,
    APPLY_DISCRIMINATOR_TYPE,
    TYPE_CONST_NARROWED_VALUES,
    SET_ONE_LITERAL_ON_DEFAULT,
    REFRESH_FIELD_CONFIG,
    RENAME_FIELDS_HIDING_TYPES,
    REMOVE_OVERRIDDEN_MODELS,
    APPLY_FIELD_TYPE_OVERRIDES,
    TYPE_DICT_KEYS_BY_ROOT_TYPES,
    FIX_CONSTRUCTOR_FIELD_ORDERING_EARLY,
    SNAPSHOT_MODULE_UNUSED_MODELS,
    APPLY_BASE_CLASS_TYPE_OVERRIDES,
    SETTLE_KEPT_PARENT_ROOTS,
    WRITE_RULE_ALIASES_AS_CLASSES,
    NAME_INNER_MODELS_IN_RULES,
    APPLY_BASE_STAND_IN_IMPORTS,
    CONSTRAIN_FIELDS_BY_THEIR_REFERENCE_SITES,
    TYPE_USERS_OF_LOOPING_REF_CHAINS_BY_ANY,
    WRITE_PLAIN_ALIASES_FOR_RECURSIVE_MODELS,
    RENAME_FIELDS_READ_THROUGH_ALIAS_STRINGS,
    FOLLOW_HIDING_FIELD_RENAMES,
    SETTLE_DISCRIMINATED_UNIONS,
    TAG_FIELDS_OF_TAGGED_BASES,
    FLATTEN_CONFLICTING_FINAL_LAYOUTS,
    FLATTEN_NARROWED_INHERITED_FIELDS,
    WRITE_ENUM_MEMBER_TAGS_AS_VALUES,
    WARN_ENUMS_ADMITTING_OTHER_VALUES,
    IMPORT_REMOVED_REUSE_CANONICALS,
    IMPORT_RENAMED_TYPES,
    IMPORT_ENUM_MEMBER_LITERAL_CLASSES,
    APPLY_GENERIC_BASE_CLASS,
    ASSIGN_FORWARD_REFERENCE_FIELDS,
    FIX_CONSTRUCTOR_FIELD_ORDERING,
    SETTLE_MODULE_UNUSED_MODELS,
    UNBIND_HIDDEN_TYPE_FIELDS,
    UPDATE_TYPE_ALIASES,
    COLLECT_LIVE_MODELS,
    SET_VALIDATE_DEFAULT_ON_FIELDS,
    WARN_REQUIRED_ASSIGNMENTS_AFTER_DEFAULTS,
    KEEP_STRING_ALIAS_NAMES_OUT_OF_UNION_OPERATOR,
    FIX_TAG_OPT_OUT_FIELD_ORDERING,
    FINALIZE_RENDERED_NULLABILITY,
    COLLECT_ALL_MODELS,
    PREPARE_TYPE_ALIAS_FIELDS,
    FINALIZE_TYPE_ALIAS_USERS,
    DECIDE_NESTED_MODEL_DEFAULT_FACTORIES,
    WRITE_CONVERTED_DEFAULTS_IN_FINAL_TYPES,
    BUILD_DEFAULT_VALUES,
    MARK_SET_ITEM_MODELS_HASHABLE,
    APPLY_DECIDED_IMPORT_ALIASES,
    FINALIZE_STRUCTURED_IMPORTS,
    FINALIZE_SEQUENCE_INTERFACE,
    ORDER_CONSTRUCTOR_FIELDS_BY_DECIDED_NESTED_FACTORIES,
    FREEZE_FIELD_RENDER_PLANS,
    SNAPSHOT_MODEL_IMPORTS,
    APPEND_MODEL_IMPORTS,
    REMOVE_UNUSED_MODELS,
    VALIDATE_EXPLICIT_FIELD_ALIASES,
    PREPARE_SCHEMA_RUNTIME_VALIDATION_MODULE_CODE,
    SYNC_SCHEMA_RUNTIME_VALIDATION_MODULE_IMPORTS,
    MERGE_RUNTIME_EXPRESSION_IMPORTS,
    REMOVE_UNUSED_IMPORTS,
    RESOLVE_MODULE_IMPORT_CONFLICTS,
    ALIAS_BUILTIN_SHADOWING_MODULE_IMPORTS,
    ALIAS_BUILTINS_HIDDEN_BY_SUBMODULES,
    BIND_MODULE_FIELD_NAMES,
    CHANGE_IMPORTED_MODEL_NAME,
    IMPORT_MODELS_OF_HIDDEN_SUBMODULES,
    NAME_FINAL_CLASSES_OF_ADDITIONAL_PROPERTIES,
    REFRESH_SEQUENCE_INTERFACE_AFTER_RENAMES,
    REPLAN_SCHEMA_VALIDATORS_AFTER_RENAMES,
    DECIDE_CONFIG_ITEMS,
    REMAP_IMPORT_OVERRIDES,
    REJECT_UNAVAILABLE_IMPORTS,
    RECORD_GENERATED_CLASS_NAMES,
    TRANSLATE_FINAL_NAME_KEYS,
    RECORD_MODEL_PLACEMENT,
    CHECK_MODEL_INHERITANCE,
    REJECT_ALIAS_CYCLES_WITHOUT_SCHEMA,
    REJECT_LONE_SURROGATES_PYDANTIC_READS,
    WARN_ABOUT_DROPPED_CONSTRAINTS,
    WARN_ABOUT_DECIMAL_DEFAULTS,
    WARN_ABOUT_VARIANT_DISCRIMINATOR_TAGS,
    WARN_ABOUT_MSGSPEC_DECODING,
    WARN_ABOUT_UNMATCHED_TYPE_OVERRIDE_KEYS,
    SET_NESTED_MODEL_DEFAULT_FACTORY_METADATA,
    REJECT_PYTHON_REGEX_UNTRUSTED_INPUT,
    RECORD_PYDANTIC_FLOOR,
    ADD_ROOT_INIT_RESULT,
    RENDER_MODULES,
)
"""Every declaration, in execution order."""


@unique
class Boundary(Enum):
    """A point between segments where what passes may read or write changes."""

    PARSED = "parsed"
    """L1 is over: the write guards are armed."""
    MODULE_DONE = "module-done"
    """The passes of one output module are over."""
    FACTS_FINAL = "B1"
    """Every fact is final; decisions start."""
    DECIDED = "decided"
    """Every decision is written; render preparation starts."""
    RENDER_READY = "B2"
    """Render preparation is over; import collection starts."""


BOUNDARY_BEFORE: Final = {
    "settle": Boundary.PARSED,
    "decide": Boundary.FACTS_FINAL,
    "render_preparation": Boundary.DECIDED,
    "imports": Boundary.RENDER_READY,
}
"""The boundary each segment enters before its steps, by segment name; ``MODULE_DONE`` ends each module body."""
HOOK_BODIES: Final = {
    "build_module_structure": "STRUCTURE_BODY",
    "process_single_module": "MODULE_BODY",
    "finalize_modules": "FINALIZE_SEGMENTS",
}
"""The table of ``parser/_passes/_tables.py`` that the default implementation of each hook runs, by hook name."""
DECISION_DECLS: Final[dict[str, PassDecl]] = {
    "omit_held_null": PassDecl(
        "omit_held_null",
        Phase.DECIDE,
        Scope.GLOBAL,
        PassKind.TRANSFORM,
        reads=frozenset({Fact.FIELD_TYPES, Fact.NULLABLE, Fact.MODEL_KIND}),
        writes=frozenset({Fact.FIELD_TYPES, Fact.NULLABLE}),
        summary="Drops the None a type restates of the model it names when that model holds null itself.",
        condition="--omit-redundant-reference-null",
        module="parser/_held_null.py",
        writer_methods=("drop_held_null",),
    ),
    "omit_untaken_union_constraints": PassDecl(
        "omit_untaken_union_constraints",
        Phase.DECIDE,
        Scope.GLOBAL,
        PassKind.TRANSFORM,
        reads=frozenset({Fact.FIELD_TYPES, Fact.CONSTRAINTS, Fact.MODEL_KIND, Fact.BASES}),
        writes=frozenset({Fact.CONSTRAINTS, Fact.FIELD_TYPES}),
        summary=(
            "Drops the keywords beside a union that a member cannot take when every member keeps the check without"
            " them, or writes them on a plain string member that would lose them."
        ),
        after=(
            After("omit_held_null", "reads the member types after the None omission rewrote them"),
            After("serialize_as_any_for_every_subclass", "copies the field types after the subclass marking"),
            After("merge_msgspec_str_like_union_members", "reads the union members after str-like members merged"),
        ),
        condition="--field-constraints",
        module="parser/_union_constraints.py",
        writer_methods=("drop_field_constraints",),
    ),
    "serialize_as_any_for_every_subclass": PassDecl(
        "serialize_as_any_for_every_subclass",
        Phase.DECIDE,
        Scope.GLOBAL,
        PassKind.TRANSFORM,
        reads=frozenset({Fact.BASES, Fact.FIELD_SET}),
        writes=frozenset({Fact.FIELD_TYPES}),
        summary=(
            "Marks each live model by whether a subclass at any depth adds fields, which wraps the types naming it in"
            " SerializeAsAny."
        ),
        after=(After("omit_held_null", "marks the models whose referencing types the None omission rewrote"),),
        condition="--use-serialize-as-any-for-every-subclass",
        module="parser/_serialize_as_any.py",
        writer_methods=("mark_serialized_as_any",),
    ),
    "write_unique_items_as_sets": PassDecl(
        "write_unique_items_as_sets",
        Phase.DECIDE,
        Scope.GLOBAL,
        PassKind.TRANSFORM,
        reads=frozenset({
            Fact.FIELD_TYPES,
            Fact.CONSTRAINTS,
            Fact.DEFAULTS,
            Fact.MODEL_KIND,
            Fact.BASES,
            Fact.FIELD_SET,
            Fact.METADATA,
            Fact.NULLABLE,
        }),
        writes=frozenset({Fact.CONTAINERS, Fact.FIELD_TYPES, Fact.DEFAULTS}),
        summary=(
            "Writes each uniqueItems list as a set where every value of its final items hashes by value, and its list"
            " default as a set."
        ),
        after=(
            After("omit_held_null", "reads the item types after the None omission rewrote them"),
            After("omit_untaken_union_constraints", "reads the constraints the union decision wrote"),
            After("merge_msgspec_str_like_union_members", "reads the item types after str-like union members merged"),
        ),
        condition="--use-unique-items-as-set-by-value",
        module="parser/_unique_sets.py",
        writer_methods=("write_sets", "write_additional_properties_sets"),
    ),
    "omit_incomplete_model_defaults": PassDecl(
        "omit_incomplete_model_defaults",
        Phase.DECIDE,
        Scope.GLOBAL,
        PassKind.TRANSFORM,
        reads=frozenset({
            Fact.DEFAULTS,
            Fact.FIELD_TYPES,
            Fact.NULLABLE,
            Fact.MODEL_KIND,
            Fact.BASES,
            Fact.FIELD_SET,
            Fact.FIELD_NAMES,
            Fact.REQUIRED,
        }),
        writes=frozenset({Fact.DEFAULTS, Fact.NULLABLE}),
        summary=(
            "Writes each field whose object default lacks required fields of its model without that default: the"
            " default None and the nullability it has without the default, which the constructor ordering then places"
            " as a field without a default."
        ),
        after=(
            After(
                "omit_held_null",
                "reads the field types and nullability after the None omission rewrote them, as the omission did when"
                " it prepared rendering",
            ),
            After(
                "write_unique_items_as_sets",
                "the set decision reads the object default, which makes its model hash by identity, as before the"
                " omission",
            ),
        ),
        condition="--omit-incomplete-model-defaults",
        module="parser/_incomplete_defaults.py",
        writer_methods=("omit_default",),
    ),
    "merge_msgspec_str_like_union_members": PassDecl(
        "merge_msgspec_str_like_union_members",
        Phase.DECIDE,
        Scope.GLOBAL,
        PassKind.TRANSFORM,
        reads=frozenset({Fact.FIELD_TYPES, Fact.MODEL_KIND}),
        writes=frozenset({Fact.FIELD_TYPES}),
        summary=(
            "Writes one str in place of the str-like members of a msgspec union that holds more than one of them, which"
            " msgspec refuses to decode."
        ),
        after=(
            After("omit_held_null", "reads the union members after the None omission rewrote them"),
            After("serialize_as_any_for_every_subclass", "writes the field types after the SerializeAsAny marks"),
        ),
        condition="--merge-msgspec-str-like-union-members",
        module="parser/_str_like_unions.py",
        writer_methods=("merge_str_like_members",),
    ),
    "order_bool_before_float_union_members": PassDecl(
        "order_bool_before_float_union_members",
        Phase.DECIDE,
        Scope.GLOBAL,
        PassKind.TRANSFORM,
        reads=frozenset({Fact.FIELD_TYPES, Fact.METADATA, Fact.MODEL_KIND}),
        writes=frozenset({Fact.FIELD_TYPES}),
        summary=(
            "Writes the bool members of each union before its first float member, which the union serializer of"
            " Pydantic before 2.9 would take a bool for."
        ),
        after=(
            After("omit_held_null", "reads the union members after the None omission rewrote them"),
            After("serialize_as_any_for_every_subclass", "copies the field types after the SerializeAsAny marks"),
            After("merge_msgspec_str_like_union_members", "reads the union members after str-like members merged"),
            After("omit_untaken_union_constraints", "copies the field types after the union constraints were written"),
            After("write_unique_items_as_sets", "copies the field types after lists became sets"),
        ),
        condition="--order-bool-before-float-union-members, without --union-mode left_to_right",
        module="parser/_union_member_order.py",
        writer_methods=("keeps_written_order", "order_union_members", "order_additional_properties_members"),
    ),
}
"""The declaration of each decision of the decision registries (``parser/_phases.py``), by the name its spec gives."""
