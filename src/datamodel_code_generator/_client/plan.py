"""Plan a client target: the resource, method, arguments, media, responses, and servers of each operation."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from itertools import starmap
from typing import TYPE_CHECKING, Final, Literal, TypeAlias
from urllib.parse import urljoin, urlsplit

from typing_extensions import TypeIs

from datamodel_code_generator._all_or_none import all_or_none
from datamodel_code_generator._client.config import absolute
from datamodel_code_generator._client.naming import HELPER_ARGUMENTS, RESERVED_ARGUMENTS, RESERVED_MEMBERS
from datamodel_code_generator._client.security import CredentialSpec, SecurityPlanner
from datamodel_code_generator._openapi_wire_plan import (
    EVENT_STREAM,
    body_kind,
    content_types,
    form_extras,
    form_styled,
    media_encodings,
    parameter_plans,
    part_json,
    single_media,
)
from datamodel_code_generator._runtime.client.options import HTTP_SCHEMES
from datamodel_code_generator._runtime.client.parts import PartPlan
from datamodel_code_generator._runtime.model_codecs.media import (
    ERROR_STATUSES,
    NOT_MODIFIED,
    SUCCESS_STATUSES,
    declaring,
    essence,
    media_kind,
    media_range,
    most_specific,
    normalize_media_type,
    normalized,
    range_key,
    status_key,
)
from datamodel_code_generator._runtime.model_codecs.parameters import parameter_key
from datamodel_code_generator._target_contract import (
    BuiltinType,
    ConstructorType,
    LiteralScalar,
    LiteralSequence,
    PartFacts,
    PartSchema,
    SourceLocation,
    TypeUseBinding,
    children_of,
    encoding_headers,
    exact_status,
    fact,
    is_required,
    label,
    operation_literal,
    parameter_place,
    property_members,
    request_media,
    type_uses,
)
from datamodel_code_generator._target_naming import (
    PATH_PLACEHOLDER,
    NameScope,
    fold_key,
    path_placeholders,
    windows_device,
)
from datamodel_code_generator._target_operations import (
    CLIENT,
    alias,
    argument_names,
    claim,
    coded_use,
    declared_by,
    declared_media_type,
    derived_name,
    first_use,
    group_tag,
    json_null,
    local,
    parameter_notes,
    placeholder_problems,
    raise_planned,
    resolve_settings,
    response_bodyless,
    type_names,
)
from datamodel_code_generator._target_types import is_alias, present
from datamodel_code_generator.python_literal import stable_repr
from datamodel_code_generator.reference import _rw_variant_flag

if TYPE_CHECKING:
    from collections.abc import Container, Iterable, Iterator, Mapping

    from datamodel_code_generator._api_generation import TargetRequest
    from datamodel_code_generator._api_types import Diagnostic
    from datamodel_code_generator._client.config import (
        BodyArguments,
        BodyFieldName,
        ClientGenerationConfig,
        ClientOperationConfig,
        IdempotencyMetadata,
    )
    from datamodel_code_generator._client.model_facts import ModelFacts
    from datamodel_code_generator._openapi_wire_plan import WirePlan
    from datamodel_code_generator._runtime.client.retry import RetrySafety
    from datamodel_code_generator._runtime.client.security import SecurityBinding, SecuritySchemeEntry
    from datamodel_code_generator._runtime.model_codecs.media import FieldPlan, MediaKind
    from datamodel_code_generator._runtime.model_codecs.parameters import ParameterLocation, ParameterPlan
    from datamodel_code_generator._target_contract import (
        Direction,
        FrozenLiteral,
        ModelFieldFacts,
        OperationContract,
        OperationId,
        SourceDocumentId,
        TypeUseId,
        TypeView,
        WireDeclaration,
    )

_problem: Final = CLIENT.problem
Role: TypeAlias = Literal["success", "error"]

_FORM_DATA: Final = "multipart/form-data"
STREAM_MEDIA: Final = {
    "sse": (EVENT_STREAM,),
    "ndjson": (
        "application/jsonl",
        "application/jsonlines",
        "application/ndjson",
        "application/x-jsonl",
        "application/x-jsonlines",
        "application/x-ndjson",
    ),
}
"""The media types a stream helper reads, by its kind: an event stream for SSE, JSON lines for NDJSON."""
STREAMED: Final = frozenset(media for kinds in STREAM_MEDIA.values() for media in kinds)
_UNDECLARED: Final = PartFacts(object=True, members=(), extra=None)
_DEFAULTS: Final = {"bool": ("bool",), "int": ("int",), "float": ("int", "float"), "str": ("str",)}


@dataclass(frozen=True, slots=True, kw_only=True)
class PartSpec:
    """One member of a form-data body with file parts: its plan, its values' type use, and its kind of part.

    A file member has no type use of its values. A received member may be required, or excluded by its direction.
    """

    plan: PartPlan
    use: TypeUseBinding | None = None
    file: bool = False
    required: bool = False
    excluded: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class MediaSpec:
    """One declared media type of a body or response, with its type use when its content has a schema.

    A form-data body or response whose schema has file parts is sent or read as parts: `members` plans each
    declared member, and `extra` any other part, which no plan allows when the schema allows no other properties.
    One sent or read whole has `parts`: of a response, how each member is read, and of a body, the members it
    writes as JSON. Its `additional_part` plans any other part: of a response, how it is read, and of a body, that
    it is written as JSON. A sent JSON body is `null` when its schema admits JSON null, as its model types it.
    A response of a media a stream helper reads whose `itemSchema` the models type has that use as `item`, and is
    read whole without a use, as its raw text or bytes: the schema types each item, not the body. A response event
    stream without an `itemSchema` is `events`: a stream helper reads its events' data as text, which no schema types.
    """

    media_type: str
    kind: MediaKind
    use: TypeUseBinding | None
    item: TypeUseBinding | None = None
    events: bool = False
    null: bool = False
    fields: tuple[FieldPlan, ...] = ()
    additional: FieldPlan | None = None
    encoded: tuple[ParameterPlan, ...] = ()
    parts: tuple[PartPlan, ...] = ()
    additional_part: PartPlan | None = None
    members: tuple[PartSpec, ...] | None = None
    extra: PartSpec | None = None
    content_types: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class ParameterSpec:
    """One effective parameter: its location and names, requiredness, type use, and wire plan.

    `description` (stripped) and `deprecated` are what the parameter or its schema says of it (`parameter_notes`).
    `argument` is the type its argument takes: the model type, with each alias and root model by the type it stands
    for. A call `converts` an argument that stands for a root model into it before it encodes it, and sends any other
    as given. `default` is the schema's default of a builtin scalar argument.
    """

    location: ParameterLocation
    wire_name: str
    python_name: str
    required: bool
    use: TypeUseBinding | None
    plan: ParameterPlan
    argument: TypeView | None = None
    default: LiteralScalar | None = None
    converts: bool = False
    description: str = ""
    deprecated: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class BodySpec:
    """A request body: its declared media, the media sent when a call names none, and whether it is required.

    `alternative` is what a call gives instead of a required body with field arguments when a call giving neither them
    nor media_type sends no valid body (`fields.py`): the fields, where the default media has fields but a required one
    or the model's property-count check refuses the empty object, or `media_type` and the fields of the media it
    selects, where no media is the default or the default has no fields. None otherwise.
    """

    required: bool
    media: tuple[MediaSpec, ...]
    default: str | None
    alternative: Literal["fields", "media_type"] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class HeaderSpec:
    """One effective declared header of a response or a member's parts, with the plan and use that decode its value."""

    name: str
    required: bool
    use: TypeUseBinding | None
    plan: ParameterPlan


