"""Plan the server-sent event and NDJSON stream helpers of a client target and the checks they must pass.

A stream helper decodes the JSON data of each event, or record, by the schema its discriminator maps it to. Each schema
is bound as a use of the helper's stream response at the schema's location, typed as the schema's own value use, so its
codec reads a received value; these uses join the codec plan before it is made, as the parts of a body do. A helper that
declares resumption is checked against the operation it reopens the stream with: where its cursor and bindings are
written, what they read, and the stream response the reopen must declare.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, cast

from datamodel_code_generator._api_types import APIGenerationError, Diagnostic, OperationRef, SchemaRef
from datamodel_code_generator._client.config import OPTION_PREFIX
from datamodel_code_generator._client.naming import HELPER_KINDS
from datamodel_code_generator._client.pagination import (
    _label,
    _Pages,
    _problem,
    _target_key,
)
from datamodel_code_generator._client.plan import STREAM_MEDIA, STREAMED, schema_use, success_media
from datamodel_code_generator._client.polling import _Polls, _Source
from datamodel_code_generator._client.protocol_plan import HelperPlanner, Protocols, missing_schema
from datamodel_code_generator._client.protocols import Helper, Link, _collides
from datamodel_code_generator._message_text import english_list
from datamodel_code_generator._runtime.model_codecs.media import essence
from datamodel_code_generator._runtime.model_codecs.parameters import parameter_key
from datamodel_code_generator._target_contract import DeclarationId, TypeUseBinding, TypeUseId
from datamodel_code_generator._target_naming import fold_key
from datamodel_code_generator.python_literal import stable_repr

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping

    from datamodel_code_generator._api_generation import TargetRequest
    from datamodel_code_generator._client.plan import ClientPlan, OperationSpec, ResponseSpec
    from datamodel_code_generator._target_contract import Direction, SourceLocation

__all__ = ("StreamSpec", "discriminator", "item_protocols", "plan_streams", "stream_only", "stream_uses")

_TARGETS: Final = {"body": "the request body", "querystring": "a querystring"}
_NEWLINE_ENDED: Final = frozenset(("application/ndjson", "application/x-ndjson"))
"""The NDJSON media types whose every record, the last too, ends with a line feed, as NDJSON requires."""


@dataclass(frozen=True, slots=True, kw_only=True)
class StreamSpec:
    """A stream helper ready to render: its operation and stream media, and each event and error schema's use.

    `media` is the event stream or NDJSON media type the operation declares in `response`, which the helper requests.
    An event's key is its discriminator value, None for a helper with one event schema. A helper declaring resumption
    reopens its stream with `reopen`, requesting the `reopen_media` its `reopen_response` declares. An SSE helper of
    an `itemSchema` decodes each event's `fields`, its parsed fields as one JSON object, instead of its data, and one
    without event schemas gives each event's data as text.
    """

    helper: Helper
    operation: OperationSpec
    media: str
    response: ResponseSpec
    events: tuple[tuple[str | None, TypeUseBinding], ...]
    errors: tuple[tuple[str, TypeUseBinding], ...]
    reopen: OperationSpec | None = None
    reopen_response: ResponseSpec | None = None
    reopen_media: str | None = None
    fields: bool = False

    @property
    def own(self) -> bool:
        """Return whether the helper reopens its stream with its own operation, repeating the caller's request."""
        return self.reopen is not None and self.reopen.contract.id == self.operation.contract.id

    @property
    def uses(self) -> tuple[TypeUseBinding, ...]:
        """Return the use of every event and error schema, in order."""
        return (*(use for _, use in self.events), *(use for _, use in self.errors))

    @property
    def keeps_unknown(self) -> bool:
        """Return whether the helper gives an event of a type its mapping lacks as an UnknownEvent, not an error."""
        return self.helper.tree["unknown"] == "raw"


