"""XML Schema parser implementation.

Converts W3C XML Schema (XSD) documents into the JSON Schema shape consumed by
the existing JSON Schema parser.
"""

from __future__ import annotations

import codecs
import contextlib
import io
import re
import warnings
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from threading import RLock
from typing import TYPE_CHECKING, Any, ClassVar, NamedTuple, cast
from xml.etree import ElementTree as ET  # noqa: S405

from typing_extensions import Unpack

from datamodel_code_generator._caches import BoundedLru, SeenKeys
from datamodel_code_generator._format_types import DatetimeClassType
from datamodel_code_generator._json_schema import definition_ref, json_nodes
from datamodel_code_generator._name_words import first_upper
from datamodel_code_generator._paths import working_directory
from datamodel_code_generator._shared_types import Error
from datamodel_code_generator._xmlschema_detection import XML_SCHEMA_NAMESPACE, XML_SCHEMA_TAG
from datamodel_code_generator._xmlschema_detection import is_xml_schema_text as _is_xml_schema_text
from datamodel_code_generator.enums import VersionMode, XMLSchemaVersion
from datamodel_code_generator.parser import _schema_documents, _xmlschema_literals
from datamodel_code_generator.parser._convert_common import _copy_schema, _name_definitions
from datamodel_code_generator.parser._null_facts import with_null
from datamodel_code_generator.parser._xmlschema_literals import (
    _PythonExpression,
    _safe_bool,
    _safe_date_expression,
    _safe_datetime_expression,
    _safe_day_time_duration_expression,
    _safe_float,
    _safe_time_expression,
    invalid_duration_message,
)
from datamodel_code_generator.parser.base import Source, title_to_class_name
from datamodel_code_generator.parser.jsonschema import JsonSchemaParser
from datamodel_code_generator.parser.schema_version import configured_version
from datamodel_code_generator.python_literal import runtime_expression_imports
from datamodel_code_generator.util import record_watch_dependency

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator, Sequence
    from collections.abc import Set as AbstractSet
    from urllib.parse import ParseResult

    from datamodel_code_generator._source import YamlValue
    from datamodel_code_generator._types import XMLSchemaParserConfigDict
    from datamodel_code_generator.config import XMLSchemaParserConfig
    from datamodel_code_generator.python_literal import PythonRuntimeExpression

XML_SCHEMA_VERSIONING_NAMESPACE = "http://www.w3.org/2007/XMLSchema-versioning"
XSD11_ELEMENTS = frozenset({"alternative", "assert", "assertion", "defaultOpenContent", "openContent", "override"})
UNBOUNDED = "unbounded"
INTERNAL_OCCURS_ARRAY = "x-xsd-occurs-array"
UNSUPPORTED_XSD_PATTERN = re.compile(r"\\[iIcCpP]|-\[|&&")

DAY_TIME_DURATION_PATTERN = _xmlschema_literals.DAY_TIME_DURATION_PATTERN
IMPORT_DATETIME_MODULE = _xmlschema_literals.IMPORT_DATETIME_MODULE
XML_DATE_PATTERN = _xmlschema_literals.XML_DATE_PATTERN
XSD_WHITESPACE_CHARS = _xmlschema_literals.XSD_WHITESPACE_CHARS
_datetime_expression = _xmlschema_literals._datetime_expression  # noqa: SLF001
_normalize_timezone = _xmlschema_literals._normalize_timezone  # noqa: SLF001
_collect_python_expression_imports = runtime_expression_imports

_XMLSCHEMA_LITERAL_REEXPORTS: tuple[tuple[str, object], ...] = (
    ("DAY_TIME_DURATION_PATTERN", DAY_TIME_DURATION_PATTERN),
    ("IMPORT_DATETIME_MODULE", IMPORT_DATETIME_MODULE),
    ("XML_DATE_PATTERN", XML_DATE_PATTERN),
    ("XSD_WHITESPACE_CHARS", XSD_WHITESPACE_CHARS),
    ("_datetime_expression", _datetime_expression),
    ("_normalize_timezone", _normalize_timezone),
    ("_collect_python_expression_imports", _collect_python_expression_imports),
)

JsonSchema = dict[str, Any]
QNameKey = tuple[str | None, str]
DefinitionKey = tuple[str, str | None, str]
_ExtensionStep = tuple[ET.Element, tuple[ET.Element, ...]]
_ElementNameKey = tuple[str, QNameKey]
PYTHON_NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_XML_SCHEMA_DATA_CACHE_MAX_SIZE = 128
_XMLSchemaDataCacheKey = tuple[
    Path, Path, str, str, XMLSchemaVersion | None, VersionMode | None, bool, bool, frozenset[Path] | None
]
_XMLSchemaDataSeenKey = tuple[
    Path, Path, str, XMLSchemaVersion | None, VersionMode | None, bool, bool, frozenset[Path] | None
]


class _XMLSchemaDataCacheEntry(NamedTuple):
    data: dict[str, YamlValue]
    dependencies: tuple[tuple[Path, str], ...]


_xml_schema_data_cache: BoundedLru[_XMLSchemaDataCacheKey, _XMLSchemaDataCacheEntry] = BoundedLru()
_xml_schema_data_seen_keys: SeenKeys[_XMLSchemaDataSeenKey] = SeenKeys()
_xml_schema_data_cache_lock = RLock()


STRING_SCHEMA: JsonSchema = {"type": "string"}
INTEGER_SCHEMA: JsonSchema = {"type": "integer"}
NUMBER_SCHEMA: JsonSchema = {"type": "number"}
BOOLEAN_SCHEMA: JsonSchema = {"type": "boolean"}
DECIMAL_SCHEMA: JsonSchema = {"type": "number", "format": "decimal"}
DATETIME_SCHEMA: JsonSchema = {"type": "string", "format": "date-time"}


class _OccurrenceContext(NamedTuple):
    required: bool = True
    repeating: bool = False
    min_items: int | None = None
    max_items: int | None = 1  # Multiplicative identity; None denotes an unbounded maximum.
    path: tuple[ET.Element, ...] = ()


DEFAULT_OCCURRENCE = _OccurrenceContext()


class _ElementDeclaration(NamedTuple):
    """One declaration of an element name in a content model, as the particle walk reads it.

    ``path`` holds the particles and group references from the content model down to the declaration, ``schema`` the
    property schema of the declaration alone, ``required`` whether every document holds the element, and
    ``expanded_name`` the namespace and local name of the XML element it declares.
    """

    path: tuple[ET.Element, ...]
    schema: JsonSchema
    required: bool
    expanded_name: QNameKey


def _occurs_array_schema(items: JsonSchema, minimum: int, maximum: int | None) -> JsonSchema:
    """Return the list schema of an element that occurs ``minimum`` to ``maximum`` times (None: unbounded)."""
    array_schema: JsonSchema = {"type": "array", "items": items}
    if minimum:
        array_schema["minItems"] = minimum
    if maximum is not None:
        array_schema["maxItems"] = maximum
    array_schema[INTERNAL_OCCURS_ARRAY] = True
    return array_schema


def _is_occurs_array(schema: JsonSchema) -> bool:
    """Whether a property schema is the list that minOccurs and maxOccurs make, not a list-typed value."""
    return schema.get("type") == "array" and bool(schema.get(INTERNAL_OCCURS_ARRAY))


def _declaration_count(declaration: _ElementDeclaration) -> tuple[int, int | None]:
    """How many values one declaration adds to a document: the minimum and the maximum, None when unbounded.

    The minimum of a list counts only where the declaration is required: its minItems holds when the element occurs,
    and a choice or an optional particle above it may leave the element out.
    """
    schema = declaration.schema
    if _is_occurs_array(schema):
        return (schema.get("minItems", 0) if declaration.required else 0), schema.get("maxItems")
    return int(declaration.required), 1


def _particle_count(declarations: Sequence[_ElementDeclaration], depth: int) -> tuple[int, int | None]:
    """How many values the declarations below one particle add up to: the minimum and the maximum, None when unbounded.

    The declarations share their path up to ``depth``. A choice holds one of its branches, so it takes the smallest
    minimum and the largest maximum of the branches that declare the name; a sequence, an all group and a group
    reference hold all of theirs, so they add the counts up. Each count already holds the occurs of every particle
    above its declaration, a factor that both the sums and the choice's minimum and maximum keep.
    """
    counts: list[tuple[int, int | None]] = []
    branches: dict[int, list[_ElementDeclaration]] = {}
    for declaration in declarations:
        if len(declaration.path) == depth:
            counts.append(_declaration_count(declaration))
        else:
            branches.setdefault(id(declaration.path[depth]), []).append(declaration)
    counts.extend(_particle_count(branch, depth + 1) for branch in branches.values())
    minimums = [minimum for minimum, _ in counts]
    maximums = [maximum for _, maximum in counts if maximum is not None]
    unbounded = len(maximums) < len(counts)
    if depth and _is_xsd_element(declarations[0].path[depth - 1], "choice"):
        return min(minimums), None if unbounded else max(maximums)
    return sum(minimums), None if unbounded else sum(maximums)


def _fold_declarations(declarations: Sequence[_ElementDeclaration]) -> JsonSchema:
    """Return the property schema that holds every declaration of one element name in a content model.

    Declarations of other XML names under the same local name (another namespace or form) give way to the last one,
    as one property holds one XML name. The declarations of the last one's name that a document can hold together
    are one list with the bounds they add up to, the schema minOccurs and maxOccurs give one declaration; alternatives
    in a choice hold one value and keep the last declaration's schema.
    """
    last = declarations[-1]
    kept = [declaration for declaration in declarations if declaration.expanded_name == last.expanded_name]
    if len(kept) == 1:
        return last.schema
    minimum, maximum = _particle_count(kept, 0)
    if maximum is not None and maximum <= 1 and not any(_is_occurs_array(declaration.schema) for declaration in kept):
        return last.schema
    items: list[JsonSchema] = []
    for declaration in kept:
        item = declaration.schema["items"] if _is_occurs_array(declaration.schema) else declaration.schema
        if item not in items:
            items.append(item)
    return _occurs_array_schema(items[0] if len(items) == 1 else {"anyOf": items}, minimum, maximum)


