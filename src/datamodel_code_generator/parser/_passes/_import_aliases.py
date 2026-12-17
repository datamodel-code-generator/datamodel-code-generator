"""How the imports of a module take aliases where a field name or another import of the module binds their names.

``alias_shadowed_imports`` gives such an import an alias: the plain ``<name>_aliased`` of the fast path for ordinary
types (``_ordinary_field_shadow_aliases``), or the aliases the lazy ``parser/_python_type_imports.py`` resolves when
the models hold structured imports (bound Python types, runtime expressions). ``_apply_structured_import_aliases``
writes the aliases into every consumer that carries the import's identity: the types, annotations and runtime
expressions of the fields, the type a TypedDict writes as ``extra_items``, a model's additional imports and its base
classes, through the generation store.
``apply_decided_import_aliases`` first decides the aliases of the imports of a module's bases, field types and
``extra_items`` that bind a name another of them binds (``_alias_colliding_imports``), then writes them with the others.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, cast

from typing_extensions import Protocol

from datamodel_code_generator.imports import Import, _aliased_as, _aliased_name, _import_key
from datamodel_code_generator.model.base import _COMPILED_PATTERN_KEY
from datamodel_code_generator.parser._imports_plan import ImportProducer
from datamodel_code_generator.parser._passes._shared import (
    GenerationStoreHost,
    iter_models_field_data_types,
    register_runtime_expression,
)
from datamodel_code_generator.python_literal import rewrite_runtime_expressions, rewrite_runtime_imports

if TYPE_CHECKING:
    from collections.abc import Mapping

    from datamodel_code_generator.imports import Imports, _ImportKey
    from datamodel_code_generator.model.base import DataModel, DataModelFieldBase
    from datamodel_code_generator.parser._passes._shared import RuntimeExpressionFlagsHost
    from datamodel_code_generator.parser._passes._state import (
        DecidedImportAliases,
        ParseConfigView,
        _ModuleState,
        _PreparedModule,
    )
    from datamodel_code_generator.parser.generation import GraphBuilder
    from datamodel_code_generator.types import DataType

_SHADOWED_IMPORTS: Final = ImportProducer("shadowed-imports")


def _aliased_import(import_: Import | None, aliased_imports: Mapping[_ImportKey, Import]) -> Import | None:
    """Return the import the module binds for the identity of ``import_``, or None when ``import_`` binds it already.

    The binding is the module's alias, or the bare import of an identity another module aliased and this module did
    not, which leaves a bare ``import_`` alone.
    """
    if (
        import_ is None
        or (aliased := aliased_imports.get(_import_key(import_))) is None
        or aliased is import_
        or (aliased.alias is None and import_.alias is None)
    ):
        return None
    return aliased


def _ordinary_field_shadow_aliases(
    models: list[DataModel],
    all_model_field_names: set[str],
) -> tuple[dict[_ImportKey, Import], bool, bool]:
    """Run the narrow fast path and report whether structured imports exist."""
    aliases: dict[_ImportKey, Import] = {}
    has_python_type = False
    has_runtime_expressions = False
    for model in models:
        for field in model.fields:
            if not has_runtime_expressions and field.runtime_expression_imports:
                has_runtime_expressions = True
            for data_type in field.data_type.all_data_types:
                if data_type.python_type:
                    has_python_type = True
                if not has_runtime_expressions and data_type.runtime_expression_imports:
                    has_runtime_expressions = True
                if (
                    data_type.import_
                    and data_type.type in all_model_field_names
                    and (key := _import_key(data_type.import_)) not in aliases
                ):
                    aliases[key] = _aliased_as(data_type.import_, _aliased_name(data_type.type))
    return aliases, has_python_type, has_runtime_expressions


def _apply_structured_import_aliases(
    builder: GraphBuilder,
    models: list[DataModel],
    aliased_imports: dict[_ImportKey, Import],
    kept_base_bindings: frozenset[tuple[_ImportKey, str]] = frozenset(),
) -> None:
    """Rewrite every identity-carrying structured consumer of selected imports, the kept base bindings aside."""
    for model in models:
        for field in model.fields:
            _alias_field_runtime_expressions(builder, field, aliased_imports)
            for data_type in field.data_type.all_data_types:
                _alias_data_type_structured_imports(builder, data_type, aliased_imports)
        if (extra_items := model.additional_properties_type) is not None:
            for data_type in extra_items.all_data_types:
                _alias_data_type_structured_imports(builder, data_type, aliased_imports)
            builder.replace_additional_properties_type(model, extra_items)
        _alias_additional_imports(model, aliased_imports)
    for model in models:
        _alias_base_class_imports(builder, model, aliased_imports, kept_base_bindings)


def _alias_field_runtime_expressions(
    builder: GraphBuilder,
    field: DataModelFieldBase,
    aliased_imports: dict[_ImportKey, Import],
) -> None:
    """Rewrite a field only when its producer registered a runtime expression."""
    imports = field.runtime_expression_imports
    if not imports or (rewritten_imports := rewrite_runtime_imports(imports, aliased_imports)) is imports:
        return
    builder.set_field_default(field, rewrite_runtime_expressions(field.default, aliased_imports))
    if _COMPILED_PATTERN_KEY in field.extras:
        pattern = rewrite_runtime_expressions(field.extras[_COMPILED_PATTERN_KEY], aliased_imports)
        builder.set_field_extra(field, _COMPILED_PATTERN_KEY, pattern)
    field._set_runtime_expression_imports(rewritten_imports)


def _alias_data_type_structured_imports(
    builder: GraphBuilder,
    data_type: DataType,
    aliased_imports: dict[_ImportKey, Import],
) -> None:
    """Apply aliases to type, annotation, and producer-registered kwargs expressions.

    A type renders by its ``alias`` first, so an alias that repeats the spelling being rewritten (the bare name a class
    type override writes, the annotation text an annotation override writes) takes the aliased spelling too; any other
    alias (a quoted forward reference, a module-qualified reference) stays.
    """
    alias = data_type.alias
    _alias_import_consumer(builder, data_type, aliased_imports)
    if python_type := data_type.python_type:
        from datamodel_code_generator._python_type_annotation import render_python_type_expr  # noqa: PLC0415
        from datamodel_code_generator._python_type_binding import alias_bound_python_type  # noqa: PLC0415

        bound_type = alias_bound_python_type(python_type, aliased_imports)
        if bound_type is not python_type:
            type_text = render_python_type_expr(bound_type.expression)
            if alias is not None and alias == render_python_type_expr(python_type.expression):
                builder.name_reference(data_type, type_text)
            builder.set_type_expressions(data_type, type_=type_text, python_type=bound_type)
    if (
        not (imports := data_type.runtime_expression_imports)
        or (rewritten_imports := rewrite_runtime_imports(imports, aliased_imports)) is imports
    ):
        return
    builder.set_type_expressions(
        data_type,
        kwargs=cast("dict[str, Any]", rewrite_runtime_expressions(data_type.kwargs, aliased_imports)),
        runtime_expression_imports=rewritten_imports,
    )


def _alias_import_consumer(
    builder: GraphBuilder, data_type: DataType, aliased_imports: Mapping[_ImportKey, Import]
) -> None:
    """Spell a type or base that imports an aliased identity by its binding, an alias that repeats its name too.

    A type renders by its ``alias`` first, so an alias that repeats the import's binding (the bare name a class type
    override or a base stand-in writes) takes the aliased binding too.
    """
    if (import_ := data_type.import_) is None or (aliased_import := _aliased_import(import_, aliased_imports)) is None:
        return
    if data_type.alias == import_.binding_name:
        builder.name_reference(data_type, aliased_import.binding_name)
    builder.set_type_expressions(data_type, type_=aliased_import.binding_name, import_=aliased_import)


def _alias_base_class_imports(
    builder: GraphBuilder,
    model: DataModel,
    aliased_imports: dict[tuple[str | None, str], Import],
    kept_base_bindings: frozenset[tuple[_ImportKey, str]] = frozenset(),
) -> None:
    """Apply aliased imports to a model's base classes, those whose identity and alias are kept aside."""
    for base_class in model.base_classes:
        if (base_import := base_class.import_) is not None and (
            _import_key(base_import),
            base_import.alias,
        ) in kept_base_bindings:
            continue
        _alias_import_consumer(builder, base_class, aliased_imports)


