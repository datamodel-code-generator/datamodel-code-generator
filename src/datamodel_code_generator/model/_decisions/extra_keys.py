"""Extra keys: what a model does with the keys it does not declare, read from its template data.

The functions read only their argument: the template data of a model (``DataModel.extra_template_data``), where the
parser stored what the schema's ``additionalProperties`` and ``unevaluatedProperties`` say. ``extra_fields`` and the
options that set ``allow_extra_fields`` come before the schema's keywords.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, Literal, TypeAlias

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["CONFIG_EXTRA_KEYS", "ConfigExtra", "get_config_extra", "schema_forbids_extra"]

ConfigExtra: TypeAlias = Literal["'allow'", "'forbid'", "'ignore'"]
CONFIG_EXTRA_KEYS: Final[frozenset[str]] = frozenset({
    "additionalProperties",
    "allow_extra_fields",
    "extra_fields",
    "force_extra_allow",
    "unevaluatedProperties",
})
"""The template-data keys ``get_config_extra`` reads."""


def get_config_extra(extra_template_data: Mapping[str, object]) -> ConfigExtra | None:
    """Get extra field configuration for ConfigDict."""
    if extra_template_data.get("force_extra_allow"):
        return "'allow'"

    allow_extra_fields = extra_template_data.get("allow_extra_fields")
    extra_fields = extra_template_data.get("extra_fields")

    config_extra: ConfigExtra | None = None
    if allow_extra_fields or extra_fields == "allow":
        config_extra = "'allow'"
    elif extra_fields == "forbid":
        config_extra = "'forbid'"
    elif extra_fields == "ignore":
        config_extra = "'ignore'"
    else:
        config_extra = _schema_config_extra(extra_template_data)
    return config_extra


def schema_forbids_extra(extra_template_data: Mapping[str, object]) -> bool:
    """Return whether the schema of a model forbids the keys it does not declare, whatever the options say.

    It is the schema's part of ``get_config_extra``: its ``additionalProperties``, then its ``unevaluatedProperties``;
    a model the parser makes keep every key (``force_extra_allow``) forbids none.
    """
    return not extra_template_data.get("force_extra_allow") and _schema_config_extra(extra_template_data) == "'forbid'"


def _schema_config_extra(extra_template_data: Mapping[str, object]) -> ConfigExtra | None:
    """Return what the schema's ``additionalProperties`` or else its ``unevaluatedProperties`` does with other keys."""
    additional_properties = extra_template_data.get("additionalProperties")
    unevaluated_properties = extra_template_data.get("unevaluatedProperties")
    config_extra: ConfigExtra | None = None
    if additional_properties is True:
        config_extra = "'allow'"
    elif additional_properties is False:
        config_extra = "'forbid'"
    elif unevaluated_properties is True:
        config_extra = "'allow'"
    elif unevaluated_properties is False:
        config_extra = "'forbid'"
    return config_extra