class _Occurs(NamedTuple):
    """The `minOccurs` and `maxOccurs` of an element, particle, group or wildcard as written, and what they say.

    Row `legacy-string-occurs-tests`: `may_occur`, `optional` and `repeats` compare the strings "0" and "1", while the
    bounds that `_apply_occurs` and the combine functions compute read the raw values with `_safe_int` (so "00" is 0
    there).
    """

    min_occurs: str | None
    max_occurs: str | None
    may_occur: bool
    optional: bool
    repeats: bool


def _occurs(owner: ET.Element) -> _Occurs:
    """Read the occurrence bounds of an element as written (row ``legacy-string-occurs-tests``)."""
    min_occurs, max_occurs = owner.get("minOccurs"), owner.get("maxOccurs")
    return _Occurs(min_occurs, max_occurs, max_occurs != "0", min_occurs == "0", max_occurs not in {None, "1"})


def _xsd_boolean_attribute(element: ET.Element, name: str) -> bool:
    """Read an xs:boolean attribute: ``true`` and ``1`` (whitespace collapsed) are true, anything else is false."""
    return (value := element.get(name)) is not None and _safe_bool(value) is True


_NUMERIC_FACET_KEYS = {
    "minInclusive": "minimum",
    "maxInclusive": "maximum",
    "minExclusive": "exclusiveMinimum",
    "maxExclusive": "exclusiveMaximum",
}
_TEMPORAL_READERS = {
    "date": _safe_date_expression,
    "time": _safe_time_expression,
    "date-time": _safe_datetime_expression,
    "duration": _safe_day_time_duration_expression,
}

BUILTIN_TYPE_SCHEMAS: dict[str, JsonSchema] = {
    "anySimpleType": {},
    "anyAtomicType": {},
    "anyType": {},
    "anyURI": {"type": "string", "format": "uri"},
    "base64Binary": {"type": "string", "format": "byte"},
    "boolean": BOOLEAN_SCHEMA,
    "byte": {"type": "integer", "minimum": -128, "maximum": 127},
    "date": {"type": "string", "format": "date"},
    "dateTime": DATETIME_SCHEMA,
    "decimal": DECIMAL_SCHEMA,
    "double": NUMBER_SCHEMA,
    "duration": STRING_SCHEMA,
    "dayTimeDuration": {"type": "string", "format": "duration"},
    "ENTITIES": {"type": "array", "items": STRING_SCHEMA},
    "ENTITY": STRING_SCHEMA,
    "float": NUMBER_SCHEMA,
    "gDay": {"type": "string"},
    "gMonth": {"type": "string"},
    "gMonthDay": {"type": "string"},
    "gYear": {"type": "string"},
    "gYearMonth": {"type": "string"},
    "hexBinary": STRING_SCHEMA,
    "ID": STRING_SCHEMA,
    "IDREF": STRING_SCHEMA,
    "IDREFS": {"type": "array", "items": STRING_SCHEMA},
    "int": {"type": "integer", "minimum": -2147483648, "maximum": 2147483647},
    "integer": INTEGER_SCHEMA,
    "language": STRING_SCHEMA,
    "long": {"type": "integer", "minimum": -9223372036854775808, "maximum": 9223372036854775807},
    "Name": STRING_SCHEMA,
    "NCName": STRING_SCHEMA,
    "negativeInteger": {"type": "integer", "maximum": -1},
    "NMTOKEN": STRING_SCHEMA,
    "NMTOKENS": {"type": "array", "items": STRING_SCHEMA},
    "nonNegativeInteger": {"type": "integer", "minimum": 0},
    "nonPositiveInteger": {"type": "integer", "maximum": 0},
    "normalizedString": STRING_SCHEMA,
    "NOTATION": STRING_SCHEMA,
    "positiveInteger": {"type": "integer", "minimum": 1},
    "QName": STRING_SCHEMA,
    "short": {"type": "integer", "minimum": -32768, "maximum": 32767},
    "string": STRING_SCHEMA,
    "time": {"type": "string", "format": "time"},
    "token": STRING_SCHEMA,
    "unsignedByte": {"type": "integer", "minimum": 0, "maximum": 255},
    "unsignedInt": {"type": "integer", "minimum": 0, "maximum": 4294967295},
    "unsignedLong": {"type": "integer", "minimum": 0, "maximum": 18446744073709551615},
    "unsignedShort": {"type": "integer", "minimum": 0, "maximum": 65535},
    "yearMonthDuration": STRING_SCHEMA,
    "dateTimeStamp": {"type": "string", "format": "date-time"},
}


def is_xml_schema_text(text: str) -> bool:
    """Return whether text is an XML Schema document."""
    return _is_xml_schema_text(text)


def _schema_dicts(value: Any) -> Iterator[dict[str, Any]]:
    return (node for node in json_nodes(value) if isinstance(node, dict))


def _local_name(tag_or_qname: str) -> str:
    if "}" in tag_or_qname:
        return tag_or_qname.rsplit("}", maxsplit=1)[-1]
    return tag_or_qname.rsplit(":", maxsplit=1)[-1]


def _namespace(tag: str) -> str | None:
    if tag.startswith("{"):
        return tag[1:].split("}", maxsplit=1)[0]
    return None


def _is_xsd_element(element: ET.Element, *names: str) -> bool:
    return _namespace(element.tag) == XML_SCHEMA_NAMESPACE and _local_name(element.tag) in names


def _xsd_children(element: ET.Element, *names: str) -> Iterator[ET.Element]:
    for child in element:
        if _is_xsd_element(child, *names):
            yield child


def _first_xsd_child(element: ET.Element, *names: str) -> ET.Element | None:
    return next(_xsd_children(element, *names), None)


def _documentation(element: ET.Element) -> str | None:
    docs: list[str] = []
    for annotation in _xsd_children(element, "annotation"):
        for documentation in _xsd_children(annotation, "documentation"):
            text = "".join(documentation.itertext()).strip()
            if text:
                docs.append(text)
    return "\n\n".join(docs) or None


def _to_class_title(name: str) -> str:
    if PYTHON_NAME_PATTERN.match(name):
        return first_upper(name)
    return title_to_class_name(name)


def _safe_int(value: str) -> int | None:
    try:
        return int(value)
    except ValueError:
        return None


def _escape_xsd_anchors(value: str) -> str:
    """Escape literal ``^`` and ``$`` outside character classes for Python and Rust regex engines."""
    out: list[str] = []
    escaped = False
    in_class = False
    for ch in value:
        if escaped:
            out.append(ch)
            escaped = False
        elif ch == "\\":
            out.append(ch)
            escaped = True
        elif ch == "[":
            in_class = True
            out.append(ch)
        elif ch == "]":
            in_class = False
            out.append(ch)
        elif not in_class and ch in {"^", "$"}:
            out.append(f"\\{ch}")
        else:
            out.append(ch)
    return "".join(out)


def _is_supported_pattern(value: str) -> bool:
    if UNSUPPORTED_XSD_PATTERN.search(value):
        return False
    with contextlib.suppress(re.error):
        re.compile(rf"\A(?:{value})$")
        return True
    return False


def _unanchor_xsd_pattern(pattern: str) -> str:
    r"""Strip one single-facet ``\A(?:...)$`` wrapper before combining patterns."""
    if pattern.startswith(r"\A(?:") and pattern.endswith(")$"):
        return pattern[5:-2]
    return pattern


def _version_decimal(version: XMLSchemaVersion) -> Decimal:
    return Decimal(version.value)


def _safe_decimal(value: str) -> Decimal | None:
    try:
        return Decimal(value)
    except InvalidOperation:
        return None


def _versioning_value(element: ET.Element, name: str) -> Decimal | None:
    value = element.get(f"{{{XML_SCHEMA_VERSIONING_NAMESPACE}}}{name}")
    return _safe_decimal(value) if value is not None else None


def _has_xmlschema_versioning_attribute(element: ET.Element) -> bool:
    return any(_namespace(attribute) == XML_SCHEMA_VERSIONING_NAMESPACE for attribute in element.attrib)


def _read_xml_text(path: Path, encoding: str, data: bytes | None = None) -> str:
    record_watch_dependency(path)
    return _decode_xml_bytes(path.read_bytes() if data is None else data, encoding)


def _decode_xml_bytes(data: bytes, encoding: str) -> str:
    for bom, xml_encoding in (
        (codecs.BOM_UTF8, "utf-8-sig"),
        (codecs.BOM_UTF32_LE, "utf-32"),
        (codecs.BOM_UTF32_BE, "utf-32"),
        (codecs.BOM_UTF16_LE, "utf-16"),
        (codecs.BOM_UTF16_BE, "utf-16"),
    ):
        if data.startswith(bom):
            return data.decode(xml_encoding)
    return data.decode(encoding)


def _digest_bytes(data: bytes) -> str:
    return sha256(data).hexdigest()


def _digest_path(path: Path) -> str:
    record_watch_dependency(path)
    return _digest_bytes(path.read_bytes())


def _xml_schema_cache_dependencies(paths: AbstractSet[Path]) -> tuple[tuple[Path, str], ...]:
    return tuple((path, _digest_path(path)) for path in sorted(paths))


def _xml_schema_cache_entry_is_fresh(entry: _XMLSchemaDataCacheEntry) -> bool:
    return all(path.is_file() and _digest_path(path) == digest for path, digest in entry.dependencies)