@dataclass(frozen=True, slots=True, kw_only=True)
class ResponseSpec:
    """One declared response: its status key, media, headers, and whether it can be a success or an error."""

    status: str
    media: tuple[MediaSpec, ...]
    headers: tuple[HeaderSpec, ...]
    success: bool
    error: bool
    bodyless: bool

    @property
    def json_use(self) -> TypeUseBinding | None:
        """Return the use of the response's one media when it is JSON, or None."""
        media = self.media
        return media[0].use if len(media) == 1 and media[0].kind == "json" else None


@dataclass(frozen=True, slots=True, kw_only=True)
class ServerSpec:
    """One effective server: an absolute URL template and its variables with their defaults and allowed values."""

    url: str
    variables: tuple[tuple[str, str, tuple[str, ...]], ...] = ()

    @property
    def default_url(self) -> str:
        """Return the URL a call sends to without a server selection: each variable at its default."""
        return _defaulted(self.url, self.variables).rstrip("/")


@dataclass(frozen=True, slots=True, kw_only=True)
class FieldArgument:
    """One field of a body that a call may give as its own keyword argument, typed as its final field type.

    `description` is what the document says of the field.
    """

    python_name: str
    wire_name: str
    required: bool
    type: TypeView
    description: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class FieldBranch:
    """The fields of one request media type's body that a call may give instead of the body."""

    media_type: str
    fields: tuple[FieldArgument, ...]

    @property
    def required(self) -> bool:
        """Return whether a call giving these fields must give some of them."""
        return any(field.required for field in self.fields)


@dataclass(frozen=True, slots=True, kw_only=True)
class OperationSpec:
    """Everything the renderer needs for one selected operation.

    `body_only` pairs each body media type of a 'both' operation that has no field arguments with the reason, and
    `scopes` names the scopes its arguments live in for the naming strategy: its resource and its derived method name.
    """

    contract: OperationContract
    index: int
    resource: str
    name: str
    pascal: str
    operation_id: str | None
    parameters: tuple[ParameterSpec, ...]
    body: BodySpec | None
    responses: tuple[ResponseSpec, ...]
    servers: tuple[ServerSpec, ...]
    success_statuses: tuple[int, ...]
    request_id_header: str | None
    response_media_type: str | None
    description: str | None
    tool: bool = True
    body_arguments: BodyArguments = "body"
    body_field_names: tuple[BodyFieldName, ...] = ()
    fields: tuple[FieldBranch, ...] = ()
    body_only: tuple[tuple[str, str], ...] = ()
    retry_safety: RetrySafety = "method_default"
    idempotency: IdempotencyMetadata | None = None
    retry_after_ms_header: str | None = None
    should_retry_header: str | None = None
    security: SecurityBinding | None = None
    auth_challenge_less_401: bool = False
    accepted_content_encodings: tuple[str, ...] = ()
    scopes: tuple[str, ...] = ()

    @property
    def head(self) -> bool:
        """Return whether the operation is a HEAD operation, whose responses have no body."""
        return self.contract.method == "head"

    @property
    def field_names(self) -> tuple[str, ...]:
        """Return the field arguments of the operation's method: every media's field names, first seen first."""
        return tuple(dict.fromkeys(field.python_name for branch in self.fields for field in branch.fields))


@dataclass(frozen=True, slots=True, kw_only=True)
class ResourceSpec:
    """One resource namespace: its operations in operation order and its direct child namespaces."""

    namespace: str
    operations: tuple[OperationSpec, ...]
    children: tuple[str, ...]
    pascal: str

    @property
    def parts(self) -> tuple[str, ...]:
        """Return the namespace's dotted parts."""
        return _namespace_parts(self.namespace)


@dataclass(frozen=True, slots=True, kw_only=True)
class ClientPlan:
    """The planned operations of one client target and its resource namespaces in first-appearance order."""

    operations: tuple[OperationSpec, ...]
    resources: tuple[ResourceSpec, ...]
    security_schemes: tuple[SecuritySchemeEntry, ...] = ()
    credentials: tuple[CredentialSpec, ...] = ()

    @property
    def roots(self) -> tuple[ResourceSpec, ...]:
        """Return the top-level resources, which the clients expose as attributes."""
        return tuple(resource for resource in self.resources if "." not in resource.namespace)


def _plain(value: FrozenLiteral) -> object:
    match value:
        case LiteralScalar():
            return value.value
        case LiteralSequence():
            return tuple(_plain(item) for item in value.items)
        case _:
            pass
    return {_plain(key): _plain(item) for key, item in value.entries}


def _is_tuple(value: object) -> TypeIs[tuple[object, ...]]:
    return isinstance(value, tuple)


def _is_dict(value: object) -> TypeIs[dict[object, object]]:
    return isinstance(value, dict)


def _strings(value: object) -> TypeIs[tuple[str, ...]]:
    return _is_tuple(value) and all(isinstance(item, str) for item in value)


