"""Plan the keyword arguments that stand for the fields of eligible request bodies, as body_arguments 'both' asks."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Final, Literal

from datamodel_code_generator._client.naming import HELPER_ARGUMENTS, RESERVED_ARGUMENTS
from datamodel_code_generator._client.plan import FieldArgument, FieldBranch
from datamodel_code_generator._runtime.model_codecs.media import normalize_media_type
from datamodel_code_generator._target_contract import label as _label
from datamodel_code_generator._target_naming import NameScope, explicit_name
from datamodel_code_generator._target_operations import CLIENT, claim, declared_by
from datamodel_code_generator.python_literal import stable_repr
from datamodel_code_generator.reference import _rw_variant_flag

if TYPE_CHECKING:
    from collections.abc import Container

    from datamodel_code_generator._api_types import Diagnostic
    from datamodel_code_generator._client.model_facts import ModelFacts, ModelField
    from datamodel_code_generator._client.plan import ClientPlan, MediaSpec, OperationSpec
    from datamodel_code_generator._target_contract import FinalModelSymbol, OperationId, TypeUseId
    from datamodel_code_generator._target_naming import TargetNames

_KINDS: Final = frozenset({"json", "form"})


class _Fields:
    """Plan the field branches of every operation whose body arguments are 'both'."""

    def __init__(
        self, facts: ModelFacts, codecs: Container[TypeUseId], names: TargetNames, helpers: Container[OperationId]
    ) -> None:
        self.facts = facts
        self.codecs = codecs
        self.names = names
        self.helpers = helpers
        self.problems: list[Diagnostic] = []

    def model(self, media: MediaSpec) -> tuple[FinalModelSymbol, tuple[ModelField, ...]] | str:
        """Return the object model a body with a codec stands for and its writable fields, or why it has none.

        A native projection constructs every field its direction does not exclude, so a call gives every field but the
        read-only ones, and must give those the model's constructor requires.
        """
        use = media.use
        if media.kind not in _KINDS or media.members is not None:
            return "only JSON and URL-encoded form bodies have field arguments"
        if (
            use is None
            or (value := use.type) is None
            or use.id not in self.codecs
            or (model := self.facts.model(value)) is None
        ):
            return "its schema is not an object model"
        fields = tuple(
            item
            for item in self.facts.fields(model.id)
            if not _rw_variant_flag("request", item.read_only, item.write_only)
        )
        return (model, fields) if fields else "its model has no writable field"

    def operation(self, spec: OperationSpec) -> OperationSpec:
        """Plan an operation's field branches and why other media have none, refusing names that name no field.

        A required body records what a call gives instead of it when one giving neither its fields nor media_type sends
        no valid body (`BodySpec.alternative`): that call sends the default media's empty object, which a required field
        or the model's property-count check refuses, and nothing valid without a default media that has fields.

        Explicit names, configured or `--aliases` entries, must be new beside the method's other arguments. A media's
        field takes the explicit name its own media gives it, the configured one first; a field its media does not name
        takes the explicit name of the first media that names that property, so media that name it differently keep
        their own names. A property that no media names takes one name in every media: its first model field's name,
        or for a key that is no identifier the name a field would take, suffixed apart from the other arguments.
        """
        if spec.body is None or spec.body_arguments != "both":
            return spec
        names = {(normalize_media_type(item.media_type), item.name): item.python_name for item in spec.body_field_names}
        declared: list[tuple[str, tuple[ModelField, ...]]] = []
        body_only: list[tuple[str, str]] = []
        alternative: Literal["fields", "media_type"] | None = "media_type" if spec.body.required else None
        for media in spec.body.media:
            if isinstance(found := self.model(media), str):
                body_only.append((media.media_type, found))
                continue
            model, fields = found
            declared.append((media.media_type, fields))
            if alternative and media.media_type == spec.body.default:
                alternative = "fields" if model.min_properties > 0 or any(item.required for item in fields) else None
        explicit = {
            (media_type, item.wire_name): given
            for media_type, fields in declared
            for item in fields
            if (given := names.pop((media_type, item.wire_name), None) or (item.name if item.explicit else None))
            is not None
        }
        shared = {wire_name: given for (_, wire_name), given in reversed(explicit.items())}

        def named(media_type: str, wire_name: str) -> str | None:
            return explicit.get((media_type, wire_name)) or shared.get(wire_name)

        self.problems.extend(
            CLIENT.problem(
                "E_CONFIG_VALUE",
                f"The body field name of the {media_type} property {stable_repr(name)} of {_label(spec.contract)} "
                "names no field argument",
                spec.contract.id.use_site,
                "operations",
            )
            for media_type, name in names
        )
        helpers = HELPER_ARGUMENTS if spec.contract.id in self.helpers else ()
        held = (*RESERVED_ARGUMENTS, *helpers, *(parameter.python_name for parameter in spec.parameters))
        for media_type, fields in declared:
            given = [name for item in fields if (name := named(media_type, item.wire_name)) is not None]
            if taken := claim(self.names, NameScope(held), given)[1]:
                self.problems.append(
                    CLIENT.problem(
                        "E_NAME_COLLISION",
                        f"The {media_type} body fields of {_label(spec.contract)} cannot take the argument names "
                        f"{', '.join(map(stable_repr, taken))}, which other arguments take",
                        spec.contract.id.use_site,
                    )
                )
        scope = NameScope((*held, *explicit.values()))
        pending: dict[str, str] = {}
        for _, fields in declared:
            for item in fields:
                if item.wire_name not in shared:
                    pending.setdefault(item.wire_name, self.base(item))
        derived = dict(
            zip(
                pending,
                self.names.claim(scope, [(base, _local(spec), spec.scopes) for base in pending.values()]),
                strict=True,
            )
        )
        described = {media.media_type: dict(media.use.described) for media in spec.body.media if media.use is not None}
        branches = tuple(
            FieldBranch(
                media_type=media_type,
                fields=tuple(
                    FieldArgument(
                        python_name=named(media_type, item.wire_name) or derived[item.wire_name],
                        wire_name=item.wire_name,
                        required=item.required,
                        type=item.type,
                        description=described[media_type].get(item.wire_name, ""),
                    )
                    for item in fields
                ),
            )
            for media_type, fields in declared
        )
        return replace(
            spec, body=replace(spec.body, alternative=alternative), fields=branches, body_only=tuple(body_only)
        )

    def base(self, field: ModelField) -> str:
        """Return the name a field's argument derives from: its model field's name, or for a key, a field's name."""
        return (
            field.name if explicit_name(field.name, self.names.python_version) else self.names.argument(field.wire_name)
        )


def _local(spec: OperationSpec) -> bool:
    """Return whether the document that names the operation declares its request body."""
    return (body := spec.contract.request_body) is not None and declared_by(body, spec.contract)


def plan_fields(
    plan: ClientPlan,
    facts: ModelFacts,
    codecs: Container[TypeUseId],
    names: TargetNames,
    helpers: Container[OperationId] = (),
) -> tuple[ClientPlan, tuple[Diagnostic, ...]]:
    """Return the plan with each operation's field branches, and the problems of naming them."""
    fields = _Fields(facts, codecs, names, helpers)
    operations = tuple(fields.operation(spec) for spec in plan.operations)
    resources = tuple(
        replace(resource, operations=tuple(operations[spec.index] for spec in resource.operations))
        for resource in plan.resources
    )
    return replace(plan, operations=operations, resources=resources), tuple(fields.problems)
