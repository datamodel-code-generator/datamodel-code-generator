"""A `PresetName` that is not a subscript lists no preset names; one that is lists the names of its literal."""

from typing import Literal, TypeAlias

PresetName = str
PresetName = Literal["standard-20260101"]
Other: TypeAlias = Literal["x"]
