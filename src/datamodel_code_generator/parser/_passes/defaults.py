"""Render preparation of field defaults: converted and built default values (rows in ``freezes.py``)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, TypeAlias, cast

from datamodel_code_generator._container_kinds import ITEM_CONTAINERS, MAPPINGS
from datamodel_code_generator._graph import reach
from datamodel_code_generator._graph_links import type_children
from datamodel_code_generator._message_text import english_list, for_count
from datamodel_code_generator._reference_graph import GroupGraph
from datamodel_code_generator.enums import DefaultValueType
from datamodel_code_generator.model._decisions.assignment import requires_value
from datamodel_code_generator.model._render_plan import RENDER_READY
from datamodel_code_generator.model.base import (
    _UNTAKEN,
    DataModel,
    _built_sources,
    _BuiltModel,
    _default_named_copies,
    _default_parts,
    _default_state,
    _DefaultConstruction,
    _field_source_name,
    _model_of_reference,
    _renamed_default,
    get_effective_fields,
)
from datamodel_code_generator.model.enum import Enum, Member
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
from datamodel_code_generator.parser._passes._import_binding import ModuleImportTarget, import_references
from datamodel_code_generator.parser._passes._shared import (
    _named_data_types,
    _unwrap_type_alias,
    has_import_override,
    module_member_keys,
    normalize_default_value_constraints,
    register_runtime_expression,
    required_fields_a_default_lacks,
    resolve_default_value_descriptor,
    run_unused_models,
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

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence
    from contextlib import AbstractContextManager

    from datamodel_code_generator.model._render_plan import RenderReady
    from datamodel_code_generator.model.base import DataModelFieldBase
    from datamodel_code_generator.parser._passes._state import ModuleContextView, _FinalizeState
    from datamodel_code_generator.parser._passes.render_prep import RenderPrepHost
    from datamodel_code_generator.types import DataType, DefaultValueDescriptor

_INTEGER_CLASSES: Final = frozenset({"int", "float", "bool"})
"""The classes (``written_classes``) that take an integer physical value: an Avro ``int`` or ``long``.

A ``bool`` member reads an integer as Python and Pydantic do (Pydantic takes 0 and 1), so a logical type mapped to
boolean (``--type-mappings date=boolean``) keeps the encoded integer that main writes.
"""


_BYTES_CLASSES: Final = frozenset({"bytes"})
"""The classes that take a bytes physical value: an Avro ``bytes`` or ``fixed``."""


_DECIMAL_WARNING_EXAMPLE_LIMIT: Final = 5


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


def _nested_factories_decided() -> AbstractContextManager[None]:
    """Return the block in which the fields' nested factories answer as render preparation decided them."""
    return cast("RenderReady", RENDER_READY.get()).nested_factories_decided()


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


def decide_nested_model_default_factories(parser: RenderPrepHost, state: _FinalizeState[Any]) -> None:
    """Decide the nested models' default factories over the model lists the modules write, unused models gone."""
    leaving = run_unused_models(parser, state)
    cast("RenderReady", RENDER_READY.get()).nested_factories = parser._nested_model_default_factory_decision(
        [leaving.written(ctx.models) for ctx in state.contexts],
        parser._recursion_facts["require_update"],
    )
