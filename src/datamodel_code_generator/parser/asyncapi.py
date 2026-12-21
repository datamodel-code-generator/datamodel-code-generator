"""AsyncAPI specification parser.

Extracts AsyncAPI message schemas and delegates Schema Object handling to the
OpenAPI/JSON Schema parser stack.
"""

from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from dataclasses import replace
from functools import partial, reduce
from typing import TYPE_CHECKING, Any, ClassVar, Final, cast
from warnings import warn

from pydantic import Field, StrictStr, ValidationError
from typing_extensions import Unpack, override

from datamodel_code_generator._debug import snooper_to_methods
from datamodel_code_generator._document_reader import (
    CHANNEL_OPERATIONS,
    SCHEMA_OBJECT_KINDS,
    as_mapping,
    held_schema,
    schema_format_media_type,
    string_keys,
    trait_layers,
)
from datamodel_code_generator._json_pointer import escape_token
from datamodel_code_generator._json_pointer import split_reference as _split_reference
from datamodel_code_generator._json_schema import definition_ref
from datamodel_code_generator._lazy_exports import module_hooks as _module_hooks
from datamodel_code_generator._name_words import (
    ASCII_WORD as NAME_PART_PATTERN,  # noqa: F401  # Keep the public asyncapi name.
)
from datamodel_code_generator._name_words import pascal_words
from datamodel_code_generator._parsed_roots import parsed_roots_recording, record_parsed_root
from datamodel_code_generator._records import record
from datamodel_code_generator._shared_types import Error
from datamodel_code_generator._url_redaction import redact_path
from datamodel_code_generator.deprecations import warn_deprecated
from datamodel_code_generator.enums import InputFileType
from datamodel_code_generator.parser import _schema_documents, _schema_refs
from datamodel_code_generator.parser._avro_defaults import AvroConvertingParser
from datamodel_code_generator.parser._schema_reading import _get_model_by_decoded_path, ref_fragment_tokens
from datamodel_code_generator.parser._schema_refs import _ref_path_parts
from datamodel_code_generator.parser.jsonschema import (
    JsonSchemaParser,
    _named_path,
)
from datamodel_code_generator.parser.jsonschema import get_model_by_path as get_model_by_path
from datamodel_code_generator.parser.jsonschema import unescape_json_pointer_segment as unescape_json_pointer_segment
from datamodel_code_generator.parser.openapi import OpenAPIParser, _DiscriminatorScan
from datamodel_code_generator.python_literal import stable_repr
from datamodel_code_generator.util import BaseModel

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator, Mapping, Sequence
    from pathlib import Path
    from urllib.parse import ParseResult

    from datamodel_code_generator._source import YamlValue
    from datamodel_code_generator._types import AsyncAPIParserConfigDict
    from datamodel_code_generator.config import AsyncAPIParserConfig
    from datamodel_code_generator.parser.schema_version import OpenAPISchemaFeatures, SchemaKind
    from datamodel_code_generator.reference import Reference, SchemaLocation


OPERATION_NAMES: tuple[str, ...] = CHANNEL_OPERATIONS
BINDING_SCHEMA_FIELD_NAMES: frozenset[str] = frozenset({"headers", "query", "key", "groupId", "clientId"})
ASYNCAPI_SCHEMA_FORMATS: frozenset[str] = frozenset({
    "application/vnd.aai.asyncapi",
    "application/vnd.aai.asyncapi+json",
    "application/vnd.aai.asyncapi+yaml",
})
JSON_SCHEMA_FORMATS: frozenset[str] = frozenset({
    "application/schema",
    "application/schema+json",
    "application/schema+yaml",
})
OPENAPI_SCHEMA_FORMATS: frozenset[str] = frozenset({
    "application/vnd.oai.openapi",
    "application/vnd.oai.openapi+json",
    "application/vnd.oai.openapi+yaml",
})
AVRO_SCHEMA_FORMATS: frozenset[str] = frozenset({
    "application/vnd.apache.avro",
    "application/vnd.apache.avro+json",
    "application/vnd.apache.avro+yaml",
})
PROTOBUF_SCHEMA_FORMATS: frozenset[str] = frozenset({"application/vnd.google.protobuf"})
XML_SCHEMA_FORMATS: frozenset[str] = frozenset({
    "application/xml",
    "application/xml+schema",
    "application/xml-schema",
    "application/xsd+xml",
    "text/xml",
})
RAML_SCHEMA_FORMATS: frozenset[str] = frozenset({"application/raml+yaml"})
_CONVERTED_ROOT_KINDS: Final = frozenset(("avro", "xmlschema"))
SCHEMA_FORMAT_KIND_BY_MEDIA_TYPE: dict[str, str] = {
    **dict.fromkeys(ASYNCAPI_SCHEMA_FORMATS, "asyncapi"),
    **dict.fromkeys(JSON_SCHEMA_FORMATS, "jsonschema"),
    **dict.fromkeys(OPENAPI_SCHEMA_FORMATS, "openapi"),
    **dict.fromkeys(AVRO_SCHEMA_FORMATS, "avro"),
    **dict.fromkeys(PROTOBUF_SCHEMA_FORMATS, "protobuf"),
    **dict.fromkeys(XML_SCHEMA_FORMATS, "xmlschema"),
}
INTERNAL_SCHEMA_CONTAINER = "x-datamodel-code-generator-asyncapi-schemas"
_LAZY_EXPORTS = {
    "convert_avro_schema_data": "datamodel_code_generator.parser.avro",
    "convert_protobuf_schema_data": "datamodel_code_generator.parser.protobuf",
    "convert_xml_schema_data": "datamodel_code_generator.parser.xmlschema",
}
__getattr__, __dir__ = _module_hooks(__name__, _LAZY_EXPORTS)


@record(slots=False)
class AsyncAPIContext:
    """Resolver context for an AsyncAPI document."""

    raw_obj: dict[str, Any]
    root_parts: list[str]
    base_path: Path | None
    base_url: str | None


@record(slots=False)
class AsyncAPIResolvedRef:
    """Resolved AsyncAPI reference with parser path and document context."""

    value: YamlValue
    path: list[str]
    context: AsyncAPIContext


@record(slots=False)
class AsyncAPISchema:
    """AsyncAPI schema candidate with the context needed to parse it."""

    name: str
    raw_schema: YamlValue
    path: list[str]
    context: AsyncAPIContext
    parse_as_file: bool = False
    location: SchemaLocation | None = None


