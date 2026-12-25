"""Keep schema-required defaulted Pydantic BaseModel fields when serializing JSON with `exclude_unset=True`."""

from __future__ import annotations

from dataclasses import is_dataclass, replace
from typing import TYPE_CHECKING

from pydantic import BaseModel, RootModel

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from pydantic import TypeAdapter


def required_defaults_json(
    required: Mapping[type[object], tuple[str, ...]],
    *,
    base: Callable[[TypeAdapter[object], object], bytes] | None = None,
) -> Callable[[TypeAdapter[object], object], bytes]:
    """Return a JSON serializer that keeps schema-required defaulted fields while omitting optional unset fields."""

    def dump(adapter: TypeAdapter[object], value: object) -> bytes:
        marked = _with_required_defaults(value, required)
        if base is not None:
            return base(adapter, marked)
        return adapter.dump_json(marked, by_alias=True, exclude_unset=True)

    return dump


def _required_names(cls: type[object], required: Mapping[type[object], tuple[str, ...]]) -> set[str]:
    names: set[str] = set()
    for base in cls.__mro__:
        if (fields := required.get(base)) is not None:
            names.update(fields)
    return names


def _mark_model(value: BaseModel, required: Mapping[type[object], tuple[str, ...]]) -> BaseModel:
    required_names = _required_names(type(value), required)
    missing = required_names - value.model_fields_set
    updates = {
        name: updated
        for name in type(value).model_fields
        if (name in value.model_fields_set or name in required_names)
        and (updated := _with_required_defaults(getattr(value, name), required)) is not getattr(value, name)
    }
    extras = value.__pydantic_extra__
    new_extras = {key: _with_required_defaults(item, required) for key, item in extras.items()} if extras else None
    extras_changed = (
        new_extras is not None and extras is not None and any(new_extras[key] is not extras[key] for key in extras)
    )
    if not updates and not missing and not extras_changed:
        return value
    clone = value.model_copy(update=updates) if updates else value.model_copy()
    if extras_changed and new_extras is not None and clone.__pydantic_extra__ is not None:
        clone.__pydantic_extra__.update(new_extras)
    if missing:
        clone.__pydantic_fields_set__.update(missing)
    return clone


def _mark_dataclass(value: object, required: Mapping[type[object], tuple[str, ...]]) -> object:
    dc_fields = value.__dataclass_fields__  # type: ignore[attr-defined]
    dc_updates = {
        name: updated
        for name in dc_fields
        if (updated := _with_required_defaults(getattr(value, name), required)) is not getattr(value, name)
    }
    raw_dict = getattr(value, "__dict__", {})
    extra_attrs = {key: val for key, val in raw_dict.items() if key not in dc_fields}
    new_extras = {key: _with_required_defaults(val, required) for key, val in extra_attrs.items()}
    extras_changed = any(new_extras[key] is not extra_attrs[key] for key in extra_attrs)
    if not dc_updates and not extras_changed:
        return value
    dc_clone = replace(value, **dc_updates)  # type: ignore[type-var]
    if extra_attrs:
        dc_clone.__dict__.update(new_extras)
    return dc_clone


def _with_required_defaults(
    value: object,
    required: Mapping[type[object], tuple[str, ...]],
) -> object:
    """Return a copy of `value` with schema-required defaulted BaseModel fields marked as set.

    Optional unset fields stay unset so `exclude_unset=True` still omits them, and the caller's
    original model instances are never mutated.
    """
    if isinstance(value, RootModel):
        inner = _with_required_defaults(value.root, required)
        return value if inner is value.root else value.model_copy(update={"root": inner})
    if isinstance(value, BaseModel):
        return _mark_model(value, required)
    if isinstance(value, (list, tuple)):
        items = [_with_required_defaults(item, required) for item in value]
        changed = any(a is not b for a, b in zip(items, value, strict=True))
        return (tuple(items) if isinstance(value, tuple) else items) if changed else value
    if isinstance(value, dict):
        mapped = {key: _with_required_defaults(item, required) for key, item in value.items()}
        return mapped if any(mapped[key] is not value[key] for key in value) else value
    if is_dataclass(value) and not isinstance(value, type):
        return _mark_dataclass(value, required)
    return value