class Planner:
    """Plan every selected operation of one client target from the accepted batch and its wire plan."""

    def __init__(
        self,
        request: TargetRequest,
        config: ClientGenerationConfig,
        wire: WirePlan,
        facts: ModelFacts,
        helpers: Container[OperationId] = (),
        *,
        selected: Iterable[OperationContract],
    ) -> None:
        """Index the batch and the wire plan, and resolve the per-operation settings to operation keys.

        `helpers` are the operations a sending helper calls, whose methods also take the helper's own arguments.
        `selected` are the operations selected before any was skipped, which the resource names must tag.
        """
        assert request.batch.names is not None
        self.names = request.batch.names
        self.helpers = helpers
        self.request = request
        self.config = config
        self.wire = wire
        self.facts = facts
        self.uses = wire.tables.uses
        self.parameter_plans = parameter_plans(wire)
        self.header_plans = dict(wire.headers)
        self.forms = {use: (fields, additional, encoded) for use, fields, additional, encoded in wire.forms}
        self.styles = {use: {plan.name: plan for plan in plans} for use, plans in wire.styles}
        self.documents = {document.id: document.uri for document in request.batch.documents}
        self.resource_names = {item.tag: item.namespace for item in config.resource_names}
        self.problems: list[Diagnostic] = []
        self.security = SecurityPlanner(request.batch, wire.tables.schemes, self.problems)
        self.settings = self.resolved()
        tags = {group_tag(operation) for operation in selected}
        self.problems.extend(
            _problem(
                "E_CONFIG_VALUE",
                f"The tag {stable_repr(item.tag)} is the first tag of no operation",
                option_path=f"resource_names[{index}]",
            )
            for index, item in enumerate(config.resource_names)
            if item.tag not in tags
        )
        self.raise_problems()
        self.namespaces = self.tag_namespaces()

    def raise_problems(self) -> None:
        """Stop the phase when it reported any failure."""
        raise_planned(self.problems)

    def resolved(self) -> dict[str, ClientOperationConfig]:
        """Resolve each operation setting's reference to its operation key."""
        entries = (
            ("operation setting", f"operations[{index}].ref", item.ref, item)
            for index, item in enumerate(self.config.operations)
        )
        return resolve_settings(CLIENT, self.request, entries, self.problems)

    def plan(self) -> ClientPlan:
        """Plan each selected operation, then its resource namespaces and the names they must keep apart."""
        specs = self.named(tuple(starmap(self.operation, enumerate(self.request.operations))))
        self.raise_problems()
        resources = self.resources(specs)
        credentials = self.security.credentials(spec.security for spec in specs)
        self.raise_problems()
        return ClientPlan(
            operations=specs, resources=resources, security_schemes=self.security.root, credentials=credentials
        )

    def operation(self, index: int, operation: OperationContract) -> OperationSpec:
        """Plan one operation's names, arguments, media, responses, and servers."""
        setting = self.settings.get(operation.id.use_site.pointer)
        name = self.method(operation, setting)
        resource = self.resource(operation, setting)
        scopes = (*_namespace_parts(resource), name)
        parameters = self.parameters(operation, setting, scopes)
        body = None if operation.request_body is None else self.body(operation, operation.request_body, setting)
        runtime = None if setting is None else setting.runtime
        security = self.security.binding(operation)
        if setting is not None and setting.runtime.idempotency is not None:
            self._idempotency_header(operation, setting, parameters, security)
        configured = () if runtime is None else runtime.success_statuses
        responses = tuple(self.response(operation, declaration, configured) for declaration in operation.responses)
        self.check_statuses(operation, responses, configured)
        return OperationSpec(
            contract=operation,
            index=index,
            resource=resource,
            name=name,
            pascal="",
            operation_id=operation.operation_id,
            parameters=parameters,
            body=body,
            responses=responses,
            servers=self.servers(operation),
            success_statuses=_success_statuses(responses, configured),
            request_id_header=None if runtime is None else runtime.request_id_header,
            response_media_type=self.response_media(operation, responses, setting),
            description=None if setting is None else setting.description,
            tool=True if setting is None else setting.tool,
            body_arguments=(None if setting is None else setting.body_arguments) or self.config.body_arguments,
            body_field_names=() if setting is None else setting.body_field_names,
            retry_safety="method_default" if runtime is None else runtime.retry_safety,
            idempotency=None if runtime is None else runtime.idempotency,
            retry_after_ms_header=None if runtime is None else runtime.retry_after_ms_header,
            should_retry_header=None if runtime is None else runtime.should_retry_header,
            security=security,
            auth_challenge_less_401=False if runtime is None else runtime.auth_challenge_less_401,
            accepted_content_encodings=() if runtime is None else runtime.accepted_content_encodings,
            scopes=scopes,
        )

    def _idempotency_header(
        self,
        operation: OperationContract,
        setting: ClientOperationConfig,
        parameters: tuple[ParameterSpec, ...],
        security: SecurityBinding | None,
    ) -> None:
        """Reject ownership shared by the key contract and an effective request header or security scheme."""
        metadata = setting.runtime.idempotency
        assert metadata is not None
        owners = {parameter_key(item.location, item.wire_name) for item in parameters}
        if security is not None:
            owners.update(
                parameter_key(requirement.scheme.location, requirement.scheme.wire_name)
                for alternative in security.alternatives
                for requirement in alternative
            )
        if parameter_key("header", metadata.header_name) in owners:
            index = self.config.operations.index(setting)
            message = (
                f"The idempotency header {stable_repr(metadata.header_name)} of {label(operation)} already has a "
                "request owner"
            )
            self.problems.append(
                _problem(
                    "E_CONFIG_CONFLICT",
                    message,
                    operation.id.use_site,
                    f"operations[{index}].runtime.idempotency.header_name",
                )
            )

    def resource(self, operation: OperationContract, setting: ClientOperationConfig | None) -> str:
        """Return the operation's resource namespace: explicit, or its first tag's mapped or derived name.

        Operations without a tag share the name `default` derives. Each other tag derives a new name beside the
        clients' members; a Windows device name needs an explicit one.
        """
        if setting is not None and setting.resource is not None:
            return setting.resource
        if (tag := group_tag(operation)) is not None and (mapped := self.resource_names.get(tag)) is not None:
            return mapped
        return self.namespaces[tag]

    def tag_namespaces(self) -> dict[str | None, str]:
        """Name the resource of each first tag that no setting names, apart from the clients' members and each other.

        The operations without a tag form one more resource, under the key None, whose name derives from `default`
        among the tags' names. A resource's place is its first operation, whether or not the operation's own
        setting moves it to another resource, as the server orders its groups. A Windows device name needs an
        explicit one where an operation stays in its resource.
        """
        first: dict[str | None, OperationContract] = {}
        staying: dict[str | None, OperationContract] = {}
        for operation in self.request.operations:
            if (tag := group_tag(operation)) not in self.resource_names:
                first.setdefault(tag, operation)
                setting = self.settings.get(operation.id.use_site.pointer)
                if setting is None or setting.resource is None:
                    staying.setdefault(tag, operation)
        bases = [self.names.function("default" if tag is None else tag) for tag in first]
        names = self.names.claim(
            NameScope(RESERVED_MEMBERS, folded=True, target_python_version=self.names.python_version),
            [(base, local(operation), ()) for operation, base in zip(first.values(), bases, strict=True)],
        )
        for tag, namespace in zip(first, names, strict=True):
            if windows_device(namespace, self.names.python_version) and (operation := staying.get(tag)) is not None:
                message = f"The tag {stable_repr(tag)} of {label(operation)} needs an explicit resource name"
                self.problems.append(_problem("E_RESERVED_NAME", message, operation.id.use_site))
        return dict(zip(first, names, strict=True))

    def method(self, operation: OperationContract, setting: ClientOperationConfig | None) -> str:
        """Return the operation's method name: explicit, or derived from its operationId or its method and path.

        The resource names derived names apart; an explicit name must not be a member the resource defines.
        """
        if setting is None or (name := setting.name) is None:
            return derived_name(self.names, operation)
        if name in RESERVED_MEMBERS:
            message = f"The method name {stable_repr(name)} of {label(operation)} is reserved"
            self.problems.append(_problem("E_RESERVED_NAME", message, operation.id.use_site))
        return name

    def _explicit_method(self, operation: OperationContract) -> bool:
        """Return whether the operation's settings name its method."""
        return (setting := self.settings.get(operation.id.use_site.pointer)) is not None and setting.name is not None

    def named(self, specs: tuple[OperationSpec, ...]) -> tuple[OperationSpec, ...]:
        """Name each resource's methods apart and give each its PascalCase type name.

        A resource holds its members and child namespaces, then explicit method names, which must be new, then
        derived ones, suffixed in operation order; their type names are suffixed by the model's class rule.
        """
        members: dict[str, list[OperationSpec]] = {}
        for spec in specs:
            members.setdefault(spec.resource, []).append(spec)
        namespaces = {namespace for resource in members for namespace in _opened(resource)}
        named = list(specs)
        for namespace, operations in members.items():
            parts = _namespace_parts(namespace)
            methods, taken = claim(
                self.names,
                NameScope(child.rpartition(".")[2] for child in namespaces if child.rpartition(".")[0] == namespace),
                [
                    spec.name if self._explicit_method(spec.contract) else (spec.name, local(spec.contract), parts)
                    for spec in operations
                ],
                RESERVED_MEMBERS,
                refused=RESERVED_MEMBERS,
            )
            head = f"The resource {stable_repr(namespace)} takes the name"
            self.problems.extend(_problem("E_NAME_COLLISION", f"{head} {stable_repr(name)} twice") for name in taken)
            prefix = (self._resource_pascal(namespace),)
            pascals = type_names(
                self.names, ((name, spec.contract, prefix) for spec, name in zip(operations, methods, strict=True))
            )
            for spec, name, pascal in zip(operations, methods, pascals, strict=True):
                named[spec.index] = replace(spec, name=name, pascal=pascal)
        return tuple(named)

    def parameters(
        self, operation: OperationContract, setting: ClientOperationConfig | None, path: tuple[str, ...]
    ) -> tuple[ParameterSpec, ...]:
        """Plan the effective parameters in order and name their arguments.

        Explicit names, configured or `--aliases` entries, are taken first and must be new identifiers; the other
        arguments are named as model fields after their wire names, then suffixed apart from the method's own
        arguments, a helper's when a helper calls the operation, and each other in declaration order.
        """
        names = () if setting is None else setting.parameter_names
        explicit = {(item.in_, item.name): item.python_name for item in names}
        plans = self.parameter_plans.get(operation.id, {})
        declared: list[tuple[WireDeclaration, ParameterLocation, str, ParameterPlan, str | None]] = []
        for declaration in operation.parameters:
            location, wire_name = parameter_place(declaration)
            if (plan := plans.get((location, wire_name))) is None:
                continue
            given = explicit.pop((location, wire_name), None) or alias(
                CLIENT, self.names, operation, location, wire_name, source=declaration.use_site, problems=self.problems
            )
            declared.append((declaration, location, wire_name, plan, given))
            if given in RESERVED_ARGUMENTS:
                message = (
                    f"The {location} parameter {stable_repr(wire_name)} of {label(operation)} cannot take the name "
                    f"{stable_repr(given)}"
                )
                self.problems.append(_problem("E_RESERVED_NAME", message, declaration.use_site))
        python_names = argument_names(
            CLIENT,
            self.names,
            operation,
            [
                (wire_name, given, declared_by(declaration, operation))
                for declaration, _, wire_name, _, given in declared
            ],
            path,
            reserved=(*RESERVED_ARGUMENTS, *(HELPER_ARGUMENTS if operation.id in self.helpers else ())),
            refused=RESERVED_ARGUMENTS,
            problems=self.problems,
        )
        specs: list[ParameterSpec] = []
        for (declaration, location, wire_name, plan, _), python_name in zip(declared, python_names, strict=True):
            required = plan.required
            use = self.use(type_uses(declaration))
            argument = None if use is None or use.type is None else self.facts.argument(use.type)
            description, deprecated = parameter_notes(declaration, use)
            specs.append(
                ParameterSpec(
                    location=location,
                    wire_name=wire_name,
                    python_name=python_name,
                    required=required,
                    use=use,
                    plan=plan,
                    argument=argument,
                    default=None if required or plan.credential else _default(use, argument),
                    converts=use is not None
                    and use.type is not None
                    and argument != self.facts.argument(use.type, is_alias),
                    description=(description or "").strip(),
                    deprecated=deprecated,
                )
            )
        self.problems.extend(
            _problem(
                "E_CONFIG_VALUE",
                f"The parameter name of the {location} parameter {stable_repr(name)} of {label(operation)} names no "
                "parameter",
                option_path="operations",
            )
            for location, name in explicit
        )
        paths = {spec.wire_name for spec in specs if spec.location == "path"}
        self.problems.extend(placeholder_problems(CLIENT, operation, path_placeholders(operation.path), paths))
        return tuple(specs)

    def use(self, uses: tuple[TypeUseId, ...]) -> TypeUseBinding | None:
        """Return the first type use of a declaration."""
        return first_use(self.uses, uses)

    def media(  # ruff: ignore[too-many-locals]
        self, operation: OperationContract, declaration: WireDeclaration, *, request: bool
    ) -> MediaSpec:
        """Return one media declaration with its normalized type, kind, type use, and form member plans."""
        media_type = declared_media_type(CLIENT, operation, declaration, self.problems)
        use = item = self.use(declaration.schemas)
        bare = essence(media_type)
        itemized = any(schema.projection == "item_stream_array" for schema in declaration.schemas)
        if request or bare not in STREAMED or not itemized:
            item = None
        else:
            use = None
        kind = body_kind(media_type, use)
        if (reason := _unsupported(kind, bare, use, request=request)) is not None:
            message = f"The {media_type} media of {label(operation)} {reason}"
            self.problems.append(
                _problem(
                    "E_CLIENT_UNSUPPORTED",
                    message,
                    declaration.use_site,
                    operation=operation,
                    feature="multipart_media",
                )
            )
        if kind == "multipart" and not request and (encoding := _encoded(declaration)) is not None:
            message = (
                f"The {encoding.name} encoding of the {media_type} media of {label(operation)} is not supported yet"
            )
            self.problems.append(_problem("E_CLIENT_UNSUPPORTED", message, encoding.use_site, operation=operation))
        fields, additional, encoded = (
            self.forms.get(use.id, ((), None, ())) if kind == "form" and use is not None else ((), None, ())
        )
        encodings = tuple(media_encodings(use, declaration)) if request else ()
        media_of, headers_of = (
            self.part_media(operation, encodings, media_type, use)
            if kind == "multipart" and request and reason is None
            else ({}, {})
        )
        styles_of = self.styles.get(use.id, {}) if request and use is not None else {}
        members: tuple[PartSpec, ...] | None = None
        extra: PartSpec | None = None
        parts: tuple[PartPlan, ...] = ()
        additional_part: PartPlan | None = None
        if reason is None and bare == _FORM_DATA and use is not None and use.schema is not None:
            if request:
                members, extra, parts, additional_part = self._sent(
                    use, encodings, media_of=media_of, styles_of=styles_of
                )
            else:
                members, extra = self._received(use, use.schema)
            if members is None:
                encoded = tuple(styles_of.values())
                self.problems.extend(
                    _problem(
                        "E_CLIENT_UNSUPPORTED",
                        f"The {encoding.name} encoding of the {media_type} media of {label(operation)} requires a "
                        "header only a body sent as parts carries",
                        encoding.use_site,
                        operation=operation,
                    )
                    for encoding in declaration.children
                    if any(
                        header.required and header.name.lower() != "content-disposition"
                        for header in headers_of.get(encoding.name or "", ())
                    )
                )
        if kind == "multipart" and not request and members is None:
            parts, additional_part = self._part_plans(use)
        return MediaSpec(
            media_type=media_type,
            kind=kind,
            use=use,
            item=item,
            events=not request and not fact(declaration, "declaresItemSchema") and bare in STREAM_MEDIA["sse"],
            null=request and json_null(kind, use, self.facts.tables),
            fields=fields,
            additional=additional,
            encoded=encoded,
            parts=parts,
            additional_part=additional_part,
            members=members,
            extra=extra,
            content_types=()
            if members is not None
            else tuple((name, types[0]) for name, types in media_of.items() if types),
        )

    def part_media(
        self,
        operation: OperationContract,
        encodings: tuple[WireDeclaration, ...],
        media_type: str,
        use: TypeUseBinding | None,
    ) -> tuple[dict[str, tuple[str, ...]], dict[str, tuple[HeaderSpec, ...]]]:
        """Return the media types and headers each form-data member's encoding names, reporting those not sent yet.

        A member holding no files takes one JSON media type, or one other than a form or multipart media type when its
        values are scalars, which are written as text in it; a file member takes any media types and ranges.
        A style, explode, or allowReserved leaves the contentType ignored, and only a member holding no files takes it.
        Only a declared header with a schema is returned; a body sent whole cannot carry a required one. The encoding
        of a property the request leaves out applies to no part: `encodings` are those of the media that apply
        (`media_encodings`).
        """
        members = dict(_parts(use).members)
        media_of: dict[str, tuple[str, ...]] = {}
        headers_of: dict[str, tuple[HeaderSpec, ...]] = {}
        for encoding in encodings:
            name = encoding.name or ""
            subject = f"The {name} encoding of the {media_type} media of {label(operation)}"
            if headers := self._headers(encoding):
                headers_of[name] = headers
            styled = form_styled(encoding, self.wire.versions, multipart=True)
            match content_types(encoding):
                case _ if styled and members[name].file:
                    message = f"{subject} gives a style to a member holding files"
                    self.problems.append(
                        _problem("E_CLIENT_UNSUPPORTED", message, encoding.use_site, operation=operation)
                    )
                case _ if styled:
                    pass
                case None:
                    self.problems.append(
                        _problem(
                            "E_METADATA_REQUIRED",
                            f"{subject} names no media type",
                            encoding.use_site,
                            operation=operation,
                        )
                    )
                case ():
                    pass
                case _ if (single := single_media(encoding)) is not None and (
                    (written := media_kind(single)) == "json"
                    or (written in {"text", "binary"} and not members[name].structured)
                ):
                    media_of[name] = (single,)
                case types if members[name].file:
                    media_of[name] = types
                case _:
                    message = f"{subject} has no builtin encoding for a member holding no files"
                    self.problems.append(
                        _problem(
                            "E_CLIENT_UNSUPPORTED",
                            message,
                            encoding.use_site,
                            operation=operation,
                            feature="part_content_type",
                        )
                    )
        return media_of, headers_of

    def _headers(self, declaration: WireDeclaration) -> tuple[HeaderSpec, ...]:
        """Return the headers with a schema a response or encoding declares, with the plans that read their values."""
        return tuple(
            HeaderSpec(name=child.name or "", required=is_required(child), use=use, plan=plan)
            for child in children_of(declaration, "header")
            if (use := self.use(type_uses(child))) is not None and (plan := self.header_plans.get(use.id)) is not None
        )

    def _sent(
        self,
        use: TypeUseBinding,
        encodings: tuple[WireDeclaration, ...],
        *,
        media_of: Mapping[str, tuple[str, ...]],
        styles_of: Mapping[str, ParameterPlan],
    ) -> tuple[tuple[PartSpec, ...] | None, PartSpec | None, tuple[PartPlan, ...], PartPlan | None]:
        """Return the member plans of a form-data body with file parts, or None when its object is sent whole.

        A member holding no files takes values of its field's type, which the part's own type use validates. It
        repeats as that type says, and is written as JSON or text as its type and encoding give (`part_json`); a
        styled member writes the parts its style gives rather than one for each item. The
        other properties a schema types are written by the same rule, by the type of their values, and those it allows
        without a type as JSON too. A body sent whole
        comes with the plans of the members it writes as JSON, then that of its other properties when they are JSON,
        which every declared member's plan then tells apart from them.
        """
        parts = _parts(use)
        declared_extra = parts.loose
        additional: PartSpec | None = PartSpec(plan=PartPlan("", "json" if declared_extra is None else "string"))
        if declared_extra == "closed":
            additional = None
        elif isinstance(declared_extra, PartSchema) and declared_extra.file:
            additional = PartSpec(
                plan=PartPlan("", repeated=declared_extra.repeated, text=declared_extra.text), file=True
            )
        elif (extras := form_extras(self.wire.kinds, use, loose=True)) is not None:
            text = not part_json(self.wire.kinds, extras.type, None, self.wire.versions)
            additional = PartSpec(
                plan=PartPlan("", "string" if text else "json", repeated=extras.repeated),
                use=_part_use(use, extras.source, None, TypeUseBinding(use.id, "bound", extras.type, None)),
            )
        declared = dict(parts.members)
        named = {encoding.name or "": encoding for encoding in encodings}
        specs: list[PartSpec] = []
        for name, member, facts in _members(use):
            part = declared[name]
            repeated = self.wire.kinds.tables.member_kind(facts.type)[2]
            text = not part_json(self.wire.kinds, facts.type, named.get(name), self.wire.versions)
            specs.append(
                PartSpec(
                    plan=PartPlan(
                        name,
                        "string" if part.file or text else "json",
                        repeated=name not in styles_of and (part.repeated if part.file else repeated),
                        content_types=media_of.get(name, ()),
                        style=styles_of.get(name),
                        text=part.text,
                    ),
                    use=None
                    if part.file
                    else _part_use(use, member, name, TypeUseBinding(use.id, "bound", facts.type, None)),
                    file=part.file,
                )
            )
        if any(spec.file for spec in specs) or (additional is not None and additional.file):
            return tuple(specs), additional, (), None
        if parts.extra == "closed":
            additional = None
        others = None if additional is None or additional.plan.kind != "json" else additional.plan
        written = tuple(
            PartPlan(spec.plan.name, spec.plan.kind, repeated=spec.plan.repeated)
            for spec in specs
            if spec.plan.style is None and (others is not None or spec.plan.kind == "json")
        )
        return None, None, written, others

    def _received(
        self, use: TypeUseBinding, site: SourceLocation
    ) -> tuple[tuple[PartSpec, ...] | None, PartSpec | None]:
        """Return the member plans of a form-data response with file parts, or None when its object is read whole.

        A part holding no file is read by the type the response gives its member's values, or their items when it
        repeats. Any other part is read by the type of the other properties' values, as a request writes it, and a part
        of an untyped extra keeps its bytes, as a file part does.
        """
        parts = _parts(use)
        declared = dict(parts.members)
        members = _members(use)
        declared_extra = parts.loose
        if not any(declared[name].file for name, _, _ in members) and not (
            isinstance(declared_extra, PartSchema) and declared_extra.file
        ):
            return None, None
        additional: PartSpec | None = PartSpec(plan=PartPlan("", repeated=True), file=True)
        extras = form_extras(self.wire.kinds, use, loose=True)
        if declared_extra == "closed":
            additional = None
        elif extras is not None and not (isinstance(declared_extra, PartSchema) and declared_extra.file):
            leaf = (
                self.wire.kinds.tables.member_kind(declared_extra.value)[1]
                if isinstance(declared_extra, PartSchema) and declared_extra.value is not None
                else extras.leaf
            )
            additional = PartSpec(
                plan=PartPlan("", extras.kind or "json", repeated=extras.repeated),
                use=_part_use(use, extras.source, None, TypeUseBinding(use.id, "bound", leaf, None)),
            )
        elif isinstance(declared_extra, PartSchema):
            additional = self._read(use, "", site, declared_extra, None, required=False)
        return tuple(
            self._read(
                use,
                name,
                member,
                declared[name],
                declared[name].value,
                required=facts.required,
                excluded=_rw_variant_flag("response", facts.read_only, facts.write_only),
            )
            for name, member, facts in members
        ), additional

    def _read(
        self,
        body: TypeUseBinding,
        name: str,
        location: SourceLocation,
        part: PartSchema,
        value: TypeView | None,
        *,
        required: bool,
        excluded: bool = False,
    ) -> PartSpec:
        """Return how a member's parts are read: a file's as bytes, any other in its kind by its or its items' type.

        A member the response leaves out (``excluded``) is not required.
        """
        required = required and not excluded
        if part.file:
            return PartSpec(
                plan=PartPlan(name, repeated=part.repeated), file=True, required=required, excluded=excluded
            )
        plan = self._part_plan(name, value, part)
        bound = (
            TypeUseBinding(body.id, "not_generated", None, None)
            if value is None
            else TypeUseBinding(body.id, "bound", self.wire.kinds.tables.member_kind(value)[1], None)
        )
        return PartSpec(
            plan=plan, use=_part_use(body, location, name or None, bound), required=required, excluded=excluded
        )

    def _part_plans(self, use: TypeUseBinding | None) -> tuple[tuple[PartPlan, ...], PartPlan | None]:
        """Return how the parts of a multipart response are read: each member's kind, then any other part's."""
        if use is None or use.schema is None:
            return (), None
        parts = _parts(use)
        declared = dict(parts.members)
        plans = tuple(
            self._part_plan(name, None if (facts := member.model_facts) is None else facts.type, declared[name])
            for name, _, member in property_members(use.members)
        )
        if (declared_extra := parts.extra) == "closed":
            return plans, None
        if (extras := form_extras(self.wire.kinds, use)) is not None:
            return plans, PartPlan("", extras.kind or "json", repeated=extras.repeated)
        untyped = PartPlan("")
        return plans, self._part_plan("", None, declared_extra) if isinstance(declared_extra, PartSchema) else untyped

    def _part_plan(self, name: str, value: TypeView | None, part: PartSchema) -> PartPlan:
        """Return how one member's parts are read: text of its type's kind, or JSON, repeated as its type says.

        A member no type is bound for is read as JSON, one part for each item when its schema is an array.
        """
        kind, _, repeated = (None, None, part.repeated) if value is None else self.wire.kinds.tables.member_kind(value)
        return PartPlan(name, kind or "json", repeated=repeated)

    def body(
        self, operation: OperationContract, declaration: WireDeclaration, setting: ClientOperationConfig | None
    ) -> BodySpec:
        """Plan a request body: its media and the media a call without media_type sends, never a media range."""
        media = self.media_list(operation, declaration, request=True)
        declared = [item.media_type for item in media]
        default = None if len(declared) != 1 or media_range(declared[0]) else declared[0]
        if setting is not None and setting.request_media_type is not None:
            default = normalize_media_type(setting.request_media_type)
            if default not in declared or media_range(default):
                message = (
                    f"The request media type {stable_repr(default)} of {label(operation)} is not a declared concrete "
                    "type"
                )
                self.problems.append(_problem("E_CONFIG_VALUE", message, operation.id.use_site, "operations"))
        return BodySpec(required=is_required(declaration), media=media, default=default)

    def media_list(
        self, operation: OperationContract, declaration: WireDeclaration, *, request: bool
    ) -> tuple[MediaSpec, ...]:
        """Return the declared media of a body or response, rejecting media types that normalize alike."""
        media = tuple(self.media(operation, child, request=request) for child in children_of(declaration, "media"))
        self.problems.extend(
            _problem(
                "E_NAME_COLLISION",
                f"Several media types of {label(operation)} normalize to {stable_repr(media_type)}",
                declaration.use_site,
                operation=operation,
            )
            for media_type, count in Counter(item.media_type for item in media).items()
            if count > 1
        )
        return media

    def response(
        self, operation: OperationContract, declaration: WireDeclaration, configured: tuple[int, ...]
    ) -> ResponseSpec:
        """Plan one declared response and classify it as a possible success or error."""
        status = declaration.name or ""
        headers = self._headers(declaration)
        self.problems.extend(
            _problem(
                "E_NAME_COLLISION",
                f"Several headers of the {status} response of {label(operation)} are named {stable_repr(name)}",
                declaration.use_site,
                operation=operation,
            )
            for name, count in Counter(header.name.lower() for header in headers).items()
            if count > 1
        )
        return ResponseSpec(
            status=status,
            media=self.media_list(operation, declaration, request=False),
            headers=headers,
            success=_success(status, configured),
            error=_error(status),
            bodyless=response_bodyless(operation, status),
        )

    def check_statuses(
        self, operation: OperationContract, responses: tuple[ResponseSpec, ...], success_statuses: tuple[int, ...]
    ) -> None:
        """Require every configured success status to select a declared response."""
        keys = {response.status for response in responses}
        self.problems.extend(
            _problem(
                "E_CONFIG_VALUE",
                f"The success status {status} of {label(operation)} selects no declared response",
                operation.id.use_site,
                "operations",
            )
            for status in success_statuses
            if status_key(status, keys) is None
        )

    def response_media(
        self,
        operation: OperationContract,
        responses: tuple[ResponseSpec, ...],
        setting: ClientOperationConfig | None,
    ) -> str | None:
        """Return the configured success media type, which must be a concrete media of a success body."""
        if setting is None or setting.response_media_type is None:
            return None
        media_type = normalize_media_type(setting.response_media_type)
        if media_type not in success_media(responses):
            message = (
                f"The response media type {stable_repr(media_type)} of {label(operation)} is not a declared success "
                "media"
            )
            self.problems.append(_problem("E_CONFIG_VALUE", message, operation.id.use_site, "operations"))
        return media_type

    def servers(self, operation: OperationContract) -> tuple[ServerSpec, ...]:
        """Resolve the operation's effective servers to absolute URL templates.

        An operation without servers has the default base URL, or else `/`, as its one server without variables.
        """
        entries = _servers(operation_literal(operation, "servers"))
        if entries is None:
            message = f"The servers of {label(operation)} are not server objects"
            self.problems.append(_problem("E_BASE_URL", message, operation.id.use_site))
            return ()
        if not entries:
            entries = ((self.config.default_base_url or "/", ()),)
        document = (
            operation.declaration.location.document
            if operation.servers_declared
            else self.request.batch.documents[0].id
        )
        source = self.documents[document]
        base = self.config.server_base_url or (source if urlsplit(source).scheme in HTTP_SCHEMES else "")
        resolved: list[ServerSpec] = []
        for url, variables in entries:
            spec = ServerSpec(
                url=url if absolute(_defaulted(url, variables)) else urljoin(base, url), variables=variables
            )
            if not absolute(_defaulted(spec.url, variables)) or not _declared(spec.url, variables):
                message = f"A server of {label(operation)} does not resolve to an absolute http or https URL"
                self.problems.append(_problem("E_BASE_URL", message, operation.id.use_site))
            resolved.append(spec)
        return tuple(resolved)

    def _resource_pascal(self, namespace: str) -> str:
        """Return the PascalCase name of a resource namespace: the class name of each of its parts, joined."""
        return "".join(map(self.names.pascal, _namespace_parts(namespace)))

    def resources(self, specs: tuple[OperationSpec, ...]) -> tuple[ResourceSpec, ...]:
        """Group operations by namespace, with every parent namespace, and check the names each resource holds."""
        members: dict[str, list[OperationSpec]] = {}
        for spec in specs:
            for namespace in _opened(spec.resource):
                members.setdefault(namespace, [])
            members[spec.resource].append(spec)
        children: dict[str, list[str]] = {namespace: [] for namespace in members}
        for namespace in members:
            if "." in namespace:
                children[namespace.rpartition(".")[0]].append(namespace)
        folded: dict[str, list[str]] = {}
        for namespace in members:
            folded.setdefault(fold_key(namespace, self.names.python_version), []).append(namespace)
        self.problems.extend(
            _problem(
                "E_NAME_COLLISION",
                f"The resource namespaces {', '.join(map(stable_repr, spellings))} differ only by case, which their "
                "directories cannot; name them explicitly",
            )
            for spellings in folded.values()
            if len(spellings) > 1
        )
        return tuple(
            ResourceSpec(
                namespace=namespace,
                operations=tuple(operations),
                children=tuple(children[namespace]),
                pascal=self._resource_pascal(namespace),
            )
            for namespace, operations in members.items()
        )