def _alias_additional_imports(
    model: DataModel,
    aliased_imports: dict[tuple[str | None, str], Import],
) -> None:
    """Replace every additional import with the module's canonical identity binding."""
    for index, import_ in enumerate(model._additional_imports):
        if (aliased_import := _aliased_import(import_, aliased_imports)) is not None:
            model._additional_imports[index] = aliased_import


def alias_module_shadowed_imports(host: RuntimeExpressionFlagsHost, state: _ModuleState[ParseConfigView]) -> None:
    """Alias the imports a field name of the module hides and keep the aliases for the types later passes write."""
    state.decided_import_aliases = alias_shadowed_imports(host, state.model_list, state.all_module_fields)


class DecidedImportAliasesHost(GenerationStoreHost, Protocol):
    """The output modules whose decided import aliases the render preparation writes again."""

    @property
    def _prepared_modules(self) -> list[_PreparedModule[ParseConfigView]]:
        """The output modules as ``_process_single_module`` left them, with the aliases each decided."""


def _alias_colliding_imports(prepared_modules: list[_PreparedModule[ParseConfigView]]) -> None:
    """Decide an alias for each import of a base or field type whose name another identity binds in its module.

    ``apply_decided_import_aliases`` calls it first: the bases and field types are final there, type overrides and the
    imports that replace base stand-ins included, and it writes the aliases with the module's other decisions.
    """
    bare_keys = {
        key for prepared in prepared_modules if (decided := prepared.decided_import_aliases) for key in decided[2]
    }
    for prepared in prepared_modules:
        decided, kept, made = prepared.decided_import_aliases or ({}, frozenset(), frozenset())
        if aliases := _colliding_import_aliases(prepared.model_list, decided, bare_keys):
            prepared.decided_import_aliases = {**decided, **aliases}, kept, made | aliases.keys()


