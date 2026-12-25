"""Send the fields a schema requires also when only their defaults set them, which Pydantic leaves out as unset."""

from __future__ import annotations

from contextlib import suppress
from copy import copy
from typing import TYPE_CHECKING, Any, Final, TypeAlias

from pydantic import BaseModel, PydanticUserError, RootModel, TypeAdapter, ValidationError
from pydantic_core import SchemaError
from typing_extensions import TypeVar

from .pydantic_adapters import AdapterCodec
from .pydantic_models import PydanticCodec

if TYPE_CHECKING:
    from typing_extensions import TypeForm

T = TypeVar("T")

Fields: TypeAlias = "tuple[tuple[str, ...], tuple[str, ...]]"
"""A model's required fields that have a default, and the fields whose values may hold such models."""
_Entry: TypeAlias = "tuple[tuple[str, ...], tuple[str, ...], list[tuple[str, object, object]]] | type[Any] | None"

_ENTRIES: Final[dict[type, _Entry]] = {}


def _entry(models: dict[type, Fields], kind: type) -> _Entry:
    """Return the container a class is, or a model's fields and those of its defaults whose types change them.

    A model keeps a default as the document writes it, so each comes with its typed value, unless its type refuses it
    or needs the model's regex engine. A user's subclass has its bases' fields, and any of its own may hold a model.
    The value of a root model counts as required: Pydantic sends it also while it is unset.
    """
    if not issubclass(kind, BaseModel):
        return next((base for base in (dict, list, tuple, set, frozenset) if issubclass(kind, base)), None)
    if (fields := models.get(kind)) is None:
        bases = [models[base] for base in kind.__mro__ if base in models]
        fields = tuple({name for names, _ in bases for name in names}), tuple(kind.model_fields)
    required, holding = fields
    typed: list[tuple[str, object, object]] = []
    for name in required:
        kept: object = (field := kind.model_fields[name]).default
        with suppress(PydanticUserError, SchemaError, ValidationError):
            value: object = TypeAdapter(field.rebuild_annotation()).validate_python(kept)
            if repr(value) != repr(kept):
                typed.append((name, kept, value))
    if issubclass(kind, RootModel):
        required += holding
    return required, holding, typed


def filled(models: dict[type, Fields], value: object) -> object:
    """Return a value whose models hold their required fields as set ones, in copies: the value itself stays as it is.

    An unset default that is still as the document writes it gets its typed value. `models` is the package's one table.
    """
    kind = type(value)
    try:
        entry = _ENTRIES[kind]
    except KeyError:
        entry = _ENTRIES[kind] = _entry(models, kind)
    if isinstance(entry, type):
        items = entry(value)
        if entry is dict:
            return {key: filled(models, item) for key, item in items.items()}
        return entry([filled(models, item) for item in items])
    if entry is None or not isinstance(value, BaseModel):
        return value
    required, holding, defaults = entry
    model = copy(value)
    held = model.__pydantic_fields_set__
    for name, default, typed in defaults:
        if name not in held and type(kept := vars(model).get(name)) is type(default) and kept == default:
            vars(model)[name] = typed
    held.update(required)
    for name in holding:
        if name in held and name in (members := vars(model)):
            members[name] = filled(models, members[name])
    if (extra := model.__pydantic_extra__) is not None and extra:
        extra.update({name: filled(models, item) for name, item in extra.items()})
    return model


class RequiredCodec(AdapterCodec[T]):
    """Serialize the fields a value sets and those its models require, as `filled` completes it."""

    __slots__ = ("codec", "models")

    def __init__(self, type_: TypeForm[T], models: dict[type, Fields]) -> None:
        """Keep the generated type's own codec and the fields of the models its values may hold."""
        super().__init__(type_)
        self.codec: PydanticCodec[object] = PydanticCodec(type_)
        self.models = models

    def encode(self, value: T) -> bytes:
        """Serialize in JSON mode with aliases, the set fields, and the required ones."""
        return self.codec.encode(filled(self.models, value))

    def dump(self, value: T) -> object:
        """Return JSON builtins through the same native serialization rules."""
        return self.codec.dump(filled(self.models, value))
