from __future__ import annotations

from msgspec import UnsetType

from typing import Annotated, TypeAlias

from msgspec import Meta, field

Labels: TypeAlias = Annotated[list[str], Meta(max_length=5)] | UnsetType


Owners: TypeAlias = Annotated[list[str], Meta(max_length=2)] | None | UnsetType
