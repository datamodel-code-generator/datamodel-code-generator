"""Render preparation of type aliases: their bodies, forward references and quotes (rows in ``freezes.py``)."""

from __future__ import annotations

import dataclasses
from itertools import takewhile
from typing import TYPE_CHECKING, Any, cast

from datamodel_code_generator._container_kinds import GENERIC_CONTAINERS
from datamodel_code_generator._graph import reach, reaching, stable_toposort
from datamodel_code_generator._graph_links import type_children
from datamodel_code_generator._python_target_names import target_builtin_names
from datamodel_code_generator._reference_graph import EdgeKind, GraphSnapshot, walk_graph
from datamodel_code_generator._requirements import pydantic_target_meets, python_target_meets
from datamodel_code_generator.model._decisions.union_assembly import FLATTENED, MemberFacts, assemble_union
from datamodel_code_generator.model.base import (
    DataModel,
    _class_evaluates_root_type,
    _joined_alias_end,
    _model_key_of_model,
)
from datamodel_code_generator.model.type_alias import TypeAliasBase, TypeStatement
from datamodel_code_generator.parser._imports_plan import ImportProducer
from datamodel_code_generator.parser._passes._import_binding import shared_import_bindings
from datamodel_code_generator.parser._passes._shared import (
    _context_models,
    _forward_enum_member_literals,
    _hidden_type_names,
    _ModelPositions,
    definition_reads,
    register_runtime_expression,
    run_unused_models,
)
from datamodel_code_generator.types import (
    ANY,
    DataType,
    _copy_data_type,
    _evaluated_alias_value,
    _groups_members,
    _quoted_reference_name,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterator, Mapping, Sequence

    from datamodel_code_generator.model.base import DataModelFieldBase
    from datamodel_code_generator.parser._passes._state import ModuleContextView, _FinalizeState, _PreparedModule
    from datamodel_code_generator.parser._passes.render_prep import RenderPrepHost
    from datamodel_code_generator.parser.generation import GraphBuilder
    from datamodel_code_generator.python_literal import PythonRuntimeExpression
    from datamodel_code_generator.reference import Reference


def _is_generic_class_container(data_type: DataType) -> bool:
    return data_type in GENERIC_CONTAINERS or (data_type.is_tuple and data_type.use_standard_collections)


def _iter_alias_references(data_type: DataType, *, in_container: bool = False) -> Iterator[tuple[DataModel, bool]]:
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
    if _is_generic_class_container(data_type):
        yield data_type, wrappers
        return
    for child in data_type.data_types:
        yield from _iter_outermost_containers(child, (*wrappers, data_type))


def _only_groups_members(data_type: DataType) -> bool:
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
    starts = [model for model in models if model.DEFERS_RECURSIVE_TYPE_HINT]
    walk = walk_graph(
        GraphSnapshot.ALIAS_CYCLES, EdgeKind.CONTAINER_ITEM, starts, _model_key_of_model, _container_item_aliases
    )
    cycles = walk.graph.circular_components((EdgeKind.CONTAINER_ITEM,))
    return {id(walk.node_of[key]): index for index, scc in enumerate(cycles) for key in scc}


def _iter_cycle_containers(
    data_type: DataType, cycle: int, cycles: Mapping[int, int], forward_references: Collection[int]
) -> Iterator[tuple[DataType, tuple[DataType, ...], set[bool]]]:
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
                data_type, index, hidden_names, quotes_type_statements=quotes_type_statements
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
            forward = {id(data_type) for data_type, _ in field_forward_references(field, positions, index)}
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
    forward = {id(data_type) for data_type, _ in field_forward_references(field, positions, index)}
    if not any(True in kinds for *_, kinds in _iter_cycle_containers(field.data_type, cycle, alias_cycles, forward)):
        return
    graph_builder.replace_field_type(field, _copy_data_type(field.data_type))
    forward = {id(data_type) for data_type, _ in field_forward_references(field, positions, index)}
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
            if name := _quoted_reference_name(nested):
                graph_builder.name_reference(nested, name)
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


def update_module_type_aliases(parser: RenderPrepHost, state: _PreparedModule[Any]) -> None:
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
        graph_builder=parser.generation_store.builder(),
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


def _quoted_names(value: DataType, index: int, rank: Callable[[Reference], int]) -> Iterator[DataType]:
    """Yield the types of an alias value at ``index`` that name a later model of its module, or any one quoted."""
    for nested in value.all_data_types:
        if nested.reference and (
            (at := rank(nested.reference)) > index or (at >= 0 and _quoted_reference_name(nested))
        ):
            yield nested


def write_quoted_aliases_after_their_models(parser: RenderPrepHost, state: _FinalizeState[ModuleContextView]) -> None:
    """Write each plain alias whose value quotes a model of its module after that model, unquoted.

    msgspec takes such an alias as the value it is at runtime, a string or a type holding one, and refuses it wherever
    a caller or a converted default names the alias. An alias of a cycle, which no order defines, or of a
    model named ``Any``, which a hint reads unquoted as ``typing.Any`` and leaves out the None beside it, keeps its
    place and quotes, and so do the aliases it names. It runs after the last pass that reads the quotes for the text
    of another module (``finalize_type_alias_users``).
    """
    builder = parser.generation_store.builder()
    for ctx in state.contexts:
        written = [_evaluated_alias_value(model, value_row="whole") for model in ctx.models]
        if not any(written):
            continue
        rank = _ModelPositions(ctx.models, "aliases of later models").rank
        names = [
            {rank(nested.reference) for nested in value.all_data_types if nested.reference} - {-1} if value else set()
            for value in written
        ]
        quoted = {
            index: types
            for index, value in enumerate(written)
            if value and (types := [*_quoted_names(value, index, rank)])
        }
        if not quoted:
            continue
        reached = [set(reach(named, names.__getitem__)) for named in names]
        kept = {
            name
            for index, named in enumerate(reached)
            if index in named
            or any(nested.reference and nested.reference.short_name == ANY for nested in quoted.get(index, ()))
            for name in (index, *named)
        }
        users: dict[int, set[int]] = {index: set() for index in range(len(names))}
        for index, named in enumerate(names):
            for name in named if index not in kept else ():
                users[name].add(index)
        for index in sorted(quoted.keys() - kept):
            field = ctx.models[index].fields[0]
            builder.replace_field_type(field, own := _copy_data_type(field.data_type))
            for nested in [*_quoted_names(own, index, rank)]:
                builder.name_reference(nested, None)
        order = stable_toposort(list(users), users, key=lambda index: index)
        builder.set_module_models(ctx.models, [ctx.models[index] for index in order])


def quote_joined_alias_ends(parser: RenderPrepHost, state: _FinalizeState[ModuleContextView]) -> None:
    """Quote the later models in the end of an alias chain that a hint writes in place of the chain, in its own copy.

    The field's own type names the first alias of the chain, which ``update_type_aliases`` quotes; the end has the
    quotes of the place of the last alias (``_joined_alias_end``), so a statement before a model it names fails as the
    module runs. It runs once the None of each field, which decides the end, the place of each alias
    (``write_quoted_aliases_after_their_models``) and the names of the copied types are final. An end whose later
    names an import, a builtin or a quote each covers does not fail and is kept.
    """
    version = parser.target_python_version.version_key
    evaluates_annotations = not (
        state.config.use_deferred_annotations or python_target_meets("python.deferred_annotations", version)
    )
    use_typing_generics = not python_target_meets("python.builtin_generic_strings", version)
    builder, inlined_holders = parser.generation_store.builder(), parser.generation_store.index.inlined_holders_of
    bound = shared_import_bindings(parser.imports) | target_builtin_names(version)
    for ctx in state.contexts:
        ends = [
            (index, field, end)
            for index, model in enumerate(ctx.models)
            for field in definition_reads(model, evaluates_annotations=evaluates_annotations) or ()
            if (end := _joined_alias_end(field)) is not None
        ]
        if not ends:
            continue
        positions = _ModelPositions(ctx.models, "joined alias ends")
        for index, field, end in ends:
            own = _copy_data_type(end, register_references=False)
            later = [
                (nested, name)
                for nested in own.all_data_types
                if (name := positions.forward_name(nested, index, quotes_type_statements=True)) is not None
            ]
            if all(nested.is_quoted_text or name in bound for nested, name in later):
                continue
            for nested, name in later:
                builder.name_reference(nested, f'"{name}"')
                disable_union_operator_for_forward_ref(
                    nested, builder, inlined_holders, use_typing_generics=use_typing_generics
                )
            aliases = (named.reference for named in field.data_type.all_data_types)
            builder.record_hint_alias_values(field, {id(alias): own for alias in aliases if alias})


def quote_root_types_beside_type_aliases(parser: RenderPrepHost, state: _FinalizeState[ModuleContextView]) -> None:
    """Quote the later models that the root types of the ``RootModel`` classes beside type aliases name.

    ``update_type_aliases`` leaves them, as whether a base of such a class names its root type is final only once its
    config is (``finalize_type_alias_users``). Without one, only the annotation names the models, and Python or Pydantic
    resolves it later. A name that ``--additional-imports`` binds is bound as the class statement runs.
    """
    if parser.pydantic_v2_root_model_type is not None:
        return
    graph_builder, inlined_holders = parser.generation_store.builder(), parser.generation_store.index.inlined_holders_of
    imported = shared_import_bindings(parser.imports)
    for ctx in state.contexts:
        positions: _ModelPositions | None = None
        for index, model in enumerate(ctx.models):
            if not _class_evaluates_root_type(model):
                continue
            positions = positions or _ModelPositions(ctx.models, "type aliases", imported)
            for field in model.fields:
                quote_forward_enum_member_literals(
                    field, positions, index, graph_builder, inlined_holders, use_typing_generics=False
                )
                for data_type, name in field_forward_references(field, positions, index, quotes_type_statements=True):
                    graph_builder.name_reference(data_type, f'"{name}"')
                    disable_union_operator_for_forward_ref(data_type, graph_builder, inlined_holders)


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
                register_runtime_expression(parser)