def _load_xml_schema_data_from_path(
    path: Path,
    base_path: Path,
    encoding: str,
    *,
    xmlschema_version: XMLSchemaVersion | None,
    schema_version_mode: VersionMode | None,
    use_xmlschema_datetime_default: bool,
    source_safe_non_finite: bool,
    input_files: frozenset[Path] | None,
) -> dict[str, YamlValue]:
    resolved_path = path.resolve()
    resolved_base_path = base_path.resolve()
    options = (
        xmlschema_version,
        schema_version_mode,
        use_xmlschema_datetime_default,
        source_safe_non_finite,
        input_files,
    )
    seen_key = (resolved_path, resolved_base_path, encoding, *options)
    with _xml_schema_data_cache_lock:
        use_cache = _xml_schema_data_seen_keys.mark(seen_key, _XML_SCHEMA_DATA_CACHE_MAX_SIZE)

    converter = _XMLSchemaConverter(
        base_path=base_path,
        encoding=encoding,
        xmlschema_version=xmlschema_version,
        schema_version_mode=schema_version_mode,
        use_xmlschema_datetime_default=use_xmlschema_datetime_default,
        source_safe_non_finite=source_safe_non_finite,
        input_files=input_files,
    )
    if not use_cache:
        return converter.convert(Source(path=path.relative_to(base_path), text=_read_xml_text(path, encoding)))

    cache_key = (resolved_path, resolved_base_path, _digest_path(resolved_path), encoding, *options)
    with _xml_schema_data_cache_lock:
        if (entry := _xml_schema_data_cache.recent(cache_key, _xml_schema_cache_entry_is_fresh)) is not None:
            return _copy_schema(entry.data)

    data = converter.convert(Source(path=path.relative_to(base_path), text=_read_xml_text(path, encoding)))
    dependencies = _xml_schema_cache_dependencies(converter.loaded_source_paths)
    with _xml_schema_data_cache_lock:
        _xml_schema_data_cache.put(
            cache_key,
            _XMLSchemaDataCacheEntry(data=_copy_schema(data), dependencies=dependencies),
            _XML_SCHEMA_DATA_CACHE_MAX_SIZE,
        )
    return data


def _clear_xml_schema_data_cache() -> None:
    with _xml_schema_data_cache_lock:
        _xml_schema_data_cache.clear()
        _xml_schema_data_seen_keys.clear()


def detect_xmlschema_version(source: ET.Element | str) -> XMLSchemaVersion:
    """Detect XML Schema version from XSD 1.1 versioning attributes and constructs."""
    root = ET.fromstring(source) if isinstance(source, str) else source  # noqa: S314
    for element in root.iter():
        if _has_xmlschema_versioning_attribute(element) or _is_xsd_element(element, *XSD11_ELEMENTS):
            return XMLSchemaVersion.V11
    return XMLSchemaVersion.V10


def convert_xml_schema_data(
    raw_schema: Any,
    *,
    base_path: Path | None = None,
    xmlschema_version: XMLSchemaVersion | None = None,
    schema_version_mode: VersionMode | None = None,
    encoding: str = "utf-8",
) -> dict[str, YamlValue]:
    """Convert an XML Schema source string to JSON Schema data."""
    return _convert_xml_schema_data(
        raw_schema,
        base_path=base_path,
        xmlschema_version=xmlschema_version,
        schema_version_mode=schema_version_mode,
        encoding=encoding,
        source_safe_non_finite=False,
    )


def _convert_xml_schema_data(
    raw_schema: Any,
    *,
    base_path: Path | None = None,
    xmlschema_version: XMLSchemaVersion | None = None,
    schema_version_mode: VersionMode | None = None,
    encoding: str = "utf-8",
    source_safe_non_finite: bool,
    placeholder_title: bool = True,
    input_files: frozenset[Path] | None = None,
) -> dict[str, YamlValue]:
    """Convert XML Schema data for a parser that may need source-safe float values.

    A root that holds several global elements takes the title ``Model``, unless ``placeholder_title`` is False. With
    ``input_files``, the schema includes or imports no other file (``_XMLSchemaConverter``).
    """
    if not isinstance(raw_schema, str):
        msg = "XML Schema schemaFormat requires an XSD schema string"
        raise Error(msg)
    return _XMLSchemaConverter(
        base_path=base_path or working_directory(),
        encoding=encoding,
        xmlschema_version=xmlschema_version,
        schema_version_mode=schema_version_mode,
        source_safe_non_finite=source_safe_non_finite,
        input_files=input_files,
    ).convert(Source(path=Path("__asyncapi_schema__.xsd"), text=raw_schema), placeholder_title=placeholder_title)


