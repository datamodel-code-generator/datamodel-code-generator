"""Runtime annotations that must retain structure through --input-model.

The classes after ``NestedRuntimeAnnotations`` name classes that Pydantic builds only with ``arbitrary_types_allowed``.
The classes from ``Arbitrary`` on build a core schema of their own, with a ``ref`` or none, that has no JSON Schema, and
containers of classes with no JSON Schema (#7602).
"""

from __future__ import annotations

from collections import UserDict
from collections.abc import Callable, Iterable, Mapping, Sequence  # noqa: TC003  # Pydantic resolves these annotations at runtime.
from dataclasses import dataclass
from typing import Annotated, Any, Generic, Optional, TypeVar

from pydantic import BaseModel, ConfigDict, Field, GetCoreSchemaHandler, GetJsonSchemaHandler, InstanceOf, RootModel
from pydantic.dataclasses import dataclass as pydantic_dataclass
from pydantic_core import core_schema
from typing_extensions import TypeAliasType, TypedDict

T = TypeVar("T")


class Wrapper(Generic[T]):
    """Arbitrary generic used to force x-python-type transport."""


class StructuredAnnotations(BaseModel):
    """Model containing a nested Callable and runtime symbols."""

    model_config = {"arbitrary_types_allowed": True}

    handler: Wrapper[Callable[[int, str], bool]]


class StructuredBase(BaseModel):
    """Base model whose field is transported into a generated $defs entry."""

    model_config = {"arbitrary_types_allowed": True}

    callback: Wrapper[Callable[[str], int]]


class StructuredChild(StructuredBase):
    """Child model combining inherited and array-nested runtime expressions."""

    handlers: list[Wrapper[Callable[[int], bool]]]


class RuntimeNamespace:
    """Namespace proving that a nested runtime class is not an import module."""

    class Nested:
        """Arbitrary nested runtime type."""


class NestedRuntimeAnnotations(BaseModel):
    """Model whose annotation must retain its runtime module and qualname."""

    model_config = {"arbitrary_types_allowed": True}

    value: RuntimeNamespace.Nested


class Thing:
    """A class no schema can describe."""


class Hooked:
    """A class that builds its own schema."""

    @classmethod
    def __get_pydantic_core_schema__(cls, source: Any, handler: Any) -> core_schema.CoreSchema:
        return core_schema.is_instance_schema(cls)


class Base(BaseModel):
    """A base class that allows the arbitrary types itself."""

    model_config = ConfigDict(arbitrary_types_allowed=True)


class Holder(BaseModel):
    """The issue: one field of a class that needs the config."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    thing: Thing


class Containers(BaseModel):
    """The class beside None, another type and in containers."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    name: str
    things: list[Thing]
    maybe: Optional[Thing] = None
    by_key: dict[str, Thing] = {}
    either: int | Thing = 0


class ListOnly(BaseModel):
    """Containers of the class alone: the items and values are the class (`list[Thing]`), not `dict[str, Any]`."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    things: list[Thing]
    by_key: dict[str, Thing]


class Outer(BaseModel):
    """A model that holds the model of a field of the class."""

    label: str
    holder: Holder


class OuterDataclass(BaseModel):
    """A model that holds a dataclass of a field of the class."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    inner: "DataclassHolder"


class HookedOnly(BaseModel):
    """A class with its own schema, and no config."""

    hooked: Hooked


class HookedAllowed(BaseModel):
    """A class with its own schema, and the config."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    hooked: Hooked


class InstanceOfOnly(BaseModel):
    """The instance check named in the annotation, no config."""

    thing: InstanceOf[Thing]


class UserDictHolder(BaseModel):
    """A class of the standard library that Pydantic builds an instance check of."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    nicknames: UserDict[str, int]


class Forbid(BaseModel):
    """A model with another config item."""

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")
    thing: Thing


class Custom(Base):
    """A model whose base class allows the arbitrary types."""

    thing: Thing


class SubclassOf(BaseModel):
    """A subclass of the class: Pydantic builds it without the config."""

    kind: type[Thing]