def _namespace_parts(namespace: str) -> tuple[str, ...]:
    """Return the names of a dotted resource namespace."""
    return tuple(namespace.split("."))


def _opened(namespace: str) -> Iterator[str]:
    """Yield each namespace a resource namespace opens, its outermost first and itself last."""
    parts = _namespace_parts(namespace)
    for size in range(1, len(parts) + 1):
        yield ".".join(parts[:size])


def _default(use: TypeUseBinding | None, argument: TypeView | None) -> LiteralScalar | None:
    """Return the default the schema of a builtin scalar argument, or one or None, declares when it is of its type."""
    if argument is None or use is None:
        return None
    if len(members := present(argument)) != 1:
        return None
    scalar = members[0].base if isinstance(members[0], ConstructorType) else members[0]
    if not isinstance(scalar, BuiltinType):
        return None
    literal = use.default
    return literal if literal is not None and literal.kind in _DEFAULTS.get(scalar.name, ()) else None


def _success_statuses(responses: tuple[ResponseSpec, ...], configured: tuple[int, ...]) -> tuple[int, ...]:
    """Return the non-2xx statuses an operation's calls take as a success: the configured ones and its exact keys'.

    An exact key outside 2xx is a success only as `_success` decides it: a configured status, or a declared 304.
    """
    declared = (
        exact
        for response in responses
        if response.success and (exact := exact_status(response.status)) is not None and exact not in SUCCESS_STATUSES
    )
    return tuple(dict.fromkeys((*configured, *declared)))


