"""Which attribute of the generation graph holds which fact.

``ATTRIBUTE_FACTS`` has one row per owner class and attribute, ``__dict__`` key, dict entry or cached property. Its
rows name members of the enums below. Building a row refuses a kind its facts contradict, so a bad row fails at import
of this module. Readers: ``tests/test_build_heki_contracts_script.py`` (an attribute of the model graph without a row),
heki's contracts (``scripts/heki_contracts/``, among them the render facts no decision reads), the write guards of the
finality check (which attributes to guard per class), the finality fingerprints (the ``fact`` rows) and
``scripts/where.py``. Where the finality check freezes a row, and which passes may still write it then, is ``FREEZES``
of ``tests/checks/freezes.py``; the Fact Finality table of ``docs/architecture.md`` says after which pass each fact is
final.

Columns of a row:

* ``owner``: the class that declares the attribute (subclasses share the row).
* ``attribute``: the attribute name, the ``__dict__`` key constant, ``name["key"]`` for one entry of a dict
  attribute, or the cached property name; ``access`` says which.
* ``kind``: ``fact`` (semantic, one writer pass, frozen at its freeze point), ``presentation`` (how a fact is written
  out), ``cache`` (derived and recomputable; banned on mutable objects, so these rows only shrink) or
  ``bookkeeping`` (identity, holder edges and pending markers; writes no ``Fact`` and no ``RenderFact``).
* ``facts``: the ``Fact`` and ``RenderFact`` members a write of the attribute changes; empty for bookkeeping rows,
  for caches that hold no fact of their own, and for construction-time option copies.

The row enforces the kind rules when it is built: a fact row names a ``Fact``, a presentation row names only
``RenderFact`` members, a cache row names no ``Fact``, a bookkeeping row names no facts, and a row of one dict entry
(``name["key"]``) has ``access=Access.ITEM`` and no other row does. Three exceptions are allowed: plan rows
(``Parser`` snapshots that later passes read) are fact rows that name only ``RenderFact.PLANS``; rows holding rendered
nullability (``is_optional`` and the record of where a type's None comes from) name ``Fact.NULLABLE``: render
preparation writes rendered nullability once, and only the null a msgspec field strips from its copied types is written
at L7, so they hold no fact final at B1; the schema-validator plan cache names ``RenderFact.MODULE_CODE``, the code it
holds.
"""

from __future__ import annotations

import re
from enum import Enum, unique
from typing import Final

from typing_extensions import final

from datamodel_code_generator._records import record  # noqa: PLC2701

