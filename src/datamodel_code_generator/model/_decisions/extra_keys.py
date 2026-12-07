"""Extra keys: what a model does with the keys it does not declare, read from its template data.

The functions read only their argument: the template data of a model (``DataModel.extra_template_data``), where the
parser stored what the schema's ``additionalProperties`` and ``unevaluatedProperties`` say. ``extra_fields`` and the
options that set ``allow_extra_fields`` come before the schema's keywords.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, Literal, TypeAlias

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["CONFIG_EXTRA_KEYS", "ConfigExtra", "get_config_extra", "schema_closes_object"]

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

    additional_properties = extra_template_data.get("additionalProperties")
    unevaluated_properties = extra_template_data.get("unevaluatedProperties")
    allow_extra_fields = extra_template_data.get("allow_extra_fields")
    extra_fields = extra_template_data.get("extra_fields")

    config_extra: ConfigExtra | None = None
    if allow_extra_fields or extra_fields == "allow":
        config_extra = "'allow'"
    elif extra_fields == "forbid":
        config_extra = "'forbid'"
    elif extra_fields == "ignore":
        config_extra = "'ignore'"
    elif additional_properties is True:
        config_extra = "'allow'"
    elif additional_properties is False:
        config_extra = "'forbid'"
    elif unevaluated_properties is True:
        config_extra = "'allow'"
    elif unevaluated_properties is False:
        config_extra = "'forbid'"
    return config_extra


def schema_closes_object(extra_template_data: Mapping[str, object]) -> bool:
    """Return whether the schema of a model admits no key of an object but those of its fields, whatever the options.

    The parser stores it as ``additionalProperties: false`` (``JsonSchemaParser._model_additional_properties``): the
    schema's own, or, for a schema with ``allOf`` members, an inline member's or an ``unevaluatedProperties: false``
    where the schemas it evaluates, the ``$ref`` targets of its members among them, evaluate no other key
    (``inline_sources_close``). An ``unevaluatedProperties: false`` beside a member that evaluates other keys, such as
    the typed ``additionalProperties`` of a map, closes nothing, though ``get_config_extra`` writes it as
    ``extra='forbid'``. A model the parser makes keep every key (``force_extra_allow``) admits them all.
    """
    return not extra_template_data.get("force_extra_allow") and extra_template_data.get("additionalProperties") is False
