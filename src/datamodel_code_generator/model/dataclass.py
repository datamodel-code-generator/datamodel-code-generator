"""Python dataclass model generator.

Generates Python dataclasses using the @dataclass decorator.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, ClassVar, Final, Literal, Optional, TypeAlias, cast

from typing_extensions import final, override

from datamodel_code_generator._container_kinds import MAPPINGS
from datamodel_code_generator._copy_on_change import unchanged
from datamodel_code_generator._format_types import (
    DateClassType,
    DatetimeClassType,
    PythonVersion,
    PythonVersionMin,
)
from datamodel_code_generator._graph import reach
from datamodel_code_generator._records import record
from datamodel_code_generator._reference_graph import EdgeKind, GraphSnapshot, GroupGraph, walk_graph
from datamodel_code_generator.model import DataModel, DataModelFieldBase, _rebuild_model_with_datamodel_namespace
from datamodel_code_generator.model._constraints import Constraints  # noqa: TC001 # needed for pydantic
from datamodel_code_generator.model._decisions.assignment import (
    DataclassItemInputs,
    DataclassWritten,
    dataclass_field_items,
    excluded_from_init,
    participates_in_constructor,
    requires_value,
    written_data,
)
from datamodel_code_generator.model._render_plan import (
    BARE_DEFAULT,
    DEFAULT_VALUE,
    FORCED_ASSIGNMENT,
    MUTABLE_FACTORY,
    NESTED_MODEL_FACTORY,
    PLAIN_ANNOTATION,
    REQUIRED_FIELD,
    CallArguments,
    CallPlan,
    FieldDefault,
    FieldRenderPlan,
    RuleId,
    Why,
    _FieldCallWriter,
    _package_class,
    written_argument_names,
    written_text,
)
from datamodel_code_generator.model.base import (
    _UNTAKEN,
    UNDEFINED,
    _ArrayValue,
    _BuildRow,
    _built_default,
    _built_row,
    _built_sources,
    _BuiltModel,
    _classify_field_assignment,
    _default_parts,
    _default_state,
    _DefaultConstruction,
    _DefaultWalker,
    _has_field_assignment,
    _holds_mutable_part,
    _MemberUse,
    _model_key_of_model,
    _nested_model_factory,
    _NestedModelFactory,
    _SelectedValues,
    _untaken_item,
    _ValueFactory,
    get_effective_fields,
)
from datamodel_code_generator.model.imports import IMPORT_DATACLASS, IMPORT_FIELD
from datamodel_code_generator.model.types import DataTypeManager as _DataTypeManager
from datamodel_code_generator.types import _takes_json_scalar

if TYPE_CHECKING:
    from collections import defaultdict
    from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
    from pathlib import Path

    from datamodel_code_generator.enums import DataclassArguments
    from datamodel_code_generator.imports import Import
    from datamodel_code_generator.model._decisions.assignment import AssignmentRow, DataclassItems, WrittenData
    from datamodel_code_generator.model._decisions.hashability import SetItemHash
    from datamodel_code_generator.model._render_plan import Omitted
    from datamodel_code_generator.reference import Reference
    from datamodel_code_generator.types import DataType, StrictTypes


_ConstructionState: TypeAlias = "tuple[DataModel, frozenset[int]]"
"""A model as one call builds it: the model and the ``id`` of each field the call sets."""


def has_field_assignment(field: DataModelFieldBase) -> bool:
    """Check if a dataclass field renders with an assignment or default value."""
    return _has_field_assignment(field)


def get_field_default_info(field: DataModelFieldBase) -> tuple[bool, bool]:
    """Return Python dataclass constructor-default semantics."""
    return field._get_constructor_default_info()  # noqa: SLF001  # output-owned field policy hook


def field_participates_in_constructor(field: DataModelFieldBase) -> bool:
    """Return whether a Python dataclass field participates in __init__."""
    return participates_in_constructor(
        "dataclass", init_excluded=excluded_from_init(field), class_var=field.is_class_var
    )


def _construction_order_key(field: DataModelFieldBase) -> bool:
    """Return whether the class body writes an assignment for the field, as ``has_field_assignment`` answers.

    The field's backend answers from the ``field()`` arguments it decides to write, without building its plan.
    """
    return _classify_field_assignment(
        field,
        "model",
        field._construction_written_assignment(),  # noqa: SLF001
    ).assigned


def _has_constructor_default(field: DataModelFieldBase) -> bool:
    """Classify a constructor default without recursively rendering structured values."""
    if requires_value(field):
        return False
    if _default_state(field.default) == "value":
        return True
    return get_field_default_info(field)[0]


def _nested_dataclass_sources(data_type: DataType) -> tuple[DataClass, ...]:
    """Return dataclass models referenced by one non-mapping annotation branch."""
    sources: list[DataClass] = []
    for nested_data_type in data_type.data_types or (data_type,):
        if (
            nested_data_type.reference
            and isinstance(source := nested_data_type.reference.source, DataClass)
            and all(source is not existing_source for existing_source in sources)
        ):
            sources.append(source)
    return tuple(sources)


def _mapping_annotation(data_type: DataType) -> bool:
    """Return whether the annotation is a mapping, or a union with a mapping member, which a mapping default fits."""
    return any(member in MAPPINGS for member in (data_type, *data_type.data_types))


def _iter_nested_mapping_default_sources(model: DataClass) -> Iterator[DataClass]:
    """Yield dataclass models that the mapping defaults of model's constructor fields materialize."""
    for field in get_effective_fields(model):
        if (
            field_participates_in_constructor(field)
            and isinstance(field.default, dict)
            and not _mapping_annotation(field.data_type)
        ):
            yield from _nested_dataclass_sources(field.data_type)


