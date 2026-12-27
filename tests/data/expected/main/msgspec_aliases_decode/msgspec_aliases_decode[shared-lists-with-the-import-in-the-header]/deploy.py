from __future__ import annotations

from msgspec import UnsetType

from msgspec import UNSET, Struct, UnsetType

from . import shared


class Deploy(Struct):
    labels: shared.Labels | UnsetType = UNSET
    owners: shared.Owners | UnsetType = UNSET
    stage: str | UnsetType = UNSET
