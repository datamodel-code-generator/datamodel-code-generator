"""The side of an OpenAPI document's operations that reaches each schema: what the client sends, or what it receives.

The parameters and request bodies of the operations of ``paths`` are the request side; their responses and response
headers the response side. Webhooks and callbacks are operations the API calls, so their request bodies are the
response side and their responses the request side. A schema has the sides of every root that reaches it through
what the models built from the schemas type. The fact is final before the first schema is parsed: one walk of every
input document (``OpenAPIParser.parse_raw``).
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, Iterator, Mapping
from typing import Final, Literal, TypeAlias, TypeVar

from datamodel_code_generator._openapi_paths import OPERATION_METHODS
from datamodel_code_generator.reference import SchemaLocation

Side: TypeAlias = Literal["request", "response"]
UsageSides: TypeAlias = Mapping[SchemaLocation, frozenset[Side]]

_K = TypeVar("_K", bound=Hashable)

_RESPONSE_ONLY: Final[frozenset[Side]] = frozenset({"response"})
_SKIPPED_KEYS: Final = frozenset({"example", "examples", "links"})
"""The keys of an operation that hold values, not schemas or objects holding schemas."""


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


Resolve: TypeAlias = Callable[[str], "tuple[tuple[str, ...], object] | None"]
"""Find the tokens and the value a ``$ref`` of the document names, None where it names another document."""


def path_item_schema_roots(
    item: object, tokens: tuple[str, ...], *, flipped: bool, resolve: Resolve
) -> Iterator[tuple[tuple[str, ...] | None, Mapping[str, object], Side]]:
    """Yield the tokens, the object and the side of each schema the path item at ``tokens`` sends or receives.

    Its parameters and those of each of its operations are read. A path item that is a ``$ref`` is read where
    ``resolve`` finds it; one it cannot find yields None tokens and an empty object on the request side, an unknown
    root that leaves every side unknown.
    """
    if (found := _followed(item, tokens, resolve)) is None:
        yield None, {}, "request"
        return
    tokens, item = found
    if not isinstance(item, dict):
        return
    if "parameters" in item:
        yield from _operation_schema_roots({"parameters": item["parameters"]}, tokens, flipped=flipped, resolve=resolve)
    for method, operation in item.items():
        if method in OPERATION_METHODS and isinstance(operation, dict):
            yield from _operation_schema_roots(operation, (*tokens, method), flipped=flipped, resolve=resolve)


def _operation_schema_roots(
    operation: Mapping[str, object], tokens: tuple[str, ...], *, flipped: bool, resolve: Resolve
) -> Iterator[tuple[tuple[str, ...] | None, Mapping[str, object], Side]]:
    """Yield the tokens, the object and the side of each schema an operation at ``tokens`` sends or receives.

    ``flipped`` reads a webhook or callback operation, which the API calls. A ``$ref`` of an object that is no schema
    (a parameter, request body, response or header) is read where ``resolve`` finds it; one it cannot find yields
    None tokens and an empty object, an unknown root of its side. The path items of its ``callbacks`` are read flipped
    once more.
    """
    for key, value in operation.items():
        match key:
            case "parameters" | "requestBody" | "responses":
                side: Side = "request" if (key != "responses") is not flipped else "response"
                yield from ((found, schema, side) for found, schema in _schemas_in(value, (*tokens, key), resolve))
            case "callbacks" if isinstance(value, dict):
                for name, callback in value.items():
                    if (found := _followed(callback, (*tokens, key, name), resolve)) is None:
                        yield None, {}, "request"
                        continue
                    callback_tokens, callback_object = found
                    for expression, item in callback_object.items() if isinstance(callback_object, dict) else ():
                        yield from path_item_schema_roots(
                            item, (*callback_tokens, expression), flipped=not flipped, resolve=resolve
                        )


def _followed(value: object, tokens: tuple[str, ...], resolve: Resolve) -> tuple[tuple[str, ...], object] | None:
    """Return the tokens and the value of an object, or of the object its ``$ref`` names; None where none is found."""
    if isinstance(value, dict) and isinstance(ref := value.get("$ref"), str):
        return resolve(ref)
    return tokens, value


def _schemas_in(
    value: object, tokens: tuple[str, ...], resolve: Resolve
) -> Iterator[tuple[tuple[str, ...] | None, Mapping[str, object]]]:
    """Yield the tokens and the object of every ``schema`` below a value, following the ``$ref`` of other objects."""
    match value:
        case {"$ref": str(ref)}:
            if (target := resolve(ref)) is None:
                yield None, {}
            else:
                yield from _schemas_in(target[1], target[0], resolve)
        case dict():
            for key, item in value.items():
                if key == "schema" and isinstance(item, dict):
                    yield (*tokens, key), item
                elif key not in _SKIPPED_KEYS:
                    yield from _schemas_in(item, (*tokens, str(key)), resolve)
        case list():
            for index, item in enumerate(value):
                yield from _schemas_in(item, (*tokens, str(index)), resolve)