def _success(status: str, configured: tuple[int, ...]) -> bool:
    """Return whether a declared response key is a success: 2xx, default, a configured status's key or range, or 304.

    A 304 answers a conditional request with the stored representation being current, so a response declared under the
    exact key 304 is a result rather than a failure. Only that exact key is: the 3XX range and a declared redirect are
    no answer, unless a configured status selects them.
    """
    if status in {"default", "2XX", str(NOT_MODIFIED)} or (
        (exact := exact_status(status)) is not None and exact in SUCCESS_STATUSES
    ):
        return True
    return any(status in {str(item), range_key(item)} for item in configured)


def _error(status: str) -> bool:
    return status in {"default", "4XX", "5XX"} or (
        (exact := exact_status(status)) is not None and exact in ERROR_STATUSES
    )


def success_response(operation: OperationSpec, status: int) -> ResponseSpec | None:
    """Return the success response a success status selects, by its exact key, its hundreds range, or default, or None.

    A success status is a 2XX one or one the operation configures as a success.
    """
    if not (status in SUCCESS_STATUSES or status in operation.success_statuses):
        return None
    return declaring(status, {response.status: response for response in operation.responses if response.success})


def success_media(responses: tuple[ResponseSpec, ...]) -> tuple[str, ...]:
    """Return the concrete media types of every success body, in response and media order without repeats.

    Media ranges such as image/* are left out, since a call never names one.
    """
    return tuple(
        dict.fromkeys(
            media.media_type
            for response in responses
            if response.success and not response.bodyless
            for media in response.media
            if not media_range(media.media_type)
        )
    )