def _colliding_import_aliases(
    models: list[DataModel], decided: Mapping[_ImportKey, Import], bare_keys: set[_ImportKey]
) -> dict[_ImportKey, Import]:
    """Return the aliases of the identities that bind a name another identity of the models' bases and types binds.

    Of the identities that bind one name (two configured bases named ``Base``, two type overrides of one class name),
    the base class of the backend, which its templates write by name, keeps it, else the first in class order; each
    other takes the first free ``<name>_aliased`` of the structured path's numbering. The imports a group of the
    backend's ``ONE_CLASS_IMPORTS`` joins count as one class, which ``resolve_module_import_conflicts`` imports once.
    """
    one_class = {
        _import_key(member): _import_key(group[0])
        for model in models
        for group in model.ONE_CLASS_IMPORTS
        for member in group
    }
    classes: dict[str, dict[_ImportKey, dict[_ImportKey, Import]]] = {}
    for model in models:
        extra_items = model.additional_properties_type
        for import_ in (
            *(base_class.import_ for base_class in model.base_classes),
            *(data_type.import_ for _, _, data_type in iter_models_field_data_types((model,))),
            *(data_type.import_ for data_type in (() if extra_items is None else extra_items.all_data_types)),
        ):
            if import_ is not None:
                binding = _module_binding(import_, decided, bare_keys)
                key = _import_key(import_)
                classes.setdefault(binding, {}).setdefault(one_class.get(key, key), {}).setdefault(key, import_)
    if all(len(by_class) == 1 for by_class in classes.values()):
        return {}
    defaults = {_import_key(Import.from_full_path(model.BASE_CLASS)) for model in models if model.BASE_CLASS}
    defaults = {one_class.get(key, key) for key in defaults}
    used = {*classes, *(model.class_name for model in models)}
    used.update(field.name for model in models for field in model.fields if field.name)
    aliases: dict[_ImportKey, Import] = {}
    for by_class in classes.values():
        for class_key, members in sorted(by_class.items(), key=lambda item: item[0] not in defaults)[1:]:
            used.add(name := _aliased_name(class_key[1], used.__contains__, "padded"))
            aliases.update((key, _aliased_as(import_, name)) for key, import_ in members.items())
    return aliases