def _has_recursive_nested_mapping_default(
    model: DataClass, materialized: Callable[[DataClass], Iterable[DataClass]] = _iter_nested_mapping_default_sources
) -> bool:
    """Return whether materializing model defaults would recurse through mapping factories.

    True when a mapping-default edge path from model reaches a model path already on it: when a walk through the
    snapshot of the models that mapping defaults materialize meets two models of one path, or one model twice. The
    models the defaults of a model materialize are those ``materialized`` yields for it.
    """
    walk = walk_graph(
        GraphSnapshot.MAPPING_DEFAULTS,
        EdgeKind.MAPPING_DEFAULT,
        (model,),
        _model_key_of_model,
        materialized,
    )
    return walk.graph.meets_a_group_twice(walk.node_of, lambda key: walk.node_of[key].path, (EdgeKind.MAPPING_DEFAULT,))


def _build_nested_dataclass_default_factory(
    data_type: DataType, default: dict[Any, Any], *, schema_names_only: bool = False
) -> tuple[DataClass, tuple[tuple[DataModelFieldBase, object], ...]] | None:
    """Return the dataclass a node of a type names and the field each item of an object default sets, if it builds one.

    The object builds the dataclass when each of its keys names a constructor field of it once, it sets every field
    without a default, and building the defaults of the dataclass's fields does not build the dataclass again
    (``_has_recursive_nested_mapping_default``). A key names a field by its schema name, or, unless
    ``schema_names_only``, by its own name (row ``legacy-defaults-build-only-the-field-model``).
    """
    if not (data_type.reference and isinstance(source := data_type.reference.source, DataClass)):
        return None
    fields: dict[str, DataModelFieldBase] = {}
    required_names: set[str] = set()
    has_nested_mapping_default = False
    for model_field in get_effective_fields(source):
        if model_field.name is None or not field_participates_in_constructor(model_field):
            continue
        fields[model_field.name] = model_field
        if not _has_constructor_default(model_field):
            required_names.add(model_field.name)
        has_nested_mapping_default = has_nested_mapping_default or (
            isinstance(model_field.default, dict) and bool(_nested_dataclass_sources(model_field.data_type))
        )
    names = {name: name for name, field in fields.items() if not schema_names_only or field.original_name is None}
    names.update({field.original_name: name for name, field in fields.items() if field.original_name is not None})
    arguments: list[tuple[DataModelFieldBase, object]] = []
    used_field_names: set[str] | None = set() if len(default) > 1 else None
    for name, value in default.items():
        if (field_name := names.get(name)) is None:
            return None
        if used_field_names is not None:
            if field_name in used_field_names:
                return None
            used_field_names.add(field_name)
        required_names.discard(field_name)
        arguments.append((fields[field_name], value))
    if required_names:
        return None
    if has_nested_mapping_default and _has_recursive_nested_mapping_default(source):
        return None
    return source, tuple(arguments)


