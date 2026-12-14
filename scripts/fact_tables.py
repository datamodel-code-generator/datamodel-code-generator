"""Which attribute of the generation graph holds which fact, and when that fact becomes final.

``ATTRIBUTE_FACTS`` has one row per owner class and attribute, ``__dict__`` key, dict entry or cached property.
``scripts/check_generation_store_usage.py`` reads this module with ``ast`` (it never imports the package), so every
row is a literal ``AttributeFact(...)`` call whose arguments are strings, tuples or members of the enums below and of
``Phase``, which the generation store enters and ``parser/_facts.py`` defines. Building a row refuses a kind its facts
contradict, so a bad row fails at import of this module. Later readers: heki's
contracts (``scripts/build_heki_contracts.py``, among them the render facts no decision reads), the write guards of the
finality check (which attributes to guard per class), the finality fingerprints (the ``fact`` rows) and the Fact
Finality table of ``docs/architecture.md``.

Columns of a row:

* ``owner``: the class that declares the attribute (subclasses share the row).
* ``attribute``: the attribute name, the ``__dict__`` key constant, ``name["key"]`` for one entry of a dict
  attribute, or the cached property name; ``access`` says which.
* ``kind``: ``fact`` (semantic, one writer pass, frozen at its freeze point), ``presentation`` (how a fact is written
  out), ``cache`` (derived and recomputable; banned on mutable objects, so these rows only shrink) or
  ``bookkeeping`` (identity, holder edges and pending markers; writes no ``Fact`` and no ``RenderFact``).
* ``facts``: the ``Fact`` and ``RenderFact`` members a write of the attribute changes; empty for bookkeeping rows,
  for caches that hold no fact of their own, and for construction-time option copies.
* ``final_after``: the last phase that writes the attribute in today's pipeline. The name, alias, ``has_default``,
  raw schema default and nullability without a default of a field and the container flags of a data type are final
  after ``CROSS_MODULE``: a TypedDict whose module is processed before its parent's copies the parent's inherited
  placeholder, which no module resolves then (row ``legacy-typed-dicts-copy-unresolved-parent-placeholders``; the
  other output types resolve it through the parent's bases), and the cross-module passes that make a model declare
  the fields of its bases (``tag_fields_of_tagged_bases``, ``flatten_conflicting_final_layouts``,
  ``flatten_narrowed_inherited_fields``) resolve it: they copy the inherited field and restore inherited names
  (``plans.flatten_base_layouts``, ``override_required_field``). The phase is shared, so ``apply_generic_base_class``,
  which declares the bases too, may also write these rows without a heki report; it writes none of them. These rows go
  back to ``MODULES`` once no output keeps that row.
* ``frozen_at``: not an argument, derived when the row is built: the latest freeze point among the row's facts (every
  ``Fact`` freezes at B1, every ``RenderFact`` at its ``RENDER_FACT_FREEZE_POINTS`` entry; B1 for a row without facts),
  after which no pass may write the attribute in the target pipeline. The finality checks still check each ``Fact`` at
  B1 unless a pass declares an exception. ``None`` for caches and bookkeeping.
* ``store_ops``: the ``GenerationStore`` operations allowed to write it (``scripts/build_heki_contracts.py`` makes them
  the writers of a heki contract); every other write is recorded in ``scripts/heki_baseline.toml`` until a later
  change routes it. Bookkeeping rows name none: holder edges are enforced separately.

The row enforces the kind rules when it is built: a fact row names a ``Fact``, a presentation row names only
``RenderFact`` members, a cache row names no ``Fact``, a bookkeeping row names no facts and no store operations, and
a row of one dict entry (``name["key"]``) has ``access=Access.ITEM`` and no other row does. Three exceptions are
allowed: plan rows (``Parser`` snapshots that later
passes read) are fact rows that name only ``RenderFact.PLANS``; rows holding rendered nullability (``is_optional``
and the record of where a type's None comes from) name ``Fact.NULLABLE`` and freeze at B2: render preparation writes
rendered nullability once, and only the null a msgspec field strips from its copied types is written at L7; the
schema-validator plan cache names ``RenderFact.MODULE_CODE``, the code it holds.

``DECISION_ACCESSORS`` lists the methods and properties of the graph classes, and the functions, that a decision may
call although they read render facts, each with what it reads, all of it final at B1;
``scripts/build_heki_contracts.py`` lets the decisions reach their reads.

``STORE_MEMBERS`` lists the members of the graph that only the generation store, the member's own class (a method)
or module (an attribute) and the modules a row names may use: the methods that write the graph for the store
operations that run them (the hooks a store operation runs and the reference mutators: ``MemberUse.CALL``), and the
bookkeeping attributes of a reference that its own module keeps (``MemberUse.READ``, ``MemberUse.WRITE``).
``scripts/build_heki_contracts.py`` makes each row a heki contract and lets the methods write what the store module
may write.
"""

from __future__ import annotations

import re
from dataclasses import field
from enum import Enum, unique
from typing import TYPE_CHECKING, Final

from typing_extensions import final

from datamodel_code_generator._records import record  # noqa: PLC2701
from datamodel_code_generator.parser._facts import Phase  # noqa: PLC2701

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = [
    "ATTRIBUTE_FACTS",
    "DECISION_ACCESSORS",
    "RENDER_FACT_FREEZE_POINTS",
    "STORE_MEMBERS",
    "Access",
    "AttributeFact",
    "DecisionAccessor",
    "Fact",
    "FactKind",
    "FreezePoint",
    "MemberUse",
    "RenderFact",
    "StoreMember",
    "freeze_point",
    "holds_render_facts",
    "require_freeze_points",
]


@unique
class FactKind(Enum):
    """What an attribute holds."""

    FACT = "fact"
    PRESENTATION = "presentation"
    CACHE = "cache"
    BOOKKEEPING = "bookkeeping"


@unique
class Fact(Enum):
    """Semantic facts of the generated models that are final at B1."""

    MODELS_EXIST = "models_exist"
    MODEL_KIND = "model_kind"
    BASES = "bases"
    FIELD_SET = "field_set"
    FIELD_NAMES = "field_names"
    FIELD_TYPES = "field_types"
    CONTAINERS = "containers"
    REQUIRED = "required"
    NULLABLE = "nullable"
    DEFAULTS = "defaults"
    CONSTRAINTS = "constraints"
    DISCRIMINATOR_TAGS = "discriminator_tags"
    TYPE_OVERRIDES = "type_overrides"
    FIELD_ALIASES = "field_aliases"
    METADATA = "metadata"