def _item_helper(
    spec: OperationSpec, media: str, item: TypeUseBinding | None, request: TargetRequest
) -> tuple[Helper, dict[SchemaRef, tuple[str, SourceLocation]]]:
    """Return the stream helper of an operation's media whose `itemSchema` types `item`, and its schema's place.

    An event stream without an item schema, `item` None, gets an SSE helper without an event schema, which gives each
    event's data as text. A JSON Lines body may end without a line feed, which NDJSON requires after its last record.
    """
    kind = "sse" if essence(media) in STREAM_MEDIA["sse"] else "ndjson"
    places: dict[SchemaRef, tuple[str, SourceLocation]] = {}
    if item is not None:
        location = item.id.schema_site
        document = request.documents.pointers[location.document]
        places[SchemaRef(pointer=location.pointer, document=document)] = (document, location)
    reference = OperationRef(pointer=spec.contract.id.use_site.pointer)
    at = f"operations[{reference.pointer!r}]"
    ended = essence(media) in _NEWLINE_ENDED
    final = {} if kind == "sse" else {"final_line": "require_newline" if ended else "allow_eof"}
    tree = {
        "kind": kind,
        "enabled": True,
        "operation": reference,
        "media": media,
        "event_schema": next(iter(places), None),
        "completion": {"kind": "eof"},
        **final,
        "unknown": "error",
        "error_events": {},
        "resume": {"enabled": False},
        "fields": kind == "sse" and item is not None,
    }
    helper = Helper(
        name=f"{spec.resource}.{spec.name}",
        kind=kind,
        enabled=True,
        at=at,
        tree=tree,
        links=(Link(at=f"{at}.operation", ref=reference),),
        schemas=tuple((f"{at}.event_schema", schema) for schema in places),
    )
    return helper, places


def item_protocols(protocols: Protocols | None, plan: ClientPlan, request: TargetRequest) -> Protocols | None:
    """Return the helpers with a stream helper of each operation whose response streams items or events.

    An operation's first success response media that a stream helper reads and whose item schema the models type
    (`MediaSpec.item`) gives an SSE or NDJSON helper of that media, as an AsyncAPI channel gives one: it decodes each
    item by that schema until the body ends, an SSE event as its parsed fields (OpenAPI 3.2 types the event, whose
    data is a string), and is named after the operation's method, `<resource>.<method>`. An event stream without an
    item schema (`MediaSpec.events`), whose `schema` describes the whole body, gives one that reads each event's data
    as text. An operation that a declared SSE or NDJSON helper names keeps only the declared ones, and a declared
    helper whose name another helper's contains, or that contains another's, is refused.
    """
    declared = () if protocols is None else protocols.helpers
    streamed = {
        protocols.operations[helper.links[0].ref].id
        for helper in declared
        if protocols is not None and helper.kind in STREAM_MEDIA
    }
    helpers: list[Helper] = []
    operations = {} if protocols is None else dict(protocols.operations)
    documents = {} if protocols is None else dict(protocols.documents)
    locations = {} if protocols is None else dict(protocols.locations)
    for spec in plan.operations:
        found = next(
            (
                (media.media_type, media.item)
                for response in spec.responses
                if response.success
                for media in response.media
                if media.item is not None or media.events
            ),
            None,
        )
        if found is None or spec.contract.id in streamed:
            continue
        media, item = found
        helper, places = _item_helper(spec, media, item, request)
        operations[helper.links[0].ref] = spec.contract
        documents.update((schema, document) for schema, (document, _) in places.items())
        locations.update((schema, location) for schema, (_, location) in places.items())
        helpers.append(helper)
    if not helpers:
        return protocols
    version = request.model_config.target_python_version
    if refused := [
        Diagnostic(
            code="E_NAME_COLLISION",
            severity="error",
            stage="config",
            message=(
                f"The helper name {stable_repr(helper.name)} collides with {stable_repr(item.name)}, the stream helper "
                f"of {'an itemSchema' if item.schemas else 'an event stream'} response"
            ),
            option_path=helper.at,
        )
        for helper in declared
        for item in helpers
        if _collides(fold_key(helper.name, version), fold_key(item.name, version))
    ]:
        raise APIGenerationError(tuple(refused), option_prefix=OPTION_PREFIX)
    return Protocols(
        helpers=(*declared, *helpers),
        operations=operations,
        documents=documents,
        locations=locations,
        python_version=version,
    )


def discriminator(helper: Helper) -> Mapping[str, Any] | None:
    """Return the selector an SSE, NDJSON, or webhook helper routes its events by, None for one event schema."""
    schema = helper.tree["event_schema"]
    return schema["discriminator"] if isinstance(schema, dict) else None


def _events(helper: Helper) -> Iterator[tuple[str, str | None, SchemaRef]]:
    """Yield where each event schema of a helper is set, its discriminator value, None for the only one, and itself."""
    at, schema = f"{helper.at}.event_schema", helper.tree["event_schema"]
    if schema is None:
        return
    if discriminator(helper) is None:
        yield at, None, schema
        return
    for key, reference in schema["mapping"].items():
        yield f"{at}.mapping[{stable_repr(key)}]", key, reference