def reachable(concrete: str, media: tuple[str, ...]) -> tuple[str, ...]:
    """Return the media type of one response a concrete type dispatches to: itself, then type/*, then */*."""
    return tuple(found for found in (most_specific(concrete, media),) if found is not None)


def _unsupported(kind: MediaKind, essence: str, use: TypeUseBinding | None, *, request: bool) -> str | None:
    """Return why a media type cannot be sent or read yet, or None when it can.

    Multipart without a schema is sent as form-data parts and read as bytes of any multipart media; with a
    schema, only form-data maps its parts to the schema's members, which must be an object's, or those of a union of
    objects that agree on the parts of each property (`PartFacts.object`).
    """
    if kind != "multipart":
        return None
    if use is None or use.schema is None:
        return None if essence == _FORM_DATA or not request else "is not supported yet"
    if essence != _FORM_DATA:
        return "is not supported yet"
    return (
        None
        if _parts(use).object
        else "needs an object schema, or objects that agree on the parts of each property, to be sent as parts"
    )


def _parts(use: TypeUseBinding | None) -> PartFacts:
    """Return what the schema of a multipart body or response says of its parts, nothing for one without a schema."""
    return _UNDECLARED if use is None or use.parts is None else use.parts


def _members(use: TypeUseBinding) -> list[tuple[str, SourceLocation, ModelFieldFacts]]:
    """Return the members of a form-data use as its model declares them, allOf branches included."""
    return [
        (name, schema, facts)
        for name, schema, member in property_members(use.members)
        if member.exclusion is None and (facts := member.model_facts) is not None
    ]


