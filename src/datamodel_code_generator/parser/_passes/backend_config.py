"""Render preparation the backend does on its models, and the imports their hints need (rows in ``freezes.py``)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from datamodel_code_generator._container_kinds import SETS
from datamodel_code_generator._graph import reach
from datamodel_code_generator._model_keys import model_key_of
from datamodel_code_generator.model._decisions.hashability import set_items_may_keep_builtin_hash
from datamodel_code_generator.model.base import (
    DataModel,
    _class_body_fields,
    _hint_body_named_types,
    _hint_types_beyond_fields,
    _joined_alias_end,
    set_item_models_keeping_builtin_hash,
)
from datamodel_code_generator.model.enum import Enum
from datamodel_code_generator.model.type_alias import TypeAliasBase
from datamodel_code_generator.parser._graph_ids import keyed_models
from datamodel_code_generator.parser._imports_plan import ImportProducer
from datamodel_code_generator.parser._passes._import_binding import ModuleImportTarget, import_references
from datamodel_code_generator.parser._passes._shared import module_member_keys
from datamodel_code_generator.types import DataType, _is_plain_leaf, _written_alias_values

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from datamodel_code_generator._model_keys import ModelKey
    from datamodel_code_generator.imports import Imports
    from datamodel_code_generator.model.base import DataModelFieldBase
    from datamodel_code_generator.parser._graph_ids import KeyedModels
    from datamodel_code_generator.parser._passes._state import ModuleContextView, _FinalizeState
    from datamodel_code_generator.parser._passes.render_prep import RenderPrepHost
    from datamodel_code_generator.reference import Reference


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
        members: KeyedModels | None = None
        for field in (field for model in ctx.models for field in _class_body_fields(model)):
            root = field.data_type
            if _is_plain_leaf(root) and (
                (ref := root.reference) is None or not getattr(reused.get(id(ref), ref.source), "IS_ALIAS", False)
            ):
                continue
            members = members if members is not None else module_member_keys(parser, ctx.models, row="members")
            values = _hint_alias_values(field, reused, members, ctx.imports)
            if (end := _joined_alias_end(field)) is not None and any(
                held.reference and members.key_of(held.reference) not in members.models for held in end.all_data_types
            ):
                values |= {id(held.reference): end for held in root.all_data_types if held.reference}
            if values:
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


def finalize_sequence_interface(state: _FinalizeState[Any]) -> None:
    for model in state.all_models:
        model.finalize_sequence_interface()