def _errors(helper: Helper) -> Iterator[tuple[str, str, SchemaRef]]:
    """Yield where each error event schema of a helper is set, its discriminator value, and itself."""
    for key, reference in helper.tree["error_events"].items():
        yield f"{helper.at}.error_events[{stable_repr(key)}]", key, reference


def stream_only(spec: OperationSpec) -> bool:
    """Return whether every success body of an operation is an event stream or NDJSON, which a stream helper reads."""
    return bool(media := success_media(spec.responses)) and all(essence(item) in STREAMED for item in media)


def _stream_response(spec: OperationSpec, bare: str) -> ResponseSpec | None:
    """Return the first success response of an operation that declares a media type, whatever its parameters."""
    return next(
        (
            response
            for response in spec.responses
            if response.success and any(essence(item.media_type) == bare for item in response.media)
        ),
        None,
    )


def _media_problem(helper: Helper) -> str | None:
    """Return why a helper's media type does not fit its kind, an event stream for SSE and JSON lines for NDJSON."""
    media, accepted = helper.tree["media"], STREAM_MEDIA[helper.kind]
    if essence(media) in accepted:
        return None
    expected = accepted[0] if len(accepted) == 1 else f"one of {english_list(accepted, 'or', 'serial')}"
    return f"The media type {stable_repr(media)} of {stable_repr(helper.name)} is not {expected}"


class _Streams(HelperPlanner):
    """Check every enabled stream helper against its operation and bind the schemas of its events."""

    def locations(
        self,
        helper: Helper,
        spec: OperationSpec,
        references: Iterable[tuple[str, str, SchemaRef]],
        problems: list[Diagnostic],
    ) -> dict[str, SourceLocation]:
        """Return the location of each schema reference by its key, refusing where it is set one its document lacks."""
        locations: dict[str, SourceLocation] = {}
        for key, where, reference in references:
            if (location := self.location(reference)) is None:
                message = missing_schema(helper, "schema", reference)
                problems.append(_problem("E_CONFIG_VALUE", "config", where, message, spec))
            else:
                locations[key] = location
        return locations

    def bind(
        self,
        spec: OperationSpec,
        location: SourceLocation,
        direction: Direction,
        media: str,
        status: str | None = None,
    ) -> TypeUseBinding:
        """Return the use that reads or sends a schema as its operation's body, bound as the schema's value use is."""
        schema = schema_use(self.facts.schemas, location, direction)
        use = TypeUseId(
            owner=spec.contract.id,
            role="request_body" if direction == "request" else "response_body",
            use_site=location,
            schema_site=location,
            declaration=DeclarationId(location) if schema is None else schema.id.declaration,
            direction=direction,
            status=status,
            media=media,
        )
        if schema is None:
            return TypeUseBinding(use, "not_generated", None, None, schema=location)
        return TypeUseBinding(use, schema.state, schema.type, schema.reason, schema=location)

    def helper(self, helper: Helper, spec: OperationSpec) -> tuple[StreamSpec | None, list[Diagnostic]]:
        """Check one enabled helper's settings against its operation, and bind its schemas when every check passes.

        A helper declaring resumption also needs a success response of its media type from the operation it reopens
        its stream with.
        """
        tree = helper.tree
        at, name, label = helper.at, helper.name, HELPER_KINDS[helper.kind].label
        reopen = next((self.spec(link.ref) for link in helper.links[1:]), None)
        bare = essence(tree["media"])
        problems: list[Diagnostic] = []
        response = reopened = None
        if (message := _media_problem(helper)) is not None:
            problems.append(_problem("E_CONFIG_VALUE", "config", f"{at}.media", message, spec))
        else:
            if (response := _stream_response(spec, bare)) is None:
                message = (
                    f"{_label(spec)} declares no {bare} success response for the {label} helper {stable_repr(name)}"
                )
                problems.append(_problem("E_CONFIG_VALUE", "config", f"{at}.operation", message, spec))
            if reopen is not None and (reopened := _stream_response(reopen, bare)) is None:
                message = (
                    f"{_label(reopen)} declares no {bare} success response for the {label} helper {stable_repr(name)} "
                    "to reopen its stream with"
                )
                where = f"{at}.resume.reopen_operation"
                problems.append(_problem("E_CONFIG_VALUE", "config", where, message, reopen))
        problems.extend(self.terminal(helper, spec))
        references = ((where, where, reference) for where, _, reference in (*_events(helper), *_errors(helper)))
        locations = self.locations(helper, spec, references, problems)
        if problems or response is None:
            return None, problems
        media = next(item.media_type for item in response.media if essence(item.media_type) == bare)
        bound = {
            where: self.bind(spec, place, "response", media, response.status) for where, place in locations.items()
        }
        return StreamSpec(
            helper=helper,
            operation=spec,
            media=media,
            response=response,
            reopen=reopen,
            reopen_response=reopened,
            reopen_media=None
            if reopened is None
            else next(item.media_type for item in reopened.media if essence(item.media_type) == bare),
            events=tuple((key, bound[where]) for where, key, _ in _events(helper)),
            errors=tuple((key, bound[where]) for where, key, _ in _errors(helper)),
            fields=tree.get("fields", False),
        ), problems

    @staticmethod
    def terminal(helper: Helper, spec: OperationSpec) -> Iterator[Diagnostic]:
        """Refuse a completion event type that the event type discriminator also maps to an event or an error."""
        completion, selector = helper.tree["completion"], discriminator(helper)
        if completion["kind"] != "event_type" or selector is None or selector["from"] != "event_type":
            return
        value, events = completion["value"], {key for _, key, _ in _events(helper)}
        for setting, keys in (("event_schema.mapping", events), ("error_events", helper.tree["error_events"])):
            if value in keys:
                where = f"{helper.at}.completion.value"
                message = (
                    f"The completion event type {stable_repr(value)} of {stable_repr(helper.name)} is also a key of "
                    f"its {setting}"
                )
                yield _problem("E_CONFIG_CONFLICT", "config", where, message, spec)