class _XMLSchemaConverter:
    def __init__(
        self,
        base_path: Path,
        encoding: str,
        *,
        xmlschema_version: XMLSchemaVersion | None = None,
        schema_version_mode: VersionMode | None = None,
        use_xmlschema_datetime_default: bool = False,
        source_safe_non_finite: bool = False,
        input_files: frozenset[Path] | None = None,
        detected_file: Path | None = None,
    ) -> None:
        """Convert XML Schema sources read from ``base_path``.

        With ``input_files`` (under --untrusted-input), an include, import, redefine or override reads only those files.
        For a root read as text during detection, ``detected_file`` anchors locations the old base would refuse.
        A location already inside the input directory keeps its meaning even when the file is missing.
        """
        self.base_path = base_path
        self.encoding = encoding
        self.xmlschema_version = xmlschema_version
        self.schema_version_mode = schema_version_mode or VersionMode.Lenient
        self.use_xmlschema_datetime_default = use_xmlschema_datetime_default
        self.source_safe_non_finite = source_safe_non_finite
        self.input_files = input_files
        self.detected_file = detected_file
        self.namespaces: dict[str, str] = {}
        self.simple_types: dict[QNameKey, ET.Element] = {}
        self.complex_types: dict[QNameKey, ET.Element] = {}
        self.elements: dict[QNameKey, ET.Element] = {}
        self.attributes: dict[QNameKey, ET.Element] = {}
        self.groups: dict[QNameKey, ET.Element] = {}
        self.attribute_groups: dict[QNameKey, ET.Element] = {}
        self.default_open_content: ET.Element | None = None
        self._redefined_bases: dict[tuple[str, QNameKey], ET.Element] = {}
        self._active_refs: set[tuple[str, QNameKey]] = set()
        self.substitution_groups: dict[QNameKey, set[QNameKey]] = {}
        self.substitution_members: set[QNameKey] = set()
        self.referenced_elements: set[QNameKey] = set()
        self.local_elements: set[QNameKey] = set()
        self._loaded_locations: set[tuple[Path, str | None]] = set()
        self._element_namespaces: dict[int, dict[str, str]] = {}
        self._chameleon_namespaces: dict[int, str | None] = {}
        self._local_element_keys: dict[int, QNameKey] = {}
        self._building_definitions: set[DefinitionKey] = set()
        self._built_definitions: dict[DefinitionKey, JsonSchema] = {}
        self._definitions: dict[str, JsonSchema] = {}
        self._definition_names: dict[DefinitionKey, str] = {}
        self._simple_type_keys: dict[str, DefinitionKey] = {}
        self._extension_node_cache: dict[int, tuple[_ExtensionStep, frozenset[_ElementNameKey], ET.Element | None]] = {}
        self.loaded_source_paths: set[Path] = set()

    def convert(self, source: Source, *, placeholder_title: bool = True) -> dict[str, YamlValue]:
        if source.raw_data is not None:
            if not isinstance(source.raw_data, dict):  # pragma: no cover - not proven unreachable
                msg = f"Expected dict, got {type(source.raw_data).__name__}"
                raise TypeError(msg)
            return source.raw_data
        source_path = self.base_path / source.path
        self.loaded_source_paths.add(source_path.resolve())
        root = self._parse_schema(source.text, source_path)
        version = self._detect_effective_xmlschema_version(root, source_path)
        self._prepare_schema_root(root, version)
        self._collect_schema(root, source_path, version, is_root=True)

        self._prepare_definition_names()
        self._build_definitions()
        global_elements = [
            (key, element)
            for key, element in self.elements.items()
            if key in self.local_elements
            and element.get("name")
            and not _xsd_boolean_attribute(element, "abstract")
            and key not in self.substitution_members
        ]

        if len(global_elements) == 1:
            root_key, root_element = global_elements[0]
            root_name = root_element.get("name") or "Model"
            root_type = root_element.get("type")
            root_type_key = (
                self._resolve_key(root_type, self.simple_types, self.complex_types, element=root_element)
                if root_type
                else None
            )
            root_definition_key = (
                self._type_definition_key(root_type_key) if root_type_key else self._element_definition_key(root_key)
            )
            root_definition_name = self._definition_name(root_definition_key)
            if (
                root_type is not None
                and _local_name(root_type) == root_name
                and root_definition_name in self._definitions
            ):
                schema = _copy_schema(self._definitions[root_definition_name])
                schema.setdefault("title", _to_class_title(root_name))
                if not self._has_definition_ref(root_definition_key):
                    self._definitions.pop(root_definition_name)
            else:
                schema = self._convert_global_element_as_root(root_element, root_name)
        else:
            properties: dict[str, JsonSchema] = {}
            for _key, element in global_elements:
                name = cast("str", element.get("name"))
                properties[name] = self._convert_global_element_as_property(element)
            schema = {
                **({"title": "Model"} if placeholder_title else {}),
                "type": "object",
                "properties": properties,
                "required": list(properties),
            }

        if self._definitions:
            schema["definitions"] = self._definitions
        schema.setdefault("$schema", "http://json-schema.org/draft-07/schema#")
        for item in _schema_dicts(schema):
            item.pop(INTERNAL_OCCURS_ARRAY, None)
        return cast("dict[str, YamlValue]", schema)

    def _detect_effective_xmlschema_version(
        self,
        root: ET.Element,
        source_path: Path,
        seen_locations: set[Path] | None = None,
    ) -> XMLSchemaVersion:
        if (configured := configured_version(self.xmlschema_version, XMLSchemaVersion.Auto)) is not None:
            return configured
        version = detect_xmlschema_version(root)
        seen = seen_locations if seen_locations is not None else set()
        for _child, location, included_root in self._included_schemas(root, source_path, seen):
            included_version = self._detect_effective_xmlschema_version(included_root, location, seen)
            if _version_decimal(included_version) > _version_decimal(version):
                version = included_version
        return version

    def _included_schemas(
        self, root: ET.Element, source_path: Path, seen: set[Path] | None = None
    ) -> Iterator[tuple[ET.Element, Path, ET.Element]]:
        """Parse each local schema an include, import, redefine or override names, skipping `seen` locations."""
        for child in _xsd_children(root, "include", "import", "redefine", "override"):
            if not (schema_location := child.get("schemaLocation")):
                continue
            location = self._resolve_schema_location(source_path, schema_location)
            # Refused before the existence check, so that the outcome tells nothing about files outside the input; a
            # location already seen was read, so it is a file of the input.
            if self.input_files is not None and location not in self.input_files:
                msg = (
                    f"Reading the XML Schema {_local_name(child.tag)} schemaLocation {schema_location} is refused "
                    "under --untrusted-input.\nReason: --untrusted-input reads only the input, so a schema can include "
                    "or import only a file of the input."
                )
                raise Error(msg)
            if (seen is not None and location in seen) or not location.is_file():
                continue
            self.loaded_source_paths.add(location)
            if seen is not None:
                seen.add(location)
            yield child, location, self._parse_schema(_read_xml_text(location, self.encoding), location)

    def _resolve_schema_location(self, source_path: Path, schema_location: str) -> Path:
        base_path = self.base_path.resolve()
        source_dir = source_path.parent if source_path.name else self.base_path
        location = (source_dir / schema_location).resolve()
        if self.detected_file is not None and source_path == self.base_path and not location.is_relative_to(base_path):
            location = (self.detected_file.parent / schema_location).resolve()
        if location.is_relative_to(base_path):
            return location

        msg = (
            f"Blocked unsafe XML Schema schemaLocation: {schema_location}\n"
            "Reason: the resolved file is outside the input base path.\n"
            f"Base path: {base_path}\n"
            f"Resolved path: {location}\n"
            "Move trusted included schemas under the input directory before generating models."
        )
        raise Error(msg)

    def _prepare_schema_root(self, root: ET.Element, version: XMLSchemaVersion) -> None:
        self._check_version_specific_features(root, version)
        self._prune_versioned_elements(root, version)

    def _check_version_specific_features(self, root: ET.Element, version: XMLSchemaVersion) -> None:
        if self.schema_version_mode != VersionMode.Strict or version != XMLSchemaVersion.V10:
            return
        for element in root.iter():
            if _has_xmlschema_versioning_attribute(element):
                warnings.warn(
                    "XML Schema versioning attributes are XSD 1.1 features, but schema version is 1.0",
                    stacklevel=2,
                )
                return
            if _is_xsd_element(element, *XSD11_ELEMENTS):
                warnings.warn(
                    f"xs:{_local_name(element.tag)} is an XSD 1.1 construct, but schema version is 1.0",
                    stacklevel=2,
                )
                return

    def _prune_versioned_elements(self, root: ET.Element, version: XMLSchemaVersion) -> None:
        processor_version = _version_decimal(version)
        for element in root.iter():
            element[:] = [child for child in element if self._is_version_applicable(child, processor_version)]

    def _is_version_applicable(self, element: ET.Element, processor_version: Decimal) -> bool:  # noqa: PLR6301
        min_version = _versioning_value(element, "minVersion")
        if min_version is not None and processor_version < min_version:
            return False
        max_version = _versioning_value(element, "maxVersion")
        return max_version is None or processor_version < max_version

    def _parse_schema(self, text: str, source_path: Path) -> ET.Element:
        """Return the root element of a schema document, recording the namespaces in scope at each element.

        ``iterparse`` yields only the events it is asked for, so an event that is no namespace event starts an element.
        """
        try:
            root: ET.Element | None = None
            active_namespaces: dict[str, str] = {}
            namespace_stack: list[tuple[str, str | None]] = []
            for event, payload in ET.iterparse(io.StringIO(text), events=("start", "start-ns", "end-ns")):  # noqa: S314
                match event:
                    case "start-ns":
                        prefix, uri = cast("tuple[str, str]", payload)
                        namespace_stack.append((prefix, active_namespaces.get(prefix)))
                        active_namespaces[prefix] = uri
                        self.namespaces.setdefault(prefix, uri)
                    case "end-ns":
                        prefix, previous_uri = namespace_stack.pop()
                        if previous_uri is None:
                            active_namespaces.pop(prefix, None)
                        else:
                            active_namespaces[prefix] = previous_uri
                    case "start":
                        element = cast("ET.Element", payload)
                        if root is None:
                            root = element
                        self._element_namespaces[id(element)] = active_namespaces.copy()
                    case _:  # pragma: no cover - not proven unreachable
                        pass
        except ET.ParseError as exc:
            msg = f"Invalid XML Schema document {source_path}: {exc}"
            raise Error(msg) from exc
        if root is None:  # pragma: no cover - not proven unreachable
            msg = f"Invalid XML Schema document {source_path}: empty document"
            raise Error(msg)
        if root.tag != XML_SCHEMA_TAG:
            msg = f"XML Schema root element must be xs:schema: {source_path}"
            raise Error(msg)
        return root

    def _collect_schema(
        self,
        root: ET.Element,
        source_path: Path,
        version: XMLSchemaVersion,
        *,
        is_root: bool = False,
        namespace_override: str | None = None,
    ) -> None:
        """Collect the declarations of a schema document and of the documents it includes or imports.

        ``namespace_override`` is the target namespace of the schema that includes a document without one. Each element
        of every collected document records it first (``None`` outside such a document), before any name is read:
        the record is keyed by ``id(element)``, and a freed element's id can be reused by an element of another
        document.
        """
        for element in root.iter():
            self._chameleon_namespaces[id(element)] = namespace_override
        schema_namespace = root.get("targetNamespace") or namespace_override
        for child, location, included_root in self._included_schemas(root, source_path):
            self._prepare_schema_root(included_root, version)
            shares_namespace = _local_name(child.tag) in {"include", "redefine", "override"}
            child_namespace_override = (
                schema_namespace if shares_namespace and included_root.get("targetNamespace") is None else None
            )
            if (load_key := (location, child_namespace_override)) not in self._loaded_locations:
                self._loaded_locations.add(load_key)
                self._collect_schema(
                    included_root,
                    location,
                    version,
                    is_root=is_root and shares_namespace,
                    namespace_override=child_namespace_override,
                )
            if _is_xsd_element(child, "redefine", "override"):
                self._collect_schema_declarations(child, schema_namespace, replace=True, is_root=is_root)
        self._collect_schema_declarations(root, schema_namespace, replace=False, is_root=is_root)
        global_declarations = {id(child) for child in root}
        for child in root.iter():
            if not _is_xsd_element(child, "element"):
                continue
            if ref := child.get("ref"):
                self.referenced_elements.add(self._qname_key(ref, child))
            elif (name := child.get("name")) and id(child) not in global_declarations:
                qualified = (child.get("form") or root.get("elementFormDefault")) == "qualified"
                self._local_element_keys[id(child)] = (schema_namespace if qualified else None, name)

    def _collect_schema_declarations(
        self,
        owner: ET.Element,
        schema_namespace: str | None,
        *,
        replace: bool,
        is_root: bool = False,
    ) -> None:
        for child in owner:
            if _namespace(child.tag) == XML_SCHEMA_NAMESPACE:
                self._collect_schema_declaration(child, schema_namespace, replace=replace, is_root=is_root)

    def _collect_schema_declaration(
        self,
        child: ET.Element,
        schema_namespace: str | None,
        *,
        is_root: bool = False,
        replace: bool = False,
    ) -> None:
        if _is_xsd_element(child, "defaultOpenContent"):
            self.default_open_content = child
            return
        name = child.get("name")
        if not name:
            return
        key = (schema_namespace, name)
        name_to_registry = {
            "simpleType": self.simple_types,
            "complexType": self.complex_types,
            "element": self.elements,
            "attribute": self.attributes,
            "group": self.groups,
            "attributeGroup": self.attribute_groups,
        }
        local_name = _local_name(child.tag)
        if (registry := name_to_registry.get(local_name)) is None:
            return
        if local_name == "element":
            if is_root:
                self.local_elements.add(key)
            for substitution_group in (child.get("substitutionGroup") or "").split():
                head_key = self._qname_key(substitution_group, child)
                self.substitution_groups.setdefault(head_key, set()).add(key)
                self.substitution_members.add(key)
        if replace:
            if key in registry:
                self._redefined_bases.setdefault((local_name, key), registry[key])
            registry[key] = child
        else:
            registry.setdefault(key, child)

    def _prepare_definition_names(self) -> None:
        keys = {self._type_definition_key(key) for key in set(self.simple_types) | set(self.complex_types)}
        keys.update(self._element_definition_key(key) for key in self._resolved_referenced_elements())
        qualified_names = {key: key for key in sorted(keys, key=self._definition_sort_key)}
        self._definition_names.update(_name_definitions(qualified_names, _to_class_title, lone="as-written"))
        self._simple_type_keys = {self._ref(key): key for key in map(self._type_definition_key, self.simple_types)}

    def _build_definitions(self) -> None:
        for keys, definition_key in (
            (self.simple_types, self._type_definition_key),
            (self.complex_types, self._type_definition_key),
            (self._resolved_referenced_elements(), self._element_definition_key),
        ):
            for key in sorted(keys, key=self._sort_key):
                self._build_definition(definition_key(key))

    def _build_definition(self, key: DefinitionKey) -> JsonSchema:
        if key in self._built_definitions:
            return self._built_definitions[key]
        if key in self._building_definitions:  # pragma: no cover - not proven unreachable: a type that refers to itself
            return {"$ref": self._ref(key)}
        self._building_definitions.add(key)
        qname_key = key[1:]
        if key[0] == "element":
            element = self.elements.get(qname_key)
            schema = self._convert_element(element) if element is not None else {}
        elif (simple_type := self.simple_types.get(qname_key)) is not None:
            schema = self._convert_simple_type(simple_type)
        else:
            schema = self._convert_complex_type(self.complex_types[qname_key])
        name = self._definition_name(key)
        schema.setdefault("title", _to_class_title(name))
        self._building_definitions.remove(key)
        self._built_definitions[key] = schema
        self._definitions[name] = schema
        return schema

    def _has_definition_ref(self, key: DefinitionKey) -> bool:
        ref = self._ref(key)
        return any(item.get("$ref") == ref for schema in self._definitions.values() for item in _schema_dicts(schema))

    def _convert_global_element_as_root(self, element: ET.Element, name: str) -> JsonSchema:
        schema = self._convert_element(element)
        if "$ref" in schema:
            schema = {"title": _to_class_title(name), "allOf": [schema]}
        else:
            schema.setdefault("title", _to_class_title(name))
        return schema

    def _convert_global_element_as_property(self, element: ET.Element) -> JsonSchema:
        schema = self._convert_element(element)
        if "$ref" in schema:
            return schema
        name = cast("str", element.get("name"))
        schema.setdefault("title", _to_class_title(name))
        return schema

    def _convert_element(self, element: ET.Element) -> JsonSchema:
        if ref := element.get("ref"):
            key = self._resolve_key(ref, self.elements, element=element)
            schema = self._schema_for_substitution_group(key) or {"$ref": self._element_ref(key)}
        else:
            schema = self._convert_declared_type(element)
        if alternative_schema := self._schema_for_alternatives(element, schema):
            schema = alternative_schema
        schema = self._apply_common_element_metadata(element, _copy_schema(schema))
        return self._apply_occurs(element, schema)

    def _schema_for_alternatives(self, element: ET.Element, fallback_schema: JsonSchema) -> JsonSchema | None:
        schemas = [
            schema
            for alternative in _xsd_children(element, "alternative")
            if (schema := self._convert_declared_type(alternative))
        ]
        if not schemas:
            return None
        if fallback_schema and fallback_schema not in schemas:
            schemas.append(fallback_schema)
        return schemas[0] if len(schemas) == 1 else {"anyOf": schemas}

    def _convert_declared_type(self, owner: ET.Element) -> JsonSchema:
        """Convert the `type` attribute or the inline simple or complex type of an element or alternative."""
        if type_name := owner.get("type"):
            return self._schema_for_qname(type_name, owner)
        if (simple_type := _first_xsd_child(owner, "simpleType")) is not None:
            return self._convert_simple_type(simple_type)
        if (complex_type := _first_xsd_child(owner, "complexType")) is not None:
            return self._convert_complex_type(complex_type)
        return {}

    def _apply_common_element_metadata(self, element: ET.Element, schema: JsonSchema) -> JsonSchema:
        if documentation := _documentation(element):
            schema["description"] = documentation
        default = element.get("default")
        self._apply_value_constraint(
            schema,
            "element",
            element.get("name"),
            default,
            element.get("fixed"),
            element.get("type"),
            _first_xsd_child(element, "simpleType") if default is not None else None,
            element,
        )
        if _xsd_boolean_attribute(element, "nillable"):
            schema = with_null(_copy_schema(schema), "type-list")
        if _xsd_boolean_attribute(element, "abstract"):
            schema["x-xsd-abstract"] = True
        return schema

    def _apply_value_constraint(  # noqa: PLR0917
        self,
        schema: JsonSchema,
        kind: str,
        name: str | None,
        default: str | None,
        fixed: str | None,
        type_name: str | None,
        simple_type: ET.Element | None,
        context: ET.Element,
    ) -> None:
        """Write the default and the fixed value of an element or attribute declaration to its schema."""
        if default is not None:
            self._warn_invalid_default(kind, name, default, type_name, simple_type, context)
            schema["default"] = self._parse_literal(default, schema, parse_temporal=True)
        if fixed is not None:
            fixed_value = self._parse_literal(fixed, schema)
            if isinstance(fixed_value, Decimal):
                schema["x-python-type"] = "Decimal"
            schema["const"] = fixed_value
            schema.setdefault("default", fixed_value)

    def _apply_occurs(self, element: ET.Element, schema: JsonSchema) -> JsonSchema:  # noqa: PLR6301
        occurs = _occurs(element)
        if not occurs.repeats:
            return schema
        min_occurs = (_safe_int(occurs.min_occurs) or 0) if occurs.min_occurs else 1
        max_occurs = cast("str", occurs.max_occurs)  # a repeating particle writes maxOccurs
        return _occurs_array_schema(schema, min_occurs, None if max_occurs == UNBOUNDED else _safe_int(max_occurs))

    def _convert_simple_type(self, simple_type: ET.Element) -> JsonSchema:
        schema: JsonSchema
        if (restriction := _first_xsd_child(simple_type, "restriction")) is not None:
            base_schema = self._restriction_base_schema(restriction)
            schema = self._apply_restriction_facets(restriction, base_schema)
        elif (list_element := _first_xsd_child(simple_type, "list")) is not None:
            item_type = list_element.get("itemType")
            item_schema = self._schema_for_qname(item_type, list_element) if item_type else {}
            if (inline_item_type := _first_xsd_child(list_element, "simpleType")) is not None:
                item_schema = self._convert_simple_type(inline_item_type)
            schema = {"type": "array", "items": item_schema}
        elif (union_element := _first_xsd_child(simple_type, "union")) is not None:
            schemas = []
            member_types = (union_element.get("memberTypes") or "").split()
            schemas.extend(self._schema_for_qname(member_type, union_element) for member_type in member_types)
            schemas.extend(self._convert_simple_type(child) for child in _xsd_children(union_element, "simpleType"))
            schema = {"anyOf": schemas} if schemas else {}
        else:
            schema = _copy_schema(STRING_SCHEMA)

        if documentation := _documentation(simple_type):
            schema = _copy_schema(schema)
            schema["description"] = documentation
        return schema

    def _restriction_base_schema(self, restriction: ET.Element) -> JsonSchema:
        if base := restriction.get("base"):
            key = self._resolve_key(base, self.simple_types, element=restriction)
            if key in self.simple_types:
                if self._type_definition_key(key) in self._building_definitions:
                    return _copy_schema(STRING_SCHEMA)
                return self._convert_simple_type(self.simple_types[key])
            return self._schema_for_qname(base, restriction)
        if (simple_type := _first_xsd_child(restriction, "simpleType")) is not None:
            return self._convert_simple_type(simple_type)
        return _copy_schema(STRING_SCHEMA)

    def _builtin_base_name(
        self,
        type_name: str | None,
        simple_type: ET.Element | None,
        context: ET.Element,
        seen: frozenset[QNameKey] = frozenset(),
    ) -> str | None:
        """Return the local name of the built-in type a declared simple type is or restricts; None for any other."""
        if type_name:
            builtin, key = self._builtin_qname(type_name, context)
            if builtin:
                return _local_name(type_name)
            if key not in self.simple_types or key in seen:
                return None
            simple_type = self.simple_types[key]
            seen |= {key}
        if simple_type is None or (restriction := _first_xsd_child(simple_type, "restriction")) is None:
            return None
        return self._builtin_base_name(
            restriction.get("base"), _first_xsd_child(restriction, "simpleType"), restriction, seen
        )

    def _warn_invalid_default(  # noqa: PLR0917
        self,
        kind: str,
        name: str | None,
        default: str,
        type_name: str | None,
        simple_type: ET.Element | None,
        context: ET.Element,
    ) -> None:
        """Warn when the default of a declaration of a built-in duration type is no lexical value of that type."""
        if (type_ := self._builtin_base_name(type_name, simple_type, context)) and (
            reason := invalid_duration_message(type_, default)
        ):
            warnings.warn(
                f"The default of {kind} {name!r} is kept as written, but {reason}",
                stacklevel=2,
            )

    def _apply_restriction_facets(self, restriction: ET.Element, schema: JsonSchema) -> JsonSchema:  # noqa: PLR0912
        schema = _copy_schema(schema)
        enum_values: list[Any] = []
        base_pattern = schema.get("pattern")
        first_pattern: str | None = None
        patterns: dict[str, None] | None = None
        for facet in restriction:
            if _namespace(facet.tag) != XML_SCHEMA_NAMESPACE or (value := facet.get("value")) is None:
                continue
            match facet_name := _local_name(facet.tag):
                case "enumeration":
                    enum_values.append(self._parse_literal(value, schema))
                case "pattern":
                    translated = _escape_xsd_anchors(value)
                    if _is_supported_pattern(translated):
                        if first_pattern is None:
                            first_pattern = translated
                        elif translated != first_pattern:
                            if patterns is None:
                                patterns = {first_pattern: None}
                            patterns[translated] = None
                case "length" | "minLength" | "maxLength":
                    self._set_length(schema, value, facet_name)
                case "totalDigits":
                    schema["x-xsd-totalDigits"] = _safe_int(value)
                case "fractionDigits":
                    schema["x-xsd-fractionDigits"] = _safe_int(value)
                case "minInclusive" | "maxInclusive" | "minExclusive" | "maxExclusive":
                    if schema.get("type") in {"integer", "number"}:
                        schema[_NUMERIC_FACET_KEYS[facet_name]] = self._parse_literal(value, schema)
        if patterns is not None:
            # Match the full XSD value; the lookahead also selects Pydantic's Python regex engine.
            schema["pattern"] = rf"(?=\A)(?:{'|'.join(patterns)})\Z"
        elif first_pattern is not None:
            schema["pattern"] = rf"\A(?:{first_pattern})$"
        if first_pattern is not None and base_pattern is not None and base_pattern != schema["pattern"]:
            schema["pattern"] = (
                rf"(?=\A(?:{_unanchor_xsd_pattern(base_pattern)})\Z)(?:{_unanchor_xsd_pattern(schema['pattern'])})\Z"
            )
        if enum_values:
            schema["enum"] = enum_values
        return schema

    @staticmethod
    def _set_length(schema: JsonSchema, value: str, facet_name: str) -> None:
        if (length := _safe_int(value)) is None:
            return
        min_key, max_key = ("minItems", "maxItems") if schema.get("type") == "array" else ("minLength", "maxLength")
        if facet_name != "maxLength":
            schema[min_key] = length
        if facet_name != "minLength":
            schema[max_key] = length

    def _parse_literal(self, value: str, schema: JsonSchema, *, parse_temporal: bool = False) -> Any:
        """Read a default or fixed value as a value of ``schema``: of the named simple type a reference names."""
        schema = self._literal_schema(schema)
        if any_of := schema.get("anyOf"):
            member = next((member for member in any_of if self._accepts(value, member)), {})
            return self._parse_literal(value, member, parse_temporal=parse_temporal)
        if parse_temporal and (parsed_temporal := self._parse_temporal_literal(value, schema)) is not None:
            return parsed_temporal
        match schema.get("type"):
            case "array":
                return self._parse_list_literal(value, schema, parse_temporal=parse_temporal)
            case "integer":
                parsed: Any = _safe_int(value)
            case "number" if schema.get("format") == "decimal":
                parsed = _safe_decimal(value)
            case "number":
                parsed = _safe_float(value, source_safe_non_finite=self.source_safe_non_finite)
            case "boolean":
                parsed = _safe_bool(value)
            case _:
                return value
        return parsed if parsed is not None else value

    @staticmethod
    def _parse_temporal_literal(value: str, schema: JsonSchema) -> _PythonExpression | None:
        if schema.get("type") != "string" or (reader := _TEMPORAL_READERS.get(schema.get("format"))) is None:
            return None
        return reader(value)

    def _literal_schema(self, schema: JsonSchema) -> JsonSchema:
        """Return the definition of the named simple type that ``schema`` refers to, else ``schema``."""
        if (ref := schema.get("$ref")) is not None and (key := self._simple_type_keys.get(ref)) is not None:
            return self._build_definition(key)
        return schema

    def _accepts(self, value: str, schema: JsonSchema) -> bool:
        """Return whether ``value`` is in the lexical space of the type of ``schema`` and meets its facets.

        XML Schema reads the value of a union as its first member that accepts it; no member: the text stays (#8253).
        """
        schema = self._literal_schema(schema)
        read = self._parse_literal(value, schema)
        if any_of := schema.get("anyOf"):
            accepted = any(self._accepts(value, member) for member in any_of)
        elif schema.get("type") == "array":
            accepted = all(self._accepts(item, schema.get("items", {})) for item in value.split())
        elif schema.get("type") == "string" and schema.get("format") in _TEMPORAL_READERS:
            accepted = self._parse_temporal_literal(value, schema) is not None
        else:
            accepted = schema.get("type", "string") == "string" or read != value
        return (
            accepted
            and ((pattern := schema.get("pattern")) is None or re.fullmatch(pattern, value) is not None)
            and ("enum" not in schema or read in schema["enum"])
            and all(
                test(read, schema[key]) for key, test in _xmlschema_literals.XSD_BOUND_TESTS.items() if key in schema
            )
            and all(
                test(len(read if isinstance(read, list) else value), schema[key])
                for key, test in _xmlschema_literals.XSD_LENGTH_TESTS.items()
                if key in schema
            )
        )

    def _parse_list_literal(self, value: str, schema: JsonSchema, *, parse_temporal: bool = False) -> list[Any]:
        items = schema.get("items")
        item_schema = items if isinstance(items, dict) else STRING_SCHEMA
        return [self._parse_literal(item, item_schema, parse_temporal=parse_temporal) for item in value.split()]

    def _new_object_schema(
        self,
        owner: ET.Element,
        *,
        mixed_owners: tuple[ET.Element, ...] | None = None,
        base_steps: Sequence[_ExtensionStep] = (),
    ) -> JsonSchema:
        steps = (*base_steps, (owner, mixed_owners or (owner,)))
        properties: JsonSchema = {}
        schema: JsonSchema = {"type": "object", "properties": properties}
        declarations: dict[str, list[_ElementDeclaration]] = {}
        element_step: dict[str, int] = {}
        attribute_schema: JsonSchema = {"properties": {}}
        attribute_step: dict[str, int] = {}
        for index, (step_owner, _) in enumerate(steps):
            self._apply_open_content(step_owner, schema)
            before_counts = {name: len(items) for name, items in declarations.items()}
            self._apply_model_group(step_owner, schema, declarations)
            element_step.update((n, index) for n, items in declarations.items() if len(items) > before_counts.get(n, 0))
            before_attrs = dict(attribute_schema["properties"])
            inherited_required = frozenset(attribute_schema.get("required", ())) if index else None
            self._apply_attributes(step_owner, attribute_schema, inherited_required=inherited_required)
            attribute_step.update(
                (n, index) for n, p in attribute_schema["properties"].items() if before_attrs.get(n) is not p
            )
        for name, name_declarations in declarations.items():
            properties[name] = _fold_declarations(name_declarations)
            if any(declaration.required for declaration in name_declarations):
                schema.setdefault("required", []).append(name)
        allowed_attrs = {n for n in attribute_schema["properties"] if attribute_step[n] >= element_step.get(n, -1)}
        properties.update((n, p) for n, p in attribute_schema["properties"].items() if n in allowed_attrs)
        if attribute_schema.get("additionalProperties"):
            schema["additionalProperties"] = True
        if attr_required := [n for n in attribute_schema.get("required", ()) if n in allowed_attrs]:
            schema["required"] = list(dict.fromkeys((*schema.get("required", ()), *attr_required)))
        for _, step_mixed_owners in steps:
            mixed_owner, *additional_owners = step_mixed_owners
            self._apply_mixed_content(mixed_owner, schema, *additional_owners)
        return schema

    def _extension_base_steps(
        self, extension: ET.Element, owner: ET.Element, base: str, extension_names: frozenset[_ElementNameKey]
    ) -> list[_ExtensionStep]:
        """Collect base `(owner, mixed_owners)` steps across extensions when any base redeclares ``extension_names``."""
        base_key = self._resolve_key(base, self.simple_types, self.complex_types, element=extension)
        current = self.complex_types.get(base_key)
        if current is owner:
            current = self._redefined_bases.get(("complexType", base_key))
        steps: list[_ExtensionStep] = []
        seen = {id(owner)}
        overlaps = False
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            if (node := self._extension_node_cache.get(id(current))) is None:
                cc = _first_xsd_child(current, "complexContent")
                child = _first_xsd_child(cc, "extension", "restriction") if cc is not None else None
                step_owner = child if child is not None else current
                mixed = (cc, current) if cc is not None and child is not None else (current,)
                next_type: ET.Element | None = None
                if child is not None and _local_name(child.tag) == "extension" and (next_base := child.get("base")):
                    next_key = self._resolve_key(next_base, self.simple_types, self.complex_types, element=child)
                    resolved = self.complex_types.get(next_key)
                    next_type = (
                        self._redefined_bases.get(("complexType", next_key)) if resolved is current else resolved
                    )
                node = ((step_owner, mixed), self._declared_element_names(step_owner), next_type)
                self._extension_node_cache[id(current)] = node
            step, step_names, current = node
            steps.append(step)
            overlaps = overlaps or not extension_names.isdisjoint(step_names)
        return list(reversed(steps)) if overlaps else []

    def _declared_element_names(self, owner: ET.Element, *, particle: bool = False) -> frozenset[_ElementNameKey]:
        """Collect `(local_name, expanded_name)` of element declarations reachable from ``owner``."""
        names: set[_ElementNameKey] = set()
        for child in owner:
            if not _occurs(child).may_occur:
                continue
            if _is_xsd_element(child, "sequence", "all", "choice") or (
                _is_xsd_element(child, "group") and not child.get("ref")
            ):
                names.update(self._declared_element_names(child, particle=True))
            elif _is_xsd_element(child, "group") and (ref := child.get("ref")):
                with self._redefinable("group", self.groups, ref, child) as target:
                    if target is not None:
                        names.update(self._declared_element_names(target))
            elif particle and _is_xsd_element(child, "element"):
                if ref := child.get("ref"):
                    names.add((_local_name(ref), self._resolve_key(ref, self.elements, element=child)))
                elif name := child.get("name"):
                    names.add((name, self._local_element_keys[id(child)]))
        return frozenset(names)

    def _convert_complex_type(self, complex_type: ET.Element) -> JsonSchema:
        if (complex_content := _first_xsd_child(complex_type, "complexContent")) is not None:
            return self._convert_complex_content(complex_content, complex_type)
        if (simple_content := _first_xsd_child(complex_type, "simpleContent")) is not None:
            return self._convert_simple_content(simple_content, complex_type)

        schema = self._new_object_schema(complex_type)
        if documentation := _documentation(complex_type):
            schema["description"] = documentation
        return schema

    def _convert_complex_content(self, complex_content: ET.Element, owner: ET.Element) -> JsonSchema:
        child = _first_xsd_child(complex_content, "extension", "restriction")
        if child is None:
            return self._new_object_schema(owner)

        if _local_name(child.tag) == "extension" and (base := child.get("base")):
            if (extension_names := self._declared_element_names(child)) and (
                base_steps := self._extension_base_steps(child, owner, base, extension_names)
            ):
                return self._new_object_schema(child, mixed_owners=(complex_content, owner), base_steps=base_steps)
            schema = self._new_object_schema(child, mixed_owners=(complex_content, owner))
            owner_key = self._key_for_declaration(self.complex_types, owner)
            base_key = self._resolve_key(base, self.simple_types, self.complex_types, element=child)
            if owner_key is not None and base_key == owner_key:
                base_complex_type = self._redefined_bases.get(("complexType", base_key))
                if base_complex_type is not None:
                    return {"allOf": [self._convert_complex_type(base_complex_type), schema]}
                return schema
            return {"allOf": [self._schema_for_qname(base, child), schema]}
        return self._new_object_schema(child, mixed_owners=(complex_content, owner))

    def _apply_open_content(self, owner: ET.Element, schema: JsonSchema) -> None:
        open_content = _first_xsd_child(owner, "openContent")
        if open_content is not None:
            if open_content.get("mode", "interleave") != "none" and _first_xsd_child(open_content, "any") is not None:
                schema["additionalProperties"] = True
            return
        if (
            self.default_open_content is not None
            and _first_xsd_child(self.default_open_content, "any") is not None
            and (
                self._has_explicit_content(owner) or _xsd_boolean_attribute(self.default_open_content, "appliesToEmpty")
            )
        ):
            schema["additionalProperties"] = True

    @staticmethod
    def _has_explicit_content(owner: ET.Element) -> bool:
        return _first_xsd_child(owner, "sequence", "all", "choice", "group") is not None

    def _inherited_simple_content_schema(self, child: ET.Element, owner: ET.Element) -> JsonSchema | None:
        """Copy only generated simple-content objects, preserving the ordinary scalar path."""
        if not (base := child.get("base")) or self._qname_namespace(base, child) == XML_SCHEMA_NAMESPACE:
            return None
        base_key = self._resolve_key(base, self.simple_types, self.complex_types, element=child)
        base_type = self.complex_types.get(base_key)
        if base_type is None or _first_xsd_child(base_type, "simpleContent") is None:
            return None
        if base_type is owner and (original := self._redefined_bases.get(("complexType", base_key))) is not None:
            return _copy_schema(self._convert_complex_type(original))
        definition_key = self._type_definition_key(base_key)
        if definition_key in self._building_definitions:
            return None
        schema = _copy_schema(self._build_definition(definition_key))
        schema.pop("title", None)
        return schema

    def _inherited_content_restriction(self, child: ET.Element, value_schema: JsonSchema) -> JsonSchema:
        """Apply derived facets to the scalar behind an inherited named simple type."""
        if (simple_type := _first_xsd_child(child, "simpleType")) is not None:
            return self._convert_simple_type(simple_type)
        if (ref := value_schema.get("$ref")) and (
            resolved := self._definitions.get(ref.removeprefix(definition_ref("definitions")))
        ) is not None:
            value_schema = _copy_schema(resolved)
            value_schema.pop("title", None)
        return value_schema

    def _convert_simple_content(self, simple_content: ET.Element, owner: ET.Element) -> JsonSchema:
        child = _first_xsd_child(simple_content, "extension", "restriction")
        inherited = self._inherited_simple_content_schema(child, owner) if child is not None else None
        if inherited is not None:
            value_schema = inherited["properties"]["value"]
        elif child is None:
            value_schema = _copy_schema(STRING_SCHEMA)
        elif base := child.get("base"):
            value_schema = self._schema_for_qname(base, child)
        elif (simple_type := _first_xsd_child(child, "simpleType")) is not None:
            value_schema = self._convert_simple_type(simple_type)
        else:
            value_schema = _copy_schema(STRING_SCHEMA)
        if child is not None and _local_name(child.tag) == "restriction":
            if inherited is not None:
                value_schema = self._inherited_content_restriction(child, value_schema)
            value_schema = self._apply_restriction_facets(child, value_schema)

        if inherited is None:
            schema: JsonSchema = {"type": "object", "properties": {"value": value_schema}, "required": ["value"]}
        else:
            schema = inherited
            schema["properties"]["value"] = value_schema
        inherited_required = frozenset(schema["required"]) if inherited is not None else None
        self._apply_attributes(owner, schema, inherited_required=inherited_required)
        if child is not None:
            self._apply_attributes(child, schema, inherited_required=inherited_required)
        return schema

    def _apply_model_group(
        self,
        owner: ET.Element,
        schema: JsonSchema,
        declarations: dict[str, list[_ElementDeclaration]],
        *,
        occurrence: _OccurrenceContext = DEFAULT_OCCURRENCE,
        particle: bool = False,
    ) -> None:
        for child in owner:
            if _is_xsd_element(child, "sequence", "all", "choice"):
                self._apply_particle(child, schema, declarations, occurrence=occurrence)
            elif _is_xsd_element(child, "group"):
                self._apply_group(child, schema, declarations, occurrence=occurrence)
            elif particle and _is_xsd_element(child, "element"):
                self._add_property_from_element(child, declarations, occurrence=occurrence)
            elif particle and _is_xsd_element(child, "any") and _occurs(child).may_occur:
                schema["additionalProperties"] = True

    def _apply_particle(
        self,
        particle: ET.Element,
        schema: JsonSchema,
        declarations: dict[str, list[_ElementDeclaration]],
        *,
        occurrence: _OccurrenceContext,
    ) -> None:
        if (child_occurrence := self._child_occurrence(particle, occurrence)) is not None:
            self._apply_model_group(particle, schema, declarations, occurrence=child_occurrence, particle=True)

    def _apply_group(
        self,
        group: ET.Element,
        schema: JsonSchema,
        declarations: dict[str, list[_ElementDeclaration]],
        *,
        occurrence: _OccurrenceContext,
    ) -> None:
        if (child_occurrence := self._child_occurrence(group, occurrence)) is None:
            return
        if not (ref := group.get("ref")):
            self._apply_particle(group, schema, declarations, occurrence=child_occurrence)
            return
        with self._redefinable("group", self.groups, ref, group) as target:
            if target is not None:
                self._apply_model_group(target, schema, declarations, occurrence=child_occurrence)

    def _child_occurrence(self, owner: ET.Element, occurrence: _OccurrenceContext) -> _OccurrenceContext | None:
        """Combine a particle's or group's occurs with its parent's; None when it may not occur."""
        occurs = _occurs(owner)
        if not occurs.may_occur:
            return None
        required = occurrence.required and not occurs.optional and _local_name(owner.tag) != "choice"
        repeating = occurs.repeats
        min_items = self._combine_min_items(
            occurrence.min_items, occurs.min_occurs if occurrence.min_items is not None or repeating else None
        )
        max_items = self._combine_max_items(occurrence.max_items, occurs.max_occurs if repeating else None)
        return _OccurrenceContext(
            required,
            occurrence.repeating or repeating,
            min_items if required else None,
            max_items,
            (*occurrence.path, owner),
        )

    @contextlib.contextmanager
    def _redefinable(
        self, kind: str, registry: dict[QNameKey, ET.Element], ref: str, owner: ET.Element
    ) -> Generator[ET.Element | None]:
        """Yield the declaration `ref` names, or its redefined base inside the declaration's own expansion."""
        marker = (kind, self._resolve_key(ref, registry, element=owner))
        if marker in self._active_refs:
            yield self._redefined_bases.get(marker)
        else:
            self._active_refs.add(marker)
            try:
                yield registry.get(marker[1])
            finally:
                self._active_refs.remove(marker)

    def _add_property_from_element(
        self,
        element: ET.Element,
        declarations: dict[str, list[_ElementDeclaration]],
        *,
        occurrence: _OccurrenceContext,
    ) -> None:
        occurs = _occurs(element)
        if not occurs.may_occur:
            return
        name = element.get("name") or _local_name(element.get("ref", ""))
        if not name:
            return
        property_schema = self._convert_element(element)
        if occurrence.repeating:
            property_schema = self._repeat_property_schema(
                property_schema,
                min_items=None if occurs.optional else occurrence.min_items,
                max_items=occurrence.max_items,
            )
        expanded_name = (
            self._resolve_key(ref, self.elements, element=element)
            if (ref := element.get("ref"))
            else self._local_element_keys[id(element)]
        )
        declarations.setdefault(name, []).append(
            _ElementDeclaration(
                occurrence.path, property_schema, occurrence.required and not occurs.optional, expanded_name
            )
        )

    def _apply_attributes(
        self, owner: ET.Element, schema: JsonSchema, *, inherited_required: frozenset[str] | None = None
    ) -> None:
        for child in owner:
            if _is_xsd_element(child, "attribute"):
                if inherited_required is not None and child.get("use") == "prohibited":
                    name = child.get("name") or _local_name(child.get("ref", ""))
                    schema.get("properties", {}).pop(name, None)
                self._add_attribute(child, schema, inherited_required=inherited_required)
            elif _is_xsd_element(child, "attributeGroup"):
                self._apply_attribute_group(child, schema, inherited_required=inherited_required)
            elif _is_xsd_element(child, "anyAttribute"):
                schema["additionalProperties"] = True

    def _apply_attribute_group(
        self, attribute_group: ET.Element, schema: JsonSchema, *, inherited_required: frozenset[str] | None = None
    ) -> None:
        ref = attribute_group.get("ref")
        if not ref:
            self._apply_attributes(attribute_group, schema, inherited_required=inherited_required)
            return
        with self._redefinable("attributeGroup", self.attribute_groups, ref, attribute_group) as target:
            if target is not None:
                self._apply_attributes(target, schema, inherited_required=inherited_required)

    def _add_attribute(
        self, attribute: ET.Element, schema: JsonSchema, *, inherited_required: frozenset[str] | None = None
    ) -> None:
        if attribute.get("use") == "prohibited":
            return
        ref = attribute.get("ref")
        source_attribute = (
            self.attributes.get(self._resolve_key(ref, self.attributes, element=attribute)) if ref else None
        )
        if source_attribute is None:
            source_attribute = attribute
        name = attribute.get("name") or source_attribute.get("name") or _local_name(ref or "")
        if not name:
            return
        use = attribute.get("use") or source_attribute.get("use")
        simple_type = None
        type_owner = attribute if attribute.get("type") else source_attribute
        if type_name := type_owner.get("type"):
            attribute_schema = self._schema_for_qname(type_name, type_owner)
        else:
            simple_type = _first_xsd_child(attribute, "simpleType")
            if simple_type is None:
                simple_type = _first_xsd_child(source_attribute, "simpleType")
            attribute_schema = self._convert_simple_type(simple_type) if simple_type is not None else STRING_SCHEMA
        attribute_schema = _copy_schema(attribute_schema)
        if documentation := _documentation(attribute) or _documentation(source_attribute):
            attribute_schema["description"] = documentation
        default = attribute.get("default")
        if default is None and "default" not in attribute.attrib and "fixed" not in attribute.attrib:
            default = source_attribute.get("default")
        fixed = attribute.get("fixed")
        if fixed is None and "fixed" not in attribute.attrib:
            fixed = source_attribute.get("fixed")
        self._apply_value_constraint(
            attribute_schema, "attribute", name, default, fixed, type_name, simple_type, type_owner
        )
        schema.setdefault("properties", {})[name] = attribute_schema
        if use == "required" and (inherited_required is None or name not in inherited_required):
            schema.setdefault("required", []).append(name)

    @staticmethod
    def _apply_mixed_content(
        owner: ET.Element,
        schema: JsonSchema,
        *additional_owners: ET.Element,
    ) -> None:
        for candidate in (owner, *additional_owners):
            if _xsd_boolean_attribute(candidate, "mixed"):
                schema.setdefault("properties", {})["value"] = _copy_schema(STRING_SCHEMA)
                return

    def _schema_for_substitution_group(self, head_key: QNameKey) -> JsonSchema | None:
        member_keys = self.substitution_groups.get(head_key)
        if not member_keys:
            return None
        schemas = []
        head_element = self.elements.get(head_key)
        if head_element is not None and not _xsd_boolean_attribute(head_element, "abstract"):
            schemas.append({"$ref": self._element_ref(head_key)})
        schemas.extend({"$ref": self._element_ref(key)} for key in sorted(member_keys, key=self._sort_key))
        return {"anyOf": schemas} if len(schemas) > 1 else schemas[0]

    def _combine_max_items(self, parent_max_items: int | None, max_occurs: str | None) -> int | None:  # noqa: PLR6301
        if max_occurs is None:
            return parent_max_items
        if max_occurs == UNBOUNDED or parent_max_items is None:
            return None
        max_items = _safe_int(max_occurs)
        if max_items is None:
            return parent_max_items
        return parent_max_items * max_items

    def _combine_min_items(self, parent_min_items: int | None, min_occurs: str | None) -> int | None:  # noqa: PLR6301
        if min_occurs is None:
            return parent_min_items
        min_items = _safe_int(min_occurs)
        if min_items is None:
            return parent_min_items
        return parent_min_items * min_items if parent_min_items is not None else min_items

    def _repeat_property_schema(
        self,
        schema: JsonSchema,
        *,
        min_items: int | None,
        max_items: int | None,
    ) -> JsonSchema:
        occurs_array = _is_occurs_array(schema)
        if not occurs_array:
            array_schema: JsonSchema = {"type": "array", "items": schema, INTERNAL_OCCURS_ARRAY: True}
        else:
            array_schema = _copy_schema(schema)
        if min_items is not None:
            self._set_repeated_bound(array_schema, "minItems", min_items)
        if max_items is None:
            array_schema.pop("maxItems", None)
        elif not occurs_array or "maxItems" in array_schema:
            self._set_repeated_bound(array_schema, "maxItems", max_items)
        return array_schema

    @staticmethod
    def _set_repeated_bound(schema: JsonSchema, key: str, value: int) -> None:
        current = schema.get(key)
        schema[key] = current * value if isinstance(current, int) else value

    def _builtin_qname(self, qname: str, element: ET.Element) -> tuple[bool, QNameKey]:
        """Return whether a qname names a built-in type, and the key of the type it resolves to.

        A name in the XML Schema namespace does, and so does a name in no namespace (written without a prefix where
        no default namespace is declared, outside a document included without a targetNamespace) of a built-in type
        that no type of the schema declares.
        """
        namespace = self._qname_namespace(qname, element)
        key = self._resolve_key(qname, self.simple_types, self.complex_types, element=element)
        return namespace == XML_SCHEMA_NAMESPACE or (
            namespace is None
            and _local_name(qname) in BUILTIN_TYPE_SCHEMAS
            and key not in self.simple_types
            and key not in self.complex_types
        ), key

    def _schema_for_qname(self, qname: str, element: ET.Element) -> JsonSchema:
        builtin, key = self._builtin_qname(qname, element)
        if builtin:
            return self._builtin_type_schema(_local_name(qname), default=STRING_SCHEMA)
        if key in self.simple_types or key in self.complex_types:
            return {"$ref": self._ref(self._type_definition_key(key))}
        return self._builtin_type_schema(_local_name(qname), default={})

    def _builtin_type_schema(self, local: str, *, default: JsonSchema) -> JsonSchema:
        schema = _copy_schema(BUILTIN_TYPE_SCHEMAS.get(local, default))
        if local == "dateTime" and self.use_xmlschema_datetime_default:
            schema["x-python-type"] = "datetime"
        return schema

    def _qname_namespace(self, qname: str, element: ET.Element) -> str | None:
        """Return the namespace of a QName written on ``element``.

        XML Schema 1.0 Part 1, section 3.15.3, "QName Interpretation": a prefix stands for the namespace bound to it
        where the name is written, and a name without a prefix is in the default namespace declared there (clause
        2.2.1). Where no default namespace is declared, or ``xmlns=""`` undeclares it (Namespaces in XML 1.0, section
        6.2), the name is in no namespace (clause 2.2.2), which in a document included without a targetNamespace
        stands for the including schema's target namespace (section 4.2.1, src-include 3.2; XML Schema 1.1 Part 1,
        section 4.2.3, note (b)), also through nested includes.
        """
        prefix = qname.split(":", maxsplit=1)[0] if ":" in qname else ""
        if namespace := self._namespaces_for(element).get(prefix):
            return namespace
        return None if prefix else self._chameleon_namespaces.get(id(element))

    def _qname_key(self, qname: str, element: ET.Element) -> QNameKey:
        return (self._qname_namespace(qname, element), _local_name(qname))

    def _resolve_key(self, qname: str, *registries: dict[QNameKey, ET.Element], element: ET.Element) -> QNameKey:
        return self._resolve_registered_key(self._qname_key(qname, element), *registries)

    @staticmethod
    def _resolve_registered_key(key: QNameKey, *registries: dict[QNameKey, ET.Element]) -> QNameKey:
        if any(key in registry for registry in registries):
            return key
        namespace, local = key
        if namespace is not None:
            return key
        matches = {candidate for registry in registries for candidate in registry if candidate[1] == local}
        if len(matches) == 1:
            return next(iter(matches))
        return key

    def _resolved_referenced_elements(self) -> set[QNameKey]:
        resolved = {self._resolve_registered_key(ref, self.elements) for ref in self.referenced_elements}
        for ref in tuple(resolved):
            resolved.update(self.substitution_groups.get(ref, set()))
        return resolved

    @staticmethod
    def _key_for_declaration(registry: dict[QNameKey, ET.Element], declaration: ET.Element) -> QNameKey | None:
        return next((key for key, element in registry.items() if element is declaration), None)

    @staticmethod
    def _type_definition_key(key: QNameKey) -> DefinitionKey:
        return ("type", key[0], key[1])

    @staticmethod
    def _element_definition_key(key: QNameKey) -> DefinitionKey:
        return ("element", key[0], key[1])

    def _definition_name(self, key: DefinitionKey) -> str:
        return self._definition_names.get(key, key[2])

    def _ref(self, key: DefinitionKey) -> str:
        return definition_ref("definitions", self._definition_name(key))

    def _element_ref(self, key: QNameKey) -> str:
        return self._ref(self._element_definition_key(key))

    def _namespaces_for(self, element: ET.Element) -> dict[str, str]:
        return self._element_namespaces.get(id(element), self.namespaces)

    @staticmethod
    def _sort_key(key: QNameKey) -> tuple[str, str]:
        namespace, local = key
        return namespace or "", local

    @staticmethod
    def _definition_sort_key(key: DefinitionKey) -> tuple[str, str, str]:
        kind, namespace, local = key
        return namespace or "", local, kind