@final
@record(eq=False)
class _DataclassConstruction(_DefaultConstruction):
    """How a dataclass module takes a default: as the Python values that build the dataclasses it holds.

    Nothing validates the default, so the module writes the values the field's type reads. Read whole (every depth,
    ``--deserialize-default-values model``): an object for a dataclass is the call that builds it (``_BuiltModel``)
    where its keys name the dataclass's constructor fields by their schema names, each once, and set every field
    without a default (``_build_nested_dataclass_default_factory``), each argument read the same way; an enum value is
    its member where ``enum`` is selected (``_MemberUse``); a leaf takes the Python value a selected descriptor's
    recipe gives (``selected``), else the values of its JSON kind (``_takes_json_scalar``). A union takes the value one
    member builds something of, or as it is where no member builds and one takes it; an object beside a mapping member
    is read by the mapping members alone. An array of a tuple type is a tuple, a tuple with a type per position takes
    an array of its length. A value another kind of type reads, or one no member takes, is ``_UNTAKEN``.
    """

    selected: _SelectedValues

    @override
    def enum_value(self, node: DataType, target: DataModel, value: object) -> object:
        """Return the member the value names where ``enum`` is selected, the value itself otherwise."""
        return value if (member := self.selected.enum_member(target, value)) is None else _MemberUse(member, node)

    @override
    def object_value(self, walk: _DefaultWalker, node: DataType, target: DataModel, value: object) -> object:
        """Return the call that builds the dataclass from the object, or ``_UNTAKEN`` where it builds none."""
        if (
            not isinstance(value, dict)
            or (found := _build_nested_dataclass_default_factory(node, value, schema_names_only=True)) is None
        ):
            return _UNTAKEN
        arguments: list[tuple[DataModelFieldBase, object]] = []
        for field, item in found[1]:
            if (argument := walk.read(field.data_type, item, found[0])) is _UNTAKEN:
                return _UNTAKEN
            arguments.append((field, argument))
        return _BuiltModel(node, found[0], tuple(arguments), "every-depth")

    @override
    def member_value(
        self, walk: _DefaultWalker, members: Sequence[DataType], value: object, holder: DataModel
    ) -> object:
        """Return the value as the one member that builds something of it reads it, a mapping one for an object."""
        if isinstance(value, dict) and (mappings := [member for member in members if member in MAPPINGS]):
            members = mappings
        if len(members) == 1:
            return walk.read(members[0], value, holder)
        taken = [read for member in members if (read := walk.read(member, value, holder)) is not _UNTAKEN]
        if not (built := [read for read in taken if read is not value]):
            return value if taken else _UNTAKEN
        return built[0] if len(built) == 1 else _UNTAKEN

    @override
    def places_value(
        self, walk: _DefaultWalker, places: Sequence[DataType], value: _ArrayValue, holder: DataModel
    ) -> object:
        """Return the tuple of the items read by the types of their positions, for an array of their number."""
        if len(places) != len(value):
            return _UNTAKEN
        items = [walk.read(place, item, holder) for place, item in zip(places, value, strict=True)]
        return _built_items(value, items, as_tuple=True)

    @override
    def copied_items(self, node: DataType, value: _ArrayValue, items: list[object]) -> object:
        """Return the array of the items as read, a tuple for a tuple type (``_built_items``)."""
        return _built_items(value, items, as_tuple=node.is_tuple)

    @override
    def other_kind_value(self, walk: _DefaultWalker, node: DataType, value: object, holder: DataModel) -> object:
        """Return ``_UNTAKEN``: an array or mapping type does not take a value of another kind."""
        return _UNTAKEN

    @override
    def leaf_value(self, node: DataType, value: object, holder: DataModel) -> object:
        """Return the Python value of a selected descriptor's recipe, else the value where its JSON kind fits."""
        if (converted := self.selected.leaf_value(node, value)) is not None:
            return converted
        return value if _takes_json_scalar(node, value) else _UNTAKEN

    @override
    def released_value(self, field: DataModelFieldBase) -> _BuiltModel | None:
        """Return the call that builds the dataclass of an object default of a field, as released, if one builds.

        Row ``legacy-defaults-build-only-the-field-model`` (released since 0.72.0): only a default that is one object,
        of a field whose type is no mapping and has no mapping member, and only where exactly one of the type's members
        (the type itself where it has none) names a dataclass the object builds by the keys' schema names or own names
        (``_build_nested_dataclass_default_factory``); the object's values are written as they are.
        """
        if not isinstance(default := field.default, dict) or _mapping_annotation(field.data_type):
            return None
        built: _BuiltModel | None = None
        for node in field.data_type.data_types or (field.data_type,):
            if (found := _build_nested_dataclass_default_factory(node, default)) is None:
                continue
            if built is not None:
                return None
            built = _BuiltModel(node, found[0], found[1], "legacy-defaults-build-only-the-field-model")
        return built

    @override
    def builds_again(self, model: DataModel, read_values: Mapping[int, object]) -> bool:
        """Return whether building the dataclass builds it again through the released mapping defaults and the values.

        ``_has_recursive_nested_mapping_default`` over the models the released mapping defaults of a dataclass build
        and those the values read of its fields build: ``__init__`` runs the factory of each field, of an ``init=False``
        field too.
        """

        def materialized(source: DataClass) -> Iterator[DataClass]:
            yield from _iter_nested_mapping_default_sources(source)
            for field in get_effective_fields(source):
                if (value := read_values.get(id(field))) is not None:
                    yield from (built for built in _built_sources(value) if isinstance(built, DataClass))

        return isinstance(model, DataClass) and _has_recursive_nested_mapping_default(model, materialized)

    @override
    def endless_writes(self, holders: Iterable[DataModel], written: Mapping[int, object]) -> frozenset[int]:
        """Return the ``id`` of each field whose written default lies on a cycle of construction states.

        A state is a dataclass with the fields its call sets. Its ``__init__`` runs the factory of every other field,
        of an ``init=False`` field too, and so builds the state of each ``_BuiltModel`` the field's written value holds
        (``written``, by field ``id``), at any depth. A walk from each of ``holders`` with no field set takes the
        states; a field whose state and one it builds are of one component builds its state again without end. A call
        that sets the field that would close the cycle builds another state, which ends. It reads what the renderer
        writes: a required field's default is not written (``requires_value``: unless ``--use-default`` keeps it), so
        it builds nothing, and a class whose decorator writes ``init=False`` (``written_dataclass_arguments``: with
        ``--keep-false-dataclass-arguments``) generates no ``__init__``, so building it runs no factory.
        """
        built: dict[_ConstructionState, tuple[tuple[int, _ConstructionState], ...]] = {}

        def visit(state: _ConstructionState) -> list[_ConstructionState]:
            model, given = state
            initialized = get_effective_fields(model) if model.written_dataclass_arguments.get("init", True) else ()
            built[state] = edges = tuple(
                (id(field), (part.model, frozenset(id(argument) for argument, _ in part.arguments)))
                for field in initialized
                if id(field) not in given
                and not requires_value(field)
                and (value := written.get(id(field))) is not None
                for part in _default_parts(value)
                if isinstance(part, _BuiltModel)
            )
            return [target for _, target in edges]

        reach([(holder, frozenset()) for holder in holders], visit)
        order = {state: index for index, state in enumerate(built)}
        graph = GroupGraph({order[state]: {order[target] for _, target in edges} for state, edges in built.items()})
        component_of = {state: index for index, component in enumerate(graph.components()) for state in component}
        return frozenset(
            field
            for state, edges in built.items()
            for field, target in edges
            if component_of[order[target]] == component_of[order[state]]
        )


