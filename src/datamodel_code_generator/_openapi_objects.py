"""The objects of an OpenAPI document by their role, and the objects and schemas each of them holds.

``OBJECT_MEMBERS`` is the one table of the members of an object of one role (a path item, an operation, a parameter, a
media type, ...) that hold other objects: whether a member holds one, a list or a map of them, and their role.
``COMPONENT_KINDS`` names the component kind of each role a reference can name, ``COMPONENT_ROLES`` the role of each
kind. ``object_members`` reads the members of one object by the table, the root of a document as an OpenAPI Object, and
``held_schemas`` the schemas an object holds, through the objects between them. A document a reference names at its
root holds an object of the role that the reference's position expects (OpenAPI: "Detecting a document containing a
referenceable Object at its root based on the expected type of the reference"), so the schemas that declare its `$id`
and `$anchor` values are the ones ``held_schemas`` yields for that role; the parser's schema resources read them so.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, TypeAlias, TypeVar

from datamodel_code_generator._openapi_paths import PATH_ITEM_METHODS
from datamodel_code_generator._runtime.model_codecs.parameters import parameter_key

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from datamodel_code_generator._source import YamlValue

__all__ = [
    "API_DECLARATIONS",
    "COMPONENT_KINDS",
    "COMPONENT_ROLES",
    "OBJECT_MEMBERS",
    "Member",
    "held_schemas",
    "holds_objects",
    "ignores_header",
    "object_members",
]

_KeyT = TypeVar("_KeyT")
_ValueT = TypeVar("_ValueT")
Member: TypeAlias = "tuple[str, str]"
"""How a member holds objects (``one``, ``list`` or ``map``) and their role."""

_MEDIA: Final[dict[str, Member]] = {
    "schema": ("one", "schema"),
    "itemSchema": ("one", "schema"),
    "examples": ("map", "example"),
    "encoding": ("map", "encoding"),
    "prefixEncoding": ("list", "encoding"),
    "itemEncoding": ("one", "encoding"),
}
_PARAMETER: Final[dict[str, Member]] = {
    "schema": ("one", "schema"),
    "content": ("map", "mediaType"),
    "examples": ("map", "example"),
}
OBJECT_MEMBERS: Final[Mapping[str, Mapping[str, Member]]] = {
    "pathItem": {
        **dict.fromkeys(PATH_ITEM_METHODS, ("one", "operation")),
        "additionalOperations": ("map", "operation"),
        "parameters": ("list", "parameter"),
    },
    "operation": {
        "parameters": ("list", "parameter"),
        "requestBody": ("one", "requestBody"),
        "responses": ("map", "response"),
        "callbacks": ("map", "callback"),
    },
    "parameter": _PARAMETER,
    "header": _PARAMETER,
    "mediaType": _MEDIA,
    "encoding": {
        "headers": ("map", "header"),
        **{key: _MEDIA[key] for key in ("encoding", "prefixEncoding", "itemEncoding")},
    },
    "requestBody": {"content": ("map", "mediaType")},
    "response": {"headers": ("map", "header"), "content": ("map", "mediaType"), "links": ("map", "link")},
}
"""The members of an object of each role that hold other objects; a callback maps its expressions to path items."""
COMPONENT_KINDS: Final[Mapping[str, str]] = {
    "pathItem": "pathItems",
    "parameter": "parameters",
    "header": "headers",
    "mediaType": "mediaTypes",
    "requestBody": "requestBodies",
    "response": "responses",
    "callback": "callbacks",
    "example": "examples",
    "link": "links",
    "schema": "schemas",
    "securityScheme": "securitySchemes",
}
"""The component kind of each role a reference can name."""
COMPONENT_ROLES: Final[Mapping[str, str]] = {kind: role for role, kind in COMPONENT_KINDS.items()}
"""The role of the objects of each component kind."""
API_DECLARATIONS: Final[Mapping[str, str]] = {
    "parameters": "Parameter",
    "requestBodies": "Request",
    "responses": "Response",
    "headers": "Header",
}
"""The component kinds the api scope generates models for, in its order, with the suffix of each model's name."""
_HOLDERS: Final[Mapping[str, Mapping[str, Member]]] = {
    **OBJECT_MEMBERS,
    "root": {"paths": ("map", "pathItem"), "webhooks": ("map", "pathItem"), "components": ("one", "components")},
    "components": {kind: ("map", role) for kind, role in COMPONENT_ROLES.items()},
}
_CALLBACK_MEMBER: Final[Member] = ("one", "pathItem")


def holds_objects(role: str) -> bool:
    """Return whether an object of ``role`` has members that hold other objects (``object_members``).

    An example, a link or a security scheme holds none, so no schema is below it.
    """
    return role == "callback" or role in _HOLDERS