class MultiFormatSchemaObject(BaseModel):
    """AsyncAPI Multi Format Schema Object fields used by the parser."""

    schema_: Any = Field(alias="schema")
    schema_format: StrictStr | None = Field(default=None, alias="schemaFormat")


def _iter_mapping_items(value: Any) -> list[tuple[str, Any]]:
    return list(as_mapping(value).items())


def _iter_trait_items(traits: Any, path: list[str]) -> Iterator[tuple[dict[str, Any], list[str]]]:
    is_trait_list = isinstance(traits, list)
    trait_items = traits if is_trait_list else [traits]
    for index, trait in enumerate(trait_items):
        if not isinstance(trait, dict):
            continue
        yield trait, [*path, str(index)] if is_trait_list else path


def _merge_patch(
    target: YamlValue,
    patch: YamlValue,
    *,
    deref: Callable[[YamlValue], AsyncAPIResolvedRef],
    reading: frozenset[tuple[int, int]] = frozenset(),
) -> YamlValue:
    """Return ``target`` with ``patch`` applied as a JSON Merge Patch (RFC 7386), reading references by ``deref``.

    Where both are objects, each is read as the object a reference names, the members of ``patch`` replace those of
    ``target`` member by member, and a member of ``patch`` that is null removes it. A value that meets no object of
    ``target`` is kept as written, so it keeps its location in its document. ``reading`` holds the pairs of objects
    being merged that references named: a pair met again, by a recursive schema in both, keeps the reference of
    ``patch`` instead of merging the same two objects once more.
    """
    if not isinstance(patch, dict) or not isinstance(target, dict):
        return patch
    read_target, read_patch = deref(target).value, deref(patch).value
    if read_target is not target or read_patch is not patch:
        if (pair := (id(read_target), id(read_patch))) in reading:
            return patch
        return _merge_patch(read_target, read_patch, deref=deref, reading=reading | {pair})
    merged = dict(target)
    for key, value in patch.items():
        if value is None:
            merged.pop(key, None)
        else:
            merged[key] = _merge_patch(merged.get(key), value, deref=deref, reading=reading)
    return merged


def _path_to_string(path: list[str]) -> str:
    """Return ``path`` as a message names it; a key on it may be no string, such as a YAML key ``1``."""
    return redact_path(map(str, path))


def _make_model_name(*parts: object) -> str:
    return pascal_words(*map(str, parts)) or "AsyncAPIModel"


def _member_schemas(
    holder: dict[str, Any],
    key: str,
    walker: Callable[..., list[AsyncAPISchema]],
    name: str,
    path: list[str],
    *rest: Any,
) -> list[AsyncAPISchema]:
    """Return the schemas ``walker`` finds in member ``key`` of ``holder`` at ``path``; none where it lacks one."""
    return walker(holder[key], name, [*path, key], *rest) if key in holder else []


def _map_schemas(
    entries: Any, walker: Callable[..., list[AsyncAPISchema]], name: str, path: list[str], *rest: Any, suffix: str = ""
) -> list[AsyncAPISchema]:
    """Return the schemas ``walker`` finds in each entry of the map ``entries`` at ``path``, named after its key."""
    return [
        schema
        for key, value in _iter_mapping_items(entries)
        for schema in walker(value, _make_model_name(name, key, suffix), [*path, key], *rest)
    ]


def _message_list_schemas(
    messages: list[Any], walker: Callable[..., list[AsyncAPISchema]], name: str, path: list[str], *rest: Any
) -> list[AsyncAPISchema]:
    """Return the schemas ``walker`` finds in each message of the list ``messages`` at ``path``, named by number."""
    return [
        schema
        for index, message in enumerate(messages, start=1)
        for schema in walker(message, _make_model_name(name, "Message", index), [*path, str(index - 1)], *rest)
    ]


def _escape_context_path_part(part: str) -> str:
    """Return a path part as a piece of a key that a JSON pointer names without escaping it, distinct for each part."""
    return escape_token(part.removeprefix("#/")).replace("-", "--").replace("~", "-")


def _check_multi_format_schema_object(raw_schema: YamlValue, path: list[str]) -> None:
    """Refuse a Multi Format Schema Object without a ``schema`` or with a ``schemaFormat`` that is no string."""
    try:
        MultiFormatSchemaObject.model_validate(raw_schema)
    except ValidationError as error:
        error_types_by_location = {
            tuple(str(part) for part in detail.get("loc", ())): detail.get("type") for detail in error.errors()
        }
        if error_types_by_location.get(("schema",)) == "missing":
            msg = f"AsyncAPI Multi Format Schema Object requires a schema field at {_path_to_string(path)}"
            raise Error(msg) from error
        msg = f"AsyncAPI schemaFormat must be a string at {_path_to_string(path)}"
        raise Error(msg) from error


def _wrapped_schema(value: YamlValue) -> tuple[str, YamlValue] | None:
    """Return the kind and the schema of a Multi Format Schema Object the parser reads, else None.

    That is a schema object or a boolean schema in an AsyncAPI, JSON Schema or OpenAPI ``schemaFormat`` (or none), read
    in place, or a schema in a format that ``_iter_schema_format_schemas`` converts. A wrapper it refuses (no
    ``schema``, a ``schemaFormat`` that is no string or names no format it reads) and any other value is None.
    """
    if (
        (held := held_schema(value)) is None
        or not isinstance(schema_format := as_mapping(value).get("schemaFormat"), str | None)
        or (kind := schema_format_kind(schema_format or None)) is None
        or (not isinstance(held[0], dict | bool) if kind in SCHEMA_OBJECT_KINDS else held[0] is None)
    ):
        return None
    return kind, held[0]


def _unsupported_schema_format_error(schema_format: str, path: list[str]) -> Error:
    msg = (
        f"Unsupported AsyncAPI schemaFormat {stable_repr(schema_format)} at {_path_to_string(path)}. Supported "
        "embedded schema formats are AsyncAPI Schema Object, JSON Schema, OpenAPI Schema Object, Avro, Protocol "
        "Buffers, and XML Schema. RAML and custom schema formats are not supported inside AsyncAPI documents."
    )
    return Error(msg)


def schema_format_kind(schema_format: str | None) -> str | None:
    """Return the kind of schema an AsyncAPI ``schemaFormat`` names, ``asyncapi`` where none is given, else None."""
    if schema_format is None:
        return "asyncapi"
    return SCHEMA_FORMAT_KIND_BY_MEDIA_TYPE.get(schema_format_media_type(schema_format))