def _built_items(value: _ArrayValue, items: list[object], *, as_tuple: bool) -> object:
    """Return ``_UNTAKEN`` where an item is, else the items as read in the container the type reads.

    That is a tuple where ``as_tuple`` tells the type is one, else a container of ``value``'s own kind; ``value``
    itself where it is that container and every item is its own.
    """
    if _untaken_item(items):
        return _UNTAKEN
    kind = tuple if as_tuple else type(value)
    return value if type(value) is kind and unchanged(items, value) else kind(items)


_FIELD_CALL = Why(RuleId("D11.dataclass.field-call"))
"""The field writes ``field(...)``: an argument, a default factory, or a forced assignment needs one."""
_FIELD_ARGUMENT = RuleId("D11.dataclass.field-argument")
_KEPT_NONE_DEFAULT = Why(RuleId("D4.default.none-beside-arguments"), keyword="default")
"""A ``None`` default goes into a ``field(...)`` other arguments need, unless ``--strip-default-none`` strips it."""
_NESTED_MAPPING_FACTORY = Why(RuleId("D4.default.nested-dataclass-from-mapping"), keyword="default")
_MODEL_INSTANCES_FACTORY = Why(
    RuleId("D4.default.model-instances"), keyword="default", option="--deserialize-default-values model"
)
"""A default holding objects for dataclasses is written as a factory that builds them at every depth."""
_VALUE_FACTORY_WHY: Final[Mapping[_BuildRow | None, Why]] = {
    None: MUTABLE_FACTORY,
    "every-depth": _MODEL_INSTANCES_FACTORY,
    "legacy-defaults-build-only-the-field-model": _NESTED_MAPPING_FACTORY,
}
"""Why a mutable default is written as a factory: by the row of the dataclasses it builds, if any (``_BuiltModel``)."""
_UNBOUND_FACTORY = Why(RuleId("D4.default.unbound-field-factory"))
"""A field that hides a type its class names writes its default through a factory, so ``dataclasses`` unbinds it."""
_REQUIRED_INHERITED_INIT_KEY = "_required_inherited_init"
_UNBOUND_FIELD_KEY = "_unbound_field"
_PSEUDO_FIELD_TYPE = re.compile(r"(?:\w+\.)*(?:ClassVar|InitVar)\b")


