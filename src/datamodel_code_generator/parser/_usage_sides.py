"""The side of an OpenAPI document's operations that reaches each schema: what the client sends, or what it receives.

The parameters and request bodies of the operations of ``paths`` are the request side; their responses and response
headers the response side. Webhooks and callbacks are operations the API calls, so their parameters and request
bodies are the response side and their responses the request side. A schema has the sides of every root that reaches
it through what the models built from the schemas type. The fact is final before the first schema is parsed: one walk
of every input document (``OpenAPIParser.parse_raw``).
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, Iterator, Mapping
from itertools import chain
from typing import Final, Literal, NamedTuple, TypeAlias, TypeVar

from datamodel_code_generator._json_pointer import join_pointer
from datamodel_code_generator._openapi_objects import (
    holds_objects,
    ignored_header_parameter,
    ignores_header,
    object_members,
)
from datamodel_code_generator.reference import SchemaLocation

Side: TypeAlias = Literal["request", "response"]
UsageSides: TypeAlias = Mapping[SchemaLocation, frozenset[Side]]

_K = TypeVar("_K", bound=Hashable)

_RESPONSE_ONLY: Final[frozenset[Side]] = frozenset({"response"})
_SIDE_ROLES: Final = frozenset({"parameter", "requestBody", "response"})
"""The roles of the members of a path item or an operation whose objects decide the side of what they hold."""


def reached_sides(
    roots: Iterable[tuple[_K, Side]], children: Callable[[_K], Iterable[_K]]
) -> dict[_K, frozenset[Side]]:
    """Return the sides that reach each key from the roots through ``children``, which is asked once per key."""
    sides: dict[_K, set[Side]] = {}
    known: dict[_K, tuple[_K, ...]] = {}
    stack = list(roots)
    while stack:
        key, side = stack.pop()
        if side in (found := sides.setdefault(key, set())):
            continue
        found.add(side)
        if key not in known:
            known[key] = tuple(children(key))
        stack.extend((child, side) for child in known[key])
    return {key: frozenset(found) for key, found in sides.items()}


def response_only(sides: UsageSides, location: SchemaLocation | None) -> bool:
    """Return whether only the response side reaches the schema at ``location``, directly or through one holding it."""
    if location is None or not sides:
        return False
    found: frozenset[Side] = frozenset().union(
        *(
            sides.get(SchemaLocation(location.document, location.tokens[:end]), ())
            for end in range(len(location.tokens) + 1)
        )
    )
    return found == _RESPONSE_ONLY


class _Reading(NamedTuple):
    """How the walk reads an object: its side, whether the API calls its operation, what it read on the way down.

    The side is None above the members that decide it; ``flipped`` reads an operation the API calls; the key of each
    reference followed and the identity of each object read on the way down are kept with that flag.
    """

    side: Side | None
    flipped: bool
    followed: frozenset[tuple[str, bool]]
    holding: frozenset[tuple[int, bool]]

    def below(self, member: str) -> _Reading:
        """Return the reading of an object of the role ``member`` that an object read so holds."""
        if member == "callback":
            return self._replace(flipped=not self.flipped)
        if self.side is None and member in _SIDE_ROLES:
            return self._replace(side="response" if (member == "response") is not self.flipped else "request")
        return self


Root: TypeAlias = "tuple[str | None, Side]"
"""The key of a schema an operation sends or receives (None where it is unknown) and the side."""
Follow: TypeAlias = Callable[[str, str], "tuple[str, object] | None"]
"""Find the key and the value of the object of a role that a ``$ref`` names, None where it cannot be read."""
Operations: TypeAlias = Callable[[Mapping[str, object], str], Iterable[tuple[tuple[str, ...], object]]]
"""Find the tokens and the operation of each field of the path item at a key that holds an operation."""


def path_item_schema_roots(
    item: object, at: str, *, flipped: bool, follow: Follow, operations: Operations
) -> Iterator[Root]:
    """Yield the key and the side of each schema the path item at the key ``at`` sends or receives.

    ``flipped`` reads a webhook, which the API calls. The fields of a path item that hold operations are those
    ``operations`` finds; every other object holds what ``object_members`` reads for its role, so the members of a
    callback are path items read flipped once more. A header OpenAPI ignores (``ignores_header``) is neither sent nor
    received, and an object of a role that holds no objects (``holds_objects``, an example or a link) holds no schema:
    neither is read, nor the reference it may be. Nor is the schema of a header parameter OpenAPI ignores
    (``ignored_header_parameter``: ``Accept``, ``Content-Type``, ``Authorization``), found where its ``$ref`` leads.
    A ``$ref`` of an object that is no schema is read where ``follow``
    finds it, once on each way down for each reading, flipped or not (a callback that declares itself is read twice);
    one it cannot find is an unknown root: of its side, or of the request side for a path item or callback, whose
    operations may send anything. An object that holds itself (a YAML alias) is read so too, as ``held_schemas`` does
    not descend into it again.
    """

    def roots(value: object, at: str, role: str, reading: _Reading) -> Iterator[Root]:
        if not isinstance(value, dict):
            return
        side = reading.side or "request"
        if role == "schema":
            yield at, side
            return
        if not holds_objects(role):
            return
        if (held := (id(value), reading.flipped)) in reading.holding:
            return
        reading = reading._replace(holding=reading.holding | {held})
        if isinstance(ref := value.get("$ref"), str):
            if (target := follow(ref, role)) is None:
                yield None, side
            elif (found := (target[0], reading.flipped)) not in reading.followed:
                yield from roots(target[1], target[0], role, reading._replace(followed=reading.followed | {found}))
            return
        if role == "parameter" and ignored_header_parameter(value) is not None:
            return
        members: Iterable[tuple[tuple[str, ...], object, str]] = object_members(value, role)
        if role == "pathItem":
            parameters = ((path, child, member) for path, child, member in members if member == "parameter")
            members = chain(
                parameters, ((tokens, operation, "operation") for tokens, operation in operations(value, at))
            )
        for path, child, member in members:
            if member != "header" or not ignores_header(path[-1]):
                yield from roots(child, f"{at}{join_pointer(path)}", member, reading.below(member))

    return roots(item, at, "pathItem", _Reading(None, flipped=flipped, followed=frozenset(), holding=frozenset()))