class OptionalSubclassOf(BaseModel):
    """A subclass of the class beside None."""

    kind: Optional[type[Thing]] = None


class CallableOf(BaseModel):
    """A callable that takes the class."""

    function: Callable[[Thing], int]


class CallableReturning(BaseModel):
    """A callable that returns the class."""

    function: Callable[[int], Thing]


class AnyType(BaseModel):
    """A class object of any class, with the config."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    kind: type


class RootOptional(RootModel):
    """A root of the class beside None."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    root: Optional[Thing]


class RootUnion(RootModel):
    """A root of the class beside another type."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    root: int | Thing


class HoldsRoot(BaseModel):
    """A model that holds a root of the class."""

    root_field: RootOptional


class RootThing(RootModel):
    """A root of a class no schema can describe."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    root: Thing


class RootInstanceOf(RootModel):
    """A root of an ``InstanceOf`` class, with no config."""

    root: InstanceOf[Thing]


class RootHooked(RootModel):
    """A root of a class that builds its own schema."""

    root: Hooked


class RootOfRootThing(RootModel):
    """A root of a root of a class no schema can describe."""

    root: RootThing


class HoldsRootThing(BaseModel):
    """A model that holds a root of a class no schema can describe."""

    a: RootThing
    b: int


class HoldsRootHooked(BaseModel):
    """A model that holds a root of a class that builds its own schema."""

    a: RootHooked
    b: int


class ListsRootThing(BaseModel):
    """A model that holds a list of the class and a root of it."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    things: list[Thing]
    r: RootThing


class PreservedUnion(BaseModel):
    """The class beside a type whose Python type the field keeps: the field's own type spells the union."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    value: Thing | set[int]


class OptionalPreservedUnion(BaseModel):
    """That union beside None."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    value: Optional[Thing | frozenset[int]] = None


class ListBesidePreserved(BaseModel):
    """A list of the class beside a type whose Python type the field keeps."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    value: list[Thing] | set[int]


class ConstrainedBranch(BaseModel):
    """A constrained list of the class beside another type."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    value: Annotated[list[Thing], Field(min_length=1)] | int


class PreservedUnionRoot(RootModel):
    """A root of the class beside a type whose Python type the root keeps."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    root: Thing | set[int]


class Parent(BaseModel):
    """A parent with a field of the class."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    thing: Thing


class Child(Parent):
    """A child with a field of the class beside the parent's."""

    other: Thing
    name: str


class ChildOnly(Parent):
    """A child that adds no field of the class."""

    name: str


@pydantic_dataclass(config=ConfigDict(arbitrary_types_allowed=True))
class PydanticDataclassHolder:
    """A Pydantic dataclass root."""

    name: str
    thing: Thing


@dataclass
class DataclassHolder:
    """A standard library dataclass root, which Pydantic reads the config of by ``__pydantic_config__``."""

    __pydantic_config__ = ConfigDict(arbitrary_types_allowed=True)
    name: str
    thing: Thing


class TypedDictHolder(TypedDict):
    """A TypedDict root, which Pydantic reads the config of by ``__pydantic_config__``."""

    __pydantic_config__ = ConfigDict(arbitrary_types_allowed=True)  # type: ignore[misc]
    name: str
    thing: Thing


class Arbitrary:
    """The class of the issue: an instance check with a ref."""

    @classmethod
    def __get_pydantic_core_schema__(cls, source: Any, handler: GetCoreSchemaHandler) -> core_schema.CoreSchema:
        return core_schema.is_instance_schema(cls, ref="Arbitrary")


class NoRef:
    """The same instance check without a ref."""

    @classmethod
    def __get_pydantic_core_schema__(cls, source: Any, handler: GetCoreSchemaHandler) -> core_schema.CoreSchema:
        return core_schema.is_instance_schema(cls)


def _check(value: Any) -> Any:
    return value


class PlainFn:
    """A plain validator function with a ref."""

    @classmethod
    def __get_pydantic_core_schema__(cls, source: Any, handler: GetCoreSchemaHandler) -> core_schema.CoreSchema:
        return core_schema.no_info_plain_validator_function(_check, ref="PlainFn")