class _DataclassReuseMixin:
    def has_keyword_only_definition(self) -> bool:
        """Return whether a dataclass declaration enables keyword-only fields."""
        return bool(cast("DataModel", self).dataclass_arguments.get("kw_only"))

    def _class_hash(self, generic_base_config: Mapping[str, Any] | None) -> SetItemHash:  # noqa: ARG002
        """Return how the dataclass hashes: by value where it compares by value (``eq``, the default) and is frozen.

        ``unsafe_hash`` hashes the values of its fields as ``frozen`` does; one that compares by value without either
        sets ``__hash__`` to None, and ``eq=False`` keeps the identity hash. Its decorator alone decides, whatever its
        bases, read as it writes them (``written_dataclass_arguments``): an argument it leaves out takes its default.
        """
        model = cast("DataModel", self)
        arguments = model.written_dataclass_arguments
        return model._compared_class_hash(  # noqa: SLF001
            compares_by_value=bool(arguments.get("eq", True)),
            frozen=bool(arguments.get("frozen")) or bool(arguments.get("unsafe_hash")),
        )

    def _derived_options(self) -> dict[str, Any]:
        """Return the constructor options a model built from this one carries over, frozen and its arguments too."""
        model = cast("DataModel", self)
        return {
            **DataModel._derived_options(model),  # noqa: SLF001
            "frozen": model.frozen,
            "dataclass_arguments": model.dataclass_arguments,
        }