def callback_path_items(callback: Mapping[_KeyT, _ValueT]) -> Iterator[tuple[_KeyT, _ValueT]]:
    """Yield each expression of a Callback Object with the path item it maps to; an ``x-`` key is an extension.

    The api scope walks these path items, for the callbacks of the operations it reads and of the components.
    """
    return ((key, item) for key, item in callback.items() if not (isinstance(key, str) and key.startswith("x-")))


def media_schema(
    schema: _ValueT | None, item_schema: _ValueT | None, *, openapi_32: bool
) -> tuple[_ValueT, bool] | None:
    """Return the schema of a Media Type Object, and whether it is its ``itemSchema``, from the two keys' values.

    The schema is ``schema``, else the ``itemSchema`` of OpenAPI 3.2 (``openapi_32``, as the version of the document
    that holds the media type object reads it), which stands for an array of its items (``item_schema_array``). A key
    set to null holds nothing, as the models read it, so the ``itemSchema`` beside ``schema: null`` is read. A media
    type object with neither has none.
    """
    if schema is not None:
        return schema, False
    if item_schema is not None and openapi_32:
        return item_schema, True
    return None


def item_schema_array(items: YamlValue) -> dict[str, YamlValue]:
    """Return the array schema OpenAPI 3.2 ``itemSchema`` stands for: an array whose items are the item schema."""
    return {"type": "array", "items": items}


def ignores_header(name: str) -> bool:
    """Return whether OpenAPI ignores the header ``name`` of a response or an encoding: ``Content-Type`` is ignored.

    The media type gives the content type, so the api scope records such a header as ignored without resolving it, and
    the usage-side walk of ``--open-enums responses`` does not read it.
    """
    return name.lower() == "content-type"


def sends_part_headers(media_type: str) -> bool:
    """Return whether the encodings of a medium of the type ``media_type`` hold headers: only multipart has parts."""
    return media_type == "multipart"


_IGNORED_HEADER_PARAMETERS: Final = frozenset({"accept", "content-type", "authorization"})


def ignored_header_parameter(parameter: Mapping[str, object]) -> str | None:
    """Return the name of a header Parameter Object that OpenAPI ignores, None for any other parameter.

    OpenAPI: a parameter ``in: header`` named ``Accept``, ``Content-Type`` or ``Authorization`` "SHALL be ignored", in
    any letter case. The api scope records such a parameter as ignored without reading its schema, and the usage-side
    walk of ``--open-enums responses`` does not read it.
    """
    name = parameter.get("name")
    if parameter.get("in") != "header" or not isinstance(name, str):
        return None
    return name if name.lower() in _IGNORED_HEADER_PARAMETERS else None


def parameter_identity(name: str, location: str) -> tuple[str, str]:
    """Return what identifies a parameter among those of an operation: its name and its location.

    A header's name is read without regard to case (``parameter_key``), so an operation's header overrides the path
    item's one that another case spells. Both walks of an operation's parameters and the recommender identify a
    parameter by this pair.
    """
    return parameter_key(location, name)[1], location


def object_members(node: Mapping[str, YamlValue], role: str) -> Iterator[tuple[tuple[str, ...], YamlValue, str]]:
    """Yield each object the members of an object of one role hold, with its path from the object and its role.

    The role ``root`` reads a document's root as an OpenAPI Object, and ``components`` its Components Object.
    """
    table = _HOLDERS.get(role, {})
    for key, value in node.items():
        name = str(key)
        form, member = _CALLBACK_MEMBER if role == "callback" else table.get(name, ("", ""))
        match form, value:
            case "one", _:
                yield (name,), value, member
            case "map", dict():
                for item, child in value.items():
                    yield (name, str(item)), child, member
            case "list", list():
                for index, child in enumerate(value):
                    yield (name, str(index)), child, member


def held_schemas(node: YamlValue, role: str) -> Iterator[tuple[tuple[str, ...], dict[str, Any]]]:
    """Yield each schema an object of one role holds, with its path from the object, in document order.

    The path is the JSON pointer tokens of the schema; ``_document_reader.member_key`` names the key that holds each.
    The walk reads the objects between them through ``object_members``; a Reference Object holds none, and its other
    members are ignored, a boolean schema declares nothing, an object that holds itself (a YAML alias) is not
    descended again, as ``SchemaGraph.index_document`` does not, and what a schema holds is the schema walker's to
    read.
    """
    return _held_below(node, role, set())


def _held_below(node: YamlValue, role: str, ancestors: set[int]) -> Iterator[tuple[tuple[str, ...], dict[str, Any]]]:
    """Yield the schemas ``held_schemas`` yields for an object, which is not one of its ``ancestors`` (by identity)."""
    if not isinstance(node, dict):
        return
    if role == "schema":
        yield (), node
        return
    if "$ref" in node or id(node) in ancestors:
        return
    ancestors.add(id(node))
    for path, child, member in object_members(node, role):
        yield from (((*path, *tokens), schema) for tokens, schema in _held_below(child, member, ancestors))
    ancestors.discard(id(node))