def _module_binding(import_: Import, decided: Mapping[_ImportKey, Import], bare_keys: set[_ImportKey]) -> str:
    """Return the name a consumer of ``import_`` binds once ``apply_decided_import_aliases`` writes the decision.

    That is the module's alias of the identity, the bare name of an identity only another module aliased, or else the
    name the consumer binds now.
    """
    if (aliased := decided.get(key := _import_key(import_))) is not None:
        return aliased.binding_name
    return import_.import_ if key in bare_keys else import_.binding_name


def apply_decided_import_aliases(host: DecidedImportAliasesHost, _: object) -> None:
    """Write each module's binding of an aliased identity into the types passes after the decisions wrote, once final.

    It first decides the aliases of imports that bind one name in a module (``_alias_colliding_imports``), as only here
    are the bases and field types final.
    Every consumer in a module spells that module's decision, whichever module its node came from: its own alias, or,
    for an identity whose alias another module's decision made and its own did not, the bare import (a root another
    module aliased that ``--collapse-root-models`` copies in). A consumer the decision already reached keeps its
    spelling: ``_aliased_import`` returns None for the module's own aliased import and for a bare import the module
    binds bare, and an alias that no longer repeats the spelling being rewritten stays.
    """
    prepared_modules = host._prepared_modules
    _alias_colliding_imports(prepared_modules)
    if not (
        decisions := [
            decided for prepared in prepared_modules if (decided := prepared.decided_import_aliases) is not None
        ]
    ):
        return
    bare_imports = {
        key: Import(from_=key[0], import_=key[1], reference_path=aliased_imports[key].reference_path)
        for aliased_imports, _, made in decisions
        for key in made
    }
    builder = host.generation_store.builder()
    for prepared in prepared_modules:
        aliased_imports, kept_base_bindings, _ = prepared.decided_import_aliases or ({}, frozenset(), frozenset())
        _apply_structured_import_aliases(
            builder, prepared.model_list, {**bare_imports, **aliased_imports}, kept_base_bindings
        )


def alias_shadowed_imports(
    host: RuntimeExpressionFlagsHost,
    models: list[DataModel],
    all_model_field_names: set[str],
    *,
    module_imports: Imports | None = None,
) -> DecidedImportAliases | None:
    """Alias the imports whose names a field name of the models hides; return the aliases written, if any."""
    ordinary_aliases, has_python_type, has_runtime_expressions = _ordinary_field_shadow_aliases(
        models,
        all_model_field_names,
    )
    if not (has_python_type or has_runtime_expressions):
        if not ordinary_aliases:
            return None
        _apply_structured_import_aliases(host._graph_builder, models, ordinary_aliases)
        return ordinary_aliases, frozenset(), frozenset(ordinary_aliases)
    host._has_bound_python_types = host._has_bound_python_types or has_python_type
    if has_runtime_expressions:
        register_runtime_expression(host)
    # Keep structured import machinery lazy: ordinary schemas must not
    # pay its import, allocation, or module-scan cost.
    from datamodel_code_generator.parser._python_type_imports import (  # noqa: PLC0415
        resolve_structured_import_aliases,
    )

    data_types = (data_type for _, _, data_type in iter_models_field_data_types(models))
    aliases = resolve_structured_import_aliases(
        data_types,
        models,
        all_model_field_names,
        (host.imports,) if module_imports is None else (host.imports, module_imports),
    )
    if not aliases.imports:
        return None
    _apply_structured_import_aliases(host._graph_builder, models, aliases.imports, aliases.kept_base_bindings)
    if module_imports is not None:
        for aliased_import in aliases.imports.values():
            host._import_ledger.apply_alias(module_imports, aliased_import, _SHADOWED_IMPORTS)
    return aliases.imports, aliases.kept_base_bindings, frozenset(aliases.imports.keys() - aliases.established)