__all__ = [
    "ATTRIBUTE_FACTS",
    "Access",
    "AttributeFact",
    "Fact",
    "FactKind",
    "RenderFact",
    "holds_render_facts",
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


_PLAN_FACTS: Final = (RenderFact.PLANS,)
_RENDERED_NULLABILITY: Final = (Fact.NULLABLE,)
_RENDERED_NULLABILITY_ROWS: Final = frozenset({"DataType.is_optional", "DataType._TYPE_NULL_DATA_TYPE_KEY"})
"""The rows of rendered nullability, which render preparation writes: they hold no fact final at B1."""
_ITEM_ATTRIBUTE: Final = re.compile(r'(\w+)\["([^"]+)"\]')


@final
@record
class AttributeFact:
    """One row of the attribute-to-fact table; building a row refuses a kind its facts contradict."""

    owner: str
    attribute: str
    kind: FactKind
    facts: tuple[Fact | RenderFact, ...]
    access: Access = Access.ATTRIBUTE

    def __post_init__(self) -> None:
        has_fact = any(isinstance(fact, Fact) for fact in self.facts)
        problem = None
        if self.kind is FactKind.BOOKKEEPING and self.facts:
            problem = "bookkeeping rows name no facts"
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


ATTRIBUTE_FACTS: tuple[AttributeFact, ...] = (
    AttributeFact("DataType", "type", FactKind.FACT, (Fact.FIELD_TYPES, RenderFact.IMPORT_ALIASES)),
    AttributeFact("DataType", "reference", FactKind.FACT, (Fact.FIELD_TYPES,)),
    AttributeFact(
        "DataType",
        "data_types",
        FactKind.FACT,
        (Fact.FIELD_TYPES, RenderFact.TYPE_ALIAS_BODY),
        access=Access.CONTAINER,
    ),
    AttributeFact("DataType", "dict_key", FactKind.FACT, (Fact.FIELD_TYPES,)),
    AttributeFact("DataType", "is_func", FactKind.FACT, (Fact.FIELD_TYPES,)),
    AttributeFact(
        "DataType",
        "kwargs",
        FactKind.FACT,
        (Fact.CONSTRAINTS, RenderFact.IMPORT_ALIASES),
        access=Access.CONTAINER,
    ),
    AttributeFact("DataType", "import_", FactKind.FACT, (Fact.FIELD_TYPES, RenderFact.IMPORT_ALIASES)),
    AttributeFact("DataType", "python_type", FactKind.FACT, (Fact.FIELD_TYPES, RenderFact.IMPORT_ALIASES)),
    AttributeFact("DataType", "python_version", FactKind.PRESENTATION, ()),
    AttributeFact("DataType", "is_optional", FactKind.FACT, (Fact.NULLABLE,)),
    AttributeFact("DataType", "is_dict", FactKind.FACT, (Fact.CONTAINERS,)),
    AttributeFact("DataType", "is_list", FactKind.FACT, (Fact.CONTAINERS,)),
    AttributeFact("DataType", "is_set", FactKind.FACT, (Fact.CONTAINERS,)),
    AttributeFact("DataType", "is_frozen_set", FactKind.FACT, (Fact.CONTAINERS,)),
    AttributeFact("DataType", "is_mapping", FactKind.FACT, (Fact.CONTAINERS,)),
    AttributeFact("DataType", "is_sequence", FactKind.FACT, (Fact.CONTAINERS,)),
    AttributeFact("DataType", "is_tuple", FactKind.FACT, (Fact.CONTAINERS,)),
    AttributeFact("DataType", "tuple_item_count", FactKind.FACT, (Fact.CONTAINERS,)),
    AttributeFact("DataType", "given_container", FactKind.FACT, (Fact.CONTAINERS,)),
    AttributeFact("DataType", "is_custom_type", FactKind.FACT, (Fact.FIELD_TYPES,)),
    AttributeFact("DataType", "needs_arbitrary_types", FactKind.FACT, (Fact.FIELD_TYPES,)),
    AttributeFact("DataType", "names_unknown_class", FactKind.FACT, (Fact.FIELD_TYPES,)),
    AttributeFact("DataType", "is_object_python_type_root", FactKind.FACT, (Fact.FIELD_TYPES,)),
    AttributeFact("DataType", "literals", FactKind.FACT, (Fact.FIELD_TYPES,), access=Access.CONTAINER),
    AttributeFact(
        "DataType",
        "enum_member_literals",
        FactKind.FACT,
        (Fact.FIELD_TYPES, RenderFact.IMPORT_ALIASES),
        access=Access.CONTAINER,
    ),
    AttributeFact("DataType", "enum_member_tag_values", FactKind.FACT, (Fact.FIELD_TYPES,)),
    AttributeFact("DataType", "use_standard_collections", FactKind.PRESENTATION, (RenderFact.QUOTING,)),
    AttributeFact("Member", "alias", FactKind.PRESENTATION, (RenderFact.IMPORT_ALIASES,)),
    AttributeFact("DataType", "use_generic_container", FactKind.PRESENTATION, ()),
    AttributeFact("DataType", "use_union_operator", FactKind.PRESENTATION, (RenderFact.QUOTING,)),
    AttributeFact("DataType", "preserve_union_member_order", FactKind.PRESENTATION, ()),
    AttributeFact("DataType", "alias", FactKind.PRESENTATION, (RenderFact.IMPORT_ALIASES, RenderFact.QUOTING)),
    AttributeFact("DataType", "parent", FactKind.BOOKKEEPING, ()),
    AttributeFact("DataType", "children", FactKind.BOOKKEEPING, (), access=Access.CONTAINER),
    AttributeFact("DataType", "strict", FactKind.FACT, (Fact.FIELD_TYPES,)),
    AttributeFact("DataType", "treat_dot_as_module", FactKind.PRESENTATION, ()),
    AttributeFact("DataType", "use_serialize_as_any", FactKind.PRESENTATION, ()),
    AttributeFact("DataType", "discriminator", FactKind.FACT, (Fact.DISCRIMINATOR_TAGS,)),
    AttributeFact(
        "DataType",
        "_RUNTIME_EXPRESSION_IMPORTS_DATA_TYPE_KEY",
        FactKind.PRESENTATION,
        (RenderFact.MODULE_IMPORTS,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataType",
        "_LITERAL_IMPORT_DATA_TYPE_KEY",
        FactKind.PRESENTATION,
        (RenderFact.IMPORT_ALIASES,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataType",
        "_FORWARD_REFERENCE_DATA_TYPE_KEY",
        FactKind.PRESENTATION,
        (RenderFact.QUOTING,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataType",
        "_ENUM_MEMBER_LITERAL_REFERENCE_DATA_TYPE_KEY",
        FactKind.FACT,
        (Fact.FIELD_TYPES,),
        access=Access.DICT_KEY,
    ),
    AttributeFact("DataType", "_SITE_CONSTRAINTS_KEY", FactKind.FACT, (Fact.CONSTRAINTS,), access=Access.DICT_KEY),
    AttributeFact("DataType", "TYPE_ORIGIN_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("DataType", "BINARY_CONTENT_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("DataType", "_JSON_NUMBER_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("DataType", "UNIQUE_ITEMS_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("DataType", "_UNIQUE_ITEMS_SET_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("DataType", "_INLINED_SITE_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("DataType", "ENUM_LITERAL_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("DataType", "_UNTYPED_VALUE_DATA_TYPE_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("DataType", "SUBTYPE_REF_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("DataType", "CLASS_KEYWORDS_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact(
        "DataType",
        "_TYPE_NULL_DATA_TYPE_KEY",
        FactKind.PRESENTATION,
        (Fact.NULLABLE,),
        access=Access.DICT_KEY,
    ),
    AttributeFact("AnnotatedConstraintDataType", "constrained_base", FactKind.FACT, (Fact.FIELD_TYPES,)),
    AttributeFact("_MetaAnnotatedType", "meta", FactKind.FACT, (Fact.CONSTRAINTS,)),
    AttributeFact("_MetaType", "meta_keywords", FactKind.FACT, (Fact.CONSTRAINTS,)),
    AttributeFact("DataModelFieldBase", "name", FactKind.FACT, (Fact.FIELD_NAMES,)),
    AttributeFact("DataModelFieldBase", "default", FactKind.FACT, (Fact.DEFAULTS, RenderFact.DEFAULT_EXPRESSION)),
    AttributeFact("DataModelFieldBase", "required", FactKind.FACT, (Fact.REQUIRED,)),
    AttributeFact("DataModelFieldBase", "alias", FactKind.FACT, (Fact.FIELD_ALIASES,)),
    AttributeFact(
        "DataModelFieldBase",
        "validation_aliases",
        FactKind.FACT,
        (Fact.FIELD_ALIASES,),
        access=Access.CONTAINER,
    ),
    AttributeFact("DataModelFieldBase", "serialization_alias", FactKind.FACT, (Fact.FIELD_ALIASES,)),
    AttributeFact("DataModelFieldBase", "data_type", FactKind.FACT, (Fact.FIELD_TYPES, RenderFact.TYPE_ALIAS_BODY)),
    AttributeFact("DataModelFieldBase", "constraints", FactKind.FACT, (Fact.CONSTRAINTS,)),
    AttributeFact("DataModelFieldBase", "strip_default_none", FactKind.PRESENTATION, ()),
    AttributeFact("DataModelFieldBase", "order_constructor_fields_by_written_defaults", FactKind.PRESENTATION, ()),
    AttributeFact("DataModelFieldBase", "nullable", FactKind.FACT, (Fact.NULLABLE,)),
    AttributeFact("DataModelFieldBase", "parent", FactKind.BOOKKEEPING, ()),
    AttributeFact(
        "DataModelFieldBase",
        "extras",
        FactKind.FACT,
        (Fact.METADATA, RenderFact.IMPORT_ALIASES),
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "DataModelFieldBase",
        'extras["discriminator"]',
        FactKind.FACT,
        (Fact.DISCRIMINATOR_TAGS,),
        access=Access.ITEM,
    ),
    AttributeFact(
        "DataModelFieldBase",
        'extras["default_factory"]',
        FactKind.FACT,
        (Fact.DEFAULTS,),
        access=Access.ITEM,
    ),
    AttributeFact("DataModelFieldBase", 'extras["union_mode"]', FactKind.FACT, (Fact.METADATA,), access=Access.ITEM),
    AttributeFact("DataModelFieldBase", 'extras["init"]', FactKind.FACT, (Fact.REQUIRED,), access=Access.ITEM),
    AttributeFact(
        "DataModelFieldBase",
        'extras["is_classvar"]',
        FactKind.FACT,
        (Fact.FIELD_SET, Fact.DISCRIMINATOR_TAGS),
        access=Access.ITEM,
    ),
    AttributeFact(
        "DataModelFieldBase",
        'extras["_compiled_python_pattern"]',
        FactKind.PRESENTATION,
        (RenderFact.IMPORT_ALIASES,),
        access=Access.ITEM,
    ),
    AttributeFact(
        "DataModelFieldBase",
        'extras["kw_only"]',
        FactKind.PRESENTATION,
        (RenderFact.KEYWORD_ONLY,),
        access=Access.ITEM,
    ),
    AttributeFact(
        "DataModelFieldBase",
        'extras["validate_default"]',
        FactKind.PRESENTATION,
        (RenderFact.DEFAULT_VALIDATION,),
        access=Access.ITEM,
    ),
    AttributeFact("DataModelFieldBase", "use_annotated", FactKind.PRESENTATION, (RenderFact.ASSIGNMENT_FORM,)),
    AttributeFact("DataModelFieldBase", "use_serialize_as_any", FactKind.PRESENTATION, ()),
    AttributeFact("DataModelFieldBase", "has_default", FactKind.FACT, (Fact.DEFAULTS,)),
    AttributeFact("DataModelFieldBase", "use_field_description", FactKind.PRESENTATION, ()),
    AttributeFact("DataModelFieldBase", "use_field_description_example", FactKind.PRESENTATION, ()),
    AttributeFact("DataModelFieldBase", "use_inline_field_description", FactKind.PRESENTATION, ()),
    AttributeFact("DataModelFieldBase", "const", FactKind.FACT, (Fact.FIELD_TYPES,)),
    AttributeFact("DataModelFieldBase", "original_name", FactKind.FACT, (Fact.FIELD_NAMES,)),
    AttributeFact("DataModelFieldBase", "use_default_kwarg", FactKind.PRESENTATION, ()),
    AttributeFact("DataModelFieldBase", "use_missing_sentinel", FactKind.PRESENTATION, ()),
    AttributeFact("DataModelFieldBase", "use_one_literal_as_default", FactKind.PRESENTATION, ()),
    AttributeFact("DataModelFieldBase", "target_python_version", FactKind.PRESENTATION, ()),
    AttributeFact("DataModelFieldBase", "type_has_null", FactKind.FACT, (Fact.NULLABLE,)),
    AttributeFact("DataModelFieldBase", "read_only", FactKind.FACT, (Fact.METADATA,)),
    AttributeFact("DataModelFieldBase", "write_only", FactKind.FACT, (Fact.METADATA,)),
    AttributeFact("DataModelFieldBase", "use_frozen_field", FactKind.PRESENTATION, ()),
    AttributeFact("DataModelFieldBase", "use_serialization_alias", FactKind.PRESENTATION, ()),
    AttributeFact("DataModelFieldBase", "use_default_factory_for_optional_nested_models", FactKind.PRESENTATION, ()),
    AttributeFact("DataModelFieldBase", "use_default_with_required", FactKind.FACT, (Fact.REQUIRED,)),
    AttributeFact(
        "DataModelFieldBase",
        "_UNTAKEN_CONSTRAINTS_KEY",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_MEMBER_UNTAKEN_CONSTRAINTS_KEY",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_OVERRIDDEN_CONSTRAINTS_KEY",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_TYPE_DEPENDENT_CONSTRAINTS_KEY",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "UNION_SIBLING_CONSTRAINTS_KEY",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_UNCONSTRAINED_UNION_MEMBERS_KEY",
        FactKind.FACT,
        (Fact.CONSTRAINTS,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "NULLABLE_WITHOUT_DEFAULT_KEY",
        FactKind.FACT,
        (Fact.NULLABLE,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_RAW_SCHEMA_DEFAULT_KEY",
        FactKind.FACT,
        (Fact.DEFAULTS,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_RAW_SCHEMA_EXPLICIT_FIELD_EXTRAS_KEY",
        FactKind.FACT,
        (Fact.METADATA,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_ALIAS_RESOLUTION_CLASS_NAME_KEY",
        FactKind.FACT,
        (Fact.FIELD_ALIASES,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_RUNTIME_EXPRESSION_IMPORTS_FIELD_KEY",
        FactKind.PRESENTATION,
        (RenderFact.MODULE_IMPORTS,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_HINT_BODY_TYPES_KEY",
        FactKind.PRESENTATION,
        (RenderFact.HINT_BODY_TYPES,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_DEFAULT_NAMED_TYPES_KEY",
        FactKind.PRESENTATION,
        (RenderFact.DEFAULT_EXPRESSION,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_BUILT_DEFAULT_KEY",
        FactKind.PRESENTATION,
        (RenderFact.DEFAULT_EXPRESSION,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_UNBUILT_DEFAULT_KEY",
        FactKind.PRESENTATION,
        (RenderFact.DEFAULT_EXPRESSION,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_HINT_ALIAS_VALUES_KEY",
        FactKind.PRESENTATION,
        (RenderFact.HINT_BODY_TYPES,),
        access=Access.DICT_KEY,
    ),
    AttributeFact("_AliasAnnotatedValue", "annotation", FactKind.PRESENTATION, (RenderFact.HINT_BODY_TYPES,)),
    AttributeFact("_AliasAnnotatedValue", "annotation_imports", FactKind.PRESENTATION, (RenderFact.HINT_BODY_TYPES,)),
    AttributeFact(
        "DataModelFieldBase",
        "_forced_field_assignment",
        FactKind.PRESENTATION,
        (RenderFact.FORCED_ASSIGNMENT,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_UNBOUND_FIELD_KEY",
        FactKind.PRESENTATION,
        (RenderFact.UNBOUND_FIELDS,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_DEFERRED_INHERITED_FIELD_KEY",
        FactKind.BOOKKEEPING,
        (),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_DEFERRED_INHERITED_CLASS_KEY",
        FactKind.BOOKKEEPING,
        (),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_DEFERRED_INHERITED_TYPE_KEY",
        FactKind.BOOKKEEPING,
        (),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_REQUIRED_INHERITED_DEFAULT_FACTORY_KEY",
        FactKind.BOOKKEEPING,
        (),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModelFieldBase",
        "_REQUIRED_INHERITED_INIT_KEY",
        FactKind.BOOKKEEPING,
        (),
        access=Access.DICT_KEY,
    ),
    AttributeFact("DataModelFieldBase", "FIELD_ORIGIN_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact(
        "DataModelFieldBase",
        "_TYPE_LIST_UNIQUE_ITEMS_KEY",
        FactKind.BOOKKEEPING,
        (),
        access=Access.DICT_KEY,
    ),
    AttributeFact("DataModelFieldBase", "_EXPLICIT_FIELD_ALIAS_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("ConstraintsBase", "has_constraints", FactKind.CACHE, (), access=Access.CACHED_PROPERTY),
    AttributeFact("ConstraintsBase", "_exclude_unset_dump", FactKind.CACHE, (), access=Access.CACHED_PROPERTY),
    AttributeFact("_RenderedDataModelField", "_field", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("_RenderedDataModelField", "docstring", FactKind.CACHE, (), access=Access.DICT_KEY),
    AttributeFact("_RenderedDataModelField", "field", FactKind.CACHE, (), access=Access.DICT_KEY),
    AttributeFact("_RenderedDataModelField", "annotated", FactKind.CACHE, (), access=Access.DICT_KEY),
    AttributeFact(
        "DataModel",
        "fields",
        FactKind.FACT,
        (Fact.FIELD_SET, RenderFact.FIELD_ORDER),
        access=Access.CONTAINER,
    ),
    AttributeFact("DataModel", "base_classes", FactKind.FACT, (Fact.BASES,), access=Access.CONTAINER),
    AttributeFact("DataModel", "reference", FactKind.BOOKKEEPING, ()),
    AttributeFact("DataModel", "class_name", FactKind.PRESENTATION, (RenderFact.CLASS_NAMES,)),
    AttributeFact("DataModel", "keyword_only", FactKind.PRESENTATION, (RenderFact.KEYWORD_ONLY,)),
    AttributeFact("DataModel", "frozen", FactKind.PRESENTATION, (RenderFact.BACKEND_CONFIG,)),
    AttributeFact(
        "DataModel",
        "dataclass_arguments",
        FactKind.PRESENTATION,
        (RenderFact.BACKEND_CONFIG, RenderFact.KEYWORD_ONLY),
        access=Access.CONTAINER,
    ),
    AttributeFact("DataModel", "decorators", FactKind.PRESENTATION, (RenderFact.MODULE_CODE,), access=Access.CONTAINER),
    AttributeFact(
        "DataModel",
        "_additional_imports",
        FactKind.PRESENTATION,
        (RenderFact.MODULE_IMPORTS,),
        access=Access.CONTAINER,
    ),
    AttributeFact("DataModel", "custom_base_class", FactKind.FACT, (Fact.BASES,)),
    AttributeFact("DataModel", "_schema_base_count", FactKind.FACT, (Fact.BASES,)),
    AttributeFact("DataModel", "file_path", FactKind.PRESENTATION, (RenderFact.MODULE_MEMBERSHIP,)),
    AttributeFact(
        "DataModel",
        "extra_template_data",
        FactKind.PRESENTATION,
        (RenderFact.BACKEND_CONFIG,),
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "DataModel",
        "_internal_template_data",
        FactKind.PRESENTATION,
        (RenderFact.BACKEND_CONFIG, RenderFact.MODULE_CODE, RenderFact.SET_ITEM_HASH),
        access=Access.CONTAINER,
    ),
    AttributeFact("DataModel", "methods", FactKind.PRESENTATION, (RenderFact.MODULE_CODE,), access=Access.CONTAINER),
    AttributeFact("DataModel", "description", FactKind.FACT, (Fact.METADATA,)),
    AttributeFact("DataModel", "default", FactKind.FACT, (Fact.DEFAULTS,)),
    AttributeFact("DataModel", "_nullable", FactKind.FACT, (Fact.NULLABLE,)),
    AttributeFact("DataModel", "_custom_template_dir", FactKind.PRESENTATION, ()),
    AttributeFact("DataModel", "_treat_dot_as_module", FactKind.PRESENTATION, ()),
    AttributeFact("DataModel", "target_python_version", FactKind.PRESENTATION, ()),
    AttributeFact("DataModel", "_field_name_bindings", FactKind.PRESENTATION, (RenderFact.UNBOUND_FIELDS,)),
    AttributeFact("DataModel", "_builtin_name_bindings", FactKind.PRESENTATION, (RenderFact.IMPORT_ALIASES,)),
    AttributeFact("DataModel", "class_alias", FactKind.PRESENTATION, (RenderFact.IMPORT_ALIASES,)),
    AttributeFact("DataModel", "discriminator_tag", FactKind.FACT, (Fact.DISCRIMINATOR_TAGS,)),
    AttributeFact("DataModel", "serialized_as_any", FactKind.FACT, (Fact.FIELD_TYPES,)),
    AttributeFact("DataModel", "has_forward_reference", FactKind.PRESENTATION, (RenderFact.QUOTING,)),
    AttributeFact("DataModel", "reused_reference", FactKind.FACT, (Fact.MODELS_EXIST,)),
    AttributeFact("DataModel", "_PATH_PARTNER_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact(
        "DataModel",
        "_NESTED_MODEL_DEFAULT_FACTORY_ORDER_KEY",
        FactKind.PRESENTATION,
        (RenderFact.DEFAULT_EXPRESSION,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModel",
        "_NESTED_MODEL_DEFAULT_FACTORY_RECURSIVE_KEYS_KEY",
        FactKind.PRESENTATION,
        (RenderFact.DEFAULT_EXPRESSION,),
        access=Access.DICT_KEY,
    ),
    AttributeFact(
        "DataModel",
        "_SCHEMA_RUNTIME_VALIDATION_MODULE_PLAN_CACHE_KEY",
        FactKind.CACHE,
        (RenderFact.MODULE_CODE,),
        access=Access.DICT_KEY,
    ),
    AttributeFact("DataModel", "path", FactKind.CACHE, (), access=Access.CACHED_PROPERTY),
    AttributeFact("DataModel", "_uses_custom_root_template", FactKind.CACHE, (), access=Access.CACHED_PROPERTY),
    AttributeFact("TemplateBase", "template_file_path", FactKind.CACHE, (), access=Access.CACHED_PROPERTY),
    AttributeFact("TemplateBase", "template", FactKind.CACHE, (), access=Access.CACHED_PROPERTY),
    AttributeFact("DataClass", "_lookaround_regex_engine_checked", FactKind.CACHE, ()),
    AttributeFact("RootModel", "_requires_literal_validation", FactKind.PRESENTATION, (RenderFact.MODULE_CODE,)),
    AttributeFact("RootModel", "_literal_values", FactKind.FACT, (Fact.CONSTRAINTS,)),
    AttributeFact("BaseModel", "_validator_bindings", FactKind.PRESENTATION, (RenderFact.MODULE_CODE,)),
    AttributeFact("TypedDict", "use_total_false_for_typed_dict", FactKind.PRESENTATION, ()),
    AttributeFact("Reference", "path", FactKind.PRESENTATION, (RenderFact.MODULE_MEMBERSHIP,)),
    AttributeFact("Reference", "original_name", FactKind.PRESENTATION, (RenderFact.CLASS_NAMES,)),
    AttributeFact("Reference", "name", FactKind.PRESENTATION, (RenderFact.CLASS_NAMES,)),
    AttributeFact("Reference", "duplicate_name", FactKind.PRESENTATION, (RenderFact.CLASS_NAMES,)),
    AttributeFact("Reference", "loaded", FactKind.BOOKKEEPING, ()),
    AttributeFact("Reference", "source", FactKind.BOOKKEEPING, ()),
    AttributeFact("Reference", "children", FactKind.BOOKKEEPING, (), access=Access.CONTAINER),
    AttributeFact("Reference", "SCHEMA_LOCATION_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("Reference", "SCHEMA_LOCATION_CONFLICT_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("Reference", "_DERIVED_FROM_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("Reference", "NAME_REQUEST_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("Reference", "FIELDLESS_SITE_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("Reference", "REF_BRANCH_SCHEMA_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("Reference", "ITEM_COUNTS_SITE_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("Reference", "SCHEMA_PATH_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact("Reference", "BUILD_RECORD_KEY", FactKind.BOOKKEEPING, (), access=Access.DICT_KEY),
    AttributeFact(
        "Parser",
        "results",
        FactKind.FACT,
        (Fact.MODELS_EXIST, RenderFact.MODEL_ORDER),
        access=Access.CONTAINER,
    ),
    AttributeFact("Parser", "_usage_sides", FactKind.FACT, (RenderFact.PLANS,)),
    AttributeFact("Parser", "_tag_plan", FactKind.FACT, (RenderFact.PLANS,)),
    AttributeFact("Parser", "_recursion_facts", FactKind.FACT, (RenderFact.PLANS,)),
    AttributeFact("Parser", "_reuse_groups", FactKind.FACT, (RenderFact.PLANS,)),
    AttributeFact("Parser", "_naming_plan", FactKind.FACT, (RenderFact.PLANS,)),
    AttributeFact(
        "ModuleContext",
        "models",
        FactKind.PRESENTATION,
        (RenderFact.MODEL_ORDER, RenderFact.MODULE_MEMBERSHIP),
        access=Access.CONTAINER,
    ),
    AttributeFact(
        "ModuleContext",
        "imports",
        FactKind.PRESENTATION,
        (RenderFact.MODULE_IMPORTS,),
        access=Access.CONTAINER,
    ),
)


def holds_render_facts(row: AttributeFact) -> bool:
    """Return whether ``row`` holds facts and none of them is a ``Fact`` final at B1: what no decision may read."""
    return bool(row.facts) and (
        not any(isinstance(fact, Fact) for fact in row.facts)
        or f"{row.owner}.{row.attribute}" in _RENDERED_NULLABILITY_ROWS
    )
