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
        required_names: set[str] = set()
        for cls in type(value).__mro__:
            if (names := required.get(cls)) is not None:
                required_names.update(names)
        missing = required_names - value.model_fields_set
        updates: dict[str, object] = {}
        for name in type(value).model_fields:
            if name in value.model_fields_set or name in required_names:
                current = getattr(value, name)
                updated = _with_required_defaults(current, required)
                if updated is not current:
                    updates[name] = updated
        extras = value.__pydantic_extra__
        new_extras: dict[str, object] | None = None
        if extras:
            cand = {key: _with_required_defaults(item, required) for key, item in extras.items()}
            if any(cand[key] is not extras[key] for key in extras):
                new_extras = cand
        if not updates and not missing and new_extras is None:
            return value
        clone = value.model_copy(update=updates) if updates else value.model_copy()
        if new_extras is not None and clone.__pydantic_extra__ is not None:
            clone.__pydantic_extra__.update(new_extras)
        if missing:
            clone.__pydantic_fields_set__.update(missing)
        return clone
    if isinstance(value, list):
        items = [_with_required_defaults(item, required) for item in value]
        return items if any(a is not b for a, b in zip(items, value, strict=True)) else value
    if isinstance(value, tuple):
        items_tuple = tuple(_with_required_defaults(item, required) for item in value)
        return items_tuple if any(a is not b for a, b in zip(items_tuple, value, strict=True)) else value
    if isinstance(value, dict):
        mapped = {key: _with_required_defaults(item, required) for key, item in value.items()}
        return mapped if any(mapped[key] is not value[key] for key in value) else value
    if is_dataclass(value) and not isinstance(value, type):
        dc_updates: dict[str, object] = {}
        for dc_field in value.__dataclass_fields__:
            current = getattr(value, dc_field)
            updated = _with_required_defaults(current, required)
            if updated is not current:
                dc_updates[dc_field] = updated
        if not dc_updates:
            return value
        dc_clone = replace(value, **dc_updates)
        extra_attrs = {k: v for k, v in getattr(value, "__dict__", {}).items() if k not in value.__dataclass_fields__}
        if extra_attrs:
            dc_clone.__dict__.update({k: _with_required_defaults(v, required) for k, v in extra_attrs.items()})
        return dc_clone
    return value