class ListRef:
    """A list of instances with a ref: what Pydantic cannot write is inside the definition, which stays a class."""

    @classmethod
    def __get_pydantic_core_schema__(cls, source: Any, handler: GetCoreSchemaHandler) -> core_schema.CoreSchema:
        return core_schema.list_schema(core_schema.is_instance_schema(cls), ref="ListRef")


class SerRef:
    """A schema with a ref that Pydantic writes: it stays a definition."""

    @classmethod
    def __get_pydantic_core_schema__(cls, source: Any, handler: GetCoreSchemaHandler) -> core_schema.CoreSchema:
        return core_schema.no_info_after_validator_function(_check, core_schema.str_schema(), ref="SerRef")


class JsonHook:
    """An instance check with a ref and a JSON Schema of its own: it stays a definition."""

    @classmethod
    def __get_pydantic_core_schema__(cls, source: Any, handler: GetCoreSchemaHandler) -> core_schema.CoreSchema:
        return core_schema.is_instance_schema(cls, ref="JsonHook")

    @classmethod
    def __get_pydantic_json_schema__(cls, schema: Any, handler: GetJsonSchemaHandler) -> dict[str, Any]:
        return {"type": "string"}


class RefHolder(BaseModel):
    """The model of the issue."""

    a: Arbitrary | None = None
    b: NoRef | None = None


class Twice(BaseModel):
    """The class referenced three times, so it is a definition Pydantic refers to."""

    a1: Arbitrary
    a2: Arbitrary | None = None
    u: Arbitrary | int = 0


class RefContainers(BaseModel):
    la: list[Arbitrary]
    da: dict[str, Arbitrary]
    ola: list[Arbitrary] | None = None


class Inner(BaseModel):
    a: Arbitrary


class RefOuter(BaseModel):
    inner: Inner
    other: Arbitrary | None = None


class Others(BaseModel):
    p: PlainFn
    lr: ListRef
    lr_or_int: ListRef | int = 0
    s: SerRef
    j: JsonHook


Fn = TypeAliasType("Fn", Callable[[int], str])
ArbitraryAlias = TypeAliasType("ArbitraryAlias", NoRef)


class Aliases(BaseModel):
    """A type alias has a ref in its core schema."""

    f: Fn
    g: ArbitraryAlias | None = None


class ArbitraryRoot(RootModel[Arbitrary]):
    pass


class HoldsArbitraryRoot(BaseModel):
    r: ArbitraryRoot


@dataclass
class StdlibHolder:
    a: Arbitrary
    b: NoRef


@pydantic_dataclass
class RefPydanticDataclassHolder:
    a: Arbitrary
    b: NoRef


class RefTypedDictHolder(TypedDict):
    a: Arbitrary
    b: NoRef


class Plain:
    """A class Pydantic builds only with arbitrary_types_allowed."""


class ContainerShapes(BaseModel):
    """RefContainers of classes with no JSON Schema and no ref: each item and value takes its class."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    la: list[NoRef]
    s: set[NoRef]
    fs: frozenset[NoRef]
    sq: Sequence[NoRef]
    tv: tuple[NoRef, ...]
    tf: tuple[NoRef, int]
    mp: Mapping[str, NoRef]
    dl: dict[str, list[NoRef]]
    ll: list[list[Plain]]
    lo: list[NoRef | None]
    lu: list[NoRef | int]
    an: Annotated[list[NoRef], Field(min_length=1)]
    lan: list[Annotated[NoRef, Field(description="An item.")]]
    lc: list[Callable[[int], int]]
    lt: list[type[int]]
    olr: list[ListRef] | None = None
    it: Iterable[NoRef]


class Ping(BaseModel):
    """Refers to Pong, which refers back: the class's definition comes after the definitions that refer to it."""

    a: Arbitrary
    pong: Pong | None = None


class Pong(BaseModel):
    a: Arbitrary | None = None
    ping: Ping | None = None


class MutualRoot(BaseModel):
    """Two models that refer to each other, each holding the class with a ref."""

    pong: Pong
    ping: Ping


OuterDataclass.model_rebuild()
