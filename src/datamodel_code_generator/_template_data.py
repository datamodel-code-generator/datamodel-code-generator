"""Copy JSON-like template data into one generation request, and lift the imports its entries declare."""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, Any, Protocol, Self, TypeAlias, TypeVar

from datamodel_code_generator._format_types import NEWEST_TARGET
from datamodel_code_generator.base_config import _validate_additional_import_paths

if TYPE_CHECKING:
    from collections.abc import Mapping

TemplateData: TypeAlias = defaultdict[str, dict[str, Any]]


def copy_extra_template_data(data: TemplateData) -> TemplateData:
    """Detach model template dictionaries with one memo for the parser lifetime."""
    memo: dict[int, Any] = {}
    factory = data.default_factory if isinstance(data, defaultdict) else dict
    detached: TemplateData = defaultdict(factory)
    memo[id(data)] = detached
    detached.update((key, copy_template_data(value, memo)) for key, value in data.items())
    return detached


def copy_template_data(value: Any, memo: dict[int, Any]) -> Any:
    """Copy mutable built-in containers without invoking user copy hooks."""
    value_id = id(value)
    if value_id in memo:
        return memo[value_id]
    detached: Any = None
    match value:
        case dict() if type(value) is dict:
            detached = {}
            memo[value_id] = detached
            detached.update((key, copy_template_data(item, memo)) for key, item in value.items())
        case list() if type(value) is list:
            detached = []
            memo[value_id] = detached
            detached.extend(copy_template_data(item, memo) for item in value)
        case _:
            return value
    return detached


def split_template_data_imports(
    data: TemplateData,
) -> tuple[TemplateData, list[str]]:
    """Return the template data without the ``additional_imports`` its entries declare, and those imports in order.

    An entry declares one import or a list of them; each text other than whitespace is an import, stripped, and any
    other value none. The data given is left as it is, and returned itself when no entry declares imports.
    """
    if not any("additional_imports" in entry for entry in data.values()):
        return data, []
    detached = copy_extra_template_data(data)
    imports = [
        stripped
        for entry in detached.values()
        for item in _declared_imports(entry.pop("additional_imports", None))
        if isinstance(item, str) and (stripped := item.strip())
    ]
    return detached, imports


def _declared_imports(value: object) -> list[object]:
    """Return the items of an entry's ``additional_imports``: a text is one, a list its items, anything else none."""
    return [value] if isinstance(value, str) else list(value) if isinstance(value, list) else []


class TemplateDataConfig(Protocol):
    """A generation config that holds template data and ``additional_imports``."""

    extra_template_data: TemplateData | None
    additional_imports: list[str] | None

    def model_copy(self, *, update: Mapping[str, object] | None = None) -> Self:
        """Return a copy of the config with the fields of ``update`` replaced."""


ConfigT = TypeVar("ConfigT", bound=TemplateDataConfig)


def lift_template_data_imports(config: ConfigT) -> ConfigT:
    """Return the config with the imports its template data declares moved after its own ``additional_imports``.

    The template data loses its ``additional_imports`` entries (``split_template_data_imports``), the imports are
    checked as the configs check ``additional_imports`` (raising ``Error``), and the config given is left as it is.
    """
    if (data := config.extra_template_data) is None or (split := split_template_data_imports(data))[0] is data:
        return config
    detached, imports = split
    update: dict[str, object] = {"extra_template_data": detached}
    if imports:
        update["additional_imports"] = [
            *(config.additional_imports or ()),
            *(_validate_additional_import_paths(imports, NEWEST_TARGET) or ()),
        ]
    return config.model_copy(update=update)
