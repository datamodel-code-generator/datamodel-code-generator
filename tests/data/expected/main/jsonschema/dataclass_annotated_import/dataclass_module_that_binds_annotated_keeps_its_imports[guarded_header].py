from __future__ import annotations

try:
    from typing import Annotated
except ImportError:
    from typing_extensions import Annotated

from pydantic import Field, StringConstraints
from pydantic.dataclasses import dataclass


@dataclass
class Route:
    name: str
    stop_codes: (
        list[Annotated[str, StringConstraints(pattern=r'^[A-Z]{3}$')]] | None
    ) = Field(default_factory=list, alias='stop-codes')