class DataClass(_DataclassReuseMixin, DataModel):
    """DataModel implementation for Python dataclasses."""

    TEMPLATE_FILE_PATH: ClassVar[str] = "dataclass.jinja2"
    DEFAULT_IMPORTS: ClassVar[tuple[Import, ...]] = (IMPORT_DATACLASS,)
    RESOLVES_STRING_ANNOTATIONS_FROM_MODULE: ClassVar[bool] = True
    FIELD_DEFAULT_CLASSIFIER = staticmethod(get_field_default_info)
    FIELD_PARTICIPATES_IN_CONSTRUCTOR = staticmethod(field_participates_in_constructor)
    FIELD_CONSTRUCTION_ORDER_KEY = staticmethod(_construction_order_key)
    _ASSIGNMENT_ROW: ClassVar[AssignmentRow | None] = "dataclass"
    _FREEZES_FIELD_RENDER_PLANS: ClassVar[bool] = True
    SUPPORTS_TREE_SCOPE_REUSE_MODEL_INHERITANCE: ClassVar[bool] = True
    USES_DATACLASS_ARGUMENTS: ClassVar[bool] = True
    SUPPORTS_REQUIRED_INHERITED_FIELD_ASSIGNMENT: ClassVar[bool] = True
    SUPPORTS_DISCRIMINATOR: ClassVar[bool] = True
    SUPPORTS_INHERITED_DISCRIMINATOR_ENUM: ClassVar[bool] = True
    SUPPORTS_KW_ONLY: ClassVar[bool] = True
    HIDING_FIELD_RESOLUTION: ClassVar[Literal["field", "type"] | None] = "type"

    @override
    def field_name_hides_types(self, field: DataModelFieldBase) -> bool:
        """Return whether the class body binds the field's name, which its annotation is evaluated after."""
        return self.field_binds_class_attribute(field)

    @override
    def unbind_fields(self, names: Collection[str | None]) -> bool:
        """Write the defaults of the fields of these names through ``default_factory``.

        ``dataclasses`` then removes their class attributes, so a resolver that looks the class up before the module,
        like Pydantic or a native deferred annotation, finds the type of that name instead of the default. A
        ``ClassVar`` or ``InitVar`` takes no default factory and stays bound.
        """
        fields = [
            field
            for field in self.fields
            if field.name in names
            and not any(_PSEUDO_FIELD_TYPE.match(data_type.type or "") for data_type in field.data_type.all_data_types)
        ]
        for field in fields:
            field.__dict__[_UNBOUND_FIELD_KEY] = True
        return bool(fields)

    @override
    def resolves_hidden_types_from_strings(self) -> bool:
        """Return whether the class needs string annotations to resolve a type that a field hides.

        ``dataclasses`` evaluates native deferred annotations while the class still binds the field's name. A class
        with slots is built anew once the name is unbound, and a string would find the slot of that name instead.
        """
        return not self._holds_slots()

    @classmethod
    @override
    def _default_construction(cls, selected: _SelectedValues) -> _DataclassConstruction:
        """Return the construction of dataclass defaults: the module builds the dataclasses a default holds."""
        return _DataclassConstruction(selected)

    @classmethod
    @override
    def prepare_required_inherited_field(
        cls,
        field: DataModelFieldBase,
        inherited_field: DataModelFieldBase,
        *,
        explicit_extras: Collection[str] = (),
    ) -> None:
        """Preserve inherited init=False until requiredness is final."""
        super().prepare_required_inherited_field(
            field,
            inherited_field,
            explicit_extras=explicit_extras,
        )
        if excluded_from_init(inherited_field) and "init" not in explicit_extras:
            field.__dict__[_REQUIRED_INHERITED_INIT_KEY] = True

    @classmethod
    @override
    def restore_required_inherited_field_state(cls, field: DataModelFieldBase) -> bool:
        """Restore a required field excluded from the inherited constructor."""
        if not (field.required and field.__dict__.pop(_REQUIRED_INHERITED_INIT_KEY, False)):
            return False
        return field.extras.pop("init", None) is False

    def __init__(
        self,
        *,
        reference: Reference,
        fields: list[DataModelFieldBase],
        decorators: list[str] | None = None,
        base_classes: list[Reference] | None = None,
        custom_base_class: str | list[str] | None = None,
        custom_template_dir: Path | None = None,
        extra_template_data: defaultdict[str, dict[str, Any]] | None = None,
        methods: list[str] | None = None,
        path: Path | None = None,
        description: str | None = None,
        default: Any = UNDEFINED,
        nullable: bool = False,
        keyword_only: bool = False,
        frozen: bool = False,
        treat_dot_as_module: bool | None = None,
        dataclass_arguments: DataclassArguments | None = None,
    ) -> None:
        """Initialize dataclass with fields sorted by field assignment requirement."""
        super().__init__(
            reference=reference,
            fields=self.order_fields_for_construction(fields),
            decorators=decorators,
            base_classes=base_classes,
            custom_base_class=custom_base_class,
            custom_template_dir=custom_template_dir,
            extra_template_data=extra_template_data,
            methods=methods,
            path=path,
            description=description,
            default=default,
            nullable=nullable,
            keyword_only=keyword_only,
            frozen=frozen,
            treat_dot_as_module=treat_dot_as_module,
            dataclass_arguments=self.resolve_dataclass_arguments(
                dataclass_arguments, frozen=frozen, keyword_only=keyword_only
            ),
        )
        self._set_deprecated_decorator()