@unique
class RenderFact(Enum):
    """What render preparation, final naming and import collection write."""

    FIELD_ORDER = "field_order"
    KEYWORD_ONLY = "keyword_only"
    FORCED_ASSIGNMENT = "forced_assignment"
    ASSIGNMENT_FORM = "assignment_form"
    QUOTING = "quoting"
    UNBOUND_FIELDS = "unbound_fields"
    DEFAULT_VALIDATION = "default_validation"
    DEFAULT_EXPRESSION = "default_expression"
    IMPORT_ALIASES = "import_aliases"
    TYPE_ALIAS_BODY = "type_alias_body"
    HINT_BODY_TYPES = "hint_body_types"
    SET_ITEM_HASH = "set_item_hash"
    CLASS_NAMES = "class_names"
    MODULE_MEMBERSHIP = "module_membership"
    MODEL_ORDER = "model_order"
    MODULE_IMPORTS = "module_imports"
    BACKEND_CONFIG = "backend_config"
    MODULE_CODE = "module_code"
    PLANS = "plans"
    STDERR = "stderr"
    """The warnings on stderr, in order: no attribute holds it, so that two passes that warn are ordered."""


@unique
class FreezePoint(Enum):
    """Where an attribute stops changing in the target pipeline."""

    B1 = "facts-final"
    B2 = "render-ready"
    RENDER = "render"


@unique
class Access(Enum):
    """How an attribute is stored and which writes reach it.

    ``ATTRIBUTE``: assignment, deletion and ``setattr``. ``CONTAINER``: also item writes and list, dict or set mutators.
    ``ITEM``: one key of a dict attribute. ``DICT_KEY``: an entry of the object's ``__dict__`` under a module constant
    or literal key. ``CACHED_PROPERTY``: a ``functools.cached_property``, which stores its value in ``__dict__``.
    """

    ATTRIBUTE = "attribute"
    CONTAINER = "container"
    ITEM = "item"
    DICT_KEY = "dict_key"
    CACHED_PROPERTY = "cached_property"


RENDER_FACT_FREEZE_POINTS: dict[RenderFact, FreezePoint] = {
    RenderFact.FIELD_ORDER: FreezePoint.B2,
    RenderFact.KEYWORD_ONLY: FreezePoint.B2,
    RenderFact.FORCED_ASSIGNMENT: FreezePoint.B2,
    RenderFact.ASSIGNMENT_FORM: FreezePoint.B2,
    RenderFact.QUOTING: FreezePoint.RENDER,
    RenderFact.UNBOUND_FIELDS: FreezePoint.RENDER,
    RenderFact.DEFAULT_VALIDATION: FreezePoint.B2,
    RenderFact.DEFAULT_EXPRESSION: FreezePoint.B2,
    RenderFact.IMPORT_ALIASES: FreezePoint.RENDER,
    RenderFact.TYPE_ALIAS_BODY: FreezePoint.B2,
    RenderFact.HINT_BODY_TYPES: FreezePoint.B2,
    RenderFact.SET_ITEM_HASH: FreezePoint.B2,
    RenderFact.CLASS_NAMES: FreezePoint.RENDER,
    RenderFact.MODULE_MEMBERSHIP: FreezePoint.RENDER,
    RenderFact.MODEL_ORDER: FreezePoint.B2,
    RenderFact.MODULE_IMPORTS: FreezePoint.RENDER,
    RenderFact.BACKEND_CONFIG: FreezePoint.B2,
    RenderFact.MODULE_CODE: FreezePoint.RENDER,
    RenderFact.PLANS: FreezePoint.B1,
    RenderFact.STDERR: FreezePoint.RENDER,
}
"""Where each render fact freezes: render preparation ends at B2; names, imports, quoting and module code at render."""


def require_freeze_points(points: Mapping[RenderFact, FreezePoint]) -> None:
    """Refuse a table that gives a render fact no freeze point: readers look up every member."""
    if missing := sorted(member.name for member in set(RenderFact) - points.keys()):
        msg = f"RENDER_FACT_FREEZE_POINTS misses {', '.join(missing)}"
        raise ValueError(msg)


require_freeze_points(RENDER_FACT_FREEZE_POINTS)

_WRITE_KINDS: Final = frozenset({FactKind.FACT, FactKind.PRESENTATION})
_PLAN_FACTS: Final = (RenderFact.PLANS,)
_RENDERED_NULLABILITY: Final = (Fact.NULLABLE,)
_ITEM_ATTRIBUTE: Final = re.compile(r'(\w+)\["([^"]+)"\]')


@final
@record
class AttributeFact:
    """One row of the attribute-to-fact table; building a row refuses a kind its facts contradict."""

    owner: str
    attribute: str
    kind: FactKind
    facts: tuple[Fact | RenderFact, ...]
    final_after: Phase
    frozen_at: FreezePoint | None = field(init=False)
    """Derived from ``kind``, ``facts`` and ``final_after``: the latest freeze point among the facts."""
    store_ops: tuple[str, ...] = ()
    access: Access = Access.ATTRIBUTE

    def __post_init__(self) -> None:
        """Refuse a row its kind, facts or access contradict, and derive ``frozen_at``."""
        has_fact = any(isinstance(fact, Fact) for fact in self.facts)
        problem = None
        if self.kind is FactKind.BOOKKEEPING and (self.facts or self.store_ops):
            problem = "bookkeeping rows name no facts and no store operations"
        elif self.kind is FactKind.FACT and not has_fact and self.facts != _PLAN_FACTS:
            problem = "fact rows name a Fact; only plan rows name RenderFact.PLANS alone"
        elif self.kind is FactKind.PRESENTATION and has_fact and self.facts != _RENDERED_NULLABILITY:
            problem = "presentation rows name RenderFacts; only rendered nullability names Fact.NULLABLE"
        elif self.kind is FactKind.CACHE and has_fact:
            problem = "cache rows name no Fact"
        if problem is not None:
            msg = f"row {self.owner}.{self.attribute}: {problem}"
            raise ValueError(msg)
        if (self.access is Access.ITEM) != (_ITEM_ATTRIBUTE.fullmatch(self.attribute) is not None):
            msg = f'row {self.owner}.{self.attribute}: write a dict entry as name["key"] with access=Access.ITEM'
            raise ValueError(msg)
        object.__setattr__(self, "frozen_at", self._frozen_at())

    def _frozen_at(self) -> FreezePoint | None:
        """Return the latest freeze point among the facts; rendered nullability is written at B2."""
        if self.kind not in _WRITE_KINDS:
            return None
        points = [
            RENDER_FACT_FREEZE_POINTS[fact] if isinstance(fact, RenderFact) else FreezePoint.B1 for fact in self.facts
        ] or [FreezePoint.B1]
        if self.facts == _RENDERED_NULLABILITY and self.final_after in {Phase.RENDER_PREPARATION, Phase.RENDER}:
            points.append(FreezePoint.B2)
        return max(points, key=list(FreezePoint).index)