class XMLSchemaParser(JsonSchemaParser):
    """Parse XML Schema documents by converting them to JSON Schema first."""

    _config_class_name = "XMLSchemaParserConfig"
    _cache_parsed_sources_from_path: ClassVar[bool] = True

    def __init__(
        self,
        source: str | Path | list[Path] | ParseResult,
        *,
        config: XMLSchemaParserConfig | None = None,
        **options: Unpack[XMLSchemaParserConfigDict],
    ) -> None:
        """Initialize the XML Schema parser with JSON Schema parser configuration."""
        if config is None:
            self.use_xmlschema_datetime_default = options.get("target_datetime_class") is None
            options.setdefault("target_datetime_class", DatetimeClassType.Awaredatetime)
        else:
            self.use_xmlschema_datetime_default = config.target_datetime_class is None
            if self.use_xmlschema_datetime_default:
                config_updates: dict[str, Any] = {"target_datetime_class": DatetimeClassType.Awaredatetime}
                config = config.model_copy(update=config_updates)
        super().__init__(source=source, config=config, **options)

    def _converter_options(self) -> dict[str, Any]:
        config = cast("XMLSchemaParserConfig", self.config)
        return {
            "xmlschema_version": config.xmlschema_version,
            "schema_version_mode": config.schema_version_mode,
            "use_xmlschema_datetime_default": self.use_xmlschema_datetime_default,
            "source_safe_non_finite": True,
            "input_files": self._input_files if self.untrusted_input else None,
        }

    def _source_from_xml_path(self, path: Path) -> Source:
        relative_path = path.relative_to(self.base_path)
        if (data := self._prefetched_data(path)) is not None or not self._use_parsed_source_cache:
            return Source(path=relative_path, text=_read_xml_text(path, self.encoding, data))
        raw_data = _load_xml_schema_data_from_path(path, self.base_path, self.encoding, **self._converter_options())
        return Source(path=relative_path, raw_data=raw_data)

    @property
    def iter_source(self) -> Iterator[Source]:
        """Iterate over XML Schema sources with XML encoding detection for local files."""
        match self.source:
            case Path() as path:
                if path.is_dir():
                    for file_path, _ in self._directory_input_files(path):
                        yield self._source_from_xml_path(file_path)
                else:
                    yield self._source_from_xml_path(path)
            case list() as paths:
                for path in paths:
                    yield self._source_from_xml_path(path)
            case _:
                yield from super().iter_source

    def parse_raw(self) -> None:
        """Parse all XML Schema input sources into data models."""
        options = self._converter_options()
        if isinstance(self.source, str) and (document := self._input_file_document()) is not None:
            options["detected_file"] = self.base_path / document
        _schema_documents.parse_converted_sources(
            self, lambda: _XMLSchemaConverter(self.base_path, self.encoding, **options)
        )
        self._register_runtime_expression_imports()

    def _register_runtime_expression_imports(self) -> None:
        """Prepare XML expressions once so repeated field import collection stays constant time."""
        # Share immutable expressions within this generation without retaining schemas in a global cache.
        prepared_patterns: dict[str, PythonRuntimeExpression] = {}
        set_type_expressions = self._graph_builder.set_type_expressions
        for model in self.results:
            for field in model.fields:
                if (prepare_patterns := field.PREPARE_PYTHON_PATTERNS) is not None:
                    # Only combined XSD patterns use this prefix; single patterns keep their existing representation.
                    prepare_patterns(field, r"(?=\A", prepared_patterns)
                    for data_type in field.data_type.all_data_types:
                        if (
                            data_type.kwargs
                            and isinstance(pattern := data_type.kwargs.get("pattern"), str)
                            and (compiled := prepared_patterns.get(pattern)) is not None
                        ):
                            set_type_expressions(
                                data_type,
                                kwargs={**data_type.kwargs, "pattern": compiled},
                                runtime_expression_imports=(*data_type.runtime_expression_imports, compiled.import_),
                            )


__all__ = ["XMLSchemaParser", "convert_xml_schema_data", "detect_xmlschema_version", "is_xml_schema_text"]