def schema_use(
    schemas: Mapping[tuple[SourceDocumentId, str, Direction], TypeUseBinding],
    location: SourceLocation,
    direction: Direction,
    referenced: SourceLocation | None = None,
) -> TypeUseBinding | None:
    """Return the use a schema is read or sent by in a body's direction.

    The direction's own use comes first, at the schema or else at the `referenced` schema it resolves to, since a split
    model's request and response variants are recorded where it is declared; the schema's neutral use comes last.
    """
    key = (location.document, location.pointer)
    return (
        schemas.get((*key, direction))
        or (None if referenced is None else schemas.get((referenced.document, referenced.pointer, direction)))
        or schemas.get((*key, "neutral"))
    )


def _part_use(
    body: TypeUseBinding, location: SourceLocation, name: str | None, bound: TypeUseBinding
) -> TypeUseBinding:
    """Return the type use of one part of a body: the body's use at the part's schema, bound as `bound` is."""
    return TypeUseBinding(
        id=replace(body.id, use_site=location, schema_site=location, name=name),
        state=bound.state,
        type=bound.type,
        reason=bound.reason,
        schema=location,
    )


def _encoded(media: WireDeclaration) -> WireDeclaration | None:
    """Return the first encoding of a multipart response, which no builtin reader applies."""
    return next(
        (
            child
            for child in children_of(media, "encoding")
            if (
                bool(child.children)
                or fact(child, "contentType") is not None
                or fact(child, "style") not in {None, "form"}
                or fact(child, "explode") is False
                or fact(child, "allowReserved") is True
            )
        ),
        None,
    )