class DataModelField(_FieldCallWriter, DataModelFieldBase):
    """Field implementation for dataclass models."""

    _FIELD_ASSIGNMENT_ROW: ClassVar[AssignmentRow] = "dataclass"
    _FREEZES_RENDER_PLAN: ClassVar[bool] = True

    _FIELD_KEYS: ClassVar[set[str]] = {
        "default_factory",
        "init",
        "repr",
        "hash",
        "compare",
        "metadata",
        "kw_only",
    }
    constraints: Optional[Constraints] = None

    @override
    def process_const(self) -> None:
        """Process const field constraint using literal type."""
        self._process_const_as_literal()

    @override
    def _call_imports(self, plan: FieldRenderPlan) -> tuple[Import, ...]:
        """Return the call's imports; a field class outside the package imports ``field`` where ``field`` writes it."""
        if _package_class(type(self)):
            return super()._call_imports(plan)
        return (IMPORT_FIELD,) if (field := self.field) and field.startswith("field(") else ()

    @property
    @override
    def field(self) -> str | None:
        """For backwards compatibility."""
        return str(self) or None

    def _get_default_factory_for_nested_model(self) -> _NestedModelFactory | None:
        """Get default_factory for nested dataclass model fields.

        Returns the factory of the nested model if the field type references a DataClass, otherwise None.
        """
        return _nested_model_factory(self, DataClass)

    def _nested_model_factory_argument(self) -> _NestedModelFactory | None:
        """Return the nested model's factory the field writes: optional, no declared factory, a factory found."""
        if self._takes_nested_model_factory() and not self.has_default_factory:
            return self._get_default_factory_for_nested_model()
        return None

    def _written_default(self) -> object:
        """Return the default the built-in renderer writes: the call that builds its dataclass as released, if any.

        ``self.default`` keeps the object a custom template reads (``_built_default``).
        """
        return self.default if (built := _built_default(self)) is None else built

    def _field_items(self, nested: _NestedModelFactory | None) -> DataclassItems:
        """Return which ``field()`` arguments the field writes (``dataclass_field_items``) with ``nested`` found."""
        default = self._written_default()
        return dataclass_field_items(
            DataclassItemInputs(
                extra_keys=tuple(key for key in self.extras if key in self._FIELD_KEYS),
                init_excluded=excluded_from_init(self),
                nested_model_factory=nested is not None,
                default=_default_state(default),
                container_default=_holds_mutable_part(default),
                strip_default_none=self.strip_default_none,
                required=requires_value(self),
                unbound=bool(self.__dict__.get(_UNBOUND_FIELD_KEY)),
            )
        )

    def _field_arguments(self, omitted: list[Omitted]) -> CallArguments:
        """Build the ``field(...)`` arguments the field writes (``_field_items``), in order, with their values.

        The item left after the others is the factory of a field that ``dataclasses`` unbinds.
        """
        nested = self._nested_model_factory_argument()
        items = self._field_items(nested)
        args = CallArguments(omitted)
        for key in items.dropped:
            args.omit(f"extra:{key}", self.extras[key], "factory-not-applicable", REQUIRED_FIELD)
        for name, item in items.written:
            match item:
                case "extra":
                    args.put(name, self.extras[name], Why(_FIELD_ARGUMENT, name), (f"extra:{name}",))
                case "nested-model-factory":
                    args.put(name, nested, NESTED_MODEL_FACTORY)
                case "kept-none-default":
                    args.put(name, None, _KEPT_NONE_DEFAULT)
                case "default":
                    args.put(name, self.default, DEFAULT_VALUE)
                case "value-factory":
                    default = self._written_default()
                    args.put(name, _ValueFactory(default), _VALUE_FACTORY_WHY[_built_row(default)])
                case _:
                    args.put(name, _ValueFactory(self.default, always_lambda=True), _UNBOUND_FACTORY)
        return args

    @override
    def _construction_written_assignment(self) -> DataclassWritten:
        """Return the ``field()`` arguments the field decides to write, without building its plan, and a forced call.

        A plan frozen at B2 writes the same arguments while the facts it read hold, as ``RenderReady`` rebuilds it.
        """
        return self._written(written_data(self._field_items(self._nested_model_factory_argument()).names()))

    @override
    def _build_render_plan(self) -> FieldRenderPlan:
        """Build the plan: ``field(...)`` with its arguments, the default alone, or nothing after the annotation."""
        args = self._field_arguments([])
        kwargs = args.kwargs()
        call: CallPlan | None = None
        default = FieldDefault(self.default, missing_sentinel=False, why=DEFAULT_VALUE)
        bare_default = False
        if not kwargs:
            if self._has_forced_field_assignment:
                call = CallPlan(None, None, (), default_keyword=False, why=FORCED_ASSIGNMENT, callee="field")
        elif len(kwargs) == 1 and kwargs[0].name == "default":
            default = FieldDefault(kwargs[0].value, missing_sentinel=False, why=BARE_DEFAULT, items=kwargs[0].items)
            bare_default = True
        else:
            call = CallPlan(None, None, kwargs, default_keyword=False, why=_FIELD_CALL, callee="field")
        return FieldRenderPlan(
            annotation_form="plain",
            call=call,
            default=default,
            has_default_factory_in_field="default_factory" in args,
            omitted=tuple(args.omitted),
            symbol_imports=() if call is None else ((IMPORT_FIELD, call.why),),
            why=PLAIN_ANNOTATION,
            bare_default=bare_default,
        )

    def _render_plan_text(self, plan: FieldRenderPlan) -> tuple[object, ...]:
        """Return what the field writes from ``plan``, to compare a frozen plan with a rebuilt one."""
        return (
            self._plan_text(plan),
            tuple(import_ for import_, _ in plan.symbol_imports),
            tuple((omitted.item, omitted.reason) for omitted in plan.omitted),
        )

    def _declared_render_items(self) -> frozenset[str]:
        """Return the items the field declares that its plan must write or omit: its ``field()`` arguments."""
        return frozenset(f"extra:{key}" for key in self.extras if key in self._FIELD_KEYS)

    @override
    def _written_assignment(self) -> DataclassWritten:
        """Return the ``field()`` arguments the field writes and whether it forces a ``field()``."""
        return self._written(written_data(written_argument_names(self._render_plan())))

    def _written(self, data: WrittenData) -> DataclassWritten:
        """Return the written assignment of the ``field()`` arguments ``data``, with what the field's call renders."""
        forced = self._has_forced_field_assignment
        return DataclassWritten(data=data, forced=forced, text=written_text(self, writes=data.any or forced))


