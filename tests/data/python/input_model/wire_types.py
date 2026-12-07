"""Python types whose validation schema uses wire property names.

The classes from ``BY_NAME`` on hold fields JSON Schema cannot type, written under a property name other than their
validation alias (#7706).
"""

from __future__ import annotations

import dataclasses
import typing
from collections.abc import Callable
from typing import Annotated, Any

from pydantic import AliasChoices, AliasPath, BaseModel, ConfigDict, Field, computed_field
from pydantic import dataclasses as pydantic_dataclasses
from pydantic.alias_generators import to_camel
from pydantic.json_schema import SkipJsonSchema
from typing_extensions import TypedDict

Callback = Callable[[int], int]


class Plain(BaseModel):
    """Plain validation property naming fixture."""

    first: int
    values: frozenset[int]
    callback: Callback
    last: str


class Aliased(BaseModel):
    """Aliased validation property naming fixture."""

    first: int
    values: frozenset[int] = Field(alias="wire_values")
    callback: Callback = Field(alias="wire_callback")
    last: str


class Validation(BaseModel):
    """Validation validation property naming fixture."""

    first: int
    values: frozenset[int] = Field(alias="ignored_values", validation_alias="wire_values")
    callback: Callback = Field(alias="ignored_callback", validation_alias="wire_callback")
    last: str


class Choices(BaseModel):
    """Choices validation property naming fixture."""

    first: int
    values: frozenset[int] = Field(validation_alias=AliasChoices(AliasPath("data", "values"), "wire_values", "other"))
    callback: Callback = Field(validation_alias=AliasChoices("wire_callback", "other_callback"))
    last: str


class Paths(BaseModel):
    """Paths validation property naming fixture."""

    first: int
    values: frozenset[int] = Field(validation_alias=AliasPath("data", "values"))
    callback: Callback = Field(validation_alias=AliasPath("callback"))
    last: str


class Serialization(BaseModel):
    """Serialization validation property naming fixture."""

    first: int
    values: frozenset[int] = Field(serialization_alias="wire_values")
    callback: Callback = Field(serialization_alias="wire_callback")
    last: str


class Swapped(BaseModel):
    """Swapped validation property naming fixture."""

    first: int
    values: frozenset[int] = Field(alias="callback")
    callback: Callback = Field(alias="values")
    last: str


NestedCallback = typing.Callable[[int], int]


class NestedItem(BaseModel):
    """Nested wire types also supported by Python 3.10 introspection."""

    first: int
    values: int = Field(alias="wire_values")
    callback: NestedCallback = Field(alias="wire_callback")
    last: str


class Nested(BaseModel):
    """Nested validation property naming fixture."""

    item: NestedItem


def hide_optional_property(schema: dict[str, Any]) -> None:
    """Omit an internal defaulted field from the published schema."""
    schema["properties"].pop("hidden")


class Hidden(Plain):
    """Hidden validation property naming fixture."""

    model_config = ConfigDict(json_schema_extra=hide_optional_property)
    hidden: frozenset[int] = frozenset()


BY_NAME = ConfigDict(validate_by_alias=False, validate_by_name=True, arbitrary_types_allowed=True)


class SchemalessClass:
    """A class Pydantic builds only with arbitrary_types_allowed."""


class ByName(BaseModel):
    """The model of the issue: read by name, so the property is the field name, not the alias."""

    model_config = BY_NAME
    cb: Callable[[int], str] = Field(alias="cbAlias")
    plain_cb: Callable[[int], str]


class AliasGenerator(BaseModel):
    model_config = ConfigDict(validate_by_alias=False, validate_by_name=True, alias_generator=to_camel)
    my_cb: Callable[[int], str]
    my_name: str


class Containers(BaseModel):
    model_config = BY_NAME
    ocb: Callable[[int], str] | None = Field(None, alias="ocbAlias")
    lcb: list[Callable[[int], str]] = Field(alias="lcbAlias")
    dcb: dict[str, Callable[[int], str]] = Field(alias="dcbAlias")
    ucb: Callable[[int], str] | int = Field(alias="ucbAlias")


class ArbitraryClass(BaseModel):
    model_config = BY_NAME
    p: SchemalessClass = Field(alias="pAlias")
    op: SchemalessClass | None = Field(None, alias="opAlias")


class SetBesideCallable(BaseModel):
    """An aliased set keeps the type its schema writes: only a field no value of whose output validates moves."""

    model_config = BY_NAME
    tags: set[str] = Field(alias="tagList")
    cb: Callable[[int], str] = Field(alias="cbAlias")


class ByNameInner(BaseModel):
    model_config = BY_NAME
    cb: Callable[[int], str] = Field(alias="cbAlias")


class NestedConfig(BaseModel):
    """A model read by alias that holds one read by name: each class's property is its own."""

    inner: ByNameInner
    cb: Callable[[int], str] = Field(alias="cbAlias")


class ByNameParent(BaseModel):
    model_config = BY_NAME
    cb: Callable[[int], str] = Field(alias="cbAlias")
    note: str = Field(alias="noteText")


class Inherited(ByNameParent):
    extra: int


class InheritedOverride(ByNameParent):
    cb: Callable[[str], str] = Field(alias="cbAlias")


class SerializationSchema(BaseModel):
    """Written in serialization mode: the property is the serialization alias, beside a computed field."""

    model_config = ConfigDict(json_schema_mode_override="serialization", arbitrary_types_allowed=True)
    cb: Callable[[int], str] = Field(validation_alias="cbIn", serialization_alias="cbOut")

    @computed_field
    @property
    def total(self) -> int:
        return 1


class AliasChoicesByName(BaseModel):
    model_config = BY_NAME
    cb: Callable[[int], str] = Field(validation_alias=AliasChoices("cbAlias", "cbOther"))


class AliasNamesOtherField(BaseModel):
    """Read by name, a field's alias is another field's name: each property is its own field's."""

    model_config = BY_NAME
    a: Callable[[int], str] = Field(alias="b")
    b: int


class DuplicateProperty(BaseModel):
    """Read by alias, two fields write one property: the last one's schema is kept."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    a: Callable[[int], str] = Field(alias="b")
    b: int


class OmittedField(BaseModel):
    """A field Pydantic omits from the schema writes no property."""

    model_config = BY_NAME
    hidden: SkipJsonSchema[Callable[[int], str] | None] = Field(None, alias="hiddenAlias")
    cb: Callable[[int], str] = Field(alias="cbAlias")


@pydantic_dataclasses.dataclass(config=BY_NAME)
class ByNameDataclass:
    cb: Callable[[int], str] = Field(alias="cbAlias")


class HoldsByNameDataclass(BaseModel):
    pd: ByNameDataclass


@dataclasses.dataclass
class AnnotatedAliasDataclass:
    cb: Annotated[Callable[[int], str], Field(alias="cbAlias")]


class AnnotatedAliasTypedDict(TypedDict):
    cb: Annotated[Callable[[int], str], Field(alias="cbAlias")]


class StdlibDataclassTypedDict(BaseModel):
    """A stdlib dataclass and a TypedDict whose fields Pydantic writes under their alias."""

    sd: AnnotatedAliasDataclass
    td: AnnotatedAliasTypedDict


class NoAlias(BaseModel):
    model_config = BY_NAME
    cb: Callable[[int], str]
    tags: set[str]


class ByNameSerialization(BaseModel):
    """A class read by name held by one written in serialization mode, and the same class at the root."""

    model_config = ConfigDict(json_schema_mode_override="serialization")
    inner: ByNameInner


class BothModes(BaseModel):
    model_config = BY_NAME
    inner: ByNameInner
    ser: ByNameSerialization