def _servers(
    value: FrozenLiteral | None,
) -> tuple[tuple[str, tuple[tuple[str, str, tuple[str, ...]], ...]], ...] | None:
    if value is None:
        return ()
    entries = _plain(value)
    return all_or_none(map(_server, entries)) if _is_tuple(entries) else None


def _server(entry: object) -> tuple[str, tuple[tuple[str, str, tuple[str, ...]], ...]] | None:
    if not _is_dict(entry) or not isinstance(url := entry.get("url"), str):
        return None
    return None if (variables := _variables(entry.get("variables", {}))) is None else (url, variables)


def _variables(value: object) -> tuple[tuple[str, str, tuple[str, ...]], ...] | None:
    return all_or_none(starmap(_variable, value.items())) if _is_dict(value) else None


def _variable(name: object, variable: object) -> tuple[str, str, tuple[str, ...]] | None:
    if not isinstance(name, str) or not _is_dict(variable) or not isinstance(default := variable.get("default"), str):
        return None
    return (name, default, enum) if _strings(enum := variable.get("enum", ())) else None


def _defaulted(url: str, variables: tuple[tuple[str, str, tuple[str, ...]], ...]) -> str:
    defaults = {name: default for name, default, _ in variables}
    return PATH_PLACEHOLDER.sub(lambda match: defaults.get(match[1], match[0]), url)


def _declared(url: str, variables: tuple[tuple[str, str, tuple[str, ...]], ...]) -> bool:
    return set(PATH_PLACEHOLDER.findall(url)) <= {name for name, _, _ in variables}


def member_parts(media: MediaSpec) -> tuple[PartSpec, ...]:
    """Return the plans of a body or response sent or read as parts: each declared member, then any other part."""
    return (*(media.members or ()), *(() if media.extra is None else (media.extra,)))


def part_uses(plan: ClientPlan) -> Iterator[TypeUseBinding]:
    """Yield the type use of each part holding no files, of every body or response sent or read as parts."""
    for spec in plan.operations:
        media = (
            *(() if spec.body is None else spec.body.media),
            *(item for response in spec.responses if not response.bodyless for item in response.media),
        )
        yield from (part.use for item in media for part in member_parts(item) if part.use is not None)


def _coded(media: MediaSpec) -> TypeUseBinding | None:
    """Return the type use whose codec reads or writes a body, unless the body is sent or read as parts."""
    return None if media.members is not None else coded_use(media.kind, media.use)


def plan_uses(plan: ClientPlan) -> Iterator[TypeUseId]:
    """Yield every type use whose codec the client binds: parameters, bodies or their parts, responses, and headers."""
    for spec in plan.operations:
        yield from (parameter.use.id for parameter in spec.parameters if parameter.use is not None)
        if spec.body is not None:
            yield from (use.id for media in spec.body.media if (use := _coded(media)) is not None)
        for response in spec.responses:
            if not response.bodyless:
                yield from (use.id for media in response.media if (use := _coded(media)) is not None)
            yield from (header.use.id for header in response.headers if header.use is not None)
    yield from (use.id for use in part_uses(plan))


def encoding_header_uses(request: TargetRequest) -> Iterator[TypeUseId]:
    """Yield the uses of the headers the encodings of the selected operations' request bodies declare."""
    for operation in request.operations:
        yield from (use for header in encoding_headers(operation) for use in type_uses(header))


def style_uses(request: TargetRequest) -> Iterator[tuple[TypeUseId, tuple[WireDeclaration, ...]]]:
    """Yield the uses of the selected operations' form-data request bodies with the encodings that give a style.

    OpenAPI 3.0 gives none: it ignores a style for multipart/form-data.
    """
    versions = request.batch.versions
    for operation in request.operations:
        for media in request_media(operation):
            if _essence(media.name or "") == _FORM_DATA and (
                encodings := tuple(
                    child for child in children_of(media, "encoding") if form_styled(child, versions, multipart=True)
                )
            ):
                yield from ((use, encodings) for use in media.schemas)


def form_uses(request: TargetRequest) -> Iterator[tuple[TypeUseId, tuple[WireDeclaration, ...]]]:
    """Yield the uses of the URL-encoded bodies and responses of the selected operations, which need member plans.

    Each use comes with the encodings of its request body media; a response's encodings do not apply.
    """
    for operation in request.operations:
        declarations = (*(() if operation.request_body is None else (operation.request_body,)), *operation.responses)
        for declaration in declarations:
            for child in children_of(declaration, "media"):
                if _form(child.name or ""):
                    encodings = tuple(
                        item for item in children_of(child, "encoding") if declaration.kind == "request_body"
                    )
                    yield from ((use, encodings) for use in child.schemas)


def _form(media_type: str) -> bool:
    return media_kind(_essence(media_type)) == "form"


def _essence(media_type: str) -> str:
    return essence(normalized(media_type) or "")