def _move_json_schema_definitions_to_components(
    schema: dict[str, YamlValue],
    *,
    ref_prefix: str = "#/components/schemas",
) -> dict[str, YamlValue]:
    if isinstance(definitions := schema.pop("definitions", None), dict):
        schema["components"] = {"schemas": definitions}

    definitions_ref = definition_ref("definitions")

    def update_refs(value: YamlValue) -> None:
        match value:
            case dict():
                if (ref := value.get("$ref")) and isinstance(ref, str) and ref.startswith(definitions_ref):
                    value["$ref"] = f"{ref_prefix}/{ref.removeprefix(definitions_ref)}"
                else:
                    for item in value.values():
                        update_refs(item)
            case list():
                for item in value:
                    update_refs(item)

    update_refs(schema)
    return schema


@snooper_to_methods()
class AsyncAPIParser(AvroConvertingParser, OpenAPIParser):
    """Parser for AsyncAPI 2.x and 3.x documents."""

    _config_class_name: ClassVar[str] = "AsyncAPIParserConfig"
    _input_file_type: ClassVar[InputFileType] = InputFileType.AsyncAPI
    _api_scope_error: ClassVar[str] = (
        "The 'api' scope of --openapi-scopes is not available for AsyncAPI input, "
        "which generates models from every location that holds a schema"
    )
    _named_entry_maps: ClassVar[frozenset[str]] = JsonSchemaParser._named_entry_maps  # ruff: ignore[private-member-access]

    def __init__(
        self,
        source: str | Path | list[Path] | ParseResult,
        *,
        config: AsyncAPIParserConfig | None = None,
        **options: Unpack[AsyncAPIParserConfigDict],
    ) -> None:
        """Initialize the AsyncAPI parser."""
        super().__init__(source=source, config=config, **options)
        self._read_components: dict[str, list[AsyncAPISchema]] = {}
        self._loaded_components: dict[str, AsyncAPISchema] = {}
        self._avro_containers: set[str] = set()

    @property
    def _placeholder_titles(self) -> bool:
        """Whether a converted payload that names no type of its own keeps the converter's title ``Model``.

        Row ``legacy-converter-placeholder-title``; under ``--name-converted-payloads-by-message`` such a payload takes
        no title, so it is named after its message as a JSON Schema payload is.
        """
        return not self.config.name_converted_payloads_by_message

    _schema_kind: ClassVar[SchemaKind] = "asyncapi"
    _discriminator_scan: ClassVar[_DiscriminatorScan] = _DiscriminatorScan(
        components_only=True, string_discriminators=True
    )

    @property
    def schema_features(self) -> OpenAPISchemaFeatures:
        """Get Schema Object features based on config or detected AsyncAPI version."""
        # Keep this uncached because AsyncAPI reference parsing swaps raw_obj between document contexts.
        return cast("OpenAPISchemaFeatures", self._schema_features_for(self.raw_obj))

    def _collect_discriminator_schemas(self) -> None:
        """Collect discriminator metadata from component schemas, in new collections for each input document."""
        self._discriminator_documents = set()
        self._discriminator_schemas = {}
        self._discriminator_subtypes = defaultdict(list)
        self._string_discriminators = set()
        self._collect_discriminator_document(self.raw_obj)

    @override
    def _definition_entries_read(
        self, schema_path: str, definitions: dict[str, YamlValue], path_parts: list[str]
    ) -> tuple[list[tuple[str, YamlValue, list[str]]], list[tuple[str, YamlValue, list[str]]]]:
        """Return the entries of a loaded document's ``components.schemas``, each read as the walk reads a component.

        A wrapper that holds a schema object is that schema, where ``_component_schemas`` parses it. One in a format
        that converts to a root schema is no entry: whether a reference names it is known after the last one is read
        (``_parse_loaded_components``).
        """
        validated, parsed = super()._definition_entries_read(schema_path, definitions, path_parts)
        for key, value, path in parsed:
            if (wrapped := _wrapped_schema(value)) is not None and wrapped[0] in _CONVERTED_ROOT_KINDS:
                location = self._member_location(definitions, key)
                self._loaded_components[self.model_resolver.join_path(tuple(path))] = self._schema(
                    key, value, path, location=location
                )
        validated, parsed = (
            [
                (key, wrapped[1], self._held_schema_path(path))
                if wrapped is not None and wrapped[0] in SCHEMA_OBJECT_KINDS
                else (key, value, path)
                for key, value, path in entries
                for wrapped in (_wrapped_schema(value),)
                if self.model_resolver.join_path(tuple(path)) not in self._loaded_components
            ]
            for entries in (validated, parsed)
        )
        return validated, parsed

    def _parse_loaded_components(self) -> None:
        """Parse the component wrappers of loaded documents that hold a schema in a format converted to a root schema.

        One that a reference names is read as the schemas it converts to, any other as the wrapper: any value.
        """
        for key, component in list(self._loaded_components.items()):
            for schema in self._read_components.get(key, [component]):
                if not self._reserved_ref_loaded(self.model_resolver.join_path(tuple(schema.path))):
                    self._parse_asyncapi_schema(schema)

    def _held_schema_path(self, path: list[str]) -> list[str]:
        """Return the parse path of the schema the wrapper at ``path`` holds, whose key a pointer lookup reads back."""
        *holder, name = path
        return [*holder, name if self.config.read_escaped_ref_pointers else name.replace("/", "~1"), "schema"]

    def _component_schemas(self, name: str, value: YamlValue, path: list[str]) -> list[AsyncAPISchema]:
        """Return the schemas the component schema ``name`` at ``path`` is read as, read once."""
        if (schemas := self._read_components.get(key := self.model_resolver.join_path(tuple(map(str, path))))) is None:
            location = self._member_location(as_mapping(self.raw_obj["components"])["schemas"], str(name))
            schemas = self._iter_schema_format_schemas(name, value, path, location=location)
            self._read_components[key] = schemas
        return schemas

    @override
    def _parse_pointer_definition(
        self, raw: dict[str, YamlValue], tokens: Sequence[str], target: YamlValue, name: str, path: list[str]
    ) -> None:
        """Parse the value a JSON pointer names; the schema of a component wrapper is named as its reference is."""
        _, name = self._wrapped_components.get(self.model_resolver.join_path(tuple(path)), (None, name))
        super()._parse_pointer_definition(raw, tokens, target, name, path)

    @override
    def _parse_reserved_ref(self, reference: Reference) -> None:
        """Parse a schema converted from Avro at the first reference to it, not after its document."""
        match _split_reference(reference.path)[1].split("/"):
            case ["", container, key, *below] if (
                container == INTERNAL_SCHEMA_CONTAINER
                and key in self._avro_containers
                and not reference.loaded
                and (below or not self.model_resolver.is_after_load(reference.path))
            ):
                root_parts = list(self.model_resolver.current_root)
                tree = self._graph.known(_schema_documents.schema_resource_document(self, root_parts)).tree
                with self._detached_naming_frames():
                    self._parse_pointer_ref(tree, reference.path, root_parts, definition=True)

    @override
    def _read_schema_key(self, key: str) -> str:
        """Return the key of the schema a component Multi Format Schema Object is read as, where ``key`` names one.

        It is the schema the wrapper holds, which ``key`` can name too, or the root of the one it is converted to.
        Protocol Buffers has no root, so a reference to its wrapper stays one to the wrapper, as does one to a wrapper
        no format reads or whose schema cannot be converted; one to a document that cannot be read fails where it is
        followed.
        """
        match _split_reference(key)[1].split("/"):
            case ["", "components", "schemas", _, *held] if held in ([], ["schema"]):
                component = key.removesuffix("/schema") if held else key
            case _:
                return key
        try:
            resolved = self._resolve_asyncapi_ref(component)
            if (wrapped := _wrapped_schema(resolved.value)) is None:
                return key
            if wrapped[0] in SCHEMA_OBJECT_KINDS:
                root_path = self._held_schema_path(resolved.path)
            elif held or wrapped[0] not in _CONVERTED_ROOT_KINDS:
                return key
            else:
                with self._asyncapi_context(resolved.context):
                    root_path = self._component_schemas(resolved.path[-1], resolved.value, resolved.path)[0].path
        except Error:
            return key
        read, component = (self.model_resolver.join_path(tuple(path)) for path in (root_path, resolved.path))
        self._wrapped_components[read] = component, resolved.path[-1]
        return read

    @override
    def _index_document(self, raw: dict[str, Any], path_parts: list[str]) -> dict[str, Any]:
        """Return a loaded document as a located tree whose root the schema graph owns, for converted payloads."""
        return self._graph.mount_root(super()._index_document(raw, path_parts))

    def _current_asyncapi_context(self) -> AsyncAPIContext:
        return AsyncAPIContext(
            raw_obj=self.raw_obj,
            root_parts=list(self.model_resolver.current_root),
            base_path=self.model_resolver.current_base_path,
            base_url=self.model_resolver.base_url,
        )

    @contextmanager
    def _asyncapi_context(self, context: AsyncAPIContext) -> Generator[dict[str, Any]]:
        """Read in an AsyncAPI context: yield its document, which is the one being parsed meanwhile."""
        previous_raw_obj = self.raw_obj
        self.raw_obj = context.raw_obj
        try:
            with (
                _schema_documents.base_path_context(self, context.base_path),
                self.model_resolver.base_url_context(context.base_url),
                self.model_resolver.current_root_context(context.root_parts),
            ):
                yield context.raw_obj
        finally:
            self.raw_obj = previous_raw_obj

    def _schema(
        self,
        name: str,
        raw_schema: YamlValue,
        path: list[str],
        context: AsyncAPIContext | None = None,
        *,
        parse_as_file: bool = False,
        location: SchemaLocation | None = None,
    ) -> AsyncAPISchema:
        return AsyncAPISchema(
            name=name,
            raw_schema=raw_schema,
            path=path,
            context=context or self._current_asyncapi_context(),
            parse_as_file=parse_as_file,
            location=location,
        )

    def _iter_converted_schema_schemas(
        self,
        name: str,
        converted_schema: dict[str, YamlValue],
        path: list[str],
        *,
        include_root_schema: bool = False,
        location: SchemaLocation | None = None,
    ) -> list[AsyncAPISchema]:
        """Mount a converted payload schema in the internal container of its document, located where the payload is.

        The container is under the root the schema graph owns for the document, so the document is not written.
        """
        context = self._current_asyncapi_context()
        converted_schema_key = "_".join(_escape_context_path_part(part) for part in path) or name
        ref_prefix = f"#/{INTERNAL_SCHEMA_CONTAINER}/{converted_schema_key}/components/schemas"
        converted_schema = _move_json_schema_definitions_to_components(converted_schema, ref_prefix=ref_prefix)
        if self._placeholder_titles:
            converted_schema.setdefault("title", name)
        converted_schema = _schema_documents.mount_converted_schema(
            self, converted_schema, location, f"/{INTERNAL_SCHEMA_CONTAINER}/{converted_schema_key}"
        )
        self._graph.mount_in(context.raw_obj, INTERNAL_SCHEMA_CONTAINER, converted_schema_key, converted_schema)
        root_path = [*context.root_parts, f"#/{INTERNAL_SCHEMA_CONTAINER}", converted_schema_key]
        schemas = [self._schema(name, converted_schema, root_path, context)] if include_root_schema else []
        schemas.extend(
            self._schema(
                schema_name,
                component_schema,
                [*root_path, "components", "schemas", schema_name],
                context,
                location=location and location.child("components", "schemas", schema_name),
            )
            for schema_name, component_schema in _iter_mapping_items(
                cast("dict[str, YamlValue]", converted_schema.get("components", {})).get("schemas", {})
            )
            if isinstance(component_schema, (dict, bool))
        )
        return schemas

    def _converted_avro_schema(
        self, name: str, raw_schema: YamlValue, path: list[str], location: SchemaLocation | None
    ) -> AsyncAPISchema:
        """Return an Avro schema at ``path`` as the JSON Schema it converts to (``_iter_converted_schema_schemas``).

        The records and enums it names are parsed after it, where a reference names them.
        """
        from datamodel_code_generator.parser.avro import _AvroSchemaConverter  # noqa: PLC0415

        converted_schema = _AvroSchemaConverter(**self._avro_converter_options()).convert_raw(
            raw_schema, placeholder_title=self._placeholder_titles
        )
        root, *_ = self._iter_converted_schema_schemas(
            name, converted_schema, path, include_root_schema=True, location=location
        )
        self._avro_containers.add(root.path[-1])
        return replace(root, parse_as_file=True)

    def _iter_schema_format_schemas(
        self,
        name: str,
        raw_schema: YamlValue,
        path: list[str],
        inherited_schema_format: str | None = None,
        *,
        location: SchemaLocation | None = None,
    ) -> list[AsyncAPISchema]:
        """Return the schemas of a payload, header, parameter or binding value located at ``location``.

        A schema in another format is converted to JSON Schema, which is mounted at the value's location. A key on
        ``path`` that is no string, such as a YAML key ``1``, is an error.
        """
        string_keys(path, "name", lambda _: _named_path(location, list(map(str, path))))
        schema_format = inherited_schema_format
        if (held := held_schema(raw_schema, schema_format)) is not None:
            _check_multi_format_schema_object(raw_schema, path)
            raw_schema, schema_format = held[0], cast("str | None", held[1])
            path = self._held_schema_path(path)
            location = location and location.child("schema")

        match schema_format_kind(schema_format):
            case kind if kind in SCHEMA_OBJECT_KINDS:
                if not isinstance(raw_schema, (dict, bool)):
                    msg = (
                        f"AsyncAPI schemaFormat {stable_repr(schema_format or 'default AsyncAPI schema')} requires a "
                        f"schema object at {_path_to_string(path)}"
                    )
                    raise Error(msg)
                return [self._schema(name, raw_schema, path, location=location)]
            case "avro":
                return [self._converted_avro_schema(name, raw_schema, path, location)]
            case "protobuf":
                from datamodel_code_generator.parser.protobuf import _convert_protobuf_schema_data  # noqa: PLC0415

                context = self._current_asyncapi_context()
                return self._iter_converted_schema_schemas(
                    name,
                    _convert_protobuf_schema_data(
                        raw_schema,
                        base_path=context.base_path,
                        encoding=self.encoding,
                        source_safe_non_finite=True,
                        untrusted_input=self.untrusted_input,
                    ),
                    path,
                    location=location,
                )
            case "xmlschema":
                from datamodel_code_generator.parser.xmlschema import _convert_xml_schema_data  # noqa: PLC0415

                context = self._current_asyncapi_context()
                return self._iter_converted_schema_schemas(
                    name,
                    _convert_xml_schema_data(
                        raw_schema,
                        base_path=context.base_path,
                        encoding=self.encoding,
                        source_safe_non_finite=True,
                        placeholder_title=self._placeholder_titles,
                        input_files=self._input_files if self.untrusted_input else None,
                    ),
                    path,
                    include_root_schema=True,
                    location=location,
                )
        raise _unsupported_schema_format_error(schema_format or "", path)

    def _resolve_ref_object(
        self,
        value: object,
        seen_paths: set[tuple[str, ...]],
    ) -> AsyncAPIResolvedRef | None:
        """Return what a Reference Object names, None for any other value or a reference to one already met."""
        if not isinstance(value, dict) or not isinstance(ref := value.get("$ref"), str):
            return None
        derived = _schema_refs.derived_ref(self, ref, self._raw_location(value), "$ref", ref)
        resolved = self._resolve_asyncapi_ref(self._ref_path(derived))
        return None if tuple(resolved.path) in seen_paths else resolved

    def _recurse_into_ref(
        self,
        value: Any,
        name: str,
        seen_paths: set[tuple[str, ...]] | None,
        recurse: Callable[[Any, str, list[str], set[tuple[str, ...]]], list[AsyncAPISchema]],
        *,
        rename: bool = True,
    ) -> list[AsyncAPISchema] | None:
        """Return ref recursion results; None means no ref or an already-seen ref."""
        seen_paths = seen_paths or set()
        if (resolved := self._resolve_ref_object(value, seen_paths)) is None:
            return None
        resolved_path = resolved.path
        ref_name = resolved_path[-1] if resolved_path else name
        with self._asyncapi_context(resolved.context):
            return recurse(
                resolved.value,
                _make_model_name(ref_name) if rename else name,
                resolved_path,
                seen_paths | {tuple(resolved_path)},
            )

    def _follow(
        self,
        value: Any,
        name: str,
        seen_paths: set[tuple[str, ...]] | None,
        walker: Callable[[Any, str, list[str], set[tuple[str, ...]]], list[AsyncAPISchema]],
        *,
        rename: bool = True,
    ) -> list[AsyncAPISchema] | None:
        """Return no schemas for a value that is no object, those of the target of a new reference, else None."""
        if not isinstance(value, dict):
            return []
        return self._recurse_into_ref(value, name, seen_paths, walker, rename=rename)

    def _member_format_schemas(
        self,
        holder: dict[str, Any],
        key: str,
        name: str,
        path: list[str],
        schema_format: str | None = None,
    ) -> list[AsyncAPISchema]:
        """Return the schemas of the schema in member ``key`` of ``holder`` at ``path``; none where it lacks one."""
        if key not in holder:
            return []
        location = self._member_location(holder, key)
        return self._iter_schema_format_schemas(name, holder[key], [*path, key], schema_format, location=location)

    def _resolve_asyncapi_ref(self, resolved_ref: str) -> AsyncAPIResolvedRef:
        """Return the raw data, parser path and document context of what a reference key names.

        The pointer is read by row ``legacy-drop-empty-tokens``.
        """
        file_part, fragment = _split_reference(resolved_ref)
        if file_part:
            context = AsyncAPIContext(
                self._get_ref_body(file_part),
                _ref_path_parts(file_part),
                directory := _schema_refs.schema_document_directory(self, file_part),
                file_part if directory is None else None,
            )
        else:
            context = self._current_asyncapi_context()
        raw_doc, root_parts = context.raw_obj, context.root_parts
        if not fragment:
            return AsyncAPIResolvedRef(raw_doc, root_parts or [resolved_ref], context)
        if not (tokens := ref_fragment_tokens(raw_doc, fragment, "legacy-drop-empty-tokens")):
            return AsyncAPIResolvedRef(raw_doc, [*root_parts, "#/"], context)
        target = _get_model_by_decoded_path(raw_doc, tokens)
        return AsyncAPIResolvedRef(target, self._pointer_parse_path(root_parts, tokens), context)

    def _iter_message_payload_schemas(
        self,
        message: Any,
        name: str,
        path: list[str],
        seen_paths: set[tuple[str, ...]] | None = None,
    ) -> list[AsyncAPISchema]:
        """Return the schemas of a message: its payload, its headers, those of its traits and its bindings.

        Under ``--merge-message-trait-headers`` the headers of a message with two or more sources of them are those of
        its traits and its own merged in order (``_message_headers``), each read as a header schema is
        (``_merged_header_layer``); else row ``legacy-one-inline-trait-headers``, where a single source is not read.
        """
        if (schemas := self._follow(message, name, seen_paths, self._iter_message_payload_schemas)) is not None:
            return schemas
        if isinstance(one_of := message.get("oneOf"), list):
            return _message_list_schemas(one_of, self._iter_message_payload_schemas, name, [*path, "oneOf"], seen_paths)
        payload_schema_format = message.get("schemaFormat")
        if payload_schema_format is not None and not isinstance(payload_schema_format, str):
            msg = f"AsyncAPI message schemaFormat must be a string at {_path_to_string(path)}"
            raise Error(msg)
        schemas = self._member_format_schemas(
            message, "payload", _make_model_name(name, "Payload"), path, payload_schema_format
        )
        self._walked_message(message, schemas[0] if schemas else None)
        headers_name = _make_model_name(name, "Headers")
        trait_headers_name = None if "headers" in message else headers_name
        if self.config.merge_message_trait_headers and len(headers := self._message_headers(message, path)) > 1:
            trait_headers_name = None
            layers = map(partial(self._merged_header_layer, headers_name), headers)
            merged = reduce(partial(_merge_patch, deref=self._dereferenced), layers)
            if merged is not None:
                schemas.extend(self._merged_headers_schemas(headers_name, merged, message, path))
        else:
            schemas.extend(self._member_format_schemas(message, "headers", headers_name, path))
        schemas.extend(
            _member_schemas(message, "traits", self._iter_trait_schemas, name, path, seen_paths, trait_headers_name)
        )
        schemas.extend(_member_schemas(message, "bindings", self._iter_binding_schemas, name, path, seen_paths))
        return schemas

    def _walked_message(self, message: object, payload: AsyncAPISchema | None) -> None:
        """Note a Message Object the walk reached, after every `$ref` and `oneOf`, and its payload schema, if any.

        ``payload`` is the first schema of the payload, the payload itself where it is read in place. The model walk
        keeps nothing of it; the target walk records it.
        """

    def _message_headers(self, message: dict[str, Any], path: list[str]) -> list[AsyncAPIResolvedRef]:
        """Return the headers of each trait of a message at ``path`` that defines them, in order, then its own.

        Under ``--merge-message-trait-headers`` they are merged in this order (``trait_layers``), a JSON Merge Patch
        each; a trait that is a reference is its target. The message's own headers win under AsyncAPI 2 as well (row
        ``legacy-own-headers-win-v2``), where AsyncAPI 2 lets each trait's win over the message's. The layers are as
        written, each at its path in its document; only a message with two or more of them reads them
        (``_merged_header_layer``).
        """
        traits = (
            self._dereferenced(trait, trait_path, siblings=True)
            for trait, trait_path in _iter_trait_items(message.get("traits"), [*path, "traits"])
        )
        own = AsyncAPIResolvedRef(message, path, self._current_asyncapi_context())
        layers = trait_layers(own, (trait for trait in traits if isinstance(trait.value, dict)), own_wins=True)
        return [
            replace(layer, value=as_mapping(layer.value)["headers"], path=[*layer.path, "headers"])
            for layer in layers
            if "headers" in as_mapping(layer.value)
        ]

    def _merged_header_layer(self, name: str, layer: AsyncAPIResolvedRef) -> YamlValue:
        """Return the headers of a message or trait as they merge, where they are, else as written.

        Read through references, a Multi Format Schema Object merges as the JSON Schema the reader of headers named
        ``name`` reads it as: one that holds a schema object as that schema (``_wrapped_schema``), one that holds
        Avro as the schema it converts it to, at the same place (``_converted_avro_schema``). One in
        Protocol Buffers or XML Schema, which the reader converts to a schema of each message or element, cannot be
        merged. Any other value merges as written, and ``_merge_patch`` reads its references.
        """
        with self._asyncapi_context(layer.context):
            read = self._dereferenced(layer.value, layer.path)
        match _wrapped_schema(read.value):
            case None:
                return layer.value
            case kind, schema if kind in SCHEMA_OBJECT_KINDS:
                return schema
            case "avro", schema:
                with self._asyncapi_context(read.context):
                    location = self._member_location(as_mapping(read.value), "schema")
                    return self._converted_avro_schema(name, schema, [*read.path, "schema"], location).raw_schema
        msg = (
            f"AsyncAPI headers in schemaFormat {stable_repr(as_mapping(read.value)['schemaFormat'])} at "
            f"{_path_to_string(read.path)} cannot be merged with the other headers of the message"
        )
        raise Error(msg)

    def _merged_headers_schemas(
        self, name: str, merged: YamlValue, message: dict[str, Any], path: list[str]
    ) -> list[AsyncAPISchema]:
        """Return the schemas of the merged headers of a message, located where the message's own headers are."""
        location = self._member_location(message, "headers")
        if isinstance(merged, dict):
            merged = _schema_documents.mount_converted_schema(self, merged, location)
        return self._iter_schema_format_schemas(name, merged, [*path, "headers"], location=location)

    def _dereferenced(
        self,
        value: YamlValue,
        path: Sequence[str] = (),
        seen_paths: frozenset[tuple[str, ...]] = frozenset(),
        *,
        siblings: bool = False,
    ) -> AsyncAPIResolvedRef:
        """Return the value a reference names, following references to references, else ``value`` at ``path``.

        It comes with its path and the context of its document. An object that holds ``$ref`` alone is a reference,
        and with ``siblings`` one beside other keywords too, as a trait is read; a reference to one already met ends
        there.
        """
        if (
            not isinstance(value, dict)
            or (len(value) > 1 and not siblings)
            or (resolved := self._resolve_ref_object(value, set(seen_paths))) is None
        ):
            return AsyncAPIResolvedRef(value, list(path), self._current_asyncapi_context())
        with self._asyncapi_context(resolved.context):
            return self._dereferenced(
                resolved.value, resolved.path, seen_paths | {tuple(resolved.path)}, siblings=siblings
            )

    def _iter_binding_schemas(
        self,
        bindings: Any,
        name: str,
        path: list[str],
        seen_paths: set[tuple[str, ...]] | None = None,
    ) -> list[AsyncAPISchema]:
        if (schemas := self._follow(bindings, name, seen_paths, self._iter_binding_schemas)) is not None:
            return schemas
        schemas: list[AsyncAPISchema] = []
        for protocol_name, binding in _iter_mapping_items(bindings):
            if (
                followed := self._recurse_into_ref(
                    binding,
                    name,
                    seen_paths,
                    lambda value, _, ref_path, seen, protocol=protocol_name: self._iter_binding_schemas(
                        {protocol: value}, name, ref_path, seen
                    ),
                    rename=False,
                )
            ) is not None:
                schemas.extend(followed)
            elif isinstance(binding, dict):
                binding_name = _make_model_name(name, protocol_name)
                schemas.extend(
                    schema
                    for field_name, _ in _iter_mapping_items(binding)
                    if field_name in BINDING_SCHEMA_FIELD_NAMES
                    for schema in self._member_format_schemas(
                        binding, field_name, _make_model_name(binding_name, field_name), [*path, protocol_name]
                    )
                )
        return schemas

    def _iter_parameter_schemas(
        self,
        parameter: Any,
        name: str,
        path: list[str],
        seen_paths: set[tuple[str, ...]] | None = None,
    ) -> list[AsyncAPISchema]:
        if (schemas := self._follow(parameter, name, seen_paths, self._iter_parameter_schemas)) is not None:
            return schemas
        return self._member_format_schemas(parameter, "schema", name, path)

    def _iter_trait_schemas(
        self,
        traits: Any,
        name: str,
        path: list[str],
        seen_paths: set[tuple[str, ...]] | None = None,
        headers_name: str | None = None,
    ) -> list[AsyncAPISchema]:
        """Return the schemas of a trait or a list of traits of a message or an operation.

        A trait that is a new reference gives the schemas of its target; any other gives its headers, as
        ``headers_name``, when a message trait may define them (at most one trait of ``traits`` that is no reference
        does, wherever the references stand), then its bindings, named after ``name`` with the suffix ``Trait``.
        """
        schemas: list[AsyncAPISchema] = []
        inline_headers: list[AsyncAPISchema] = []
        for trait, trait_path in _iter_trait_items(traits, path):
            if (
                followed := self._recurse_into_ref(
                    trait, name, seen_paths, partial(self._iter_trait_schemas, headers_name=headers_name), rename=False
                )
            ) is not None:
                schemas.extend(followed)
                continue
            if "headers" in trait and headers_name is not None:
                if any(schema.name == headers_name for schema in inline_headers):
                    msg = f"Multiple AsyncAPI message traits define headers for {_path_to_string(path)}"
                    raise Error(msg)
                inline_headers = self._member_format_schemas(trait, "headers", headers_name, trait_path)
                schemas.extend(inline_headers)
            schemas.extend(
                _member_schemas(
                    trait,
                    "bindings",
                    self._iter_binding_schemas,
                    _make_model_name(name, "Trait"),
                    trait_path,
                    seen_paths,
                )
            )
        return schemas

    def _iter_operation_message_schemas(
        self,
        message: Any,
        name: str,
        path: list[str],
    ) -> list[AsyncAPISchema]:
        if isinstance(message, list):
            return _message_list_schemas(message, self._iter_operation_message_schemas, name, path)
        return self._iter_message_payload_schemas(message, name, path)

    def _iter_operation_reply_schemas(
        self,
        reply: Any,
        name: str,
        path: list[str],
        seen_paths: set[tuple[str, ...]] | None = None,
    ) -> list[AsyncAPISchema]:
        if (
            schemas := self._follow(reply, name, seen_paths, self._iter_operation_reply_schemas, rename=False)
        ) is not None:
            return schemas
        return _member_schemas(
            reply, "messages", self._iter_operation_message_schemas, _make_model_name(name, "Reply"), path
        )

    def _iter_operation_schemas(
        self,
        operation: Any,
        name: str,
        path: list[str],
        seen_paths: set[tuple[str, ...]] | None = None,
    ) -> list[AsyncAPISchema]:
        if (schemas := self._follow(operation, name, seen_paths, self._iter_operation_schemas)) is not None:
            return schemas
        return [
            *_member_schemas(operation, "traits", self._iter_trait_schemas, name, path, seen_paths),
            *_member_schemas(operation, "bindings", self._iter_binding_schemas, name, path, seen_paths),
            *_member_schemas(operation, "messages", self._iter_operation_message_schemas, name, path),
            *_member_schemas(operation, "reply", self._iter_operation_reply_schemas, name, path),
        ]

    def _iter_channel_schemas(
        self,
        channel: Any,
        name: str,
        path: list[str],
        seen_paths: set[tuple[str, ...]] | None = None,
    ) -> list[AsyncAPISchema]:
        if (schemas := self._follow(channel, name, seen_paths, self._iter_channel_schemas)) is not None:
            return schemas
        schemas = _map_schemas(
            channel.get("parameters"), self._iter_parameter_schemas, name, [*path, "parameters"], seen_paths
        )
        schemas.extend(_member_schemas(channel, "bindings", self._iter_binding_schemas, name, path, seen_paths))
        for operation_name in OPERATION_NAMES:
            if isinstance(operation := channel.get(operation_name), dict) and "message" in operation:
                schemas.extend(
                    self._iter_operation_message_schemas(
                        operation["message"], _make_model_name(name, operation_name), [*path, operation_name, "message"]
                    )
                )
        schemas.extend(
            _map_schemas(channel.get("messages"), self._iter_message_payload_schemas, name, [*path, "messages"])
        )
        return schemas

    def _iter_readable_operation_schemas(
        self, operation: object, name: str, path: list[str], seen_paths: set[tuple[str, ...]] | None
    ) -> list[AsyncAPISchema]:
        """Return the schemas of an operation, or none, with a warning, where one is no schema or cannot be found."""
        try:
            return self._iter_operation_schemas(operation, name, path, seen_paths)
        except Error as error:
            warn(f"The traits and bindings of an AsyncAPI operation are left out: {error}", stacklevel=2)
            return []

    def _iter_channel_operation_schemas(
        self, channel: object, name: str, path: list[str], seen_paths: set[tuple[str, ...]] | None = None
    ) -> list[AsyncAPISchema]:
        """Return the schemas of the traits and bindings of the AsyncAPI 2 operations of a channel."""
        if (schemas := self._follow(channel, name, seen_paths, self._iter_channel_operation_schemas)) is not None:
            return schemas
        members = as_mapping(channel)
        operations = {key: members[key] for key in OPERATION_NAMES if key in members}
        return _map_schemas(operations, self._iter_readable_operation_schemas, name, path, seen_paths)

    def _iter_asyncapi_schemas(
        self,
        specification: dict[str, Any],
        path_parts: list[str],
    ) -> list[AsyncAPISchema]:
        """Return the schemas of a document: its component schemas, then those of each of its maps, in that order."""
        components = as_mapping(specification.get("components", {}))
        component_schemas = components.get("schemas")
        schemas = [
            schema
            for schema_name, raw_schema in _iter_mapping_items(component_schemas)
            if isinstance(raw_schema, (dict, bool))
            for schema in self._component_schemas(
                schema_name, raw_schema, [*path_parts, "#/components", "schemas", schema_name]
            )
        ]
        component_maps: tuple[tuple[str, Callable[..., list[AsyncAPISchema]], str], ...] = (
            ("messages", self._iter_message_payload_schemas, ""),
            (
                "messageTraits",
                lambda trait, name, path: self._iter_trait_schemas(
                    trait, name.removesuffix("Headers") or name, path, headers_name=name
                ),
                "Headers",
            ),
            ("parameters", self._iter_parameter_schemas, ""),
            ("channels", self._iter_channel_schemas, ""),
            ("replies", self._iter_operation_reply_schemas, ""),
            ("operations", self._iter_operation_schemas, ""),
            ("operationTraits", self._iter_trait_schemas, ""),
        )
        for key, walker, suffix in component_maps:
            path = [*path_parts, "#/components", key]
            schemas.extend(_map_schemas(components.get(key), walker, "", path, suffix=suffix))
        for key, walker in (("channels", self._iter_channel_schemas), ("operations", self._iter_operation_schemas)):
            schemas.extend(_map_schemas(specification.get(key), walker, "", [*path_parts, f"#/{key}"]))
        return schemas

    def _iter_channels_operation_schemas(
        self, specification: Mapping[str, object], path_parts: list[str]
    ) -> list[AsyncAPISchema]:
        """Return the schemas of the traits and bindings of the AsyncAPI 2 operations of a document."""
        components = as_mapping(specification.get("components", {}))
        walker = self._iter_channel_operation_schemas
        return [
            *_map_schemas(components.get("channels"), walker, "", [*path_parts, "#/components", "channels"]),
            *_map_schemas(specification.get("channels"), walker, "", [*path_parts, "#/channels"]),
        ]

    def _resolve_asyncapi_unparsed_json_pointer(
        self,
        context_sources: dict[tuple[str, ...], AsyncAPIContext],
    ) -> None:
        """Parse the targets each AsyncAPI context reserves (``_parse_reserved_rounds``), from its document.

        Then the components of loaded documents that wait for the last reference (``_parse_loaded_components``).
        """
        self._parse_reserved_rounds(
            lambda: ((list(root), self._asyncapi_context(context)) for root, context in context_sources.items())
        )
        self._parse_loaded_components()

    def parse_raw(self) -> None:
        """Parse AsyncAPI component schemas and message payload/header schemas.

        The schemas of the traits and bindings of AsyncAPI 2 operations come after those of every document, so every
        other schema is named before them; one a reference names by then is left to it. They read the discriminators
        their own document and those it loaded declare, as its other schemas do.
        """
        parsed_paths: set[tuple[str, ...]] = set()
        context_sources: dict[tuple[str, ...], AsyncAPIContext] = {}
        documents = []
        with self._parsing_session(lambda: self._resolve_asyncapi_unparsed_json_pointer(context_sources)):
            self._prepare_input_documents()
            for path, raw in self._input_documents.items():
                self.remote_object_cache[str((self.base_path / path).resolve())] = raw
            for source, path_parts in _schema_documents.get_context_source_path_parts(self):
                if self.validation:
                    warn_deprecated("cli.validation")

                self.raw_obj = specification = self._load_source_dict(source)
                _schema_documents.cache_source_ref_body(self, source, specification)
                self.raw_obj = specification = _schema_documents.prepare_schema_resources(
                    self, self.raw_obj, path_parts
                )
                record_parsed_root("document", _schema_documents.document_root(self, path_parts), path_parts)
                context_sources[tuple(path_parts)] = self._current_asyncapi_context()
                self._collect_discriminator_schemas()
                discriminators = (
                    self._discriminator_documents,
                    self._discriminator_schemas,
                    self._discriminator_subtypes,
                    self._string_discriminators,
                )
                documents.append((source.path, path_parts, context_sources[tuple(path_parts)], discriminators))
                self._parse_asyncapi_schemas(
                    self._iter_asyncapi_schemas(specification, path_parts), parsed_paths, context_sources
                )
            for source_path, path_parts, context, discriminators in documents:
                if self.current_source_path is not None:
                    self.current_source_path = source_path
                (
                    self._discriminator_documents,
                    self._discriminator_schemas,
                    self._discriminator_subtypes,
                    self._string_discriminators,
                ) = discriminators
                with self._asyncapi_context(context) as specification:
                    schemas = self._iter_channels_operation_schemas(specification, path_parts)
                for schema in [schema for schema in schemas if self.model_resolver.get(schema.path) is None]:
                    self._parse_readable_operation_schema(schema, parsed_paths, context_sources)

    def _parse_asyncapi_schemas(
        self,
        schemas: list[AsyncAPISchema],
        parsed_paths: set[tuple[str, ...]],
        context_sources: dict[tuple[str, ...], AsyncAPIContext],
    ) -> None:
        """Parse schemas, each path once, and keep the context of each root they are read in."""
        for schema in schemas:
            context_sources[tuple(schema.context.root_parts)] = schema.context
            path_key = tuple(schema.path)
            if path_key in parsed_paths:
                continue
            parsed_paths.add(path_key)
            self._parse_asyncapi_schema(schema)

    def _parse_readable_operation_schema(
        self,
        schema: AsyncAPISchema,
        parsed_paths: set[tuple[str, ...]],
        context_sources: dict[tuple[str, ...], AsyncAPIContext],
    ) -> None:
        """Parse a trait or binding schema, or leave it out with a warning where it cannot be read."""
        try:
            self._parse_asyncapi_schemas([schema], parsed_paths, context_sources)
        except Error as error:
            warn(f"A schema of the traits and bindings of an AsyncAPI operation is left out: {error}", stacklevel=2)

    def _parse_asyncapi_schema(self, schema: AsyncAPISchema) -> None:
        """Parse one schema a document holds, in the document context it is read in, the first time its path is met."""
        if parsed_roots_recording():
            role = "avro" if schema.parse_as_file else "declared"
            location = schema.location or self._raw_location(schema.raw_schema)
            converted = location is not None and self._graph.is_converted(location)
            record_parsed_root(role, location, schema.path, schema.raw_schema if converted else None)
        with self._asyncapi_context(schema.context):
            self._parse_raw_at(schema.name, schema.raw_schema, schema.path, schema.location)
