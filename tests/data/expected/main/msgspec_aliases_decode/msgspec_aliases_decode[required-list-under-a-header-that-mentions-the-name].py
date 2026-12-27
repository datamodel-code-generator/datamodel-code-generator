# Licensed under the European Union Public Licence 1.2

from __future__ import annotations

from typing import Annotated, TypeAlias

from msgspec import Meta, Struct, UnsetType, field

Reviewers: TypeAlias = Annotated[list[str], Meta(min_length=1)] | UnsetType


class Release(Struct):
    reviewers: Reviewers