def stream_uses(
    streams: _Streams | None,
) -> tuple[tuple[StreamSpec, ...], tuple[TypeUseBinding, ...], dict[str, list[Diagnostic]]]:
    """Check every enabled stream helper before its codecs are planned, returning the helpers, uses, and problems.

    Each use appears once, however many helpers decode its schema from the same response.
    """
    if streams is None:
        return (), (), {}
    return streams.coded(STREAM_MEDIA, streams.helper)


def plan_streams(
    specs: tuple[StreamSpec, ...], polls: _Polls | None, problems: dict[str, list[Diagnostic]]
) -> tuple[StreamSpec, ...]:
    """Plan every stream helper whose events have native codecs and whose body discriminator each schema declares.

    A helper declaring resumption also needs its cursor, bindings, and expiry to fit. The problems found are added to
    each helper's.
    """
    if polls is None or not specs:
        return ()
    pages = polls.pages
    planned: list[StreamSpec] = []
    for spec in specs:
        helper = spec.helper
        found = problems[helper.name]
        found.extend(_discriminated(helper, spec, pages))
        found.extend(_resumed(helper, spec, pages, polls))
        if not found:
            planned.append(spec)
    return tuple(planned)


def _resumed(helper: Helper, spec: StreamSpec, pages: _Pages, polls: _Polls) -> Iterator[Diagnostic]:
    """Check a declared resumption: its cursor and where it is written, its bindings, and the expiry it reads.

    The bindings read the stream responses, the open one for `initial` and the latest open or reopen one for
    `previous`, whose bodies are the stream, so only their headers and status give a value. A reopen with another
    operation sends only what is written, so it must write each of that operation's required parameters and body.
    """
    if (reopen := spec.reopen) is None:
        return
    resume, at = helper.tree["resume"], f"{helper.at}.resume"
    opened = _Source(spec.operation, spec.response, None)
    reopened = _Source(reopen, cast("ResponseSpec", spec.reopen_response), None)
    yield from _cursor(helper, spec, reopen, pages)
    written = ((_target_key(resume["write"]), "cursor"),)
    sources = {"initial": [opened], "previous": [opened, reopened]}
    bindings = resume["bindings"]
    yield from polls.bindings(
        helper, reopen, bindings, f"{at}.bindings", sources, "binding", written=written, complete=not spec.own
    )
    if (read := resume.get("expires_at")) is None:
        return
    where = f"{at}.expires_at"
    if read["from"] != "header":
        message = (
            f"The expiry of {stable_repr(helper.name)} reads a {read['from']}, where only a header of a stream gives "
            "one"
        )
        yield _problem("E_CONFIG_VALUE", "config", where, message, spec.operation)
    elif isinstance(found := polls.read(helper, [opened], read, where, "expiry"), Diagnostic):
        yield found