ATTRIBUTE_FACTS: tuple[AttributeFact, ...] = (
    AttributeFact(
        "DataType",
        "type",
        FactKind.FACT,
        (Fact.FIELD_TYPES, RenderFact.IMPORT_ALIASES),
        Phase.IMPORTS,
        store_ops=("set_type_expressions",),
    ),
    AttributeFact(
        "DataType",
        "reference",
        FactKind.FACT,
        (Fact.FIELD_TYPES,),
        Phase.MODULES,
        store_ops=(
            "collapse_root_data_type",
            "detach_data_type_ref",
            "detach_model_data_type_refs",
            "redirect_model_reference_users",
            "redirect_reference_users",
            "replace_data_type_ref",
        ),
    ),
    AttributeFact(
        "DataType",
        "data_types",
        FactKind.FACT,
        (Fact.FIELD_TYPES, RenderFact.TYPE_ALIAS_BODY),
        Phase.RENDER_PREPARATION,
        store_ops=(
            "drop_union_member_constraints",
            "replace_nested_data_type",
            "set_nested_data_types",
            "swap_data_type",
        ),
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "DataType",
        "dict_key",
        FactKind.FACT,
        (Fact.FIELD_TYPES,),
        Phase.MODULES,
        store_ops=("replace_nested_data_type",),
    ),
    AttributeFact("DataType", "is_func", FactKind.FACT, (Fact.FIELD_TYPES,), Phase.PARSE),
    AttributeFact(
        "DataType",
        "kwargs",
        FactKind.FACT,
        (Fact.CONSTRAINTS, RenderFact.IMPORT_ALIASES),
        Phase.IMPORTS,
        store_ops=("set_type_expressions",),
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "DataType",
        "import_",
        FactKind.FACT,
        (Fact.FIELD_TYPES, RenderFact.IMPORT_ALIASES),
        Phase.RENDER,
        store_ops=("override_type_import", "set_type_expressions"),
    ),
    AttributeFact(
        "DataType",
        "python_type",
        FactKind.FACT,
        (Fact.FIELD_TYPES, RenderFact.IMPORT_ALIASES),
        Phase.IMPORTS,
        store_ops=("set_type_expressions",),
    ),
    AttributeFact("DataType", "python_version", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact(
        "DataType",
        "is_optional",
        FactKind.FACT,
        (Fact.NULLABLE,),
        Phase.RENDER_PREPARATION,
        store_ops=("drop_held_null", "write_rendered_null"),
    ),
    AttributeFact("DataType", "is_dict", FactKind.FACT, (Fact.CONTAINERS,), Phase.CROSS_MODULE),
    AttributeFact("DataType", "is_list", FactKind.FACT, (Fact.CONTAINERS,), Phase.CROSS_MODULE),
    AttributeFact("DataType", "is_set", FactKind.FACT, (Fact.CONTAINERS,), Phase.CROSS_MODULE),
    AttributeFact("DataType", "is_frozen_set", FactKind.FACT, (Fact.CONTAINERS,), Phase.CROSS_MODULE),
    AttributeFact("DataType", "is_mapping", FactKind.FACT, (Fact.CONTAINERS,), Phase.CROSS_MODULE),
    AttributeFact("DataType", "is_sequence", FactKind.FACT, (Fact.CONTAINERS,), Phase.CROSS_MODULE),
    AttributeFact("DataType", "is_tuple", FactKind.FACT, (Fact.CONTAINERS,), Phase.CROSS_MODULE),
    AttributeFact("DataType", "tuple_item_count", FactKind.FACT, (Fact.CONTAINERS,), Phase.CROSS_MODULE),
    AttributeFact("DataType", "given_container", FactKind.FACT, (Fact.CONTAINERS,), Phase.PARSE),
    AttributeFact("DataType", "is_custom_type", FactKind.FACT, (Fact.FIELD_TYPES,), Phase.PARSE),
    AttributeFact("DataType", "needs_arbitrary_types", FactKind.FACT, (Fact.FIELD_TYPES,), Phase.PARSE),
    AttributeFact("DataType", "names_unknown_class", FactKind.FACT, (Fact.FIELD_TYPES,), Phase.PARSE),
    AttributeFact("DataType", "is_object_python_type_root", FactKind.FACT, (Fact.FIELD_TYPES,), Phase.PARSE),
    AttributeFact(
        "DataType",
        "literals",
        FactKind.FACT,
        (Fact.FIELD_TYPES,),
        Phase.MODULES,
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "DataType",
        "enum_member_literals",
        FactKind.FACT,
        (Fact.FIELD_TYPES, RenderFact.IMPORT_ALIASES),
        Phase.IMPORTS,
        store_ops=("name_enum_member_literal_class",),
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "DataType",
        "enum_member_tag_values",
        FactKind.FACT,
        (Fact.FIELD_TYPES,),
        Phase.MODULES,
    ),
    AttributeFact(
        "DataType",
        "use_standard_collections",
        FactKind.PRESENTATION,
        (RenderFact.QUOTING,),
        Phase.MODULES,
        store_ops=("use_typing_generics",),
    ),
    AttributeFact(
        "Member",
        "alias",
        FactKind.PRESENTATION,
        (RenderFact.IMPORT_ALIASES,),
        Phase.IMPORTS,
        store_ops=("name_enum_member",),
    ),
    AttributeFact("DataType", "use_generic_container", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact(
        "DataType",
        "use_union_operator",
        FactKind.PRESENTATION,
        (RenderFact.QUOTING,),
        Phase.MODULES,
        store_ops=("drop_union_operator",),
    ),
    AttributeFact("DataType", "preserve_union_member_order", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact(
        "DataType",
        "alias",
        FactKind.PRESENTATION,
        (RenderFact.IMPORT_ALIASES, RenderFact.QUOTING),
        Phase.IMPORTS,
        store_ops=("name_reference",),
    ),
    AttributeFact(
        "DataType",
        "parent",
        FactKind.BOOKKEEPING,
        (),
        Phase.RENDER_PREPARATION,
    ),
    AttributeFact("DataType", "children", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.CONTAINER),
    AttributeFact("DataType", "strict", FactKind.FACT, (Fact.FIELD_TYPES,), Phase.PARSE),
    AttributeFact("DataType", "treat_dot_as_module", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact("DataType", "use_serialize_as_any", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact(
        "DataType",
        "discriminator",
        FactKind.FACT,
        (Fact.DISCRIMINATOR_TAGS,),
        Phase.MODULES,
        store_ops=("drop_field_discriminator", "set_inlined_discriminator", "set_type_discriminator"),
    ),
    AttributeFact(
        "DataType",
        "_RUNTIME_EXPRESSION_IMPORTS_DATA_TYPE_KEY",
        FactKind.PRESENTATION,
        (RenderFact.MODULE_IMPORTS,),
        Phase.IMPORTS,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataType",
        "_LITERAL_IMPORT_DATA_TYPE_KEY",
        FactKind.PRESENTATION,
        (RenderFact.IMPORT_ALIASES,),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataType",
        "_FORWARD_REFERENCE_DATA_TYPE_KEY",
        FactKind.PRESENTATION,
        (RenderFact.QUOTING,),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataType",
        "_ENUM_MEMBER_LITERAL_REFERENCE_DATA_TYPE_KEY",
        FactKind.FACT,
        (Fact.FIELD_TYPES,),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataType",
        "_SITE_CONSTRAINTS_KEY",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        Phase.MODULES,
        store_ops=("record_site_constraints",),
        access=Access.DICT_KEY,
    ),
    AttributeFact("DataType", "TYPE_ORIGIN_KEY", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.DICT_KEY),
    AttributeFact("DataType", "BINARY_CONTENT_KEY", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.DICT_KEY),
    AttributeFact("DataType", "_JSON_NUMBER_KEY", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.DICT_KEY),
    AttributeFact("DataType", "UNIQUE_ITEMS_KEY", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.DICT_KEY),
    AttributeFact("DataType", "_UNIQUE_ITEMS_SET_KEY", FactKind.BOOKKEEPING, (), Phase.MODULES, access=Access.DICT_KEY),
    AttributeFact("DataType", "_INLINED_SITE_KEY", FactKind.BOOKKEEPING, (), Phase.MODULES, access=Access.DICT_KEY),
    AttributeFact("DataType", "ENUM_LITERAL_KEY", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.DICT_KEY),
    AttributeFact(
        "DataType",
        "_UNTYPED_VALUE_DATA_TYPE_KEY",
        FactKind.BOOKKEEPING,
        (),
        Phase.PARSE,
        access=Access.DICT_KEY,
    ),
    AttributeFact("DataType", "SUBTYPE_REF_KEY", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.DICT_KEY),
    AttributeFact(
        "DataType",
        "_TYPE_NULL_DATA_TYPE_KEY",
        FactKind.PRESENTATION,
        (Fact.NULLABLE,),
        Phase.RENDER,
        store_ops=(
            "clear_target_null",
            "drop_held_null",
            "mark_target_null",
            "redirect_model_reference_users",
            "redirect_reference_users",
            "write_rendered_null",
        ),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "AnnotatedConstraintDataType",
        "constrained_base",
        FactKind.FACT,
        (Fact.FIELD_TYPES,),
        Phase.PARSE,
    ),
    AttributeFact(
        "_MetaAnnotatedType",
        "meta",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        Phase.PARSE,
    ),
    AttributeFact(
        "_MetaType",
        "meta_keywords",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        Phase.PARSE,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "name",
        FactKind.FACT,
        (Fact.FIELD_NAMES,),
        Phase.CROSS_MODULE,
        store_ops=("rename_field", "set_field_identity"),
    ),
    AttributeFact(
        "DataModelFieldBase",
        "default",
        FactKind.FACT,
        (Fact.DEFAULTS, RenderFact.DEFAULT_EXPRESSION),
        Phase.IMPORTS,
        store_ops=("set_field_default", "set_field_runtime_default", "apply_literal_default", "omit_field_default"),
    ),
    AttributeFact(
        "DataModelFieldBase",
        "required",
        FactKind.FACT,
        (Fact.REQUIRED,),
        Phase.CROSS_MODULE,
        store_ops=("require_field", "apply_literal_default"),
    ),
    AttributeFact(
        "DataModelFieldBase",
        "alias",
        FactKind.FACT,
        (Fact.FIELD_ALIASES,),
        Phase.CROSS_MODULE,
        store_ops=("rename_field", "set_field_identity"),
    ),
    AttributeFact(
        "DataModelFieldBase",
        "validation_aliases",
        FactKind.FACT,
        (Fact.FIELD_ALIASES,),
        Phase.MODULES,
        store_ops=("set_field_identity",),
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "serialization_alias",
        FactKind.FACT,
        (Fact.FIELD_ALIASES,),
        Phase.MODULES,
        store_ops=("set_field_identity",),
    ),
    AttributeFact(
        "DataModelFieldBase",
        "data_type",
        FactKind.FACT,
        (Fact.FIELD_TYPES, RenderFact.TYPE_ALIAS_BODY),
        Phase.RENDER_PREPARATION,
        store_ops=("apply_const", "replace_field_type", "swap_data_type"),
    ),
    AttributeFact(
        "DataModelFieldBase",
        "constraints",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        Phase.MODULES,
        store_ops=("set_field_constraints",),
    ),
    AttributeFact("DataModelFieldBase", "strip_default_none", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact(
        "DataModelFieldBase",
        "order_constructor_fields_by_written_defaults",
        FactKind.PRESENTATION,
        (),
        Phase.PARSE,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "nullable",
        FactKind.FACT,
        (Fact.NULLABLE,),
        Phase.CROSS_MODULE,
        store_ops=("apply_literal_default", "omit_field_default"),
    ),
    AttributeFact(
        "DataModelFieldBase",
        "parent",
        FactKind.BOOKKEEPING,
        (),
        Phase.MODULES,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "extras",
        FactKind.FACT,
        (Fact.METADATA, RenderFact.IMPORT_ALIASES),
        Phase.IMPORTS,
        store_ops=(
            "drop_field_discriminator",
            "drop_field_extra",
            "set_field_extra",
            "set_field_extras",
            "withdraw_default_build",
        ),
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "DataModelFieldBase",
        'extras["discriminator"]',
        FactKind.FACT,
        (Fact.DISCRIMINATOR_TAGS,),
        Phase.MODULES,
        store_ops=("drop_field_discriminator", "set_field_extra"),
        access=Access.ITEM,
    ),
    AttributeFact(
        "DataModelFieldBase",
        'extras["default_factory"]',
        FactKind.FACT,
        (Fact.DEFAULTS,),
        Phase.MODULES,
        access=Access.ITEM,
    ),
    AttributeFact(
        "DataModelFieldBase",
        'extras["union_mode"]',
        FactKind.FACT,
        (Fact.METADATA,),
        Phase.MODULES,
        access=Access.ITEM,
    ),
    AttributeFact(
        "DataModelFieldBase",
        'extras["init"]',
        FactKind.FACT,
        (Fact.REQUIRED,),
        Phase.MODULES,
        access=Access.ITEM,
    ),
    AttributeFact(
        "DataModelFieldBase",
        'extras["is_classvar"]',
        FactKind.FACT,
        (Fact.FIELD_SET, Fact.DISCRIMINATOR_TAGS),
        Phase.CROSS_MODULE,
        store_ops=("drop_field_extra", "set_field_extra"),
        access=Access.ITEM,
    ),
    AttributeFact(
        "DataModelFieldBase",
        'extras["_compiled_python_pattern"]',
        FactKind.PRESENTATION,
        (RenderFact.IMPORT_ALIASES,),
        Phase.IMPORTS,
        store_ops=("set_field_extra",),
        access=Access.ITEM,
    ),
    AttributeFact(
        "DataModelFieldBase",
        'extras["kw_only"]',
        FactKind.PRESENTATION,
        (RenderFact.KEYWORD_ONLY,),
        Phase.MODULES,
        access=Access.ITEM,
    ),
    AttributeFact(
        "DataModelFieldBase",
        'extras["validate_default"]',
        FactKind.PRESENTATION,
        (RenderFact.DEFAULT_VALIDATION,),
        Phase.MODULES,
        access=Access.ITEM,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "use_annotated",
        FactKind.PRESENTATION,
        (RenderFact.ASSIGNMENT_FORM,),
        Phase.MODULES,
        store_ops=("write_field_call_in_annotated",),
    ),
    AttributeFact("DataModelFieldBase", "use_serialize_as_any", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact("DataModelFieldBase", "has_default", FactKind.FACT, (Fact.DEFAULTS,), Phase.CROSS_MODULE),
    AttributeFact("DataModelFieldBase", "use_field_description", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact("DataModelFieldBase", "use_field_description_example", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact("DataModelFieldBase", "use_inline_field_description", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact("DataModelFieldBase", "const", FactKind.FACT, (Fact.FIELD_TYPES,), Phase.MODULES),
    AttributeFact(
        "DataModelFieldBase",
        "original_name",
        FactKind.FACT,
        (Fact.FIELD_NAMES,),
        Phase.MODULES,
        store_ops=("set_field_identity",),
    ),
    AttributeFact("DataModelFieldBase", "use_default_kwarg", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact("DataModelFieldBase", "use_missing_sentinel", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact("DataModelFieldBase", "use_one_literal_as_default", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact("DataModelFieldBase", "target_python_version", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact("DataModelFieldBase", "type_has_null", FactKind.FACT, (Fact.NULLABLE,), Phase.MODULES),
    AttributeFact("DataModelFieldBase", "read_only", FactKind.FACT, (Fact.METADATA,), Phase.MODULES),
    AttributeFact("DataModelFieldBase", "write_only", FactKind.FACT, (Fact.METADATA,), Phase.MODULES),
    AttributeFact("DataModelFieldBase", "use_frozen_field", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact(
        "DataModelFieldBase",
        "use_serialization_alias",
        FactKind.PRESENTATION,
        (),
        Phase.MODULES,
        store_ops=("set_field_identity",),
    ),
    AttributeFact(
        "DataModelFieldBase",
        "use_default_factory_for_optional_nested_models",
        FactKind.PRESENTATION,
        (),
        Phase.PARSE,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "use_default_with_required",
        FactKind.FACT,
        (Fact.REQUIRED,),
        Phase.CROSS_MODULE,
        store_ops=("require_field",),
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_UNTAKEN_CONSTRAINTS_KEY",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_MEMBER_UNTAKEN_CONSTRAINTS_KEY",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_OVERRIDDEN_CONSTRAINTS_KEY",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_TYPE_DEPENDENT_CONSTRAINTS_KEY",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        Phase.MODULES,
        store_ops=("set_field_constraints",),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "UNION_SIBLING_CONSTRAINTS_KEY",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        Phase.MODULES,
        store_ops=("set_field_constraints",),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_UNCONSTRAINED_UNION_MEMBERS_KEY",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "NULLABLE_WITHOUT_DEFAULT_KEY",
        FactKind.FACT,
        (Fact.NULLABLE,),
        Phase.CROSS_MODULE,
        store_ops=("record_nullable_without_default", "apply_literal_default"),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_RAW_SCHEMA_DEFAULT_KEY",
        FactKind.FACT,
        (Fact.DEFAULTS,),
        Phase.CROSS_MODULE,
        store_ops=("record_raw_schema_default",),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_RAW_SCHEMA_EXPLICIT_FIELD_EXTRAS_KEY",
        FactKind.FACT,
        (Fact.METADATA,),
        Phase.MODULES,
        store_ops=("take_explicit_field_extras",),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_ALIAS_RESOLUTION_CLASS_NAME_KEY",
        FactKind.FACT,
        (Fact.FIELD_ALIASES,),
        Phase.MODULES,
        store_ops=("record_alias_resolution_scope",),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_RUNTIME_EXPRESSION_IMPORTS_FIELD_KEY",
        FactKind.PRESENTATION,
        (RenderFact.MODULE_IMPORTS,),
        Phase.IMPORTS,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_HINT_BODY_TYPES_KEY",
        FactKind.PRESENTATION,
        (RenderFact.HINT_BODY_TYPES,),
        Phase.RENDER_PREPARATION,
        store_ops=("record_hint_body_types",),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_DEFAULT_NAMED_TYPES_KEY",
        FactKind.PRESENTATION,
        (RenderFact.DEFAULT_EXPRESSION,),
        Phase.RENDER_PREPARATION,
        store_ops=("record_default_named_types",),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_BUILT_DEFAULT_KEY",
        FactKind.PRESENTATION,
        (RenderFact.DEFAULT_EXPRESSION,),
        Phase.RENDER_PREPARATION,
        store_ops=("record_built_default",),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_UNBUILT_DEFAULT_KEY",
        FactKind.PRESENTATION,
        (RenderFact.DEFAULT_EXPRESSION,),
        Phase.RENDER_PREPARATION,
        store_ops=("withdraw_default_build",),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_HINT_ALIAS_VALUES_KEY",
        FactKind.PRESENTATION,
        (RenderFact.HINT_BODY_TYPES,),
        Phase.RENDER_PREPARATION,
        store_ops=("record_hint_alias_values",),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "_AliasAnnotatedValue",
        "annotation",
        FactKind.PRESENTATION,
        (RenderFact.HINT_BODY_TYPES,),
        Phase.RENDER_PREPARATION,
    ),
    AttributeFact(
        "_AliasAnnotatedValue",
        "annotation_imports",
        FactKind.PRESENTATION,
        (RenderFact.HINT_BODY_TYPES,),
        Phase.RENDER_PREPARATION,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_forced_field_assignment",
        FactKind.PRESENTATION,
        (RenderFact.FORCED_ASSIGNMENT,),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_UNBOUND_FIELD_KEY",
        FactKind.PRESENTATION,
        (RenderFact.UNBOUND_FIELDS,),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_DEFERRED_INHERITED_FIELD_KEY",
        FactKind.BOOKKEEPING,
        (),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_DEFERRED_INHERITED_CLASS_KEY",
        FactKind.BOOKKEEPING,
        (),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_DEFERRED_INHERITED_TYPE_KEY",
        FactKind.BOOKKEEPING,
        (),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_REQUIRED_INHERITED_DEFAULT_FACTORY_KEY",
        FactKind.BOOKKEEPING,
        (),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_REQUIRED_INHERITED_INIT_KEY",
        FactKind.BOOKKEEPING,
        (),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase", "FIELD_ORIGIN_KEY", FactKind.BOOKKEEPING, (), Phase.MODULES, access=Access.DICT_KEY
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_TYPE_LIST_UNIQUE_ITEMS_KEY",
        FactKind.BOOKKEEPING,
        (),
        Phase.PARSE,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_EXPLICIT_FIELD_ALIAS_KEY",
        FactKind.BOOKKEEPING,
        (),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "ConstraintsBase", "has_constraints", FactKind.CACHE, (), Phase.RENDER, access=Access.CACHED_PROPERTY
    ),
    AttributeFact(
        "ConstraintsBase", "_exclude_unset_dump", FactKind.CACHE, (), Phase.RENDER, access=Access.CACHED_PROPERTY
    ),
    AttributeFact("_RenderedDataModelField", "_field", FactKind.BOOKKEEPING, (), Phase.RENDER, access=Access.DICT_KEY),
    AttributeFact("_RenderedDataModelField", "docstring", FactKind.CACHE, (), Phase.RENDER, access=Access.DICT_KEY),
    AttributeFact("_RenderedDataModelField", "field", FactKind.CACHE, (), Phase.RENDER, access=Access.DICT_KEY),
    AttributeFact("_RenderedDataModelField", "annotated", FactKind.CACHE, (), Phase.RENDER, access=Access.DICT_KEY),
    AttributeFact(
        "DataModel",
        "fields",
        FactKind.FACT,
        (Fact.FIELD_SET, RenderFact.FIELD_ORDER),
        Phase.RENDER_PREPARATION,
        store_ops=(
            "append_field",
            "insert_field",
            "set_fields",
            "use_assignment_for_forward_references",
        ),
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "DataModel",
        "base_classes",
        FactKind.FACT,
        (Fact.BASES,),
        Phase.CROSS_MODULE,
        store_ops=("reset_base_classes", "set_base_classes"),
        access=Access.CONTAINER,
    ),
    AttributeFact("DataModel", "reference", FactKind.BOOKKEEPING, (), Phase.MODULES),
    AttributeFact(
        "DataModel",
        "class_name",
        FactKind.PRESENTATION,
        (RenderFact.CLASS_NAMES,),
        Phase.IMPORTS,
        store_ops=("rename_model",),
    ),
    AttributeFact("DataModel", "keyword_only", FactKind.PRESENTATION, (RenderFact.KEYWORD_ONLY,), Phase.PARSE),
    AttributeFact("DataModel", "frozen", FactKind.PRESENTATION, (RenderFact.BACKEND_CONFIG,), Phase.PARSE),
    AttributeFact(
        "DataModel",
        "dataclass_arguments",
        FactKind.PRESENTATION,
        (RenderFact.BACKEND_CONFIG, RenderFact.KEYWORD_ONLY),
        Phase.PARSE,
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "DataModel",
        "decorators",
        FactKind.PRESENTATION,
        (RenderFact.MODULE_CODE,),
        Phase.PARSE,
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "DataModel",
        "_additional_imports",
        FactKind.PRESENTATION,
        (RenderFact.MODULE_IMPORTS,),
        Phase.RENDER,
        store_ops=("add_model_import",),
        access=Access.CONTAINER,
    ),
    AttributeFact("DataModel", "custom_base_class", FactKind.FACT, (Fact.BASES,), Phase.PARSE),
    AttributeFact("DataModel", "_schema_base_count", FactKind.FACT, (Fact.BASES,), Phase.PARSE),
    AttributeFact(
        "DataModel",
        "file_path",
        FactKind.PRESENTATION,
        (RenderFact.MODULE_MEMBERSHIP,),
        Phase.CROSS_MODULE,
        store_ops=("rename_model", "update_model_reference"),
    ),
    AttributeFact(
        "DataModel",
        "extra_template_data",
        FactKind.PRESENTATION,
        (RenderFact.BACKEND_CONFIG,),
        Phase.RENDER,
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "DataModel",
        "_internal_template_data",
        FactKind.PRESENTATION,
        (RenderFact.BACKEND_CONFIG, RenderFact.MODULE_CODE, RenderFact.SET_ITEM_HASH),
        Phase.RENDER,
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "DataModel",
        "methods",
        FactKind.PRESENTATION,
        (RenderFact.MODULE_CODE,),
        Phase.PARSE,
        access=Access.CONTAINER,
    ),
    AttributeFact("DataModel", "description", FactKind.FACT, (Fact.METADATA,), Phase.PARSE),
    AttributeFact("DataModel", "default", FactKind.FACT, (Fact.DEFAULTS,), Phase.PARSE),
    AttributeFact("DataModel", "_nullable", FactKind.FACT, (Fact.NULLABLE,), Phase.PARSE),
    AttributeFact("DataModel", "_custom_template_dir", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact("DataModel", "_treat_dot_as_module", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact("DataModel", "target_python_version", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact(
        "DataModel",
        "_field_name_bindings",
        FactKind.PRESENTATION,
        (RenderFact.UNBOUND_FIELDS,),
        Phase.IMPORTS,
    ),
    AttributeFact(
        "DataModel",
        "_builtin_name_bindings",
        FactKind.PRESENTATION,
        (RenderFact.IMPORT_ALIASES,),
        Phase.IMPORTS,
        store_ops=("bind_builtin_names",),
    ),
    AttributeFact("DataModel", "discriminator_tag", FactKind.FACT, (Fact.DISCRIMINATOR_TAGS,), Phase.CROSS_MODULE),
    AttributeFact(
        "DataModel",
        "serialized_as_any",
        FactKind.FACT,
        (Fact.FIELD_TYPES,),
        Phase.DECIDE,
        store_ops=("mark_serialized_as_any",),
    ),
    AttributeFact(
        "DataModel",
        "has_forward_reference",
        FactKind.PRESENTATION,
        (RenderFact.QUOTING,),
        Phase.MODULES,
        store_ops=("mark_forward_references",),
    ),
    AttributeFact("DataModel", "reused_reference", FactKind.FACT, (Fact.MODELS_EXIST,), Phase.MODULES),
    AttributeFact(
        "DataModel",
        "_PATH_PARTNER_KEY",
        FactKind.BOOKKEEPING,
        (),
        Phase.MODULES,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModel",
        "_NESTED_MODEL_DEFAULT_FACTORY_ORDER_KEY",
        FactKind.PRESENTATION,
        (RenderFact.DEFAULT_EXPRESSION,),
        Phase.IMPORTS,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModel",
        "_NESTED_MODEL_DEFAULT_FACTORY_RECURSIVE_KEYS_KEY",
        FactKind.PRESENTATION,
        (RenderFact.DEFAULT_EXPRESSION,),
        Phase.IMPORTS,
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModel",
        "_SCHEMA_RUNTIME_VALIDATION_MODULE_PLAN_CACHE_KEY",
        FactKind.CACHE,
        (RenderFact.MODULE_CODE,),
        Phase.RENDER,
        access=Access.DICT_KEY,
    ),
    AttributeFact("DataModel", "path", FactKind.CACHE, (), Phase.RENDER, access=Access.CACHED_PROPERTY),
    AttributeFact(
        "DataModel", "_uses_custom_root_template", FactKind.CACHE, (), Phase.RENDER, access=Access.CACHED_PROPERTY
    ),
    AttributeFact(
        "TemplateBase", "template_file_path", FactKind.CACHE, (), Phase.RENDER, access=Access.CACHED_PROPERTY
    ),
    AttributeFact("TemplateBase", "template", FactKind.CACHE, (), Phase.RENDER, access=Access.CACHED_PROPERTY),
    AttributeFact("DataClass", "_lookaround_regex_engine_checked", FactKind.CACHE, (), Phase.RENDER),
    AttributeFact(
        "RootModel",
        "_requires_literal_validation",
        FactKind.PRESENTATION,
        (RenderFact.MODULE_CODE,),
        Phase.PARSE,
    ),
    AttributeFact("RootModel", "_literal_values", FactKind.FACT, (Fact.CONSTRAINTS,), Phase.PARSE),
    AttributeFact(
        "BaseModel",
        "_validator_bindings",
        FactKind.PRESENTATION,
        (RenderFact.MODULE_CODE,),
        Phase.PARSE,
    ),
    AttributeFact("TypedDict", "use_total_false_for_typed_dict", FactKind.PRESENTATION, (), Phase.PARSE),
    AttributeFact(
        "Reference",
        "path",
        FactKind.PRESENTATION,
        (RenderFact.MODULE_MEMBERSHIP,),
        Phase.CROSS_MODULE,
        store_ops=("rename_model", "update_model_reference"),
    ),
    AttributeFact("Reference", "original_name", FactKind.PRESENTATION, (RenderFact.CLASS_NAMES,), Phase.PARSE),
    AttributeFact(
        "Reference",
        "name",
        FactKind.PRESENTATION,
        (RenderFact.CLASS_NAMES,),
        Phase.IMPORTS,
        store_ops=("rename_model",),
    ),
    AttributeFact(
        "Reference",
        "duplicate_name",
        FactKind.PRESENTATION,
        (RenderFact.CLASS_NAMES,),
        Phase.IMPORTS,
        store_ops=("rename_model",),
    ),
    AttributeFact("Reference", "loaded", FactKind.BOOKKEEPING, (), Phase.PARSE),
    AttributeFact("Reference", "source", FactKind.BOOKKEEPING, (), Phase.MODULES),
    AttributeFact("Reference", "children", FactKind.BOOKKEEPING, (), Phase.MODULES, access=Access.CONTAINER),
    AttributeFact("Reference", "SCHEMA_LOCATION_KEY", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.DICT_KEY),
    AttributeFact(
        "Reference", "SCHEMA_LOCATION_CONFLICT_KEY", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.DICT_KEY
    ),
    AttributeFact("Reference", "_DERIVED_FROM_KEY", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.DICT_KEY),
    AttributeFact("Reference", "NAME_REQUEST_KEY", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.DICT_KEY),
    AttributeFact("Reference", "FIELDLESS_SITE_KEY", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.DICT_KEY),
    AttributeFact("Reference", "REF_BRANCH_SCHEMA_KEY", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.DICT_KEY),
    AttributeFact("Reference", "ITEM_COUNTS_SITE_KEY", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.DICT_KEY),
    AttributeFact("Reference", "SCHEMA_PATH_KEY", FactKind.BOOKKEEPING, (), Phase.MODULES, access=Access.DICT_KEY),
    AttributeFact("Reference", "BUILD_RECORD_KEY", FactKind.BOOKKEEPING, (), Phase.PARSE, access=Access.DICT_KEY),
    AttributeFact(
        "Parser",
        "results",
        FactKind.FACT,
        (Fact.MODELS_EXIST, RenderFact.MODEL_ORDER),
        Phase.SETTLE,
        store_ops=("register_model",),
        access=Access.CONTAINER,
    ),
    AttributeFact("Parser", "_usage_sides", FactKind.FACT, (RenderFact.PLANS,), Phase.PARSE),
    AttributeFact("Parser", "_tag_plan", FactKind.FACT, (RenderFact.PLANS,), Phase.CROSS_MODULE),
    AttributeFact("Parser", "_recursion_facts", FactKind.FACT, (RenderFact.PLANS,), Phase.MODULES),
    AttributeFact("Parser", "_reuse_groups", FactKind.FACT, (RenderFact.PLANS,), Phase.SETTLE),
    AttributeFact("Parser", "_naming_plan", FactKind.FACT, (RenderFact.PLANS,), Phase.SETTLE),
    AttributeFact(
        "ModuleContext",
        "models",
        FactKind.PRESENTATION,
        (RenderFact.MODEL_ORDER, RenderFact.MODULE_MEMBERSHIP),
        Phase.IMPORTS,
        store_ops=("set_module_models",),
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "ModuleContext",
        "imports",
        FactKind.PRESENTATION,
        (RenderFact.MODULE_IMPORTS,),
        Phase.RENDER,
        access=Access.CONTAINER,
    ),
)


def freeze_point(row: AttributeFact, fact: Fact | RenderFact) -> FreezePoint:
    """Return where ``fact`` of ``row`` is final: a render fact at its point, a fact at B1 or its row's later point."""
    if isinstance(fact, RenderFact):
        return RENDER_FACT_FREEZE_POINTS[fact]
    if row.frozen_at is not None and all(isinstance(item, Fact) for item in row.facts):
        return row.frozen_at
    return FreezePoint.B1


def holds_render_facts(row: AttributeFact) -> bool:
    """Return whether ``row`` holds facts and none of them is a ``Fact`` final at B1: what no decision may read."""
    return bool(row.facts) and not any(
        isinstance(fact, Fact) and freeze_point(row, fact) is FreezePoint.B1 for fact in row.facts
    )


@unique
class MemberUse(Enum):
    """What only the generation store, the member's class or module and the modules its row names may do with it."""

    CALL = "call"
    """Call the method, or hand it on to be called; overrides of it in subclasses are the same member."""
    READ = "read"
    WRITE = "write"
    """Write the attribute; the row names a bookkeeping row of ``ATTRIBUTE_FACTS``."""


@final
@record
class StoreMember:
    """One row of ``STORE_MEMBERS``: a member of a class of the graph, by the package-relative path of its module."""

    path: str
    owner: str
    name: str
    use: MemberUse
    homes: tuple[str, ...] = ()
    """The package-relative paths of the modules besides the store that may use the member.

    A method is also used by its own class, an attribute by the module of its class.
    """


STORE_MEMBERS: tuple[StoreMember, ...] = (
    StoreMember("model/base.py", "DataModel", "_write_additional_properties_type", MemberUse.CALL),
    StoreMember("model/base.py", "DataModel", "adopt_base_options", MemberUse.CALL),
    StoreMember("model/base.py", "DataModel", "assign_forward_reference_fields", MemberUse.CALL),
    StoreMember("model/base.py", "DataModel", "mark_root_model_subclass", MemberUse.CALL),
    StoreMember("model/base.py", "DataModel", "replace_children_in_models", MemberUse.CALL),
    StoreMember("model/base.py", "DataModel", "set_base_class", MemberUse.CALL),
    StoreMember("model/base.py", "DataModel", "set_reference_path", MemberUse.CALL),
    StoreMember("model/base.py", "DataModelFieldBase", "_process_const_as_literal", MemberUse.CALL),
    StoreMember("model/base.py", "DataModelFieldBase", "process_const", MemberUse.CALL),
    StoreMember("model/base.py", "DataModelFieldBase", "replace_data_type", MemberUse.CALL),
    StoreMember("model/base.py", "DataModelFieldBase", "unconstrain_union_members", MemberUse.CALL),
    StoreMember(
        "model/pydantic_v2/base_model.py",
        "_PydanticV2Model",
        "_drop_config",
        MemberUse.CALL,
        homes=("model/pydantic_v2/root_model.py",),
    ),
    StoreMember("reference.py", "Reference", "replace_children_references", MemberUse.CALL),
    StoreMember("types.py", "DataType", "_update_type_null", MemberUse.CALL),
    StoreMember("types.py", "DataType", "remove_reference", MemberUse.CALL),
    StoreMember("types.py", "DataType", "replace_reference", MemberUse.CALL),
    StoreMember("types.py", "DataType", "swap_with", MemberUse.CALL),
    StoreMember("reference.py", "Reference", "children", MemberUse.READ, homes=("_graph_links.py",)),
    StoreMember("reference.py", "Reference", "children", MemberUse.WRITE, homes=("_graph_links.py",)),
    StoreMember("reference.py", "Reference", "loaded", MemberUse.WRITE),
    StoreMember("reference.py", "Reference", "source", MemberUse.WRITE),
)
"""The members only the generation store, their own class or module and the modules a row names may use.

``CALL`` rows are the methods that write the graph for the store operations that run them: the hooks those operations
run (``process_const``, ``set_base_class``, ...) and the reference mutators. They may call each other, as they run only
inside a store operation. The ``READ`` and ``WRITE`` rows keep the reverse edges and the loading state of a reference
in its module; the parser asks the generation index for the users of a reference instead.
"""


@final
@record
class DecisionAccessor:
    """One row of ``DECISION_ACCESSORS``: a method or property of a graph class, or a function, by its module's path."""

    path: str
    owner: str | None
    """The class that defines the member, or None for a function of the module."""
    name: str
    reads: str
    """What it reads, each final at B1."""


DECISION_ACCESSORS: tuple[DecisionAccessor, ...] = (
    DecisionAccessor(
        "types.py",
        "DataType",
        "admits_none",
        "rendered nullability, which is final at B1 (model/_decisions/nullability.py)",
    ),
    DecisionAccessor(
        "types.py",
        "DataType",
        "_renders_none",
        "the type, the name a type override gives it, the reference, the literals and the container kind of the type"
        " and of its one member, final at B1: the names import binding and forward references give later go to types"
        " that name a model",
    ),
    DecisionAccessor(
        "types.py",
        "DataType",
        "_writes_nothing_of_its_own",
        "the type, the name a type override gives it, the reference and the container kind, final at B1: the names"
        " import binding and forward references give later go to types that name a model",
    ),
    DecisionAccessor(
        "model/base.py",
        "DataModelFieldBase",
        "nullable_without_default",
        "the nullability the parse records without the default (NULLABLE_WITHOUT_DEFAULT_KEY), else NULLABLE, final"
        " at B1",
    ),
    DecisionAccessor(
        "model/base.py",
        "DataModelFieldBase",
        "has_default_factory",
        "whether the field names a default factory (the default_factory entry of extras, DEFAULTS), final at B1",
    ),
    DecisionAccessor(
        "model/base.py",
        "DataModelFieldBase",
        "union_sibling_constraints",
        "the constraints written beside a union (UNION_SIBLING_CONSTRAINTS_KEY)",
    ),
    DecisionAccessor(
        "model/base.py",
        "DataModelFieldBase",
        "written_constraints",
        "the CONSTRAINTS its call writes for its field type, final at B1",
    ),
    DecisionAccessor(
        "model/base.py",
        "DataModel",
        "effective_fields",
        "the fields of the model and of its bases in C3 order (BASES, FIELD_SET), final at B1",
    ),
    DecisionAccessor(
        "model/base.py",
        "DataModel",
        "additional_properties_type",
        "the type of the additional properties that the parser stores for the settings of the class (TypedDict"
        " extra_items), whose nodes are field types, final at B1",
    ),
    DecisionAccessor("model/base.py", "DataModel", "form", "the model kind, final at B1"),
    DecisionAccessor(
        "model/base.py",
        "DataModel",
        "has_length",
        "the sequence interface a root model takes where it is parsed (L1) and the container kind of its root type,"
        " final at B1",
    ),
    DecisionAccessor(
        "model/base.py",
        "DataModel",
        "holds_null",
        "the model kind, and the nullability of its root type or its enum members, final at B1",
    ),
    DecisionAccessor(
        "model/base.py",
        "DataModel",
        "set_item_hash",
        "the model kind, the dataclass decorator, the struct options of its chain and the class and field types of a"
        " frozen Pydantic class, final at B1",
    ),
    DecisionAccessor(
        "model/base.py", "DataModel", "value_base", "the model kind and the base classes of an enum, final at B1"
    ),
    DecisionAccessor(
        "model/_field_imports.py",
        None,
        "field_admits_none",
        "whether the field is required, nullable or names a default factory, whether its type holds a null, the"
        " fall-back option and the rendered nullability of its type, the facts DataModel.holds_null reads, final at B1",
    ),
)
"""The members of the graph classes and the functions a decision may call although they read render facts: each reads
only facts final at B1. ``scripts/build_heki_contracts.py`` makes them, with their overrides, the allowed callees of the
decisions' boundary, so the reads inside count as theirs, not the decision's."""