class DataTypeManager(_DataTypeManager):
    """Type manager for dataclass models."""

    def __init__(  # noqa: PLR0917
        self,
        python_version: PythonVersion = PythonVersionMin,
        use_standard_collections: bool = False,  # noqa: FBT001, FBT002
        use_generic_container_types: bool = False,  # noqa: FBT001, FBT002
        strict_types: Sequence[StrictTypes] | None = None,
        use_non_positive_negative_number_constrained_types: bool = False,  # noqa: FBT001, FBT002
        use_decimal_for_multiple_of: bool = False,  # noqa: FBT001, FBT002
        use_union_operator: bool = False,  # noqa: FBT001, FBT002
        use_pendulum: bool = False,  # noqa: FBT001, FBT002
        use_standard_primitive_types: bool = False,  # noqa: FBT001, FBT002
        use_object_type: bool = False,  # noqa: FBT001, FBT002
        target_datetime_class: DatetimeClassType = DatetimeClassType.Datetime,
        target_date_class: DateClassType | None = None,
        treat_dot_as_module: bool | None = None,  # noqa: FBT001
        use_serialize_as_any: bool = False,  # noqa: FBT001, FBT002
    ) -> None:
        """Initialize type manager with dataclass datetime defaults."""
        super().__init__(
            python_version=python_version,
            use_standard_collections=use_standard_collections,
            use_generic_container_types=use_generic_container_types,
            strict_types=strict_types,
            use_non_positive_negative_number_constrained_types=use_non_positive_negative_number_constrained_types,
            use_decimal_for_multiple_of=use_decimal_for_multiple_of,
            use_union_operator=use_union_operator,
            use_pendulum=use_pendulum,
            use_standard_primitive_types=use_standard_primitive_types,
            use_object_type=use_object_type,
            target_datetime_class=target_datetime_class,
            target_date_class=target_date_class,
            treat_dot_as_module=treat_dot_as_module,
            use_serialize_as_any=use_serialize_as_any,
        )


_rebuild_model_with_datamodel_namespace(DataModelField)