def _cursor(helper: Helper, spec: StreamSpec, reopen: OperationSpec, pages: _Pages) -> Iterator[Diagnostic]:
    """Check a resumption's cursor: what it reads from the events, and where it is written, the types it accepts.

    A cursor is never written where a request carries credentials, nor to a path parameter, and one that can be
    cleared, an SSE event ID or a body cursor whose null clears it, only to an optional header or query parameter, which
    a reopen then omits.
    """
    resume, name, label = helper.tree["resume"], helper.name, _label(reopen)
    at, write, cursor = f"{helper.at}.resume", helper.tree["resume"]["write"], helper.tree["resume"]["cursor"]
    where, place = f"{at}.write", f"the {write['in']} parameter {stable_repr(write.get('name'))} of {label}"
    if (secret := pages.credential(helper, reopen, write, where, "cursor")) is not None:
        yield secret
        return
    if write["in"] == "path":
        message = f"The cursor of {stable_repr(name)} is written to {place}, which is not supported yet"
        yield _problem("E_CLIENT_UNSUPPORTED", "target", where, message, reopen)
        return
    if cursor == "event_id" or resume["null"] == "clear":
        if write["in"] not in {"header", "query"}:
            message = (
                f"The cursor of {stable_repr(name)} can be cleared, which only a header or query parameter can omit; "
                f"writing it to {_TARGETS[write['in']]} of {label} is not supported yet"
            )
            yield _problem("E_CLIENT_UNSUPPORTED", "target", where, message, reopen)
            return
        key = _target_key(write)
        if any(item.required and parameter_key(item.location, item.wire_name) == key for item in reopen.parameters):
            message = f"The cursor of {stable_repr(name)} can be cleared, which {place}, a required one, cannot omit"
            yield _problem("E_CONFIG_VALUE", "config", where, message, reopen)
            return
    if cursor == "event_id":
        types: frozenset[str] | None = frozenset({"string"})
    else:
        found = _read(helper, spec, cursor, pages)
        if isinstance(found, Diagnostic):
            yield found
            return
        types = found
    yield from pages.fits(helper, reopen, write, types, where, "cursor", null=False)


def _read(
    helper: Helper, spec: StreamSpec, cursor: Mapping[str, Any], pages: _Pages
) -> frozenset[str] | Diagnostic | None:
    """Return the JSON types a body cursor reads from the events, or why it reads none.

    Every event schema must declare the property under `missing: error`, and at least one under `inherit`.
    """
    name, at = helper.name, f"{helper.at}.resume.cursor"
    if cursor["from"] != "body":
        message = (
            f"The cursor of {stable_repr(name)} reads a {cursor['from']}, where only a body pointer reads an event's "
            "cursor"
        )
        return _problem("E_CONFIG_VALUE", "config", at, message, spec.operation)
    pointer, inherit = cursor["pointer"], helper.tree["resume"]["missing"] == "inherit"
    found: set[str] | None = set()
    declared = False
    for _, use in spec.events:
        location = cast("SourceLocation", use.schema)
        if (types := pages.declared(use.type, pointer)) == "absent":
            if inherit:
                continue
            message = (
                f"The cursor pointer {stable_repr(pointer)} of {stable_repr(name)} names no property of "
                f"{stable_repr(location.pointer)}"
            )
            return _problem("E_CONFIG_VALUE", "config", f"{at}.pointer", message, spec.operation)
        declared = True
        found = None if types is None or found is None else found | types
    if not declared:
        message = (
            f"The cursor pointer {stable_repr(pointer)} of {stable_repr(name)} names no property of any event schema"
        )
        return _problem("E_CONFIG_VALUE", "config", f"{at}.pointer", message, spec.operation)
    return None if found is None else frozenset(found)


def _discriminated(helper: Helper, spec: StreamSpec, pages: _Pages) -> Iterator[Diagnostic]:
    """Refuse a schema that does not declare its body discriminator as a property whose values can be strings."""
    if (selector := discriminator(helper)) is None or selector["from"] != "body":
        return
    pointer, where = selector["pointer"], f"{helper.at}.event_schema.discriminator.pointer"
    for location, value in {use.schema: use.type for use in spec.uses if use.schema is not None}.items():
        label = location.pointer
        if (types := pages.declared(value, pointer)) == "absent":
            message = (
                f"The discriminator pointer {stable_repr(pointer)} of {stable_repr(helper.name)} names no property of "
                f"{stable_repr(label)}"
            )
            yield _problem("E_CONFIG_VALUE", "config", where, message, spec.operation)
        elif types is not None and "string" not in types:
            message = (
                f"The discriminator of {stable_repr(helper.name)} reads {english_list(sorted(types), 'or', 'serial')} "
                f"values from {stable_repr(label)}, where only string values fit"
            )
            yield _problem("E_CONFIG_VALUE", "config", where, message, spec.operation)
