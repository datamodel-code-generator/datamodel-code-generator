"""The one walk that reads a default along its field's type: ``read_default``.

A default is a JSON value; the runtime of the output reads it by the field's type: a reference to a model (an enum,
a root model or type alias read by its type, an object model read key by key), the items of an array (by position in
a tuple with a type per position), the values of a mapping, the members of a union and the leaves. The walk is the
same for every backend; what differs is how the runtime reads each step, a ``_DefaultReading`` (``model/base.py``):
``PydanticValidation`` gives the values Pydantic validates as Python input where a strict type refuses the JSON value,
and a backend that builds the models a default holds declares its own (``DataModel._default_construction``), given
the values the selected ``--deserialize-default-values`` give (``SelectedValues``); ``RuntimeConstruction`` gives the
models the runtime builds of a default it validates or converts when a call leaves the field out.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Final, Literal, runtime_checkable

from typing_extensions import Protocol, final, override

from datamodel_code_generator._container_kinds import ARRAYS, MAPPINGS
from datamodel_code_generator._copy_on_change import unchanged
from datamodel_code_generator._records import record
from datamodel_code_generator.enums import DefaultValueType
from datamodel_code_generator.imports import IMPORT_DATETIME_MODULE
from datamodel_code_generator.model.base import (
    _UNTAKEN,
    _BuiltModel,
    _DefaultReading,
    _model_of_reference,
    _SelectedValues,
    _untaken_item,
)
from datamodel_code_generator.model.enum import Enum
from datamodel_code_generator.parser._passes._shared import has_import_override
from datamodel_code_generator.python_literal import _rfc3339_expression, _text_constructor_expression
from datamodel_code_generator.types import DefaultValueRecipe, _sole_member

if TYPE_CHECKING:
    from collections.abc import Sequence

    from datamodel_code_generator.imports import Import
    from datamodel_code_generator.model.base import (
        DataModel,
        DataModelFieldBase,
        _ArrayValue,
        _DefaultConstruction,
        _DefaultWalker,
        _RuntimeBuild,
    )
    from datamodel_code_generator.types import DataType, DataTypeManager


_ARRAY_VALUES: Final = (list, tuple, set, frozenset)
"""The values a default of an array type holds: a JSON array, or a set ``--use-unique-items-as-set`` wrote."""


@final
@record(eq=False)
class DefaultWalk:
    """The traversal of a default along a type; each step the backend reads its own way goes to ``reading``.

    ``holder`` is the model whose config reads a value: the model of the field, the model whose field holds a key,
    the holder of a type alias. A value that is None, or of a kind no JSON value has (an enum member, a runtime
    expression an earlier step wrote), is kept. Each model a reference names is followed once per value
    (``_visiting``), so a type alias that names itself ends. A container is copied only where an item changes, and a
    value an item does not take (``_UNTAKEN``) is not taken.
    """

    reading: _DefaultReading
    _visiting: set[tuple[int, int]]

    def read(self, node: DataType, value: object, holder: DataModel) -> object:
        """Return what the backend reads of ``value`` along ``node``; None and non-JSON kinds come back unchanged."""
        if value is None or not isinstance(value, (*_ARRAY_VALUES, dict, str, int, float)):
            return value
        if (reference := node.reference) is not None:
            return self._model_value(node, _model_of_reference(reference), value, holder)
        if node in ARRAYS and isinstance(value, _ARRAY_VALUES):
            return self._array_value(node, value, holder)
        if node in MAPPINGS and isinstance(value, dict):
            items = {key: self.reading.member_value(self, node.data_types, item, holder) for key, item in value.items()}
            return copied_mapping(value, items)
        if node in ARRAYS or node in MAPPINGS:
            return self.reading.other_kind_value(self, node, value, holder)
        return self.members_or_leaf(node, value, holder)

    def members_or_leaf(self, node: DataType, value: object, holder: DataModel) -> object:
        """Return ``value`` as the members of ``node`` read it, or as ``node`` reads it where it has none."""
        if node.data_types:
            return self.reading.member_value(self, node.data_types, value, holder)
        return self.reading.leaf_value(node, value, holder)

    def _array_value(self, node: DataType, value: _ArrayValue, holder: DataModel) -> object:
        if node.is_tuple and node.tuple_item_count is None:
            return self.reading.places_value(self, node.data_types, value, holder)
        items = [self.reading.member_value(self, node.data_types, item, holder) for item in value]
        return self.reading.copied_items(node, value, items)

    def _model_value(self, node: DataType, target: DataModel | None, value: object, holder: DataModel) -> object:
        key = (id(target), id(value))
        if target is None or key in self._visiting:
            return value
        if target.form == "enum":
            return self.reading.enum_value(node, target, value)
        self._visiting.add(key)
        try:
            if target.form != "object":
                inner = holder if target.form == "alias" else target
                return self.read(target.fields[0].data_type, value, inner) if target.fields else value
            return self.reading.object_value(self, node, target, value)
        finally:
            self._visiting.discard(key)


def read_default(holder: DataModel, data_type: DataType, value: object, reading: _DefaultReading) -> object:
    """Return a default of ``data_type`` in the model ``holder`` as ``reading`` reads it, or ``_UNTAKEN``."""
    return DefaultWalk(reading, set()).read(data_type, value, holder)


def copied_items(value: _ArrayValue, items: list[object]) -> object:
    """Return ``value``, or a container of its type with ``items`` where one of them is another object."""
    return value if unchanged(items, value) else type(value)(items)


def copied_mapping(value: dict[object, object], items: dict[object, object]) -> object:
    """Return ``value``, ``_UNTAKEN`` where an item is, or ``items`` where one of its values is another object."""
    if _untaken_item(items.values()):
        return _UNTAKEN
    return value if unchanged(items.values(), value.values()) else items


@final
@record(eq=False)
class PydanticValidation(_DefaultReading):
    """How Pydantic validates a default as Python input (``validate_default``), where a strict type refuses JSON values.

    A strict type refuses the JSON value it reads from a JSON document: text for bytes, a date, a time or a datetime,
    a number for a ``Decimal`` (#7380). Each such value takes the Python value of its recipe (``deserialized_value``);
    Pydantic still validates the default and judges it. A type is strict as written: its import (``StrictBytes``),
    ``Annotated[<type>, Strict()]`` or ``strict=True`` among its arguments. An enum keeps the value, an object model
    reads each key under the field that reads it whatever the config (``_certain_input_names``) and keeps the others,
    which Pydantic may not read at all, a union reads it by its one member beside ``None`` (``_sole_member``; which
    member of a larger union takes a value is Pydantic's choice), and so do the items of an array and the values of a
    mapping. Bytes are read from text only where the config of the model that holds them reads JSON bytes as UTF-8 text
    (``_ReadsJsonBytes``). A value the recipe gives nothing for, or one under a type whose imports an override
    redirects, is kept.
    """

    manager: DataTypeManager
    import_overrides: dict[str, str] | None
    alias_generator: bool

    @override
    def enum_value(self, node: DataType, target: DataModel, value: object) -> object:
        """Return the value: Pydantic reads it as the enum."""
        return value

    @override
    def object_value(self, walk: _DefaultWalker, node: DataType, target: DataModel, value: object) -> object:
        """Return an object with each key a field of ``target`` reads read by that field's type."""
        if not isinstance(value, dict):
            return value
        fields = {
            name: field
            for field in target.effective_fields
            for name in _certain_input_names(field, alias_generator=self.alias_generator)
        }
        return copied_mapping(
            value,
            {
                key: walk.read(fields[key].data_type, item, target) if key in fields else item
                for key, item in value.items()
            },
        )

    @override
    def member_value(
        self, walk: _DefaultWalker, members: Sequence[DataType], value: object, holder: DataModel
    ) -> object:
        """Return the value as the one member beside ``None`` reads it, the value itself for another number."""
        return value if (member := _sole_member(members)) is None else walk.read(member, value, holder)

    @override
    def places_value(
        self, walk: _DefaultWalker, places: Sequence[DataType], value: _ArrayValue, holder: DataModel
    ) -> object:
        """Return the items read by the types of their positions, an item past the last position kept."""
        items = [walk.read(place, item, holder) for place, item in zip(places, value, strict=False)]
        return copied_items(value, [*items, *list(value)[len(items) :]])

    @override
    def copied_items(self, node: DataType, value: _ArrayValue, items: list[object]) -> object:
        """Return the array as ``value``'s own kind of container."""
        return copied_items(value, items)

    @override
    def other_kind_value(self, walk: _DefaultWalker, node: DataType, value: object, holder: DataModel) -> object:
        """Return the value as the members of the container type read it."""
        return walk.members_or_leaf(node, value, holder)

    @override
    def leaf_value(self, node: DataType, value: object, holder: DataModel) -> object:
        """Return the Python value of a strict type's recipe, the value itself where it has none."""
        if (
            not (node.strict or (node.kwargs or {}).get("strict") is True)
            or (strict_recipe := _strict_recipe(self.manager, node)) is None
            or (
                strict_recipe[0] is DefaultValueRecipe.Bytes
                and not (isinstance(holder, _ReadsJsonBytes) and holder.reads_json_bytes_as_text())
            )
            or has_import_override(self.import_overrides, *filter(None, (node.import_, strict_recipe[1])))
        ):
            return value
        return value if (converted := deserialized_value(*strict_recipe, value)) is None else converted


@final
@record(eq=False)
class RuntimeConstruction(_DefaultReading):
    """What the runtime builds of a default when a call leaves its field out (``DataModelFieldBase._runtime_build``).

    Pydantic builds it where it validates the default (``validate_default``), msgspec where a factory converts it
    (``convert``). An object for an object model is the build of that model (``_BuiltModel``) with the fields its keys
    set, each key read by the field that reads it: by the names Pydantic reads in every config the generator writes
    (``_certain_input_names``) or by the names a Struct encodes (``name=``, else the name). An object with a key no
    field certainly reads, a union with more than one member beside None (``_sole_member``) and every leaf keep the
    value, so the reading builds no more than the runtime does and a cycle of builds it shows never ends.
    """

    names: Literal["validation-input", "encoded"]
    alias_generator: bool

    def _field_names(self, field: DataModelFieldBase) -> tuple[str, ...]:
        """Return the names the runtime certainly reads ``field`` by."""
        if self.names == "validation-input":
            return _certain_input_names(field, alias_generator=self.alias_generator)
        return () if (name := field.alias if field.alias is not None else field.name) is None else (name,)

    @override
    def enum_value(self, node: DataType, target: DataModel, value: object) -> object:
        """Return the value: an enum builds no model."""
        return value

    @override
    def object_value(self, walk: _DefaultWalker, node: DataType, target: DataModel, value: object) -> object:
        """Return the build of ``target`` from the object, the object itself where a key may set no field."""
        if not isinstance(value, dict):
            return value
        fields = {name: field for field in target.effective_fields for name in self._field_names(field)}
        if any(key not in fields for key in value):
            return value
        arguments = tuple((fields[key], walk.read(fields[key].data_type, item, target)) for key, item in value.items())
        return _BuiltModel(node, target, arguments, "runtime")

    @override
    def member_value(
        self, walk: _DefaultWalker, members: Sequence[DataType], value: object, holder: DataModel
    ) -> object:
        """Return the value as the one member beside ``None`` reads it, the value itself for another number."""
        return value if (member := _sole_member(members)) is None else walk.read(member, value, holder)

    @override
    def places_value(
        self, walk: _DefaultWalker, places: Sequence[DataType], value: _ArrayValue, holder: DataModel
    ) -> object:
        """Return the items read by the types of their positions, an item past the last position kept."""
        items = [walk.read(place, item, holder) for place, item in zip(places, value, strict=False)]
        return copied_items(value, [*items, *list(value)[len(items) :]])

    @override
    def copied_items(self, node: DataType, value: _ArrayValue, items: list[object]) -> object:
        """Return the array as ``value``'s own kind of container."""
        return copied_items(value, items)

    @override
    def other_kind_value(self, walk: _DefaultWalker, node: DataType, value: object, holder: DataModel) -> object:
        """Return the value as the members of the container type read it."""
        return walk.members_or_leaf(node, value, holder)

    @override
    def leaf_value(self, node: DataType, value: object, holder: DataModel) -> object:
        """Return the value: a leaf builds no model."""
        return value


class RuntimeBuildHost(Protocol):
    """A field as ``build_default_values`` asks it what the runtime builds of its default."""

    def _runtime_build(self) -> _RuntimeBuild | None:
        """Return how the runtime builds the models of the default when a call leaves the field out, None for none."""


def runtime_build_of(field: RuntimeBuildHost) -> _RuntimeBuild | None:
    """Return how the runtime builds the models of a field's default when a call leaves the field out, None for none."""
    return field._runtime_build()


def deserialized_value(recipe: DefaultValueRecipe, constructor_import: Import | None, value: object) -> object | None:
    """Return the Python value the JSON value ``value`` gives under ``recipe``, None for no value.

    A ``Decimal`` is built from the text of a number or of a string (``Decimal('1.5')``); bytes are the UTF-8 bytes of a
    string, as Pydantic reads JSON bytes (``val_json_bytes='utf8'``, its default); a date, time or datetime is the
    object an RFC 3339 string gives, built at run time from its ISO text (``_rfc3339_expression``). A bool, and a
    value of another JSON type, has none.
    """
    if isinstance(value, bool):
        return None
    match recipe:
        case DefaultValueRecipe.Decimal:
            if not isinstance(value, int | float | str) or constructor_import is None:
                return None
            try:
                text = str(Decimal(str(value)))
            except (InvalidOperation, ValueError):
                return None
            return _text_constructor_expression(constructor_import, text)
        case DefaultValueRecipe.Bytes:
            return value.encode() if isinstance(value, str) else None
    return _rfc3339_expression(_TEMPORAL_KINDS[recipe], value) if isinstance(value, str) else None


@runtime_checkable
class _ReadsJsonBytes(Protocol):
    """A model whose config tells how validating it reads bytes from JSON text: the Pydantic v2 models."""

    def reads_json_bytes_as_text(self) -> bool:
        """Return whether validating the model reads bytes from JSON text as the text's UTF-8 bytes."""


def _strict_recipe(manager: DataTypeManager, node: DataType) -> tuple[DefaultValueRecipe, Import | None] | None:
    """Return the recipe of a strict scalar type and the import its value names, None for a type that has none.

    ``Decimal`` keeps the recipe and constructor of its ``--deserialize-default-values`` descriptor; bytes, date, time
    and datetime take theirs from ``DataTypeManager.STRICT_DEFAULT_VALUE_RECIPES`` (bytes are a literal and name none).
    """
    if (descriptor := manager.get_default_value_descriptor(node)) is not None:
        return descriptor.recipe, descriptor.constructor_import
    if (recipe := manager.get_strict_default_value_recipe(node)) is None:
        return None
    return recipe, None if recipe is DefaultValueRecipe.Bytes else IMPORT_DATETIME_MODULE


_TEMPORAL_KINDS: Final = {
    DefaultValueRecipe.Date: "date",
    DefaultValueRecipe.Time: "time",
    DefaultValueRecipe.DateTime: "datetime",
}
"""The ``datetime`` module class each temporal recipe builds."""


def _certain_input_names(field: DataModelFieldBase, *, alias_generator: bool) -> tuple[str, ...]:
    """Return the names Pydantic reads the field from in every config the generator writes, as the field is written.

    Its validation aliases, else its alias unless it is only the serialization alias, else its name where no alias
    generator gives it another. A config the generator does not write (a configured base class it cannot read,
    ``validate_by_alias=False`` given as template data) may read others; ``parser/_schema_validators.field_input_names``
    lists every name Pydantic may read instead.
    """
    if field.validation_aliases:
        return tuple(field.validation_aliases)
    if field.alias is not None and not field.use_serialization_alias:
        return (field.alias,)
    return () if alias_generator or field.name is None else (field.name,)


class DefaultConstructionHost(Protocol):
    """A model as ``build_default_values`` asks it how its runtime builds the models its defaults hold."""

    def default_construction(self, selected: _SelectedValues) -> _DefaultConstruction | None:
        """Return how the runtime builds the models the defaults of the model's fields hold, None for none."""


@final
@record(eq=False)
class SelectedValues(_SelectedValues):
    """The values the selected ``--deserialize-default-values`` give the leaves and enum values of a default.

    A leaf of a type whose descriptor's value is selected takes the Python value of its recipe (``deserialized_value``,
    ``Decimal('1.5')``) unless an import override redirects the type; an enum value names its member where ``enum`` is
    selected (``Enum.find_member``).
    """

    manager: DataTypeManager
    import_overrides: dict[str, str] | None
    deserializers: frozenset[DefaultValueType]

    @override
    def leaf_value(self, node: DataType, value: object) -> object | None:
        """Return the Python value of the recipe of the node's selected descriptor, None for none."""
        if (
            (descriptor := self.manager.get_default_value_descriptor(node)) is None
            or descriptor.option_kind not in self.deserializers
            or has_import_override(self.import_overrides, *filter(None, (node.import_, descriptor.constructor_import)))
        ):
            return None
        return deserialized_value(descriptor.recipe, descriptor.constructor_import, value)

    @override
    def enum_member(self, target: DataModel, value: object) -> DataModelFieldBase | None:
        """Return the field of the member of the enum that the value names where ``enum`` is selected."""
        if (
            DefaultValueType.Enum not in self.deserializers
            or not isinstance(target, Enum)
            or (member := target.find_member(value)) is None
        ):
            return None
        return member.field
